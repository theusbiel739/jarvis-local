"""Auditoria transversal (Sprint 3) — AuditEvent + AuditTrail + redação.

COMPÕE os contratos existentes (não estende o `Evento` do OperationalHistory):
- `correlation_id` = `Solicitacao.id` (já propagado a Resposta e aos eventos);
- `decision` compõe os estados de aprovação (approval.py) + política (policy.py);
- `status` reusa `Resposta.status`.

Redação por ALLOWLIST: o AuditEvent só carrega campos estruturados conhecidos — NUNCA o
payload/mensagem do usuário. Além disso, valores string são passados por `redigir()`, que
mascara caminhos de home (PII) e segredos conhecidos (Authorization/Bearer/api_key/token/
password). IDs são locais (uuid), sem PII."""
from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

# -- decisões possíveis (compõem approval + policy) --------------------------
PERMITIDO = "permitido"
NEGADO = "negado"
PENDENTE_APROVACAO = "pendente_aprovacao"
APROVADO = "aprovado"
RECUSADO = "recusado"
DECISOES = (PERMITIDO, NEGADO, PENDENTE_APROVACAO, APROVADO, RECUSADO)


def novo_correlation_id() -> str:
    """ID de correlação LOCAL (uuid), sem PII. Alinhado ao formato de `contract.novo_id`."""
    return "req-" + uuid.uuid4().hex[:12]


def novo_task_id() -> str:
    """ID de tarefa LOCAL para operações multi-etapa (ex.: candidatura assistida)."""
    return "task-" + uuid.uuid4().hex[:12]


# home paths expõem o nome de usuário; padrões de segredo conhecidos → mascarar.
_HOME_RE = re.compile(r"(/Users/|/home/)[^/\s\"':]+")
_SEGREDO_RE = re.compile(
    r"(?i)(authorization|bearer\s+[\w.\-]+"
    r"|api[_-]?key\s*[=:]\s*\S+|token\s*[=:]\s*\S+"
    r"|password\s*[=:]\s*\S+|senha\s*[=:]\s*\S+)")


def redigir(texto):
    """Mascara PII (home/usuário) e segredos conhecidos em uma string. Idempotente."""
    if not texto:
        return texto
    t = _HOME_RE.sub(r"\1<user>", str(texto))
    t = _SEGREDO_RE.sub("<redacted>", t)
    return t


@dataclass
class AuditEvent:
    """Evento de auditoria — quem (actor), com que intenção (intent), usando qual capability,
    que risco, qual decisão, qual resultado, sob qual correlação. Campos-allowlist apenas."""
    correlation_id: str
    actor: str
    intent: str
    capability: str
    risk: str
    decision: str
    status: str
    timestamp: float = field(default_factory=time.time)
    task_id: Optional[str] = None
    error: Optional[str] = None

    def to_dict(self) -> dict:
        # todos os campos string passam por redigir(); nada de payload do usuário aqui.
        return {
            "timestamp": self.timestamp,
            "correlation_id": redigir(self.correlation_id),
            "task_id": redigir(self.task_id),
            "actor": redigir(self.actor),
            "intent": redigir(self.intent),
            "capability": redigir(self.capability),
            "risk": self.risk,
            "decision": self.decision,
            "status": self.status,
            "error": redigir(self.error),
        }


class AuditTrail:
    """Trilha append-only de AuditEvents (em RAM; `sink` opcional para persistir/exportar).
    Determinística via `relogio` injetável. `registrar` valida a decisão e devolve o evento."""

    def __init__(self, relogio=None, sink=None) -> None:
        self._eventos: list = []
        self._relogio = relogio or time.time
        self._sink = sink

    def registrar(self, *, correlation_id: str, actor: str, intent: str, capability: str,
                  risk: str, decision: str, status: str, task_id: Optional[str] = None,
                  error: Optional[str] = None) -> AuditEvent:
        if decision not in DECISOES:
            raise ValueError(f"decisão inválida: {decision!r}")
        ev = AuditEvent(correlation_id=correlation_id, actor=actor, intent=intent,
                        capability=capability, risk=risk, decision=decision, status=status,
                        timestamp=self._relogio(), task_id=task_id, error=error)
        self._eventos.append(ev)
        if self._sink is not None:
            try:
                self._sink(ev.to_dict())   # já redigido
            except Exception:              # noqa: BLE001 — sink não pode derrubar a trilha em RAM
                pass
        return ev

    @property
    def eventos(self) -> list:
        return list(self._eventos)

    def por_correlation(self, correlation_id: str) -> list:
        return [e for e in self._eventos if e.correlation_id == correlation_id]

    def to_list(self) -> list:
        return [e.to_dict() for e in self._eventos]

    def __len__(self) -> int:
        return len(self._eventos)
