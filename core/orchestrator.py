"""Orquestração multiagente local (Sprint 9 — canônica).

Planner/DAG determinístico + Supervisor (autoridade única de estado) + Leases com fencing
sobre recursos lógicos (single-writer) + retry/idempotência por classe de efeito + controle
humano (pause/resume/cancel/takeover) + event stream auditável, TUDO stdlib e Python 3.9.

Princípios (extraídos como INVARIANTES, não como frameworks):
  - estado AUTORITATIVO de Task/Lease vive em tabelas (`orchestration_tasks/leases`), não
    escondido em JSON; a trilha auditável reusa `operational_events` + `AuditTrail`;
  - o SUPERVISOR é a única autoridade que muda o estado de uma Task; agentes/executores
    apenas produzem resultado — nunca mudam o estado autoritativo;
  - fencing token = GERAÇÃO da posse de um recurso (monotônico, persistido); um holder cujo
    lease expirou/foi superado NÃO consegue mais gravar (write-fencing);
  - retry consulta a CLASSE DE EFEITO: efeito externo já comprometido nunca repete; ação de
    risco reusa o Approval Gate existente (single-use);
  - concorrência é COOPERATIVA/serializada (sem threads reais) → determinística e empacotável;
  - o clock é injetável (testes deterministas de TTL/timeout).

Não implementa: threads/broker/cluster/Redis/Celery/Prefect/Temporal/LangGraph/RAG.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Callable, Optional

from .audit import AuditTrail, novo_task_id, redigir

# ---------------------------------------------------------------------------
# Estados, transições e classes de efeito (contratos tipados).
# ---------------------------------------------------------------------------
PENDING = "PENDING"
READY = "READY"
RUNNING = "RUNNING"
SUCCEEDED = "SUCCEEDED"
FAILED = "FAILED"
CANCELLED = "CANCELLED"
PAUSED = "PAUSED"
BLOCKED_APPROVAL = "BLOCKED_APPROVAL"

_TERMINAIS = frozenset({SUCCEEDED, CANCELLED})

# Transições VÁLIDAS (única autoridade = Supervisor).
_TRANSICOES = {
    PENDING: {READY, BLOCKED_APPROVAL, CANCELLED, PAUSED, FAILED},
    READY: {RUNNING, CANCELLED, PAUSED, BLOCKED_APPROVAL, FAILED},
    RUNNING: {SUCCEEDED, FAILED, CANCELLED, PAUSED, READY},   # READY = re-enfileirar (restart)
    BLOCKED_APPROVAL: {READY, RUNNING, CANCELLED, FAILED},
    PAUSED: {READY, RUNNING, CANCELLED},
    FAILED: {READY, CANCELLED},            # READY = retry
    SUCCEEDED: set(),
    CANCELLED: set(),
}

# Classes de efeito (governam retry/idempotência).
INTERNAL = "INTERNAL"                        # pura → re-executa livre
IDEMPOTENT_EXTERNAL = "IDEMPOTENT_EXTERNAL"  # externa sem efeito colateral → re-executa
EXTERNAL_SIDE_EFFECT = "EXTERNAL_SIDE_EFFECT"  # efeito externo → NÃO repete se committed
REQUIRES_HUMAN_APPROVAL = "REQUIRES_HUMAN_APPROVAL"  # exige Approval Gate (single-use)
_EFFECT_CLASSES = frozenset({INTERNAL, IDEMPOTENT_EXTERNAL, EXTERNAL_SIDE_EFFECT,
                             REQUIRES_HUMAN_APPROVAL})

# Kinds de evento (auditáveis em operational_events).
EV_TASK_CREATED = "orch.task_created"
EV_STATE = "orch.task_state"
EV_LEASE_ACQUIRED = "orch.lease_acquired"
EV_LEASE_RENEWED = "orch.lease_renewed"
EV_LEASE_RELEASED = "orch.lease_released"
EV_LEASE_EXPIRED = "orch.lease_expired"
EV_FENCING_REJECT = "orch.fencing_rejected"
EV_RETRY = "orch.retry"
EV_TIMEOUT = "orch.timeout"
EV_BUDGET = "orch.budget_exceeded"
EV_LOOP_GUARD = "orch.loop_guard"
EV_APPROVAL_REQ = "orch.approval_requested"
EV_EFFECT_COMMITTED = "orch.effect_committed"
EV_CANCEL = "orch.cancel"
EV_PAUSE = "orch.pause"
EV_RESUME = "orch.resume"
EV_TAKEOVER = "orch.takeover"
EV_DAG_FAILED = "orch.dag_failed"


class OrchestratorError(Exception):
    """Violação de contrato de orquestração (transição inválida, DAG cíclico, etc.)."""


def novo_dag_id() -> str:
    return "dag-" + uuid.uuid4().hex[:12]


# ---------------------------------------------------------------------------
# Contratos de dados (mínimos, tipados).
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Resource:
    """Recurso lógico compartilhado; `single_writer` exige lease exclusivo para escrever."""
    resource_id: str
    capacity: int = 1
    single_writer: bool = True


@dataclass
class AgentResult:
    ok: bool
    output: Optional[dict] = None
    error: Optional[str] = None
    external_effect: bool = False          # o executor efetivou um efeito externo?


@dataclass(frozen=True)
class Agent:
    """Executor de uma capability. `fn(task, ctx) -> AgentResult`. Em produção, `fn` encapsula
    um `SpecialistBase.executar`/`Specialist.atender` (reuso do Specialist SDK; sem registry novo)."""
    capability: str
    fn: Callable
    resource_id: Optional[str] = None      # recurso exigido (lease) quando houver efeito/estado

    def executar(self, task: dict, ctx: dict) -> AgentResult:
        r = self.fn(task, ctx)
        return r if isinstance(r, AgentResult) else AgentResult(**r)


def nova_task(capability: str, *, dag_id: str = None, deps=None, input: dict = None,
              effect_class: str = INTERNAL, idempotency_key: str = None,
              max_attempts: int = 1, budget_calls: int = None, approval_id: str = None,
              correlation_id: str = None, deadline_ts: float = None) -> dict:
    """Cria o dict de uma Task no estado inicial PENDING (contrato de entrada do Supervisor)."""
    if effect_class not in _EFFECT_CLASSES:
        raise OrchestratorError(f"effect_class inválida: {effect_class!r}")
    return {
        "task_id": novo_task_id(), "dag_id": dag_id, "capability": capability,
        "state": PENDING, "deps": list(deps or []), "input": dict(input or {}),
        "output": None, "effect_class": effect_class, "idempotency_key": idempotency_key,
        "effect_committed": 0, "attempts": 0, "max_attempts": int(max_attempts),
        "deadline_ts": deadline_ts, "budget_calls": budget_calls, "approval_id": approval_id,
        "correlation_id": correlation_id, "erro": None,
    }


# ---------------------------------------------------------------------------
# Persistência ↔ dict de Task (serialização das listas/deps).
# ---------------------------------------------------------------------------
def _para_row(task: dict) -> dict:
    import json
    d = dict(task)
    d["deps_json"] = json.dumps(list(task.get("deps") or []))
    d["input_json"] = json.dumps(task.get("input") or {}, ensure_ascii=False, default=str)
    d["output_json"] = (json.dumps(task["output"], ensure_ascii=False, default=str)
                        if task.get("output") is not None else None)
    return d


def _de_row(row: dict) -> dict:
    import json
    if row is None:
        return None
    t = dict(row)
    t["deps"] = json.loads(t.get("deps_json") or "[]")
    t["input"] = json.loads(t.get("input_json") or "{}")
    t["output"] = json.loads(t["output_json"]) if t.get("output_json") else None
    return t


# ---------------------------------------------------------------------------
# Lease Manager — acquire/renew/release/expire/recover + write-fencing.
# ---------------------------------------------------------------------------
class LeaseManager:
    def __init__(self, store, clock: Callable[[], float] = time.time,
                 ttl: float = 30.0, emit: Callable = None) -> None:
        self.store = store
        self.clock = clock
        self.ttl = float(ttl)
        self._emit = emit or (lambda *a, **k: None)

    def acquire(self, resource_id: str, owner_task_id: str, ttl: float = None):
        agora = self.clock()
        expira = agora + float(ttl if ttl is not None else self.ttl)
        lease = self.store.lease_acquire(resource_id, owner_task_id, expira, agora)
        if lease is not None:
            self._emit(EV_LEASE_ACQUIRED, task_id=owner_task_id, resource_id=resource_id,
                       detalhe={"fencing_token": lease["fencing_token"], "expires_at": expira})
        return lease

    def renew(self, lease: dict, ttl: float = None) -> bool:
        agora = self.clock()
        expira = agora + float(ttl if ttl is not None else self.ttl)
        ok = self.store.lease_renew(lease["resource_id"], lease["owner_task_id"],
                                    lease["fencing_token"], expira, agora)
        if ok:
            lease["expires_at"] = expira
            self._emit(EV_LEASE_RENEWED, task_id=lease["owner_task_id"],
                       resource_id=lease["resource_id"], detalhe={"expires_at": expira})
        return ok

    def release(self, lease: dict) -> bool:
        ok = self.store.lease_release(lease["resource_id"], lease["owner_task_id"],
                                      lease["fencing_token"])
        if ok:
            self._emit(EV_LEASE_RELEASED, task_id=lease["owner_task_id"],
                       resource_id=lease["resource_id"],
                       detalhe={"fencing_token": lease["fencing_token"]})
        return ok

    def pode_escrever(self, resource_id: str, fencing_token: int) -> bool:
        """Write-fencing: só o holder ATUAL (não expirado, token vigente) grava."""
        ok = self.store.lease_write_valido(resource_id, fencing_token, self.clock())
        if not ok:
            self._emit(EV_FENCING_REJECT, resource_id=resource_id,
                       detalhe={"fencing_token": fencing_token})
        return ok

    def recuperar_expirados(self) -> list:
        ids = self.store.leases_expirar(self.clock())
        for rid in ids:
            self._emit(EV_LEASE_EXPIRED, resource_id=rid, detalhe={})
        return ids


# ---------------------------------------------------------------------------
# Supervisor — autoridade única de estado + execução do DAG.
# ---------------------------------------------------------------------------
class Supervisor:
    def __init__(self, store, agents: dict, clock: Callable[[], float] = time.time,
                 ttl_lease: float = 30.0, max_tasks: int = 100, max_iteracoes: int = 500,
                 auditoria: AuditTrail = None, actor: str = "supervisor") -> None:
        self.store = store
        self.agents = dict(agents or {})
        self.clock = clock
        self.max_tasks = int(max_tasks)
        self.max_iteracoes = int(max_iteracoes)
        self.auditoria = auditoria if auditoria is not None else AuditTrail()
        self.actor = actor
        self.leases = LeaseManager(store, clock=clock, ttl=ttl_lease, emit=self._emit)

    # -- eventos / auditoria ---------------------------------------------
    def _emit(self, kind: str, task_id: str = None, resource_id: str = None,
              detalhe: dict = None) -> None:
        import json
        payload = dict(detalhe or {})
        if resource_id:
            payload["resource_id"] = resource_id
        det = redigir(json.dumps(payload, ensure_ascii=False, default=str))
        try:
            self.store.salvar_evento(request_id=None, solicitacao_id=task_id,
                                     modulo="orchestrator", evento=kind, detalhe=det)
        except Exception:   # noqa: BLE001 — falha de auditoria não derruba a orquestração
            pass
        try:
            self.auditoria.registrar(correlation_id=(task_id or "orch"), actor=self.actor,
                                     intent=kind, capability="orchestrator", risk="baixo",
                                     decision="orch", status="ok", task_id=task_id)
        except Exception:   # noqa: BLE001
            pass

    # -- autoridade de estado --------------------------------------------
    def _transicionar(self, task: dict, novo: str, **campos) -> dict:
        atual = task["state"]
        if novo != atual and novo not in _TRANSICOES.get(atual, set()):
            raise OrchestratorError(f"transição inválida: {atual} -> {novo} (task {task['task_id']})")
        task = dict(task)
        task["state"] = novo
        task.update(campos)
        self.store.task_upsert(_para_row(task))
        self._emit(EV_STATE, task_id=task["task_id"],
                   detalhe={"de": atual, "para": novo, "attempts": task.get("attempts"),
                            "erro": task.get("erro")})
        return task

    def _get(self, task_id: str) -> dict:
        return _de_row(self.store.task_get(task_id))

    # -- submissão de DAG ------------------------------------------------
    def submeter_dag(self, tasks: list, dag_id: str = None) -> str:
        dag_id = dag_id or novo_dag_id()
        tasks = [dict(t) for t in tasks]
        if len(tasks) > self.max_tasks:
            raise OrchestratorError(f"DAG excede max_tasks ({self.max_tasks})")
        ids = {t["task_id"] for t in tasks}
        # arestas válidas + detecção de ciclo (Kahn).
        for t in tasks:
            for d in t.get("deps") or []:
                if d not in ids:
                    raise OrchestratorError(f"dependência inexistente: {d}")
        if _tem_ciclo(tasks):
            raise OrchestratorError("DAG cíclico rejeitado")
        for t in tasks:
            t["dag_id"] = dag_id
            t["state"] = PENDING
            self.store.task_upsert(_para_row(t))
            self._emit(EV_TASK_CREATED, task_id=t["task_id"],
                       detalhe={"dag_id": dag_id, "capability": t["capability"],
                                "deps": t.get("deps"), "effect_class": t.get("effect_class")})
        return dag_id

    # -- execução de UMA task --------------------------------------------
    def executar_task(self, task_id: str) -> dict:
        task = self._get(task_id)
        if task is None:
            raise OrchestratorError(f"task inexistente: {task_id}")
        if task["state"] in (CANCELLED, PAUSED, SUCCEEDED):
            return task
        # Timeout/deadline.
        if task.get("deadline_ts") is not None and self.clock() > task["deadline_ts"]:
            self._emit(EV_TIMEOUT, task_id=task_id, detalhe={"deadline_ts": task["deadline_ts"]})
            return self._transicionar(task, FAILED, erro="timeout")
        # Idempotência de efeito externo já comprometido → NÃO reexecuta o efeito.
        if task["effect_class"] == EXTERNAL_SIDE_EFFECT and int(task.get("effect_committed") or 0):
            self._emit(EV_EFFECT_COMMITTED, task_id=task_id, detalhe={"replay": True})
            return self._transicionar(task if task["state"] in (READY, RUNNING, FAILED, PENDING)
                                      else task, SUCCEEDED)
        # Ação de risco → reusa o Approval Gate existente (single-use).
        if task["effect_class"] == REQUIRES_HUMAN_APPROVAL:
            bloqueio = self._checar_aprovacao(task)
            if bloqueio is not None:
                return bloqueio
        # Aquisição de lease (single-writer) quando a capability declara recurso.
        agent = self.agents.get(task["capability"])
        if agent is None:
            return self._transicionar(task, FAILED, erro=f"sem_agente:{task['capability']}")
        lease = None
        if agent.resource_id:
            lease = self.leases.acquire(agent.resource_id, task_id)
            if lease is None:
                return task   # recurso ocupado → permanece READY (tenta depois)
        task = self._transicionar(task, RUNNING, attempts=int(task.get("attempts") or 0) + 1)
        try:
            ctx = {"lease": lease, "clock": self.clock, "leases": self.leases}
            res = agent.executar(task, ctx)
        except Exception as exc:   # noqa: BLE001 — falha do executor não derruba o Supervisor
            res = AgentResult(ok=False, error=type(exc).__name__)
        finally:
            if lease is not None:
                self.leases.release(lease)
        if res.ok:
            if task["effect_class"] == EXTERNAL_SIDE_EFFECT and res.external_effect:
                task["effect_committed"] = 1
                self._emit(EV_EFFECT_COMMITTED, task_id=task_id,
                           detalhe={"idempotency_key": task.get("idempotency_key")})
            return self._transicionar(task, SUCCEEDED, output=res.output, erro=None)
        return self._transicionar(task, FAILED, erro=res.error or "falha")

    def _checar_aprovacao(self, task: dict):
        aid = task.get("approval_id") or task["task_id"]
        ap = self.store.aprovacao_get(aid)
        if ap is None:
            self.store.salvar_aprovacao(aid, request_id=task.get("correlation_id"),
                                        solicitacao={"task_id": task["task_id"],
                                                     "capability": task["capability"]},
                                        motivos=["acao_de_risco_requer_aprovacao"])
            self._emit(EV_APPROVAL_REQ, task_id=task["task_id"], detalhe={"approval_id": aid})
            return self._transicionar(task, BLOCKED_APPROVAL, approval_id=aid)
        if ap["status"] == "pendente":
            return self._transicionar(task, BLOCKED_APPROVAL, approval_id=aid) \
                if task["state"] != BLOCKED_APPROVAL else task
        if ap["status"] == "recusada":
            return self._transicionar(task, FAILED, erro="aprovacao_recusada", approval_id=aid)
        return None   # aprovada → segue (single-use é garantido por approval/resolver_aprovacao)

    # -- execução do DAG (fail-fast + loop guard) ------------------------
    def rodar_dag(self, dag_id: str) -> dict:
        iteracoes = 0
        while True:
            iteracoes += 1
            if iteracoes > self.max_iteracoes:
                self._emit(EV_LOOP_GUARD, detalhe={"dag_id": dag_id, "iteracoes": iteracoes})
                for t in self.store.tasks_list(dag_id=dag_id):
                    tk = _de_row(t)
                    if tk["state"] not in _TERMINAIS and tk["state"] != FAILED:
                        self._transicionar(tk, FAILED, erro="budget_loop_guard")
                break
            tasks = [_de_row(r) for r in self.store.tasks_list(dag_id=dag_id)]
            by_id = {t["task_id"]: t for t in tasks}
            # fail-fast: dependência em estado FAILED terminal cancela dependentes.
            falhou = False
            for t in tasks:
                if t["state"] in (PENDING, READY):
                    dep_states = [by_id[d]["state"] for d in t["deps"] if d in by_id]
                    if any(s == FAILED for s in dep_states):
                        self._transicionar(t, CANCELLED, erro="dependencia_falhou")
                        falhou = True
            if falhou:
                self._emit(EV_DAG_FAILED, detalhe={"dag_id": dag_id, "motivo": "dependencia"})
            # promove PENDING→READY quando deps concluídas; retry FAILED→READY se cabe.
            progrediu = False
            for t in tasks:
                if t["state"] == PENDING:
                    if all(by_id.get(d, {}).get("state") == SUCCEEDED for d in t["deps"]):
                        self._transicionar(t, READY); progrediu = True
                elif t["state"] == FAILED and int(t["attempts"] or 0) < int(t["max_attempts"] or 1) \
                        and t.get("erro") not in ("timeout", "budget_loop_guard", "dependencia_falhou"):
                    self._emit(EV_RETRY, task_id=t["task_id"],
                               detalhe={"attempt": t["attempts"], "max": t["max_attempts"]})
                    self._transicionar(t, READY); progrediu = True
            # executa as READY (deps satisfeitas).
            executou = False
            for t in [_de_row(r) for r in self.store.tasks_list(dag_id=dag_id)]:
                if t["state"] == READY and all(by_id.get(d, {}).get("state") == SUCCEEDED
                                               for d in t["deps"]):
                    self.executar_task(t["task_id"]); executou = True
            if not progrediu and not executou:
                if not any(_de_row(r)["state"] in (PENDING, READY, RUNNING, BLOCKED_APPROVAL)
                           for r in self.store.tasks_list(dag_id=dag_id)):
                    break
                # nada progrediu mas há bloqueadas (approval/lease): encerra o ciclo.
                break
        return self.board(dag_id)

    # -- controle humano --------------------------------------------------
    def cancelar(self, task_id: str) -> dict:
        t = self._get(task_id)
        self._emit(EV_CANCEL, task_id=task_id, detalhe={})
        return self._transicionar(t, CANCELLED, erro="cancelado")

    def pausar(self, task_id: str) -> dict:
        t = self._get(task_id)
        self._emit(EV_PAUSE, task_id=task_id, detalhe={})
        return self._transicionar(t, PAUSED)

    def retomar(self, task_id: str) -> dict:
        t = self._get(task_id)
        self._emit(EV_RESUME, task_id=task_id, detalhe={})
        return self._transicionar(t, READY)

    def takeover(self, task_id: str, actor: str) -> dict:
        """Assunção humana: registra a autoria SEM apagar histórico (eventos preservados)."""
        t = self._get(task_id)
        self._emit(EV_TAKEOVER, task_id=task_id, detalhe={"actor": actor, "estado_anterior": t["state"]})
        alvo = PAUSED if t["state"] in (READY, RUNNING, PENDING) else t["state"]
        return self._transicionar(t, alvo) if alvo != t["state"] else t

    # -- recuperação após restart ----------------------------------------
    def recuperar(self) -> dict:
        expirados = self.leases.recuperar_expirados()
        recuperadas = []
        for r in self.store.tasks_list(state=RUNNING):
            t = _de_row(r)
            if int(t["attempts"] or 0) < int(t["max_attempts"] or 1):
                self._transicionar(t, READY, erro="recuperada_apos_restart")
            else:
                self._transicionar(t, FAILED, erro="interrompida_sem_retry")
            recuperadas.append(t["task_id"])
        return {"leases_expirados": expirados, "tasks_recuperadas": recuperadas}

    # -- Task Board (projeção read-only) ---------------------------------
    def board(self, dag_id: str = None) -> dict:
        tasks = [_de_row(r) for r in self.store.tasks_list(dag_id=dag_id)]
        vista = [{"task_id": t["task_id"], "capability": t["capability"], "state": t["state"],
                  "attempts": t["attempts"], "deps": t["deps"],
                  "effect_committed": int(t.get("effect_committed") or 0),
                  "erro": t.get("erro")} for t in tasks]
        return {"dag_id": dag_id, "tasks": vista,
                "resumo": _contar(vista)}


def _contar(vista: list) -> dict:
    r = {}
    for t in vista:
        r[t["state"]] = r.get(t["state"], 0) + 1
    return r


def _tem_ciclo(tasks: list) -> bool:
    """Kahn: sobra algum nó com grau de entrada > 0 após remoção topológica → ciclo."""
    ids = {t["task_id"] for t in tasks}
    indeg = {t["task_id"]: 0 for t in tasks}
    adj = {t["task_id"]: [] for t in tasks}
    for t in tasks:
        for d in t.get("deps") or []:
            if d in ids:
                adj[d].append(t["task_id"])
                indeg[t["task_id"]] += 1
    fila = [i for i, g in indeg.items() if g == 0]
    visitados = 0
    while fila:
        n = fila.pop()
        visitados += 1
        for m in adj[n]:
            indeg[m] -= 1
            if indeg[m] == 0:
                fila.append(m)
    return visitados != len(ids)


# ---------------------------------------------------------------------------
# Planner determinístico — caso REAL do Jarvis (busca de vagas multi-site).
# ---------------------------------------------------------------------------
def elegivel_para_orquestrar(policy_decision) -> bool:
    """INVARIANTE de integração com a Sprint 8.6: SOMENTE `EXECUTE_TOOL` chega ao Orchestrator.
    REUSE/TRANSFORM/ASK_CLARIFICATION são resolvidos na camada conversacional (short-circuit),
    nunca criam Task. Não cria segunda memória nem segundo Artifact — a busca real executada
    pelo DAG persiste sua Resposta em `executions`, de onde o active set/Artifact é derivado."""
    from .conversation_policy import EXECUTE_TOOL
    return getattr(policy_decision, "acao", None) == EXECUTE_TOOL


def planejar_busca_multi_site(sites: list, cargo: str, dag_id: str = None) -> list:
    """Monta um DAG determinístico: 1 Task de busca por site (capability 'job_hunter',
    recurso 'web_search') + 1 Task 'merge' que depende de todas. Sem LLM, sem autonomia."""
    dag_id = dag_id or novo_dag_id()
    buscas = []
    for site in sites:
        buscas.append(nova_task("job_hunter", dag_id=dag_id,
                                input={"site": site, "cargo": cargo},
                                effect_class=IDEMPOTENT_EXTERNAL, max_attempts=2))
    merge = nova_task("merge", dag_id=dag_id, deps=[b["task_id"] for b in buscas],
                      input={"cargo": cargo}, effect_class=INTERNAL)
    return buscas + [merge]
