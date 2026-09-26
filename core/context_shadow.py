"""Execução e observabilidade bounded do Semantic Interpreter em shadow mode."""
from __future__ import annotations

import queue
import threading
from collections import deque
from dataclasses import dataclass
from typing import Optional

from .context_contract import ContextSnapshot
from .semantic_contract import StructuredIntent


_ROUTE_ALIASES = {
    "general": "core", "conversation": "core", "unknown": None,
    "job": "job_hunter", "jobs": "job_hunter", "vacancy": "job_hunter",
    "vacancies": "job_hunter", "code": "developer",
    "software_development": "developer", "development": "developer",
    "personal": "personal_organization", "organization": "personal_organization",
}


def normalize_route(value):
    """Normalização somente para COMPARAR taxonomias; nunca alimenta o router real."""
    if not isinstance(value, str) or not value.strip():
        return None
    normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
    return _ROUTE_ALIASES.get(normalized, normalized)


@dataclass(frozen=True)
class ShadowDecision:
    request_id: str
    conversation_id: Optional[str]
    legacy_module: Optional[str]
    legacy_specialist: Optional[str]
    semantic_intent: str
    semantic_domain: str
    semantic_specialist: Optional[str]
    target_project_id: Optional[str]
    target_artifact_id: Optional[str]
    requested_capability: Optional[str]
    confidence: float
    agreement: Optional[bool]
    disagreement: bool
    ambiguity: bool
    clarification_needed: bool
    entity_ids: tuple
    reference_entity_ids: tuple
    context_source_ids: tuple
    model: str
    latency_ms: float
    parse_status: str
    fallback_reason: Optional[str] = None
    # D.1: permite comparar "continua"/troca de assunto com o Fast Resolver.
    continuation: Optional[bool] = None


class ShadowObserver:
    """Observabilidade RAM thread-safe; não retém prompt, input ou snapshot bruto."""

    def __init__(self, max_records: int = 100) -> None:
        self._records = deque(maxlen=max_records)
        self._condition = threading.Condition()

    def record(self, decision: ShadowDecision) -> None:
        with self._condition:
            self._records.append(decision)
            self._condition.notify_all()

    @property
    def records(self) -> list:
        with self._condition:
            return list(self._records)

    def latest(self) -> Optional[ShadowDecision]:
        with self._condition:
            return self._records[-1] if self._records else None

    def wait_for(self, request_id: str, timeout: float = 2.0):
        with self._condition:
            found = next((r for r in reversed(self._records)
                          if r.request_id == request_id), None)
            if found is not None:
                return found
            self._condition.wait(timeout)
            return next((r for r in reversed(self._records)
                         if r.request_id == request_id), None)


class SemanticShadowRunner:
    """Worker daemon único com fila bounded. `submit` nunca bloqueia o request."""

    def __init__(self, interpreter, observer: ShadowObserver = None,
                 queue_size: int = 8) -> None:
        self.interpreter = interpreter
        self.observer = observer or ShadowObserver()
        self._queue = queue.Queue(maxsize=max(1, int(queue_size)))
        self._worker = None
        self._lock = threading.Lock()

    def _ensure_worker(self) -> None:
        with self._lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(
                    target=self._run, name="jarvis-semantic-shadow", daemon=True)
                self._worker.start()

    def submit(self, snapshot: ContextSnapshot, *, legacy_module: Optional[str],
               legacy_specialist: Optional[str]) -> bool:
        self._ensure_worker()
        try:
            self._queue.put_nowait((snapshot, legacy_module, legacy_specialist))
            return True
        except queue.Full:
            self.observer.record(ShadowDecision(
                request_id=snapshot.request_id, conversation_id=snapshot.conversation_id,
                legacy_module=legacy_module, legacy_specialist=legacy_specialist,
                semantic_intent="unknown", semantic_domain="unknown",
                semantic_specialist=None, target_project_id=None, target_artifact_id=None,
                requested_capability=None, confidence=0.0, agreement=None,
                disagreement=False, ambiguity=True, clarification_needed=True,
                entity_ids=(), reference_entity_ids=(), context_source_ids=(),
                model=getattr(self.interpreter, "model", "unknown"), latency_ms=0.0,
                parse_status="model_unavailable", fallback_reason="shadow_queue_full"))
            return False

    def _run(self) -> None:
        while True:
            snapshot, legacy_module, legacy_specialist = self._queue.get()
            try:
                self.evaluate(snapshot, legacy_module=legacy_module,
                              legacy_specialist=legacy_specialist)
            finally:
                self._queue.task_done()

    def evaluate(self, snapshot: ContextSnapshot, *, legacy_module: Optional[str],
                 legacy_specialist: Optional[str]) -> ShadowDecision:
        try:
            semantic = self.interpreter.interpret(
                snapshot.short_term_context.current_input, snapshot)
            decision = self.compare(snapshot, semantic, legacy_module, legacy_specialist)
        except Exception as exc:  # noqa: BLE001 — falha shadow vira observação, não efeito
            decision = ShadowDecision(
                request_id=snapshot.request_id, conversation_id=snapshot.conversation_id,
                legacy_module=legacy_module, legacy_specialist=legacy_specialist,
                semantic_intent="unknown", semantic_domain="unknown",
                semantic_specialist=None, target_project_id=None, target_artifact_id=None,
                requested_capability=None, confidence=0.0, agreement=None,
                disagreement=False, ambiguity=True, clarification_needed=True,
                entity_ids=(), reference_entity_ids=(), context_source_ids=(),
                model=getattr(self.interpreter, "model", "unknown"), latency_ms=0.0,
                parse_status="model_unavailable",
                fallback_reason="shadow_exception:" + type(exc).__name__)
        self.observer.record(decision)
        return decision

    @staticmethod
    def compare(snapshot: ContextSnapshot, semantic: StructuredIntent,
                legacy_module: Optional[str], legacy_specialist: Optional[str]) -> ShadowDecision:
        semantic_candidate = semantic.suggested_specialist or semantic.domain
        left = normalize_route(legacy_specialist or legacy_module)
        right = normalize_route(semantic_candidate)
        agreement = None if right is None else left == right
        resolved = tuple(r.resolved_entity_id for r in semantic.references
                         if r.resolved_entity_id)
        return ShadowDecision(
            request_id=snapshot.request_id, conversation_id=snapshot.conversation_id,
            legacy_module=legacy_module, legacy_specialist=legacy_specialist,
            semantic_intent=semantic.intent, semantic_domain=semantic.domain,
            semantic_specialist=semantic.suggested_specialist,
            target_project_id=semantic.target_project_id,
            target_artifact_id=semantic.target_artifact_id,
            requested_capability=semantic.requested_capability,
            confidence=semantic.confidence, agreement=agreement,
            disagreement=agreement is False, ambiguity=semantic.ambiguity,
            clarification_needed=semantic.clarification_needed,
            entity_ids=semantic.entity_ids, reference_entity_ids=resolved,
            context_source_ids=semantic.context_used, model=semantic.model,
            latency_ms=semantic.latency_ms, parse_status=semantic.parse_status,
            fallback_reason=semantic.fallback_reason, continuation=semantic.continuation)
