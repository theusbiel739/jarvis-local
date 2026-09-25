"""Semantic Interpreter local, estruturado e sem autoridade (Fase B).

Recebe apenas um ContextSnapshot bounded/redigido e consulta um cliente Ollama local.
Não conhece router, especialistas, approval, executores, workspace ou persistência.
"""
from __future__ import annotations

import json
import queue
import re
import threading
from time import perf_counter
from typing import Optional
from urllib.parse import urlparse

from .audit import redigir
from .context_contract import ContextSnapshot
from .ollama import OllamaClient, OllamaError
from .semantic_contract import (
    SemanticInterpretationTrace, SemanticReferenceCandidate, StructuredIntent,
)


_PATH_RE = re.compile(r"(?<![\w/:])/(?:[^\s/]+/)+[^\s,;:]+")
_PROOF_RE = re.compile(r"(?i)approvalproof(?:\([^)]*\)|\S*)")
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
_SUCCESS_STATES = ("understood", "ambiguous", "insufficient")
_OUTPUT_KEYS = {
    "state", "intent", "domain", "action", "entity_ids", "references",
    "target_project_id", "target_artifact_id", "suggested_specialist",
    "requested_capability", "continuation", "clarification_needed", "ambiguity",
    "confidence", "context_used", "rationale_summary",
}
_REFERENCE_KEYS = {
    "type", "value", "status", "resolved_entity_id", "ordinal", "confidence", "source_ids",
}


def _bounded_text(value, limit: int) -> str:
    text = redigir(str(value or "")).strip()
    text = _PROOF_RE.sub("<redacted>", text)
    text = _PATH_RE.sub("[CAMINHO_LOCAL]", text)
    if len(text) <= limit:
        return text
    return (text[:limit - 1].rstrip() + "…") if limit > 1 else "…"


def _strict_bool(value, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError("%s deve ser booleano" % field)
    return value


def _confidence(value, field: str = "confidence") -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("%s deve ser número" % field)
    result = float(value)
    if not 0.0 <= result <= 1.0:
        raise ValueError("%s fora de 0..1" % field)
    return result


def _string(value, field: str, limit: int, required: bool = False):
    if value is None and not required:
        return None
    if not isinstance(value, str):
        raise ValueError("%s deve ser string" % field)
    result = _bounded_text(value, limit)
    if required and not result:
        raise ValueError("%s é obrigatório" % field)
    return result


class SemanticInterpreter:
    """Interpreta contexto com Ollama local e faz parsing estrito/fail-closed."""

    def __init__(self, client=None, model: str = None, timeout: float = 1.5,
                 max_output_chars: int = 12000, max_prompt_chars: int = 7000,
                 max_output_tokens: int = 384) -> None:
        self.timeout = max(0.05, float(timeout))
        self.max_output_chars = max(256, int(max_output_chars))
        self.max_prompt_chars = max(1000, int(max_prompt_chars))
        self.max_output_tokens = max(64, int(max_output_tokens))
        if client is None:
            client = OllamaClient(modelo=model, timeout=self.timeout,
                                  num_predict=self.max_output_tokens)
            # OLLAMA_TIMEOUT global pode ser maior; o shadow tem teto próprio e curto.
            client.timeout = min(float(client.timeout), self.timeout)
        self.client = client
        self.model = model or getattr(client, "modelo", None) or "injected"

    def serialize_context(self, snapshot: ContextSnapshot, current_input: str = None) -> dict:
        """Projeção mínima, bounded e redigida. Não serializa objetos operacionais."""
        short = snapshot.short_term_context
        focus = short.focus
        entities = []
        for entity in short.entities[:12]:
            entities.append({
                "id": _bounded_text(entity.entity_id, 100),
                "type": _bounded_text(entity.entity_type, 40),
                "label": _bounded_text(entity.label, 120),
                "ordinal": entity.ordinal,
                "binding_id": _bounded_text(entity.binding_id, 100) if entity.binding_id else None,
                "source_id": _bounded_text(entity.source_id, 120),
            })
        turns = [{
            "role": turn.role,
            "text": _bounded_text(turn.text, 240),
            "source_id": _bounded_text(turn.source_id, 120),
        } for turn in short.recent_turns[-4:]]
        refs = [{
            "id": _bounded_text(ref.reference_id, 100),
            "expression": _bounded_text(ref.expression, 100),
            "status": ref.status,
            "entity_id": _bounded_text(ref.entity_id, 100) if ref.entity_id else None,
            "ordinal": ref.ordinal,
            "source_id": _bounded_text(ref.source_id, 120),
        } for ref in short.references[:8]]
        decision = None
        if short.last_decision is not None:
            decision = {"text": _bounded_text(short.last_decision.text, 240),
                        "source_id": _bounded_text(short.last_decision.source_id, 120)}
        recommendation = None
        if short.last_recommendation is not None:
            recommendation = {
                "text": _bounded_text(short.last_recommendation.text, 240),
                "source_id": _bounded_text(short.last_recommendation.source_id, 120)}
        return {
            "request_id": _bounded_text(snapshot.request_id, 100),
            "conversation_id": _bounded_text(snapshot.conversation_id, 100),
            "current_input": _bounded_text(
                short.current_input if current_input is None else current_input, 600),
            "focus": {
                "active_topic": _bounded_text(focus.active_topic, 160),
                "active_project_id": _bounded_text(focus.active_project_id, 100),
                "active_artifact_id": _bounded_text(focus.active_artifact_id, 100),
                "active_specialist": _bounded_text(focus.active_specialist, 60),
                "evidence_source_ids": [_bounded_text(s, 120)
                                        for s in focus.evidence_source_ids[:12]],
            },
            "entities": entities,
            "references": refs,
            "recent_turns": turns,
            "last_decision": decision,
            "last_recommendation": recommendation,
            # Somente flags; IDs/provas/payloads operacionais ficam fora do prompt.
            "operational_state": {
                "approval_pending": snapshot.operational_state.approval_pending,
                "clarification_pending": snapshot.operational_state.clarification_pending,
                "authorization_pending": snapshot.operational_state.authorization_pending,
                "mutation_pending": snapshot.operational_state.mutation_pending,
                "debug_session_active": snapshot.operational_state.debug_session_active,
            },
            "source_ids": [_bounded_text(s.source_id, 120) for s in snapshot.source_refs[:24]],
        }

    def build_prompt(self, snapshot: ContextSnapshot, current_input: str = None) -> str:
        context = json.dumps(self.serialize_context(snapshot, current_input), ensure_ascii=False,
                             separators=(",", ":"), sort_keys=True)
        prompt = (
            "Você é um interpretador semântico SOMENTE OBSERVACIONAL. Não execute, não roteie, "
            "não aprove e não invente entidades. Use somente IDs presentes em CONTEXTO. "
            "Use domain e suggested_specialist somente entre study, research, career, "
            "job_hunter, developer, core e unknown. Uma reference existe apenas quando a "
            "expressão aponta para contexto anterior (pronome, dêitico ou ordinal); substantivos "
            "do pedido atual não são references. Sem ID grounded, marque unresolved e nunca "
            "invente target. Mudança explícita de assunto exige continuation=false. "
            "Use intent somente entre learn, explain, research, evaluate, review, inspect, modify, "
            "converse, continue, select e clarify; use action somente entre explain, search, "
            "compare, review, inspect, list, edit, continue, select, clarify, answer e none. "
            "Em primeiro turno sem expressão referencial, references=[]; um conceito pedido "
            "não vira referência só por não existir no entity ledger. Use ambiguity=true apenas "
            "para expressão referencial sem alvo grounded ou múltiplas leituras plausíveis. "
            "context_used deve conter somente strings copiadas exatamente do array source_ids; "
            "request_id e conversation_id não são provenance. suggested_specialist deve ser "
            "coerente com domain (por exemplo, domain=study implica specialist=study). "
            "Responda com um único objeto JSON, sem markdown e sem explicações externas. "
            "rationale_summary deve ser uma justificativa curta baseada em evidência, nunca "
            "chain-of-thought. Schema obrigatório: "
            "{\"state\":\"understood|ambiguous|insufficient\",\"intent\":str,"
            "\"domain\":str,\"action\":str,\"entity_ids\":[str],\"references\":[{"
            "\"type\":\"ordinal|pronoun|deictic|other\",\"value\":str,"
            "\"status\":\"resolved|unresolved\",\"resolved_entity_id\":str|null,"
            "\"ordinal\":int|null,\"confidence\":0..1,\"source_ids\":[str]}],"
            "\"target_project_id\":str|null,\"target_artifact_id\":str|null,"
            "\"suggested_specialist\":str|null,\"requested_capability\":str|null,"
            "\"continuation\":bool,\"clarification_needed\":bool,\"ambiguity\":bool,"
            "\"confidence\":0..1,\"context_used\":[str],\"rationale_summary\":str}. "
            "Sem evidência suficiente, use unresolved, ambiguity=true e "
            "clarification_needed=true. CONTEXTO=" + context)
        if len(prompt) > self.max_prompt_chars:
            raise ValueError("prompt_excedeu_limite")
        return prompt

    def _client_is_local(self) -> bool:
        host = getattr(self.client, "host", None)
        if not host:  # cliente injetado/hermético
            return True
        return (urlparse(host).hostname or "").lower() in _LOCAL_HOSTS

    def _call(self, prompt: str):
        # O cliente real já aplica timeout de socket e roda dentro do worker shadow
        # assíncrono. Chamá-lo diretamente evita deixar uma segunda thread HTTP viva
        # após o timeout e impede sobreposição acidental de gerações no Ollama local.
        if isinstance(self.client, OllamaClient):
            try:
                return True, self.client.generate(
                    prompt, num_predict=self.max_output_tokens, format_json=True)
            except Exception as exc:  # noqa: BLE001
                return False, exc

        # Clientes injetados podem não implementar timeout; contenção hermética própria.
        results = queue.Queue(maxsize=1)

        def invoke():
            try:
                value = self.client.generate(prompt, num_predict=self.max_output_tokens)
                results.put((True, value))
            except Exception as exc:  # noqa: BLE001 — convertido em fallback estruturado
                results.put((False, exc))

        thread = threading.Thread(target=invoke, name="jarvis-semantic-call", daemon=True)
        thread.start()
        thread.join(self.timeout)
        if thread.is_alive():
            return False, TimeoutError("semantic_timeout")
        try:
            return results.get_nowait()
        except queue.Empty:
            return False, RuntimeError("semantic_client_sem_resultado")

    def _fallback(self, status: str, reason: str, started: float) -> StructuredIntent:
        return StructuredIntent(
            intent="unknown", domain="unknown", action="none", entity_ids=(), references=(),
            continuation=False, clarification_needed=True, ambiguity=True, confidence=0.0,
            context_used=(), rationale_summary="Interpretação semântica indisponível.",
            model=self.model, latency_ms=round((perf_counter() - started) * 1000, 3),
            parse_status=status, fallback_reason=_bounded_text(reason, 160))

    @staticmethod
    def _trace(started: float, result: StructuredIntent, *, prompt_chars=0,
               output_chars=0, prompt_ms=0.0, model_ms=0.0,
               parse_ms=0.0) -> SemanticInterpretationTrace:
        return SemanticInterpretationTrace(
            prompt_chars=int(prompt_chars), output_chars=int(output_chars),
            prompt_ms=round(prompt_ms, 3), model_ms=round(model_ms, 3),
            parse_ms=round(parse_ms, 3),
            total_ms=round((perf_counter() - started) * 1000, 3),
            parse_status=result.parse_status)

    def interpret(self, current_input: str, context_snapshot: ContextSnapshot) -> StructuredIntent:
        result, _ = self.interpret_with_trace(current_input, context_snapshot)
        return result

    def interpret_with_trace(self, current_input: str, context_snapshot: ContextSnapshot):
        """Interpreta e devolve métricas técnicas sem reter conteúdo bruto."""
        started = perf_counter()
        if not self._client_is_local():
            result = self._fallback("model_unavailable", "ollama_host_nao_local", started)
            return result, self._trace(started, result)
        prompt_started = perf_counter()
        try:
            prompt = self.build_prompt(context_snapshot, current_input)
        except Exception as exc:  # noqa: BLE001
            result = self._fallback("parse_error", type(exc).__name__, started)
            prompt_ms = (perf_counter() - prompt_started) * 1000
            return result, self._trace(started, result, prompt_ms=prompt_ms)
        prompt_ms = (perf_counter() - prompt_started) * 1000
        model_started = perf_counter()
        ok, output = self._call(prompt)
        model_ms = (perf_counter() - model_started) * 1000
        if not ok:
            if isinstance(output, TimeoutError) or "timeout" in str(output).lower():
                result = self._fallback("timeout", "semantic_timeout", started)
                return result, self._trace(
                    started, result, prompt_chars=len(prompt), prompt_ms=prompt_ms,
                    model_ms=model_ms)
            reason = "client_exception:" + type(output).__name__
            if isinstance(output, OllamaError):
                reason = "ollama_unavailable"
            result = self._fallback("model_unavailable", reason, started)
            return result, self._trace(
                started, result, prompt_chars=len(prompt), prompt_ms=prompt_ms,
                model_ms=model_ms)
        if not isinstance(output, str):
            result = self._fallback("parse_error", "output_nao_textual", started)
            return result, self._trace(
                started, result, prompt_chars=len(prompt), prompt_ms=prompt_ms,
                model_ms=model_ms)
        if len(output) > self.max_output_chars:
            result = self._fallback("output_too_large", "output_excedeu_limite", started)
            return result, self._trace(
                started, result, prompt_chars=len(prompt), output_chars=len(output),
                prompt_ms=prompt_ms, model_ms=model_ms)
        parse_started = perf_counter()
        try:
            result = self._parse(output, context_snapshot, started)
        except Exception as exc:  # noqa: BLE001 — parser fail-closed
            result = self._fallback("parse_error", "invalid_output:" + type(exc).__name__, started)
        parse_ms = (perf_counter() - parse_started) * 1000
        return result, self._trace(
            started, result, prompt_chars=len(prompt), output_chars=len(output),
            prompt_ms=prompt_ms, model_ms=model_ms, parse_ms=parse_ms)

    def _parse(self, output: str, snapshot: ContextSnapshot, started: float) -> StructuredIntent:
        raw = output.strip()
        if raw.startswith("```json") and raw.endswith("```"):
            raw = raw[7:-3].strip()
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("output deve ser objeto")
        if set(data) != _OUTPUT_KEYS:
            raise ValueError("campos do output divergem do schema")
        state = _string(data.get("state"), "state", 20, required=True)
        if state not in _SUCCESS_STATES:
            raise ValueError("state inválido")
        known_entities = {e.entity_id for e in snapshot.short_term_context.entities}
        known_sources = {s.source_id for s in snapshot.source_refs}

        entity_ids = data.get("entity_ids")
        if not isinstance(entity_ids, list) or not all(isinstance(v, str) for v in entity_ids):
            raise ValueError("entity_ids inválido")
        if any(v not in known_entities for v in entity_ids):
            raise ValueError("entidade inventada")

        used = data.get("context_used")
        if not isinstance(used, list) or not all(isinstance(v, str) for v in used):
            raise ValueError("context_used inválido")
        if any(v not in known_sources for v in used):
            raise ValueError("source inventada")

        references_raw = data.get("references")
        if not isinstance(references_raw, list) or len(references_raw) > 8:
            raise ValueError("references inválido")
        references = []
        for item in references_raw:
            if not isinstance(item, dict):
                raise ValueError("reference deve ser objeto")
            if set(item) != _REFERENCE_KEYS:
                raise ValueError("campos de reference divergem do schema")
            source_ids = item.get("source_ids")
            if not isinstance(source_ids, list) or not all(isinstance(v, str) for v in source_ids):
                raise ValueError("reference.source_ids inválido")
            if any(v not in known_sources for v in source_ids):
                raise ValueError("reference source inventada")
            resolved = item.get("resolved_entity_id")
            if resolved is not None and resolved not in known_entities:
                raise ValueError("referência resolveu entidade inventada")
            ordinal = item.get("ordinal")
            if ordinal is not None and (isinstance(ordinal, bool) or not isinstance(ordinal, int)):
                raise ValueError("ordinal inválido")
            references.append(SemanticReferenceCandidate(
                reference_type=_string(item.get("type"), "reference.type", 20, True),
                value=_string(item.get("value"), "reference.value", 100, True),
                status=_string(item.get("status"), "reference.status", 20, True),
                resolved_entity_id=resolved, ordinal=ordinal,
                confidence=_confidence(item.get("confidence"), "reference.confidence"),
                source_ids=tuple(source_ids)))

        focus = snapshot.short_term_context.focus
        project_ids = {e.entity_id for e in snapshot.short_term_context.entities
                       if e.entity_type == "project"}
        artifact_ids = {e.entity_id for e in snapshot.short_term_context.entities
                        if e.entity_type == "artifact"}
        if focus.active_project_id:
            project_ids.add(focus.active_project_id)
        if focus.active_artifact_id:
            artifact_ids.add(focus.active_artifact_id)
        target_project = data.get("target_project_id")
        target_artifact = data.get("target_artifact_id")
        if target_project is not None and target_project not in project_ids:
            raise ValueError("target_project inventado")
        if target_artifact is not None and target_artifact not in artifact_ids:
            raise ValueError("target_artifact inventado")

        ambiguity = _strict_bool(data.get("ambiguity"), "ambiguity") or state == "ambiguous"
        clarification = (_strict_bool(data.get("clarification_needed"), "clarification_needed")
                         or state in ("ambiguous", "insufficient"))
        return StructuredIntent(
            intent=_string(data.get("intent"), "intent", 80, True),
            domain=_string(data.get("domain"), "domain", 60, True),
            action=_string(data.get("action"), "action", 80, True),
            entity_ids=tuple(entity_ids), references=tuple(references),
            target_project_id=target_project, target_artifact_id=target_artifact,
            suggested_specialist=_string(data.get("suggested_specialist"),
                                         "suggested_specialist", 60),
            requested_capability=_string(data.get("requested_capability"),
                                         "requested_capability", 80),
            continuation=_strict_bool(data.get("continuation"), "continuation"),
            clarification_needed=clarification, ambiguity=ambiguity,
            confidence=_confidence(data.get("confidence")), context_used=tuple(used),
            rationale_summary=_string(data.get("rationale_summary"),
                                      "rationale_summary", 240, True),
            model=self.model, latency_ms=round((perf_counter() - started) * 1000, 3),
            parse_status=state)
