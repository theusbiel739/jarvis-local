"""Hybrid Shadow Contract (Contextual Intelligence — Fase D.1). Somente observação.

Coloca lado a lado, para o MESMO request, a rota já decidida pelo router legado, o
resultado do Fast Context Resolver e o `ShadowDecision` do Semantic Interpreter.
Nada aqui volta ao request: o legado continua autoritativo e os candidatos não ganham
autoridade. O resolver rápido é injetado (duck typing) e o resultado semântico chega
pronto; este módulo não importa Runtime, router, especialistas, Approval Gate,
Developer, executores, LLM, rede ou disco, e não guarda input/prompt/snapshot bruto.
"""
from __future__ import annotations

from dataclasses import dataclass
from time import perf_counter
from typing import Optional

from .context_contract import ContextSnapshot
from .context_shadow import ShadowDecision, normalize_route

# Desfecho comum a qualquer candidato; o detalhe nativo fica em `reason`.
CANDIDATE_STATUS = ("resolved", "abstain", "defer", "failed", "timeout", "unavailable")
_FAST_DECISIONS = ("resolved", "abstain", "defer")
_SEMANTIC_STATUS = {
    "understood": "resolved", "ambiguous": "abstain", "insufficient": "abstain",
    "timeout": "timeout", "parse_error": "failed", "model_unavailable": "failed",
    "output_too_large": "failed",
}
_MAX_CODE_CHARS = 80


def _code(value) -> Optional[str]:
    """Códigos/IDs curtos; nunca texto livre longo."""
    if value is None:
        return None
    return str(value)[:_MAX_CODE_CHARS]


@dataclass(frozen=True)
class CandidateObservation:
    status: str
    latency_ms: float
    reason: Optional[str] = None
    target_id: Optional[str] = None
    continuation: Optional[bool] = None
    route: Optional[str] = None

    def __post_init__(self) -> None:
        if self.status not in CANDIDATE_STATUS:
            raise ValueError("status de candidato inválido: %r" % self.status)


@dataclass(frozen=True)
class HybridShadowObservation:
    request_id: str
    conversation_id: Optional[str]
    legacy_route: Optional[str]
    fast: CandidateObservation
    semantic: CandidateObservation
    # None = não comparável (um dos lados não emitiu o campo).
    fast_route_agrees: Optional[bool]
    semantic_route_agrees: Optional[bool]
    target_agrees: Optional[bool]
    continuation_agrees: Optional[bool]


def _observe_fast(resolver, snapshot: ContextSnapshot) -> CandidateObservation:
    if resolver is None:
        return CandidateObservation("unavailable", 0.0, "fast_resolver_ausente")
    started = perf_counter()
    try:
        result = resolver.resolve(snapshot.short_term_context.current_input, snapshot)
        latency = round((perf_counter() - started) * 1000, 3)
        if result.decision not in _FAST_DECISIONS:
            return CandidateObservation("failed", latency, "decisao_invalida")
        fields, hints = dict(result.fields), dict(result.hints)
        continuation = fields.get("continuation", hints.get("continuation"))
        return CandidateObservation(
            result.decision, latency, _code(result.reason),
            target_id=_code(fields.get("target_id")),
            continuation=continuation if isinstance(continuation, bool) else None,
            route=normalize_route(fields.get("specialist_candidate")))
    except Exception as exc:  # noqa: BLE001 — falha do candidato vira observação
        return CandidateObservation("failed", round((perf_counter() - started) * 1000, 3),
                                    "exception:" + type(exc).__name__)


def _observe_semantic(decision: Optional[ShadowDecision]) -> CandidateObservation:
    if decision is None:
        return CandidateObservation("unavailable", 0.0, "semantic_sem_resultado")
    try:
        status = _SEMANTIC_STATUS.get(decision.parse_status, "failed")
        # A referência resolvida é o equivalente do target do Fast ("e o segundo?" -> item,
        # não a lista em foco); sem referência, cai no alvo explícito.
        refs = decision.reference_entity_ids
        target = (refs[0] if refs else None) or decision.target_artifact_id \
            or decision.target_project_id
        continuation = decision.continuation
        return CandidateObservation(
            status, float(decision.latency_ms),
            _code(decision.fallback_reason or decision.parse_status),
            target_id=_code(target) if status == "resolved" else None,
            continuation=continuation if isinstance(continuation, bool) else None,
            route=normalize_route(decision.semantic_specialist or decision.semantic_domain))
    except Exception as exc:  # noqa: BLE001
        return CandidateObservation("failed", 0.0, "exception:" + type(exc).__name__)


def _agrees(left, right) -> Optional[bool]:
    return None if left is None or right is None else left == right


def observe_hybrid(snapshot: ContextSnapshot, legacy_route: Optional[str], *,
                   fast_resolver=None,
                   semantic: Optional[ShadowDecision] = None) -> HybridShadowObservation:
    """Chamar só DEPOIS da decisão legada. O retorno é informativo e nunca levanta."""
    fast = _observe_fast(fast_resolver, snapshot)
    sem = _observe_semantic(semantic)
    legacy = normalize_route(legacy_route)
    fast_ok = fast.status == "resolved"
    sem_ok = sem.status == "resolved"
    return HybridShadowObservation(
        request_id=snapshot.request_id, conversation_id=snapshot.conversation_id,
        legacy_route=legacy, fast=fast, semantic=sem,
        fast_route_agrees=_agrees(legacy, fast.route) if fast_ok else None,
        semantic_route_agrees=_agrees(legacy, sem.route) if sem_ok else None,
        target_agrees=_agrees(fast.target_id, sem.target_id) if fast_ok and sem_ok else None,
        continuation_agrees=_agrees(fast.continuation, sem.continuation)
        if sem_ok else None)
