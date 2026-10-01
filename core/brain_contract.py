"""Contrato mínimo do Brain Gateway (Sprints 1.1 e 1.2 — local, cloud desligada; DEC-044).

Fonte: 01_DOCUMENTATION/BRAIN_GATEWAY_CONTRACT.md. Só o subconjunto em uso: pedido ao cérebro
(com contexto opcional em itens classificáveis, Sprint 1.2), resultado e observação. Sem I/O,
sem autoridade: nenhum campo carrega ApprovalProof, Solicitação, segredo, tool, callback ou
objeto operacional.

Cloud não existe nesta Sprint: `PROVIDERS` contém apenas `local`. `allow_cloud` é aceito para
o contrato ser estável, mas não torna nenhum provider cloud candidato.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

from .audit import redigir

PROVIDER_LOCAL = "local"
PROVIDER_NONE = "none"          # nenhum provider produziu conteúdo
PROVIDERS = (PROVIDER_LOCAL,)   # cloud entra só com gate humano próprio (DEC-044)

TASK_CLASSES = ("light", "standard", "heavy")
OUTPUT_FORMATS = ("text", "json")

# Sprint 1.2 — sensibilidade (ordem = gravidade). public: pode ser elegível a cloud no futuro;
# personal: só com minimização/redação e opt-in futuro; restricted: nunca sai da máquina.
SENSITIVITIES = ("public", "personal", "restricted")

# Origem do `task`. `opaque_prompt` (padrão): prompt montado pelo chamador, com MKB/histórico/
# documento embutidos — conteúdo desconhecido, logo restricted. `user_request`: só o pedido do
# usuário; o contexto vem em `context`, item a item, classificável.
TASK_ORIGIN_OPAQUE = "opaque_prompt"
TASK_ORIGIN_USER = "user_request"
TASK_ORIGINS = (TASK_ORIGIN_OPAQUE, TASK_ORIGIN_USER)

# O Gateway recebe trechos, nunca MKB/arquivo/histórico inteiros. 8000 = teto de documento que o
# Study já usa (`StudySpecialist.max_doc_chars`).
MAX_CONTEXT_ITEMS = 16
MAX_CONTEXT_ITEM_CHARS = 8000

STATUS_SUCCESS = "success"
STATUS_FAILED = "failed"
BRAIN_STATUS = (STATUS_SUCCESS, STATUS_FAILED)

# Motivos de rota (códigos curtos, sem conteúdo).
REASON_LOCAL_ONLY = "local_only"                 # único caminho existente
REASON_CLOUD_UNAVAILABLE = "cloud_unavailable"   # allow_cloud=True, mas não há provider cloud

# Erros seguros.
ERROR_LOCAL_UNAVAILABLE = "local_unavailable"    # OllamaError: desligado, timeout, resposta inválida
ERROR_INTERNAL = "internal"                      # falha do provider fora do contrato Ollama
ERROR_GATEWAY = "gateway_internal"               # falha ANTES de chamar o provider

_MAX_ERROR_CHARS = 300


class BrainContractError(ValueError):
    """Violação do contrato do Brain Gateway (construção inválida)."""


@dataclass(frozen=True)
class BrainContextItem:
    """Um trecho de contexto com origem declarada. `sensitivity` do chamador só pode ELEVAR a
    classificação (ex.: marcar local-only com `restricted`); nunca rebaixa."""

    kind: str
    text: str
    sensitivity: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, str) or not self.kind.strip() or len(self.kind) > 40:
            raise BrainContractError("kind é obrigatório (string curta)")
        if not isinstance(self.text, str) or not self.text.strip():
            raise BrainContractError("text é obrigatório (string não vazia)")
        if len(self.text) > MAX_CONTEXT_ITEM_CHARS:
            raise BrainContractError("text excede %d caracteres: envie um trecho"
                                     % MAX_CONTEXT_ITEM_CHARS)
        if self.sensitivity is not None and self.sensitivity not in SENSITIVITIES:
            raise BrainContractError("sensitivity inválida: %r" % (self.sensitivity,))


@dataclass(frozen=True)
class BrainRequest:
    """Pedido ao cérebro. Por padrão `task` é um prompt opaco montado pelo chamador."""

    task: str
    caller: str
    task_class: str = "standard"
    request_id: Optional[str] = None
    max_output_tokens: Optional[int] = None
    output_format: str = "text"
    allow_cloud: bool = False
    task_origin: str = TASK_ORIGIN_OPAQUE
    context: Tuple[BrainContextItem, ...] = ()

    def __post_init__(self) -> None:
        if self.task_origin not in TASK_ORIGINS:
            raise BrainContractError("task_origin inválido: %r" % (self.task_origin,))
        if not isinstance(self.context, tuple) or not all(
                isinstance(i, BrainContextItem) for i in self.context):
            raise BrainContractError("context deve ser tupla de BrainContextItem")
        if len(self.context) > MAX_CONTEXT_ITEMS:
            raise BrainContractError("context excede %d itens" % MAX_CONTEXT_ITEMS)
        if self.context and self.task_origin != TASK_ORIGIN_USER:
            raise BrainContractError("context exige task_origin=user_request")
        if not isinstance(self.task, str) or not self.task.strip():
            raise BrainContractError("task é obrigatória (string não vazia)")
        if not isinstance(self.caller, str) or not self.caller.strip():
            raise BrainContractError("caller é obrigatório")
        if self.task_class not in TASK_CLASSES:
            raise BrainContractError("task_class inválida: %r" % (self.task_class,))
        if self.output_format not in OUTPUT_FORMATS:
            raise BrainContractError("output_format inválido: %r" % (self.output_format,))
        if not isinstance(self.allow_cloud, bool):
            raise BrainContractError("allow_cloud deve ser booleano")
        if self.max_output_tokens is not None and (
                isinstance(self.max_output_tokens, bool)
                or not isinstance(self.max_output_tokens, int) or self.max_output_tokens < 1):
            raise BrainContractError("max_output_tokens deve ser inteiro positivo")


@dataclass(frozen=True)
class BrainResult:
    """Resultado do cérebro: conteúdo + metadados. Nunca carrega tool call nem permissão."""

    request_id: Optional[str]
    status: str
    provider: str
    model: Optional[str]
    reason: str
    latency_ms: float
    text: Optional[str] = None
    fallback_used: bool = False
    estimated_cost_usd: float = 0.0
    error_code: Optional[str] = None
    error_message: Optional[str] = None

    def __post_init__(self) -> None:
        if self.status not in BRAIN_STATUS:
            raise BrainContractError("status inválido: %r" % (self.status,))
        if self.provider not in PROVIDERS + (PROVIDER_NONE,):
            raise BrainContractError("provider inválido: %r" % (self.provider,))
        if self.status == STATUS_SUCCESS and self.text is None:
            raise BrainContractError("text é obrigatório quando status é success")
        if self.status == STATUS_FAILED and not self.error_code:
            raise BrainContractError("error_code é obrigatório quando status é failed")


@dataclass(frozen=True)
class BrainObservation:
    """Metadados de uma chamada para observabilidade. Sem prompt, sem resposta."""

    request_id: Optional[str]
    caller: str
    task_class: str
    output_format: str
    allow_cloud: bool
    provider: str
    model: Optional[str]
    reason: str
    status: str
    latency_ms: float
    fallback_used: bool
    estimated_cost_usd: float
    error_code: Optional[str]
    # Sprint 1.2 — barreira de dados: só classificação e contagens, nunca conteúdo.
    sensitivity: str
    cloud_eligible: bool
    privacy_reason: str
    privacy_findings: Tuple[str, ...]
    context_items: int
    context_items_dropped: int
    texts_redacted: int
    # Sprint 1.3 — até onde um pedido de cloud chegaria: not_requested | privacy_blocked |
    # budget_unavailable | budget_zero | no_provider. Nunca seleciona provider.
    cloud_gate: str = "not_requested"

    @classmethod
    def from_result(cls, request: BrainRequest, result: BrainResult,
                    privacy, cloud_gate: str = "not_requested") -> "BrainObservation":
        return cls(request_id=result.request_id, caller=request.caller,
                   task_class=request.task_class, output_format=request.output_format,
                   allow_cloud=request.allow_cloud, provider=result.provider,
                   model=result.model, reason=result.reason, status=result.status,
                   latency_ms=result.latency_ms, fallback_used=result.fallback_used,
                   estimated_cost_usd=result.estimated_cost_usd, error_code=result.error_code,
                   sensitivity=privacy.sensitivity, cloud_eligible=privacy.cloud_eligible,
                   privacy_reason=privacy.reason, privacy_findings=privacy.findings,
                   context_items=privacy.items_received,
                   context_items_dropped=privacy.items_dropped,
                   texts_redacted=privacy.texts_redacted, cloud_gate=cloud_gate)


def safe_error(message) -> str:
    """Mensagem de erro curta e redigida (home paths e padrões de segredo mascarados)."""
    text = redigir(str(message or "")).strip()
    return text[:_MAX_ERROR_CHARS]
