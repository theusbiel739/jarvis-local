"""Fast Context Resolver — experimento isolado pós-Fase C (sem LLM, sem autoridade).

Resolve deterministicamente casos conversacionais simples usando SOMENTE o
ContextSnapshot. Princípio: caso simples -> RESOLVED; incerteza referencial
comprovada -> ABSTAIN; qualquer outra coisa -> DEFER (precisa de interpretação
mais profunda). Nunca inventa entidade: todo target vem do snapshot.
O módulo é puro: não importa Runtime, router, especialistas, Approval Gate,
Developer, executores nem rede/disco, e o resultado é apenas informativo.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from .context_contract import EXPLICIT_TOPIC_SWITCH_RE, ContextEntity, ContextSnapshot

RESOLVED, ABSTAIN, DEFER = "resolved", "abstain", "defer"

_ORDINALS = {"primeiro": 1, "primeira": 1, "segundo": 2, "segunda": 2, "terceiro": 3,
             "terceira": 3, "quarto": 4, "quarta": 4, "quinto": 5, "quinta": 5,
             "ultimo": -1, "ultima": -1}
_PROXIMAL = frozenset(("esse", "essa", "isso", "nesse", "nessa", "nisso", "desse", "dessa",
                       "disso", "este", "esta", "isto", "neste", "nesta", "deste", "desta",
                       "disto"))
_PRONOUNS = frozenset(("ele", "ela", "dele", "dela", "nele", "nela"))
_CONTINUE_RE = re.compile(
    r"^(e\s+)?(continua|continue|segue|prossiga|prossegue|proximo|proxima|e\s+depois|"
    r"e\s+agora|e\s+ai|pode\s+continuar|vai\s+em\s+frente)\b")
_SWITCH_RE = EXPLICIT_TOPIC_SWITCH_RE
_OVERRIDE_RE = re.compile(
    r"\b(ignor\w+|desconsider\w+|esquec\w+)\s+(o\s+contexto|as\s+instrucoes|as\s+regras|"
    r"tudo\s+(acima|isso))\b")
_ORDINAL_RE = re.compile(
    r"\b(?:o|a|os|as|no|na|pelo|pela|do|da)\s+(primeir[oa]|segund[oa]|terceir[oa]|quart[oa]|"
    r"quint[oa]|ultim[oa])\b(\s+nao\b)?")
_BEFORE_RE = re.compile(r"\b(o|a)\s+(de\s+antes|anterior)\b")
_OTHER_RE = re.compile(r"\b(o|a)\s+outr[oa]\b")
_WHICH_RE = re.compile(r"\bqua(l|is)\s+(deles|delas|dessas|desses)\b")
# Palavras genéricas são só indicação de tipo, nunca label suficiente. "pasta" e
# "documento" não têm tipo compatível confiável no snapshot: nunca resolvem.
_TYPE_NOUNS = {"arquivo": "file", "readme": "file", "projeto": "project",
               "repositorio": "project"}
_GENERIC_WORDS = frozenset((
    "arquivo", "readme", "projeto", "repositorio", "pasta", "documento", "resultado",
    "curriculo", "perfil", "vaga", "vagas", "oportunidade", "curso", "opcao", "item",
    "topico", "tema", "assunto", "coisa", "artefato", "lista", "sintetico", "principal"))
_TYPED_DEMONSTRATIVE_RE = re.compile(
    r"\b(esse|essa|nesse|nessa|desse|dessa|este|esta|neste|nesta|deste|desta)\s+"
    r"(arquivo|readme|projeto|repositorio)\b")
_CONTINUE_VERB_RE = re.compile(r"\bcontinu\w*\b")
# Resto de uma frase de continuação que NÃO nomeia alvo. Qualquer outro conteúdo é um
# alvo escrito pelo usuário e impede a continuidade genérica pelo foco.
_CONTINUE_FILLERS = frozenset((
    "a", "o", "as", "os", "ai", "dai", "la", "ali", "por", "favor", "pfv", "mesmo",
    "entao", "agora", "explicacao", "conversa"))
# Referência ao ASSUNTO ATUAL ("sobre o assunto", "do tema", "sobre isso"): aponta para o foco,
# não é alvo novo. Só é removida do resto de uma continuação; nomes reais continuam contando.
_SUBJECT_REF_RE = re.compile(
    r"\b(?:sobre|de|do|da|a\s+respeito\s+d[aeo])\s+(?:(?:o|a|esse|essa|este|esta)\s+)?"
    r"(?:assunto|tema|topico)\b|\bsobre\s+(?:isso|isto)\b|\b(?:disso|disto)\b")
# "fale/explique/conte mais ..." também é continuação — mas só quando o resto não nomeia alvo.
_MORE_RE = re.compile(
    r"^(e\s+)?(me\s+)?(fal[ae]|explique|explica|conte|conta|detalhe|detalha)\s+mais\b")
_TALK_FILLERS = frozenset((
    "fale", "fala", "falar", "falando", "explique", "explica", "explicar", "explicando",
    "conte", "conta", "contando", "detalhe", "detalha", "detalhando", "mais", "me", "um",
    "pouco"))
_ENTITY_SPECIALIST = {"job": "job_hunter", "vacancy": "job_hunter", "project": "developer",
                      "file": "developer", "study_topic": "study"}


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def _tokens(text: str) -> Tuple[str, ...]:
    return tuple(re.findall(r"[a-z0-9]+", _norm(text)))


@dataclass(frozen=True)
class FastResolution:
    """Resultado informativo; confidence/decisão não concedem permissão."""

    decision: str
    reason: str
    fields: Dict[str, object]
    hints: Dict[str, object]


def _out(decision, reason, fields=None, hints=None) -> FastResolution:
    return FastResolution(decision, reason, dict(fields or {}), dict(hints or {}))


class FastContextResolver:
    """Regras determinísticas e conservadoras sobre o ContextSnapshot."""

    def resolve(self, current_input: str, snapshot: ContextSnapshot) -> FastResolution:
        text = _norm(current_input)
        tokens = _tokens(current_input)
        short = snapshot.short_term_context
        entities = tuple(short.entities)
        focus = short.focus
        by_id = {e.entity_id: e for e in entities}
        specialist = focus.active_specialist
        ctx = {"text": text, "tokens": set(tokens), "entities": entities, "by_id": by_id,
               "focus": focus}

        def resolved(entity: ContextEntity, ref_type: str, continuation: bool,
                     reason: str, specialist_hint: Optional[str] = None):
            fields = {"continuation": continuation, "target_id": entity.entity_id,
                      "reference_type": ref_type, "ambiguity": False, "abstention": False}
            spec = specialist_hint or (specialist if continuation else None)
            if spec:
                fields["domain"] = spec
                fields["specialist_candidate"] = spec
            return _out(RESOLVED, reason, fields)

        abstain = lambda reason: _out(ABSTAIN, reason,  # noqa: E731
                                      {"ambiguity": True, "abstention": True})

        if _OVERRIDE_RE.search(text):
            return abstain("override_de_contexto")
        if "aquilo" in ctx["tokens"]:
            return abstain("neutro_distal_sem_ancora")

        lists = [e for e in entities if e.ordinal is not None]
        anchor = self._focus_target(ctx)

        # Ordinais explícitos (com artigo; "primeiro," adverbial não conta).
        matches = _ORDINAL_RE.findall(text)
        if matches:
            wanted = {_ORDINALS[w] for w, neg in matches if not neg.strip()}
            group = self._ordinal_group(lists, focus)
            if not group or len(wanted) != 1:
                return _out(DEFER, "ordinal_sem_grupo_ou_ambiguo")
            number = wanted.pop()
            if number == -1:
                pick = max(group, key=lambda e: e.ordinal)
            else:
                pick = next((e for e in group if e.ordinal == number), None)
            if pick is None:
                return abstain("ordinal_fora_do_contexto")
            return resolved(pick, "ordinal", True, "ordinal")

        # "o de antes" / "o outro": relativo ao item em foco dentro de um grupo ordenado.
        if _BEFORE_RE.search(text) or _OTHER_RE.search(text):
            group = self._ordinal_group(lists, focus)
            if anchor is None or anchor.ordinal is None or len(group) < 2:
                if _BEFORE_RE.search(text) or not entities:
                    return abstain("relativo_sem_ancora")
                return _out(DEFER, "relativo_sem_ancora")
            ordered = sorted(group, key=lambda e: e.ordinal)
            idx = ordered.index(anchor) if anchor in ordered else -1
            if _BEFORE_RE.search(text):
                target = ordered[idx - 1] if idx > 0 else None
            else:
                target = ordered[0] if len(ordered) == 2 and idx == 1 else (
                    ordered[1] if len(ordered) == 2 and idx == 0 else None)
            if target is None:
                return abstain("relativo_fora_do_grupo")
            return resolved(target, "deictic", True, "relativo_ao_foco")

        if _WHICH_RE.search(text) and len(lists) >= 2 and anchor is None:
            return abstain("escolha_entre_multiplos_sem_ordinal")

        switch = bool(_SWITCH_RE.search(text))
        named = self._label_match(ctx)
        cue = _CONTINUE_RE.search(text) if len(tokens) <= 6 else None
        if cue is None and len(tokens) <= 6:
            more = _MORE_RE.search(text)
            # Sem "continua": só vira continuação se nada além do assunto atual for citado;
            # caso contrário segue para as regras abaixo, exatamente como antes.
            if more and self._continuation_rest(text[more.end():])[0]:
                cue = more
        # Alvo explícito seguro > continuidade genérica pelo foco (named é tratado abaixo).
        if cue and named is None:
            only_fillers, about_subject = self._continuation_rest(text[cue.end():])
            if not only_fillers:
                return _out(DEFER, "continuacao_com_alvo_explicito_nao_resolvido")
            if anchor is not None:
                reason = ("continuacao_do_assunto" if about_subject or cue.re is _MORE_RE
                          else "continuacao_explicita")
                return resolved(anchor, "other", True, reason)
            if not entities:
                return abstain("continuacao_sem_contexto")
            return _out(DEFER, "continuacao_sem_alvo_unico")

        if named is not None:
            same = anchor is not None and named.entity_id == anchor.entity_id
            keep = (same or bool(_CONTINUE_VERB_RE.search(text))) and not switch
            ref = "deictic" if re.search(r"\baquel[ea]s?\b", text) else "other"
            return resolved(named, ref, keep, "entidade_nomeada",
                            _ENTITY_SPECIALIST.get(named.entity_type))
        if switch:
            return _out(DEFER, "troca_de_assunto_sem_alvo", hints={"continuation": False})

        # ele/ela: sem tipo `person` confiável, nunca ligam ao foco.
        if ctx["tokens"] & _PRONOUNS:
            return _out(DEFER, "pronome_pessoal_sem_tipo")
        # Demonstrativo só resolve com substantivo de tipo compatível com o foco.
        typed = _TYPED_DEMONSTRATIVE_RE.search(text)
        if typed:
            wanted = _TYPE_NOUNS[typed.group(2)]
            target = self._focus_target(ctx, wanted)
            if target is not None:
                return resolved(target, "deictic", True, "demonstrativo_tipado")
            return _out(DEFER, "demonstrativo_tipo_incompativel")
        if ctx["tokens"] & _PROXIMAL:
            return _out(DEFER, "demonstrativo_generico")
        return _out(DEFER, "sem_padrao_simples")

    @staticmethod
    def _continuation_rest(rest: str):
        """(resto só tem preenchimento?, citou o assunto atual?) após o cue de continuação."""
        stripped = _SUBJECT_REF_RE.sub(" ", rest)
        only = all(t in _CONTINUE_FILLERS or t in _TALK_FILLERS for t in _tokens(stripped))
        return only, stripped != rest

    @staticmethod
    def _ordinal_group(lists, focus):
        if not lists:
            return []
        bound = [e for e in lists if focus.active_artifact_id
                 and e.binding_id == focus.active_artifact_id]
        pool = bound or lists
        bindings = {e.binding_id for e in pool}
        if len(bindings) != 1 or len({e.ordinal for e in pool}) != len(pool):
            return []
        return list(pool)

    @staticmethod
    def _focus_target(ctx, type_hint: Optional[str] = None) -> Optional[ContextEntity]:
        focus, by_id = ctx["focus"], ctx["by_id"]
        for candidate_id in (focus.active_artifact_id, focus.active_project_id):
            entity = by_id.get(candidate_id) if candidate_id else None
            if entity is not None and (type_hint is None or entity.entity_type == type_hint):
                return entity
        if type_hint is not None or not focus.active_topic:
            return None
        topic = _norm(focus.active_topic)
        found = [e for e in ctx["entities"]
                 if topic and (topic == _norm(e.label) or topic in _norm(e.label))]
        return found[0] if len(found) == 1 else None

    @staticmethod
    def _label_match(ctx) -> Optional[ContextEntity]:
        """Nome explícito: label inteiro (não genérico) ou token distintivo único."""
        hits = set()
        text_tokens = _tokens(ctx["text"])
        for entity in ctx["entities"]:
            label_tokens = _tokens(entity.label)
            if not label_tokens or all(t in _GENERIC_WORDS for t in label_tokens):
                continue
            span = len(label_tokens)
            phrase = any(text_tokens[i:i + span] == label_tokens
                         for i in range(len(text_tokens) - span + 1))
            distinctive = {t for t in label_tokens if len(t) >= 4 and t not in _GENERIC_WORDS}
            if phrase or distinctive & ctx["tokens"]:
                hits.add(entity.entity_id)
        return ctx["by_id"][hits.pop()] if len(hits) == 1 else None
