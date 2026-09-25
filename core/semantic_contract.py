"""Contratos imutáveis do Semantic Interpreter em shadow mode (Fase B).

São observações candidatas, sem autoridade para rotear, aprovar ou executar ações.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple


SEMANTIC_SCHEMA_VERSION = "1.0"
PARSE_STATUS = (
    "understood", "ambiguous", "insufficient", "parse_error",
    "model_unavailable", "timeout", "output_too_large",
)
REFERENCE_TYPES = ("ordinal", "pronoun", "deictic", "other")
REFERENCE_STATES = ("resolved", "unresolved")


@dataclass(frozen=True)
class SemanticReferenceCandidate:
    reference_type: str
    value: str
    status: str
    confidence: float
    source_ids: Tuple[str, ...] = ()
    resolved_entity_id: Optional[str] = None
    ordinal: Optional[int] = None

    def __post_init__(self) -> None:
        if self.reference_type not in REFERENCE_TYPES:
            raise ValueError("reference_type inválido: %r" % self.reference_type)
        if self.status not in REFERENCE_STATES:
            raise ValueError("status de referência inválido: %r" % self.status)
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence deve estar entre 0 e 1")
        if self.ordinal is not None and self.ordinal < 1:
            raise ValueError("ordinal deve ser >= 1")
        if self.status == "resolved" and not self.resolved_entity_id:
            raise ValueError("referência resolvida exige resolved_entity_id")


@dataclass(frozen=True)
class StructuredIntent:
    intent: str
    domain: str
    action: str
    entity_ids: Tuple[str, ...]
    references: Tuple[SemanticReferenceCandidate, ...]
    continuation: bool
    clarification_needed: bool
    ambiguity: bool
    confidence: float
    context_used: Tuple[str, ...]
    rationale_summary: str
    model: str
    latency_ms: float
    parse_status: str
    target_project_id: Optional[str] = None
    target_artifact_id: Optional[str] = None
    suggested_specialist: Optional[str] = None
    requested_capability: Optional[str] = None
    fallback_reason: Optional[str] = None
    schema_version: str = SEMANTIC_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.parse_status not in PARSE_STATUS:
            raise ValueError("parse_status inválido: %r" % self.parse_status)
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence deve estar entre 0 e 1")


@dataclass(frozen=True)
class SemanticInterpretationTrace:
    """Tempos técnicos da interpretação; não contém prompt, input ou resposta bruta."""

    prompt_chars: int
    output_chars: int
    prompt_ms: float
    model_ms: float
    parse_ms: float
    total_ms: float
    parse_status: str

    def __post_init__(self) -> None:
        if self.parse_status not in PARSE_STATUS:
            raise ValueError("parse_status inválido: %r" % self.parse_status)
        for value in (self.prompt_chars, self.output_chars):
            if not isinstance(value, int) or value < 0:
                raise ValueError("contagens do trace devem ser inteiros não negativos")
        for value in (self.prompt_ms, self.model_ms, self.parse_ms, self.total_ms):
            if value < 0:
                raise ValueError("latências do trace devem ser não negativas")
