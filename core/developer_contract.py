"""Contrato do Jarvis Developer / Autonomous Workspace — Fase 0.

Define estados, capabilities, escopo, aprovação e decisões de policy sem executar I/O.
Compõe Approval Gate, níveis de risco e AuditTrail existentes; não integra terminal,
workspace, Git mutável, rede, instalação, publicação ou segredos.

Segurança: default deny. Uma capability só pode ser autorizada quando está habilitada
explicitamente, pertence ao plano e escopo atuais, é válida no estado atual e, quando
necessário, possui aprovação de uso único vinculada à operação exata.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

from .approval import APROVADA, ApprovalGate
from .audit import AuditTrail, NEGADO, PERMITIDO
from .contract import NIVEIS_RISCO, Solicitacao
from .policy import exige_aprovacao

DEVELOPER_CONTRACT_VERSION = "0.1"

INVESTIGAR = "INVESTIGAR"
PROPOR = "PROPOR"
APROVAR = "APROVAR"  # aguardando/validando autorizações; não significa autorizado
EXECUTAR = "EXECUTAR"
VALIDAR = "VALIDAR"
RELATAR = "RELATAR"
CONCLUIDA = "CONCLUIDA"
CANCELADA = "CANCELADA"
FALHOU = "FALHOU"

ESTADOS = (INVESTIGAR, PROPOR, APROVAR, EXECUTAR, VALIDAR, RELATAR,
           CONCLUIDA, CANCELADA, FALHOU)
TRANSICOES = {
    INVESTIGAR: frozenset({PROPOR, CANCELADA}),
    PROPOR: frozenset({INVESTIGAR, APROVAR, CANCELADA}),
    APROVAR: frozenset({PROPOR, EXECUTAR, CANCELADA}),
    EXECUTAR: frozenset({VALIDAR, CANCELADA, FALHOU}),
    VALIDAR: frozenset({EXECUTAR, RELATAR, CANCELADA, FALHOU}),
    RELATAR: frozenset({CONCLUIDA, FALHOU}),
    CANCELADA: frozenset({RELATAR}),
    FALHOU: frozenset({RELATAR, CANCELADA}),
    CONCLUIDA: frozenset(),
}

READ = "read"
WRITE = "write"
NETWORK = "network"
INSTALL = "install"
PROCESS_EXEC = "process.execute"
GIT_READ = "git.read"
GIT_WRITE = "git.write"
GIT_COMMIT = "git.commit"
GIT_PUSH = "git.push"
PUBLISH = "publish"
SECRETS = "secrets"


class DeveloperContractError(ValueError):
    """Violação fail-closed do contrato Developer."""


@dataclass(frozen=True)
class CapabilitySpec:
    nome: str
    risco: str
    requer_aprovacao: bool
    mutavel: bool = False
    externa: bool = False
    reversivel: bool = True

    def __post_init__(self) -> None:
        if self.risco not in NIVEIS_RISCO:
            raise DeveloperContractError("risco inválido: %r" % self.risco)
        if self.requer_aprovacao != exige_aprovacao(self.risco):
            raise DeveloperContractError("aprovação inconsistente com o risco")


# Escrita, rede, instalação, processos, Git, publicação e segredos são independentes.
CAPABILITY_MATRIX = {
    READ: CapabilitySpec(READ, "baixo", False),
    GIT_READ: CapabilitySpec(GIT_READ, "baixo", False),
    PROCESS_EXEC: CapabilitySpec(PROCESS_EXEC, "medio", True),
    WRITE: CapabilitySpec(WRITE, "alto", True, mutavel=True),
    NETWORK: CapabilitySpec(NETWORK, "alto", True, externa=True),
    INSTALL: CapabilitySpec(INSTALL, "alto", True, mutavel=True, externa=True),
    GIT_WRITE: CapabilitySpec(GIT_WRITE, "alto", True, mutavel=True),
    GIT_COMMIT: CapabilitySpec(GIT_COMMIT, "alto", True, mutavel=True),
    GIT_PUSH: CapabilitySpec(GIT_PUSH, "alto", True, mutavel=True, externa=True,
                             reversivel=False),
    PUBLISH: CapabilitySpec(PUBLISH, "alto", True, mutavel=True, externa=True,
                            reversivel=False),
    SECRETS: CapabilitySpec(SECRETS, "alto", True),
}


def _id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:12]


@dataclass(frozen=True)
class DeveloperOperation:
    """Operação autorizável; target é literal e não é executado por este módulo."""
    capability: str
    target: str
    operation_id: str = field(default_factory=lambda: _id("op-"))

    def __post_init__(self) -> None:
        if not self.operation_id or not self.capability or not self.target:
            raise DeveloperContractError("operação exige id, capability e target")

    def assinatura(self) -> str:
        raw = json.dumps({"operation_id": self.operation_id,
                          "capability": self.capability,
                          "target": self.target}, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class DeveloperPlan:
    task_id: str
    operations: tuple
    plan_id: str = field(default_factory=lambda: _id("plan-"))

    def __post_init__(self) -> None:
        ops = tuple(self.operations)
        if not self.task_id or not self.plan_id or not ops:
            raise DeveloperContractError("plano exige task_id, plan_id e operações")
        if not all(isinstance(op, DeveloperOperation) for op in ops):
            raise DeveloperContractError("plano aceita apenas DeveloperOperation")
        ids = [op.operation_id for op in ops]
        if len(ids) != len(set(ids)):
            raise DeveloperContractError("operation_id duplicado no plano")
        object.__setattr__(self, "operations", ops)

    def contem(self, operation: DeveloperOperation) -> bool:
        return any(op == operation for op in self.operations)

    def assinatura(self) -> str:
        raw = json.dumps({"plan_id": self.plan_id, "task_id": self.task_id,
                          "operations": [op.assinatura() for op in self.operations]},
                         sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class DeveloperScope:
    """Allowlist capability -> targets/padrões. Capability ausente significa deny."""
    allowlist: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        normalizada = {}
        for capability, patterns in dict(self.allowlist).items():
            normalizada[str(capability)] = tuple(str(p) for p in patterns)
        object.__setattr__(self, "allowlist", normalizada)

    def permite(self, operation: DeveloperOperation) -> bool:
        return any(fnmatch.fnmatchcase(operation.target, pattern)
                   for pattern in self.allowlist.get(operation.capability, ()))


# Autoridade privada das provas de aprovação (mesmo conceito de _POLICY_AUTHORITY).
# Só o DeveloperApprovalGate carimba uma ApprovalProof com este objeto; uma prova
# construída fora do gate nasce sem ele e é rejeitada pela policy (fail-closed).
_APPROVAL_AUTHORITY = object()


@dataclass
class ApprovalProof:
    approval_id: str
    plan_signature: str
    operation_signature: str
    operation_id: str
    expires_at: float
    used_by_policy: bool = False
    # Não é parte do vínculo (plano/operação/target); é a prova de ORIGEM no gate.
    _authority: object = field(default=None, repr=False, compare=False)


@dataclass
class _ApprovalBinding:
    plan_signature: str
    operation_signature: str
    operation_id: str
    expires_at: float
    consumed: bool = False


class DeveloperApprovalGate:
    """Adapter do ApprovalGate: vincula e consome aprovação para uma operação exata."""

    def __init__(self, gate: ApprovalGate = None, clock=time.time,
                 default_ttl: float = 900.0) -> None:
        self.gate = gate if gate is not None else ApprovalGate()
        self.clock = clock
        self.default_ttl = float(default_ttl)
        self._bindings = {}

    def solicitar(self, plan: DeveloperPlan, operation: DeveloperOperation,
                  ttl: float = None) -> str:
        if not plan.contem(operation):
            raise DeveloperContractError("operação não pertence ao plano atual")
        spec = CAPABILITY_MATRIX.get(operation.capability)
        if spec is None or not spec.requer_aprovacao:
            raise DeveloperContractError("capability não exige/apóia aprovação neste gate")
        approval_id = _id("approval-")
        expires_at = self.clock() + float(self.default_ttl if ttl is None else ttl)
        solicitacao = Solicitacao(
            id=approval_id, intencao="autorizar operação Developer vinculada",
            contexto_autorizado={"plan_signature": plan.assinatura(),
                                  "operation_signature": operation.assinatura()},
            modulo="developer", restricoes=["uso_unico", "escopo_exato"],
            nivel_risco=spec.risco, necessidade_aprovacao=True)
        self.gate.criar_pendencia(solicitacao, motivos=[operation.capability])
        self._bindings[approval_id] = _ApprovalBinding(
            plan.assinatura(), operation.assinatura(), operation.operation_id, expires_at)
        return approval_id

    def decidir(self, approval_id: str, aprovado: bool) -> None:
        self.gate.registrar_decisao(approval_id, aprovado)

    def autorizar(self, approval_id: str, plan: DeveloperPlan,
                  operation: DeveloperOperation) -> Optional[ApprovalProof]:
        binding = self._bindings.get(approval_id)
        if binding is None or binding.consumed:
            return None
        if self.gate.status(approval_id) != APROVADA or self.clock() >= binding.expires_at:
            return None
        if (binding.plan_signature != plan.assinatura()
                or binding.operation_signature != operation.assinatura()
                or binding.operation_id != operation.operation_id):
            return None
        binding.consumed = True
        return ApprovalProof(approval_id, binding.plan_signature,
                             binding.operation_signature, binding.operation_id,
                             binding.expires_at, _authority=_APPROVAL_AUTHORITY)


_POLICY_AUTHORITY = object()


@dataclass(frozen=True)
class PolicyDecision:
    operation_id: str
    capability: str
    risco: str
    permitido: bool
    requer_aprovacao: bool
    motivo: str
    plan_signature: str = ""
    operation_signature: str = ""
    _authority: object = field(default=None, repr=False, compare=False)


@dataclass
class DeveloperTask:
    task_id: str
    scope: DeveloperScope
    state: str = INVESTIGAR
    plan: Optional[DeveloperPlan] = None
    executed_operations: list = field(default_factory=list)
    rollback_required: bool = False
    recovery_status: str = "nao_aplicavel"

    def __post_init__(self) -> None:
        if not self.task_id or self.state not in ESTADOS:
            raise DeveloperContractError("task_id/estado inválido")
        if not isinstance(self.scope, DeveloperScope):
            raise DeveloperContractError("scope deve ser DeveloperScope")

    def definir_plano(self, plan: DeveloperPlan) -> None:
        if self.state != PROPOR or plan.task_id != self.task_id:
            raise DeveloperContractError("plano só pode ser definido em PROPOR para a task atual")
        self.plan = plan

    def transicionar(self, novo: str, decisions=(), audit: AuditTrail = None) -> None:
        if novo not in ESTADOS or novo not in TRANSICOES[self.state]:
            self._audit_transition(audit, NEGADO, novo, "transicao_invalida")
            raise DeveloperContractError("transição inválida: %s -> %s" % (self.state, novo))
        if novo == APROVAR and self.plan is None:
            self._audit_transition(audit, NEGADO, novo, "plano_ausente")
            raise DeveloperContractError("APROVAR exige plano atual")
        if novo == EXECUTAR:
            recebidas = {d.operation_id: d for d in decisions if d.permitido}
            operations = tuple(self.plan.operations if self.plan else ())
            corretas = bool(operations) and set(recebidas) == {
                op.operation_id for op in operations}
            if corretas:
                plan_signature = self.plan.assinatura()
                corretas = all(
                    recebidas[op.operation_id]._authority is _POLICY_AUTHORITY
                    and
                    recebidas[op.operation_id].plan_signature == plan_signature
                    and recebidas[op.operation_id].operation_signature == op.assinatura()
                    and recebidas[op.operation_id].capability == op.capability
                    for op in operations)
            if not corretas:
                self._audit_transition(audit, NEGADO, novo, "autorizacao_incompleta")
                raise DeveloperContractError("EXECUTAR exige autorização de todas as operações")
        anterior = self.state
        self.state = novo
        self._audit_transition(audit, PERMITIDO, novo, anterior)

    def registrar_execucao(self, operation: DeveloperOperation) -> None:
        if self.state != EXECUTAR or self.plan is None or not self.plan.contem(operation):
            raise DeveloperContractError("execução fora do estado/plano atual")
        self.executed_operations.append(operation.operation_id)
        spec = CAPABILITY_MATRIX.get(operation.capability)
        if spec and spec.mutavel and spec.reversivel:
            self.rollback_required = True
            self.recovery_status = "pendente"

    def cancelar(self, motivo: str = "cancelado", audit: AuditTrail = None) -> None:
        del motivo  # texto livre não entra no evento estruturado
        self.transicionar(CANCELADA, audit=audit)

    def registrar_rollback(self, sucesso: bool) -> None:
        if self.state not in (CANCELADA, FALHOU) or not self.rollback_required:
            raise DeveloperContractError("rollback não aplicável ao estado atual")
        self.recovery_status = "recuperado" if sucesso else "falhou"
        self.rollback_required = not sucesso

    def _audit_transition(self, audit, decision, target, error) -> None:
        if audit is not None:
            audit.registrar(correlation_id=self.task_id, task_id=self.task_id,
                            actor="developer_contract", intent="developer.transition",
                            capability="developer.state", risk="baixo", decision=decision,
                            status="sucesso" if decision == PERMITIDO else "erro",
                            error=None if decision == PERMITIDO else error + ":" + str(target))


class DeveloperPolicy:
    """Policy pura. Por padrão nenhuma capability está habilitada (default deny)."""

    def __init__(self, enabled_capabilities=(), audit: AuditTrail = None) -> None:
        self.enabled = frozenset(enabled_capabilities)
        self.audit = audit if audit is not None else AuditTrail()

    def avaliar(self, task: DeveloperTask, operation: DeveloperOperation,
                proof: ApprovalProof = None) -> PolicyDecision:
        spec = CAPABILITY_MATRIX.get(operation.capability)
        if spec is None:
            return self._deny(task, operation, "capability_desconhecida", "alto", True)
        if operation.capability not in self.enabled:
            return self._deny(task, operation, "capability_desabilitada", spec.risco,
                              spec.requer_aprovacao)
        estados_permitidos = ({READ, GIT_READ} if task.state == INVESTIGAR else
                              {READ, GIT_READ, PROCESS_EXEC} if task.state == VALIDAR else
                              set(CAPABILITY_MATRIX) if task.state == APROVAR else set())
        if operation.capability not in estados_permitidos:
            return self._deny(task, operation, "capability_invalida_no_estado", spec.risco,
                              spec.requer_aprovacao)
        if task.state == APROVAR and (task.plan is None or not task.plan.contem(operation)):
            return self._deny(task, operation, "operacao_fora_do_plano", spec.risco,
                              spec.requer_aprovacao)
        if not task.scope.permite(operation):
            return self._deny(task, operation, "fora_da_allowlist", spec.risco,
                              spec.requer_aprovacao)
        if spec.requer_aprovacao:
            if (proof is None
                    or getattr(proof, "_authority", None) is not _APPROVAL_AUTHORITY
                    or proof.used_by_policy
                    or proof.operation_id != operation.operation_id
                    or proof.operation_signature != operation.assinatura()
                    or task.plan is None or proof.plan_signature != task.plan.assinatura()):
                return self._deny(task, operation, "aprovacao_ausente_ou_invalida", spec.risco,
                                  True)
            proof.used_by_policy = True
        return self._result(task, operation, True, spec, "permitido_pelo_contrato")

    def _deny(self, task, operation, motivo, risco, requer):
        return self._result(task, operation, False,
                            CapabilitySpec(operation.capability, risco, requer), motivo)

    def _result(self, task, operation, permitido, spec, motivo):
        decision = PolicyDecision(
            operation.operation_id, operation.capability, spec.risco, permitido,
            spec.requer_aprovacao, motivo,
            task.plan.assinatura() if permitido and task.plan is not None else "",
            operation.assinatura() if permitido else "")
        object.__setattr__(decision, "_authority", _POLICY_AUTHORITY)
        self.audit.registrar(correlation_id=task.task_id, task_id=task.task_id,
                            actor="developer_policy", intent="developer.authorize",
                            capability=operation.capability, risk=spec.risco,
                            decision=PERMITIDO if permitido else NEGADO,
                            status="sucesso" if permitido else "erro",
                            error=None if permitido else motivo)
        return decision
