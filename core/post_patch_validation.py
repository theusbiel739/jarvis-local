"""Jarvis Developer — Fase 4.2 (VALIDAÇÃO / TESTE PROPORCIONAL PÓS-PATCH).

Depois que uma alteração EXPLICITAMENTE APROVADA foi aplicada (Fase 3.2), executa UMA validação
proporcional, DECLARADA PELO PRÓPRIO PROJETO, e devolve evidência factual (argv, rc, stdout,
stderr, duração). NÃO é Debug Loop: falha de teste é REPORTADA, nunca corrigida, nunca
re-proposta, nunca revertida automaticamente.

REUSO (sem segunda infraestrutura):
  - `command_executor.SafeCommandExecutor` — MESMO executor do Terminal Seguro (shell=False,
    argv estruturado, cwd preso à raiz autorizada, process-group, timeout, cancelamento,
    saída bounded, auditoria). Aqui é usado pelo método irmão `executar_validacao`, que troca a
    classe exigida (TEST em vez de READ_ONLY) e a allowlist de binários — a MECÂNICA é a mesma.
  - `code_policy.classificar_comando` — classe canônica do comando (mesma política read-only/test).
  - `code_policy.PathPolicy` — contenção real (realpath + commonpath) para LER o manifesto.
  - `audit.AuditTrail` — auditoria do ciclo de seleção/execução da validação.

SELEÇÃO DA VALIDAÇÃO — determinística e FAIL-CLOSED. A validação NÃO é inventada pelo LLM, nem
descoberta por heurística, nem lida de README. Ela vem de UMA fonte estrutural: o manifesto
`.jarvis/validacao.json` DENTRO do workspace autorizado:

    {"versao": 1,
     "validacoes": [{"alvos": ["calculadora.py"],
                     "argv": ["python", "-m", "unittest", "-v", "test_calculadora"]}]}

Regras (qualquer desvio → VALIDATION_UNAVAILABLE, sem executar nada):
  - manifesto ausente/ilegível/corrompido/fora do formato → VALIDATION_UNAVAILABLE;
  - `alvos` são globs (fnmatch) sobre o caminho relativo ALTERADO; entrada sem `alvos` é o
    default. Escolhe-se a PRIMEIRA entrada que casa, na ordem declarada (determinístico);
  - nenhuma entrada casa → VALIDATION_UNAVAILABLE.

O manifesto declara INTENÇÃO, não concede privilégio: o argv declarado ainda precisa passar pela
política (classe TEST), pela allowlist de binários de teste, pelo boundary de caminhos e pela
recusa de metacaracteres. Um manifesto hostil não consegue rodar `rm`, `curl`, `pip install`,
`git commit/push`, shell, nem tocar em nada fora da raiz — nesse caso o resultado é
VALIDATION_DENIED e ZERO execução.

A aprovação da ESCRITA não autoriza esta execução (capability separada) e esta execução não
autoriza escrita alguma. Falha de validação NÃO dispara rollback: o estado observável é
"mudança aplicada + validação falhou".

Python 3.9 / stdlib.
"""
from __future__ import annotations

import fnmatch
import json
import os
from dataclasses import dataclass
from typing import Optional

from .audit import AuditTrail, NEGADO, PERMITIDO, redigir
from .code_policy import PathPolicy

# -- estados observáveis da validação pós-patch ------------------------------
VALIDATED = "VALIDATED"                          # executou e rc == 0
VALIDATION_FAILED = "VALIDATION_FAILED"          # executou e rc != 0 (ou timeout/cancelamento)
VALIDATION_UNAVAILABLE = "VALIDATION_UNAVAILABLE"  # nenhuma validação segura declarada/aplicável
VALIDATION_DENIED = "VALIDATION_DENIED"          # declarada, mas recusada pela política (zero exec)

MANIFESTO_REL = os.path.join(".jarvis", "validacao.json")
VALIDACAO_TIMEOUT_PADRAO = 20.0     # clampado por EXEC_TIMEOUT_MAX do executor
MAX_MANIFESTO_BYTES = 64 * 1024     # leitura bounded do manifesto
MAX_ENTRADAS = 20                   # teto de entradas consideradas
MAX_ARGV = 12                       # teto de tokens de um argv declarado


@dataclass(frozen=True)
class ValidationSpec:
    """Uma validação DECLARADA pelo projeto. `alvos` vazio = default (casa com qualquer arquivo)."""
    argv: tuple
    alvos: tuple = ()

    def casa(self, caminho_rel: str) -> bool:
        if not self.alvos:
            return True
        alvo = (caminho_rel or "").replace("\\", "/")
        return any(fnmatch.fnmatch(alvo, g) for g in self.alvos)

    def to_dict(self) -> dict:
        return {"argv": list(self.argv), "alvos": list(self.alvos)}


@dataclass(frozen=True)
class ValidationResult:
    """Evidência factual da validação pós-patch. `executada=False` ⇒ nada rodou."""
    estado: str
    executada: bool
    argv: tuple = ()
    rc: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    duracao_ms: int = 0
    timed_out: bool = False
    cancelled: bool = False
    truncado_stdout: bool = False
    truncado_stderr: bool = False
    motivo: str = ""
    origem: str = ""
    manifesto: str = ""

    @property
    def ok(self) -> bool:
        return self.estado == VALIDATED

    def to_dict(self) -> dict:
        return {"estado": self.estado, "executada": self.executada, "argv": list(self.argv),
                "rc": self.rc, "stdout": self.stdout, "stderr": self.stderr,
                "duracao_ms": self.duracao_ms, "timed_out": self.timed_out,
                "cancelled": self.cancelled, "truncado_stdout": self.truncado_stdout,
                "truncado_stderr": self.truncado_stderr, "motivo": self.motivo,
                "origem": self.origem, "manifesto": self.manifesto}


def _entrada_valida(item) -> Optional[ValidationSpec]:
    """Converte UMA entrada do manifesto em ValidationSpec. Qualquer desvio → None (fail-closed)."""
    if not isinstance(item, dict):
        return None
    argv = item.get("argv")
    if not isinstance(argv, list) or not argv or len(argv) > MAX_ARGV:
        return None
    if not all(isinstance(t, str) and t != "" for t in argv):
        return None
    alvos = item.get("alvos", [])
    if alvos is None:
        alvos = []
    if not isinstance(alvos, list) or not all(isinstance(a, str) and a for a in alvos):
        return None
    return ValidationSpec(argv=tuple(argv), alvos=tuple(alvos))


def carregar_manifesto(ident):
    """Lê `.jarvis/validacao.json` DENTRO da raiz autorizada. Devolve (specs, motivo).
    `specs` é None quando não há manifesto utilizável; `motivo` explica factualmente por quê.
    Nunca levanta: ausência/corrupção é estado observável, não exceção."""
    if ident is None or not getattr(ident, "caminho", None):
        return None, "workspace_nao_autorizado"
    try:
        pol = PathPolicy(root=ident.caminho, read_globs=(MANIFESTO_REL,))
    except Exception:   # noqa: BLE001 — raiz inválida → fail-closed
        return None, "workspace_inacessivel"
    alvo = pol.resolver_leitura(MANIFESTO_REL)          # realpath + commonpath (anti-symlink/..)
    if alvo is None or not os.path.isfile(alvo):
        return None, "manifesto_ausente"
    try:
        if os.path.getsize(alvo) > MAX_MANIFESTO_BYTES:
            return None, "manifesto_grande_demais"
        with open(alvo, "r", encoding="utf-8") as fh:
            dados = json.loads(fh.read(MAX_MANIFESTO_BYTES + 1))
    except (OSError, ValueError):
        return None, "manifesto_invalido"
    if not isinstance(dados, dict):
        return None, "manifesto_invalido"
    bruto = dados.get("validacoes")
    if not isinstance(bruto, list) or not bruto:
        return None, "manifesto_sem_validacoes"
    specs = []
    for item in bruto[:MAX_ENTRADAS]:
        spec = _entrada_valida(item)
        if spec is None:
            return None, "entrada_invalida"             # fail-closed: não ignora silenciosamente
        specs.append(spec)
    return tuple(specs), ""


def selecionar_validacao(specs, caminho_rel: str):
    """PRIMEIRA entrada declarada que casa com o arquivo alterado (ordem do manifesto)."""
    for spec in specs or ():
        if spec.casa(caminho_rel):
            return spec
    return None


class PostPatchValidator:
    """Seleciona e executa a validação DECLARADA de um patch já aplicado. Não escreve, não corrige,
    não reverte, não encadeia. Compõe o SafeCommandExecutor existente (sem segundo executor)."""

    def __init__(self, executor=None, audit: Optional[AuditTrail] = None) -> None:
        self.audit = audit if audit is not None else AuditTrail()
        if executor is None:
            from .command_executor import SafeCommandExecutor
            executor = SafeCommandExecutor(audit=self.audit)
        self._executor = executor

    def validar(self, ident, caminho_rel: str, *, timeout: Optional[float] = None,
                cancel=None, correlation_id: str = "developer.validacao") -> ValidationResult:
        specs, motivo = carregar_manifesto(ident)
        if specs is None:
            return self._indisponivel(motivo, correlation_id)
        spec = selecionar_validacao(specs, caminho_rel)
        if spec is None:
            return self._indisponivel("nenhuma_validacao_para_o_alvo", correlation_id)
        res = self._executor.executar_validacao(
            ident.caminho, list(spec.argv), timeout=timeout or VALIDACAO_TIMEOUT_PADRAO,
            cancel=cancel, correlation_id=correlation_id)
        if not res.permitido or not res.executado:
            self._auditar(correlation_id, NEGADO, "erro", "recusada:%s" % res.motivo)
            return ValidationResult(VALIDATION_DENIED, False, argv=tuple(spec.argv),
                                    motivo=res.motivo or "recusada_pela_politica",
                                    origem="manifesto", manifesto=MANIFESTO_REL)
        aprovado = (res.rc == 0 and not res.timed_out and not res.cancelled)
        estado = VALIDATED if aprovado else VALIDATION_FAILED
        self._auditar(correlation_id, PERMITIDO, "sucesso" if aprovado else "erro",
                      None if aprovado else (res.motivo or "rc!=0"))
        return ValidationResult(
            estado, True, argv=res.argv, rc=res.rc, stdout=res.stdout, stderr=res.stderr,
            duracao_ms=res.duracao_ms, timed_out=res.timed_out, cancelled=res.cancelled,
            truncado_stdout=res.truncado_stdout, truncado_stderr=res.truncado_stderr,
            motivo=res.motivo, origem="manifesto", manifesto=MANIFESTO_REL)

    # -- internos --------------------------------------------------------------
    def _indisponivel(self, motivo: str, correlation_id: str) -> ValidationResult:
        self._auditar(correlation_id, NEGADO, "erro", "indisponivel:%s" % motivo)
        return ValidationResult(VALIDATION_UNAVAILABLE, False, motivo=motivo,
                                origem="manifesto", manifesto=MANIFESTO_REL)

    def _auditar(self, correlation_id, decision, status, error) -> None:
        self.audit.registrar(correlation_id=correlation_id, task_id=None,
                             actor="developer_validacao", intent="developer.validacao.pos_patch",
                             capability="process.execute.test", risk="baixo",
                             decision=decision, status=status,
                             error=redigir(error) if error else None)
