"""Builder passivo, determinístico e somente leitura da Context Foundation.

Não importa roteador, especialistas, Ollama, executores, subprocessos nem APIs de
escrita. A integração viva usa o resultado apenas em shadow mode/observabilidade.
"""
from __future__ import annotations

import hashlib
import re
import time
import unicodedata
from collections import deque
from dataclasses import dataclass
from typing import Optional

from .audit import redigir
from .context_contract import (
    CONTEXT_SCHEMA_VERSION, CONTINUATION_CUE_RE, EXPLICIT_TOPIC_SWITCH_RE, MORE_CUE_RE,
    ContextBudget, ContextDecision, ContextEntity, ContextFocus,
    ContextLongTermMemory, ContextOperationalState, ContextRecommendation, ContextShortTerm,
    ContextSnapshot, ContextSourceRef, ContextTurn,
)
from .contract import Resposta
from .conversation_memory import ConversationMemory
from .conversation_state import ConversationStateError, artifact_de_resposta


_ABS_PATH_RE = re.compile(r"(?<![\w/:])/(?:[^\s/]+/)+[^\s,;:]+")


def _id(prefix: str, *parts) -> str:
    raw = "\0".join(str(p or "") for p in parts)
    return prefix + "-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def _safe_text(value, limit: int):
    if value is None:
        return None, False
    text = redigir(str(value)).strip()
    text = _ABS_PATH_RE.sub("[CAMINHO_LOCAL]", text)
    if len(text) <= limit:
        return text, False
    if limit == 1:
        return "…", True
    return text[:limit - 1].rstrip() + "…", True


def _first_text(mapping, keys):
    if not isinstance(mapping, dict):
        return None
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return None


# Marcador explícito do legado para turno que o Jarvis NÃO entendeu (rota core + erro).
_UNSERVED_MARKER = "intencao_nao_reconhecida"


def _field(obj, name):
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def _unserved(solicitacao, resposta) -> bool:
    """Turno não atendido: o próprio legado o marcou como intenção não reconhecida."""
    return (_field(solicitacao, "intencao") == _UNSERVED_MARKER
            or _UNSERVED_MARKER in (_field(resposta, "lacunas") or ()))


def _norm(text) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def _is_follow_up(text) -> bool:
    """Frase de continuação ("continua", "beleza, continua", "fale mais sobre o assunto",
    "continua no Atlas"): refere-se ao assunto atual ou a um alvo a resolver, e por isso
    nunca é o assunto. Troca explícita de assunto não é follow-up."""
    norm = _norm(text)
    if EXPLICIT_TOPIC_SWITCH_RE.search(norm):
        return False
    clauses = (c.strip() for c in re.split(r"[,;.!?]", norm))
    return any(CONTINUATION_CUE_RE.search(c) or MORE_CUE_RE.search(c) for c in clauses)


def _is_bare_switch(text) -> bool:
    """Troca explícita SEM assunto depois do sinal ("agora outra coisa", "esquece isso"):
    invalida o assunto anterior e também não é, ela própria, um assunto."""
    norm = _norm(text)
    match = EXPLICIT_TOPIC_SWITCH_RE.search(norm)
    return bool(match) and not re.findall(r"[a-z0-9]+", norm[match.end():])


@dataclass(frozen=True)
class ContextBuildObservation:
    request_id: str
    conversation_id: Optional[str]
    schema_version: str
    source_ids: tuple
    turn_count: int
    entity_count: int
    reference_count: int
    active_project_id: Optional[str]
    active_artifact_id: Optional[str]
    active_specialist: Optional[str]
    latency_ms: float
    truncation_flags: tuple
    status: str
    error_type: Optional[str] = None


class ContextObserver:
    """Buffer RAM bounded de metadados; nunca armazena o snapshot/contexto bruto."""

    def __init__(self, max_records: int = 100) -> None:
        self._records = deque(maxlen=max_records)

    def record_success(self, snapshot: ContextSnapshot, latency_ms: float) -> None:
        focus = snapshot.short_term_context.focus
        self._records.append(ContextBuildObservation(
            request_id=snapshot.request_id, conversation_id=snapshot.conversation_id,
            schema_version=snapshot.schema_version,
            source_ids=tuple(s.source_id for s in snapshot.source_refs),
            turn_count=len(snapshot.short_term_context.recent_turns),
            entity_count=len(snapshot.short_term_context.entities),
            reference_count=len(snapshot.short_term_context.references),
            active_project_id=focus.active_project_id,
            active_artifact_id=focus.active_artifact_id,
            active_specialist=focus.active_specialist,
            latency_ms=round(latency_ms, 3),
            truncation_flags=snapshot.truncation_flags, status="success"))

    def record_failure(self, request_id: str, conversation_id: Optional[str],
                       latency_ms: float, error: Exception) -> None:
        self._records.append(ContextBuildObservation(
            request_id=request_id, conversation_id=conversation_id,
            schema_version=CONTEXT_SCHEMA_VERSION, source_ids=(), turn_count=0,
            entity_count=0, reference_count=0, active_project_id=None,
            active_artifact_id=None, active_specialist=None,
            latency_ms=round(latency_ms, 3), truncation_flags=(), status="failure",
            error_type=type(error).__name__))

    @property
    def records(self) -> list:
        return list(self._records)

    def latest(self) -> Optional[ContextBuildObservation]:
        return self._records[-1] if self._records else None


class ContextBuilder:
    """Monta um ContextSnapshot grounded sem alterar qualquer dependência de entrada."""

    def __init__(self, budget: ContextBudget = None, clock=None) -> None:
        self.budget = budget or ContextBudget()
        self._clock = clock or time.time

    def _trailing_unserved(self, messages, store) -> Optional[int]:
        """Índice da 1ª mensagem da sequência FINAL de turnos não atendidos, ou None.

        None também quando não há evidência persistida (execution) ou quando alguma dessas
        tentativas traz sinal explícito de troca de assunto — aí o foco antigo é invalidado.
        """
        if store is None or not hasattr(store, "buscar_execucao"):
            return None
        cut, checked = None, 0
        try:
            for index in range(len(messages) - 1, -1, -1):
                msg = messages[index]
                if msg.get("role") != "user":
                    continue
                checked += 1
                execution = store.buscar_execucao(msg.get("request_id")) \
                    if msg.get("request_id") and checked <= self.budget.max_turns else None
                if not execution or not _unserved(execution.get("solicitacao"),
                                                  execution.get("resposta")):
                    break
                if EXPLICIT_TOPIC_SWITCH_RE.search(_norm(msg.get("texto"))):
                    return None
                cut = index
        except Exception:  # noqa: BLE001 — sem evidência confiável, mantém o comportamento
            return None
        return cut

    @staticmethod
    def _last_served_turn(working):
        """Interação mais recente da WorkingMemory que o Jarvis de fato atendeu."""
        for turn in reversed(list(getattr(working, "turnos", None) or ())):
            if not _unserved(getattr(turn, "solicitacao", None), getattr(turn, "resposta", None)):
                return turn
        return None

    def build(self, *, request_id: str, conversation_id: Optional[str], current_input: str,
              working=None, store=None, project_catalog=None) -> ContextSnapshot:
        b = self.budget
        flags = []
        sources = []
        source_ids = set()

        def source(source_type, sid, rid=None, field=None):
            if sid not in source_ids:
                sources.append(ContextSourceRef(sid, source_type, rid, field))
                source_ids.add(sid)
            return sid

        input_id = source("current_input", "input:" + request_id, request_id, "texto")
        input_text, cut = _safe_text(current_input, b.max_input_chars)
        if cut:
            flags.append("current_input_chars")

        messages = []
        if store is not None and conversation_id:
            conv = store.buscar_conversa(conversation_id)
            if isinstance(conv, dict):
                messages = list(conv.get("mensagens") or ())
        # Foco = último turno ATENDIDO. Tentativas finais não entendidas (sem sinal explícito
        # de troca de assunto) não apagam o assunto; sem evidência persistida, nada muda.
        focus_cut = self._trailing_unserved(messages, store)

        recent = []
        remaining = b.max_recent_chars
        selected = messages[-b.max_turns:]
        if len(messages) > len(selected):
            flags.append("recent_turns_count")
        # O budget preserva os turnos MAIS RECENTES; a saída volta à ordem cronológica.
        selected_bounded = []
        for msg in reversed(selected):
            if remaining <= 0:
                flags.append("recent_turns_chars")
                break
            msg_id = "message:%s" % (msg.get("id") or _id(
                "msg", conversation_id, len(selected_bounded)))
            source("persistence.messages", msg_id, msg.get("request_id"), "texto")
            text, msg_cut = _safe_text(msg.get("texto") or "", min(b.max_turn_chars, remaining))
            if msg_cut:
                flags.append("turn_chars")
            remaining -= len(text or "")
            selected_bounded.append(ContextTurn(
                role="user" if msg.get("role") == "user" else "assistant",
                text=text or "", source_id=msg_id, request_id=msg.get("request_id"),
                truncated=msg_cut))
        recent = list(reversed(selected_bounded))

        prior_response = getattr(working, "ultima_resposta", None) if working is not None else None
        response_source = None
        if isinstance(prior_response, Resposta):
            response_source = source("working_memory", "response:" + prior_response.id,
                                     prior_response.id, "ultima_resposta")
        focus_sol = getattr(working, "ultima_solicitacao", None) if working is not None else None
        focus_response, focus_source, sol_field = prior_response, response_source, \
            "ultima_solicitacao.modulo"
        if focus_cut is not None:
            served = self._last_served_turn(working)
            focus_sol = getattr(served, "solicitacao", None)
            focus_response = getattr(served, "resposta", None)
            focus_source, sol_field = None, "turno_atendido.modulo"
            if isinstance(focus_response, Resposta):
                focus_source = source("working_memory", "response:" + focus_response.id,
                                      focus_response.id, "turno_atendido")

        last_summary = None
        if recent:
            assistants = [turn for turn in recent if turn.role == "assistant"]
            if assistants:
                last_summary, cut = _safe_text(assistants[-1].text, b.max_summary_chars)
                if cut:
                    flags.append("last_response_summary")
        if last_summary is None and isinstance(prior_response, Resposta):
            result = prior_response.resultado or {}
            raw = _first_text(result, ("mensagem", "conteudo", "observacao"))
            last_summary, cut = _safe_text(raw, b.max_summary_chars)
            if cut:
                flags.append("last_response_summary")

        entities = []
        focus_sources = []
        active_project_id = None
        active_artifact_id = None
        active_specialist = None
        active_topic = None

        # Projeto ativo somente por correspondência explícita no catálogo já autorizado.
        if project_catalog is not None:
            resolution = project_catalog.resolver_em_texto(current_input)
            entry = getattr(resolution, "entrada", None)
            if getattr(resolution, "status", None) == "encontrado" and entry is not None:
                active_project_id = entry.project_id
                catalog_sid = source("project_catalog", "project:" + entry.project_id,
                                     field="project_id")
                focus_sources.extend((input_id, catalog_sid))
                label, _ = _safe_text(entry.nome, b.max_label_chars)
                entities.append(ContextEntity(
                    entity_id=entry.project_id, entity_type="project", label=label or "project",
                    source_id=catalog_sid, introduced_by=input_id,
                    mentions=(label,) if label else (), salience=100, recency=100))

        last_sol = focus_sol
        if last_sol is not None and getattr(last_sol, "modulo", None):
            active_specialist = str(last_sol.modulo)
            sol_sid = source("working_memory", "request:" + str(last_sol.id),
                             str(last_sol.id), sol_field)
            focus_sources.append(sol_sid)
            entities.append(ContextEntity(
                entity_id="specialist:" + active_specialist, entity_type="specialist",
                label=active_specialist, source_id=sol_sid, introduced_by=sol_sid,
                salience=70, recency=90))

        artifact = None
        if isinstance(focus_response, Resposta):
            try:
                artifact = artifact_de_resposta(focus_response)
            except ConversationStateError:
                artifact = None
        if artifact is not None and focus_source:
            active_artifact_id = artifact.artifact_id
            focus_sources.append(focus_source)
            entities.append(ContextEntity(
                entity_id=artifact.artifact_id, entity_type="artifact", label=artifact.kind,
                source_id=focus_source, introduced_by=focus_source,
                salience=90, recency=95))
            for ordinal, item in enumerate(artifact.itens, 1):
                data = item.to_dict()
                raw_label = _first_text(data, ("titulo", "cargo", "empresa")) or item.item_id
                label, _ = _safe_text(raw_label, b.max_label_chars)
                entities.append(ContextEntity(
                    entity_id=item.item_id, entity_type="list_item", label=label or item.item_id,
                    source_id=focus_source, introduced_by=focus_source, ordinal=ordinal,
                    binding_id=artifact.artifact_id, subtype="vacancy", salience=60,
                    recency=max(1, 90 - ordinal)))

        result = focus_response.resultado if isinstance(focus_response, Resposta) else None
        if active_project_id is None and isinstance(result, dict):
            pid = result.get("project_id")
            if isinstance(pid, str) and pid.startswith("proj-") and focus_source:
                active_project_id = pid
                focus_sources.append(focus_source)
                entities.append(ContextEntity(
                    entity_id=pid, entity_type="project", label=pid,
                    source_id=focus_source, introduced_by=focus_source,
                    salience=95, recency=95))

        # Arquivos só entram quando uma Resposta real Developer já os observou. Caminho
        # absoluto é reduzido ao basename; caminho relativo é preservado e redigido.
        if isinstance(result, dict) and focus_source:
            files = result.get("arquivos_reais")
            if isinstance(files, list):
                for raw_path in files:
                    if not isinstance(raw_path, str) or not raw_path.strip():
                        continue
                    candidate = raw_path.strip()
                    if candidate.startswith("/"):
                        candidate = candidate.rstrip("/").rsplit("/", 1)[-1]
                    label, _ = _safe_text(candidate, b.max_label_chars)
                    if not label:
                        continue
                    entities.append(ContextEntity(
                        entity_id=_id("file", active_project_id, label), entity_type="file",
                        label=label, source_id=focus_source, introduced_by=focus_source,
                        binding_id=active_project_id, mentions=(label,), salience=45, recency=80))

        decision = None
        recommendation = None
        if isinstance(result, dict) and focus_source:
            raw_decision = _first_text(result, ("decisao", "decision"))
            text, cut = _safe_text(raw_decision, b.max_summary_chars)
            if text:
                decision = ContextDecision(_id("decision", focus_source, text), text,
                                           focus_source)
                entities.append(ContextEntity(
                    entity_id=decision.decision_id, entity_type="decision", label=text,
                    source_id=focus_source, introduced_by=focus_source,
                    salience=80, recency=90))
            if cut:
                flags.append("decision_chars")
        if isinstance(prior_response, Resposta) and response_source:
            raw_rec = _first_text(prior_response.proxima_acao_sugerida,
                                  ("sugestao", "pergunta", "acao"))
            text, cut = _safe_text(raw_rec, b.max_summary_chars)
            if text:
                recommendation = ContextRecommendation(
                    _id("recommendation", response_source, text), text, response_source)
                entities.append(ContextEntity(
                    entity_id=recommendation.recommendation_id,
                    entity_type="recommendation", label=text, source_id=response_source,
                    introduced_by=response_source, salience=75, recency=90))
            if cut:
                flags.append("recommendation_chars")

        focus_messages = messages if focus_cut is None else messages[:focus_cut]
        # Assunto = "sobre o que estamos falando", não a última frase: follow-ups do usuário
        # nunca são âncora (o critério do legado é para reescrita de rota, não para assunto).
        topic_messages = []
        for msg in focus_messages:
            text = msg.get("texto")
            if msg.get("role") == "user" and EXPLICIT_TOPIC_SWITCH_RE.search(_norm(text)):
                # Barreira: nada antes da troca é elegível; ela só vira assunto se nomear um.
                topic_messages = [] if _is_bare_switch(text) else [msg]
            elif msg.get("role") != "user" or not _is_follow_up(text):
                topic_messages.append(msg)
        focus_messages = topic_messages
        if focus_messages:
            focus_state = ConversationMemory(focus_messages, limite=b.max_turns).foco()
            topic, cut = _safe_text(getattr(focus_state, "assunto", None), b.max_label_chars)
            if topic:
                active_topic = topic
                topic_sid = source(
                    "conversation_memory", "conversation_focus:" + (conversation_id or "default"),
                    field="active_topic")
                focus_sources.append(topic_sid)
                if recent:
                    focus_sources.append(recent[-1].source_id)
            if cut:
                flags.append("active_topic_chars")

        if active_topic and active_specialist == "study":
            topic_sid = focus_sources[-1] if focus_sources else input_id
            entities.append(ContextEntity(
                entity_id=_id("topic", active_topic), entity_type="study_topic",
                label=active_topic, source_id=topic_sid, introduced_by=topic_sid,
                mentions=(active_topic,), salience=70, recency=85))

        if len(entities) > b.max_entities:
            entities = entities[:b.max_entities]
            flags.append("entities_count")

        operational_refs = []
        if working is not None:
            op_sid = source("operational_state", "operational:" + (conversation_id or "default"))
            operational_refs.append(next(s for s in sources if s.source_id == op_sid))
        approval = getattr(working, "solicitacao_pendente", None) if working is not None else None
        operational = ContextOperationalState(
            approval_pending=approval is not None,
            approval_request_id=getattr(approval, "id", None),
            clarification_pending=bool(getattr(working, "clarificacao", None)),
            authorization_pending=bool(getattr(working, "autorizacao_pendente", None)),
            mutation_pending=bool(getattr(working, "mutacao_pendente", None)),
            debug_session_active=bool(getattr(working, "debug_sessao", None)),
            source_refs=tuple(operational_refs))

        # Em A, memória durável é apenas referenciada quando o catálogo foi usado.
        durable = tuple(s for s in sources if s.source_type == "project_catalog")
        focus = ContextFocus(
            active_project_id=active_project_id, active_artifact_id=active_artifact_id,
            active_specialist=active_specialist, active_topic=active_topic,
            evidence_source_ids=tuple(dict.fromkeys(focus_sources)))
        short = ContextShortTerm(
            current_input=input_text or "", recent_turns=tuple(recent),
            entities=tuple(entities), references=(), focus=focus,
            last_response_summary=last_summary, last_decision=decision,
            last_recommendation=recommendation)
        return ContextSnapshot(
            request_id=request_id, conversation_id=conversation_id,
            created_at=float(self._clock()), short_term_context=short,
            long_term_memory=ContextLongTermMemory(durable),
            operational_state=operational, source_refs=tuple(sources),
            truncation_flags=tuple(dict.fromkeys(flags)))
