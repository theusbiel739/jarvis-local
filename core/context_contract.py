"""Contratos puros da Context Foundation (Contextual Intelligence v1 — Fase A).

O snapshot separa explicitamente contexto curto, memória longa e estado operacional.
Ele não decide rota, não executa ferramentas e não concede autoridade.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional, Tuple


CONTEXT_SCHEMA_VERSION = "1.0"
ENTITY_TYPES = (
    "project", "file", "specialist", "artifact", "recommendation", "decision",
    "list_item", "study_topic", "job", "vacancy",
)
REFERENCE_STATUS = ("unresolved", "resolved")
# Sinal EXPLÍCITO de troca de assunto (texto minúsculo e sem acento). Fonte única para o
# ContextBuilder (invalidar foco) e o resolver rápido de contexto (não continuar o foco).
EXPLICIT_TOPIC_SWITCH_RE = re.compile(
    r"\b(agora\s+(outra\s+coisa|quero|preciso|vamos|vou)|esquece\s+isso|deixa\s+isso|"
    r"mudando\s+de\s+assunto|outro\s+assunto|outra\s+coisa)\b")
# Cue de CONTINUAÇÃO no início de uma frase ("continua", "e depois", "fale/explique/conte
# mais"): o usuário se refere ao assunto atual, não nomeia um assunto novo. Fonte única para o
# ContextBuilder (follow-up nunca vira assunto) e o resolver rápido de contexto.
CONTINUATION_CUE_RE = re.compile(
    r"^(e\s+)?(continua|continue|segue|prossiga|prossegue|proximo|proxima|e\s+depois|"
    r"e\s+agora|e\s+ai|pode\s+continuar|vai\s+em\s+frente)\b")
MORE_CUE_RE = re.compile(
    r"^(e\s+)?(me\s+)?(fal[ae]|explique|explica|conte|conta|detalhe|detalha)\s+mais\b")


@dataclass(frozen=True)
class ContextSourceRef:
    source_id: str
    source_type: str
    request_id: Optional[str] = None
    field: Optional[str] = None


@dataclass(frozen=True)
class ContextTurn:
    role: str
    text: str
    source_id: str
    request_id: Optional[str] = None
    truncated: bool = False


@dataclass(frozen=True)
class ContextEntity:
    entity_id: str
    entity_type: str
    label: str
    source_id: str
    introduced_by: str
    ordinal: Optional[int] = None
    binding_id: Optional[str] = None
    subtype: Optional[str] = None
    mentions: Tuple[str, ...] = ()
    salience: int = 0
    recency: int = 0

    def __post_init__(self) -> None:
        if self.entity_type not in ENTITY_TYPES:
            raise ValueError("entity_type inválido: %r" % self.entity_type)
        if self.ordinal is not None and self.ordinal < 1:
            raise ValueError("ordinal deve ser >= 1")


@dataclass(frozen=True)
class ContextReference:
    reference_id: str
    expression: str
    status: str
    source_id: str
    entity_id: Optional[str] = None
    ordinal: Optional[int] = None

    def __post_init__(self) -> None:
        if self.status not in REFERENCE_STATUS:
            raise ValueError("status de referência inválido: %r" % self.status)


@dataclass(frozen=True)
class ContextFocus:
    active_project_id: Optional[str] = None
    active_artifact_id: Optional[str] = None
    active_specialist: Optional[str] = None
    active_topic: Optional[str] = None
    evidence_source_ids: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ContextDecision:
    decision_id: str
    text: str
    source_id: str


@dataclass(frozen=True)
class ContextRecommendation:
    recommendation_id: str
    text: str
    source_id: str


@dataclass(frozen=True)
class ContextShortTerm:
    current_input: str
    recent_turns: Tuple[ContextTurn, ...] = ()
    entities: Tuple[ContextEntity, ...] = ()
    references: Tuple[ContextReference, ...] = ()
    focus: ContextFocus = field(default_factory=ContextFocus)
    last_response_summary: Optional[str] = None
    last_decision: Optional[ContextDecision] = None
    last_recommendation: Optional[ContextRecommendation] = None


@dataclass(frozen=True)
class ContextLongTermMemory:
    """Somente referências às fontes duráveis usadas; nunca copia a base inteira."""

    source_refs: Tuple[ContextSourceRef, ...] = ()


@dataclass(frozen=True)
class ContextOperationalState:
    approval_pending: bool = False
    approval_request_id: Optional[str] = None
    clarification_pending: bool = False
    authorization_pending: bool = False
    mutation_pending: bool = False
    debug_session_active: bool = False
    source_refs: Tuple[ContextSourceRef, ...] = ()


@dataclass(frozen=True)
class ContextBudget:
    max_turns: int = 8
    max_entities: int = 32
    max_references: int = 16
    max_turn_chars: int = 500
    max_recent_chars: int = 2400
    max_input_chars: int = 1200
    max_summary_chars: int = 600
    max_label_chars: int = 160

    def __post_init__(self) -> None:
        for value in self.__dict__.values():
            if not isinstance(value, int) or value < 1:
                raise ValueError("limites de contexto devem ser inteiros positivos")


@dataclass(frozen=True)
class ContextSnapshot:
    request_id: str
    conversation_id: Optional[str]
    created_at: float
    short_term_context: ContextShortTerm
    long_term_memory: ContextLongTermMemory
    operational_state: ContextOperationalState
    source_refs: Tuple[ContextSourceRef, ...] = ()
    truncation_flags: Tuple[str, ...] = ()
    schema_version: str = CONTEXT_SCHEMA_VERSION
