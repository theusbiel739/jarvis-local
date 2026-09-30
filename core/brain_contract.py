"""Contrato mínimo do Brain Gateway (Sprint 1.1 — local, cloud desligada; DEC-044).

Fonte: 01_DOCUMENTATION/BRAIN_GATEWAY_CONTRACT.md. Só o subconjunto usado nesta Sprint:
pedido ao cérebro, resultado e observação. Sem I/O, sem autoridade: nenhum campo carrega
ApprovalProof, Solicitação, segredo, tool, callback ou objeto operacional.

Cloud não existe nesta Sprint: `PROVIDERS` contém apenas `local`. `allow_cloud` é aceito para
o contrato ser estável, mas não torna nenhum provider cloud candidato.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .audit import redigir

PROVIDER_LOCAL = "local"
PROVIDER_NONE = "none"          # nenhum provider produziu conteúdo
PROVIDERS = (PROVIDER_LOCAL,)   # cloud entra só com gate humano próprio (DEC-044)

TASK_CLASSES = ("light", "standard", "heavy")
OUTPUT_FORMATS = ("text", "json")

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
class BrainRequest:
    """Pedido ao cérebro. `task` é o prompt já montado pelo chamador (opaco nesta Sprint)."""

    task: str
    caller: str
    task_class: str = "standard"
    request_id: Optional[str] = None
    max_output_tokens: Optional[int] = None
    output_format: str = "text"
    allow_cloud: bool = False

    def __post_init__(self) -> None:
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

    @classmethod
    def from_result(cls, request: BrainRequest, result: BrainResult) -> "BrainObservation":
        return cls(request_id=result.request_id, caller=request.caller,
                   task_class=request.task_class, output_format=request.output_format,
                   allow_cloud=request.allow_cloud, provider=result.provider,
                   model=result.model, reason=result.reason, status=result.status,
                   latency_ms=result.latency_ms, fallback_used=result.fallback_used,
                   estimated_cost_usd=result.estimated_cost_usd, error_code=result.error_code)


def safe_error(message) -> str:
    """Mensagem de erro curta e redigida (home paths e padrões de segredo mascarados)."""
    text = redigir(str(message or "")).strip()
    return text[:_MAX_ERROR_CHARS]
