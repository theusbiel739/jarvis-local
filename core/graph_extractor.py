"""Extração determinística fonte → evidência → PROPOSTA (Sprint 6.4).

Transforma fontes/chunks já ingeridos (Sprint 5) em PROPOSTAS de conhecimento para o
Knowledge Graph, sempre como `proposed` e nunca como fato. Regras desta primeira versão:

  - `evidences` (observed): um alias de skill do LÉXICO CONTROLADO aparece LITERALMENTE (token
    de palavra inteira) num chunk → propõe `source --evidences--> skill`. Semântica ESTRITA:
    "a fonte contém evidência explícita relacionada à skill" — NÃO "o usuário possui a skill".
  - `uses` (observed): padrão relacional EXPLÍCITO `<projeto> <verbo> <skill>` (ambos do léxico,
    na ordem, dentro de uma janela curta) → propõe `project --uses--> skill`.
  - Co-ocorrência sem padrão explícito, ambiguidade ou léxico ausente → ZERO proposta
    (silêncio, nunca chute). O contrato `inferred` continua existindo, mas estas regras
    determinísticas NÃO o produzem.

Sem LLM, embeddings, fuzzy matching ou edit-distance. O léxico/aliases é DADO injetável
(fixtures/config), separado da lógica. Evidência aponta para source_id+chunk_id+locator; o
TEXTO não é duplicado no grafo (resolvido sob demanda por `resolver_trecho`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .graph_contract import (Entity, Relation, Evidence, EV_SOURCE, OBSERVED, PROPOSED,
                             RelationExtractor, sanitizar_propostas, _norm, novo_entity_id,
                             _hash12)

# Verbos relacionais controlados p/ `uses` (dados, não regra de produto). Injetável via Lexicon.
USES_VERBOS_PADRAO = ("usa", "usam", "usando", "uses", "use", "using", "utiliza", "utilizam",
                      "built with", "made with", "stack")
_JANELA_USES = 60          # distância máx. (chars) entre projeto→verbo→skill no padrão explícito

# Versão do extrator determinístico (regras + ontology_version). Muda quando uma REGRA muda,
# tornando o resultado do rebuild rastreável. Constante de módulo (não persistida como coluna).
EXTRACTOR_VERSION = "0.1"

# Namespace RESERVADO em `correlation_id` que marca uma relação como DERIVADA do pipeline
# determinístico oficial: "derived:<extractor_version>:<source_id>". É o único sinal que
# concede ownership de rebuild. `correlation_id` continua sendo metadado de proveniência do
# pipeline; se um dia precisarmos de correlation_id de request + ownership persistente ao mesmo
# tempo, isso motiva reavaliar o schema — não concatenar mais conceitos aqui.
DERIVED_NS = "derived"


def source_entity_id(source_id: str) -> str:
    """Id determinístico da entidade `source` chaveado por source_id (NÃO por display_name):
    arquivos homônimos nunca são fundidos."""
    return "ent-" + _hash12("source", source_id or "")


def marcador_derivado(source_id: str) -> str:
    """`correlation_id` reservado que identifica a relação como derivada desta fonte/versão."""
    return f"{DERIVED_NS}:{EXTRACTOR_VERSION}:{source_id}"


def parse_marcador(correlation_id):
    """(extractor_version, source_id) se `correlation_id` for um marcador `derived:` BEM-FORMADO;
    senão None. Marcador malformado (partes vazias/faltando) NUNCA concede ownership."""
    if not correlation_id or not isinstance(correlation_id, str):
        return None
    partes = correlation_id.split(":", 2)
    if len(partes) != 3:
        return None
    ns, versao, source_id = partes
    if ns != DERIVED_NS or not versao.strip() or not source_id.strip():
        return None
    return (versao, source_id)


def e_derivada_owned(rel) -> bool:
    """True só se a relação for de propriedade do rebuild (removível): observed + proposed +
    marcador `derived:` bem-formado + evidência kind=source cujo source_id casa com o marcador.
    Qualquer outra coisa (approved/official/superseded/rejected/sem marcador/marcador malformado/
    sem evidência de fonte) → False (protegida)."""
    if getattr(rel, "origin", None) != OBSERVED or getattr(rel, "status", None) != PROPOSED:
        return False
    m = parse_marcador(getattr(rel, "correlation_id", None))
    if m is None:
        return False
    _versao, src = m
    return any(getattr(e, "kind", None) == EV_SOURCE and getattr(e, "source_id", None) == src
               for e in (rel.evidence or []))


class Lexicon:
    """Léxico CONTROLADO e injetável: canônico → aliases explícitos. Sem fuzzy/edit-distance.
    Resolução por normalização segura (`_norm`) + alias exato. Ambiguidade (alias mapeando p/
    mais de um canônico) → NÃO resolve (retorna None), nunca funde."""

    def __init__(self, skills: dict = None, projects: dict = None,
                 uses_verbos=USES_VERBOS_PADRAO) -> None:
        self.skills, self._skill_alias = self._indexar(skills or {})
        self.projects, self._proj_alias = self._indexar(projects or {})
        self.uses_verbos = tuple(_norm(v) for v in uses_verbos)

    @staticmethod
    def _indexar(mapa: dict):
        canonicos = {}
        alias_para = {}       # alias_norm -> set(canônicos) — set p/ detectar ambiguidade
        for canonico, aliases in mapa.items():
            canonicos[canonico] = [canonico] + list(aliases or [])
            for a in canonicos[canonico]:
                an = _norm(a)
                if an:
                    alias_para.setdefault(an, set()).add(canonico)
        return canonicos, alias_para

    @staticmethod
    def _resolver(alias_norm, alias_para):
        cands = alias_para.get(alias_norm)
        if not cands or len(cands) != 1:   # ausente OU ambíguo → não resolve (não funde)
            return None
        return next(iter(cands))

    def skill_de(self, token_norm):
        return self._resolver(token_norm, self._skill_alias)

    def projeto_de(self, token_norm):
        return self._resolver(token_norm, self._proj_alias)

    def _aliases_ordenados(self, alias_para):
        # aliases mais longos primeiro → evita casar 'react' dentro de 'react.js'
        return sorted(alias_para.keys(), key=len, reverse=True)

    def skills_aliases(self):
        return self._aliases_ordenados(self._skill_alias)

    def projects_aliases(self):
        return self._aliases_ordenados(self._proj_alias)

    def fingerprint(self) -> str:
        """Hash estável do léxico (canônicos+aliases+verbos) — determinismo observável no
        RebuildResult. Mesmo léxico → mesmo fingerprint."""
        import hashlib
        payload = repr((sorted((c, sorted(a)) for c, a in self.skills.items()),
                        sorted((c, sorted(a)) for c, a in self.projects.items()),
                        tuple(sorted(self.uses_verbos))))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _regex_token(alias_norm: str):
    # fronteira de palavra (só \w): casa "node." (ponto de frase) e "react.js" (alias com '.'),
    # mas NÃO casa dentro de outra palavra ("node" em "nodejs", "react" em "reactive"). Aliases
    # que compartilham prefixo mapeiam ao mesmo canônico → o dedup por canônico é seguro.
    return re.compile(r"(?<![\w])" + re.escape(alias_norm) + r"(?![\w])")


@dataclass
class Propostas:
    """Saída do extrator: entidades necessárias + relações `proposed` (já sanitizadas). Carrega
    as entidades porque o orquestrador precisa delas p/ upsert FK-safe antes das relações."""
    entities: list = field(default_factory=list)
    relations: list = field(default_factory=list)


class SourceRelationExtractor(RelationExtractor):
    """Extrator determinístico que APENAS PROPÕE (proposed + observed). Reusa o contrato da 6.1:
    toda relação passa por `sanitizar_propostas`. Não aprova, não oficializa, não escreve MKB."""

    def __init__(self, lexicon: Lexicon = None) -> None:
        self.lex = lexicon or Lexicon()

    def propor(self, source: dict, chunks: list) -> Propostas:
        source_id = source.get("id")
        nome = source.get("display_name") or source_id or ""
        src_ent = Entity("source", nome, ref=source_id, id=source_entity_id(source_id))
        entidades = {src_ent.id: src_ent}
        relacoes, vistos = [], set()

        for ch in chunks or []:
            texto_norm = _norm(ch.get("texto") or "")
            if not texto_norm:
                continue
            ev = Evidence(kind=EV_SOURCE, source_id=source_id, chunk_id=ch.get("id"),
                          locator=ch.get("locator"))
            # -- evidences (observed): presença literal de alias de skill --
            for canonico in self._skills_presentes(texto_norm):
                skill_ent = Entity("skill", canonico)
                entidades.setdefault(skill_ent.id, skill_ent)
                self._add(relacoes, vistos, src_ent.id, "evidences", skill_ent.id, ev)
            # -- uses (observed): padrão relacional EXPLÍCITO projeto<verbo>skill --
            for proj_canon, skill_canon in self._uses_explicitos(texto_norm):
                proj_ent = Entity("project", proj_canon)
                skill_ent = Entity("skill", skill_canon)
                entidades.setdefault(proj_ent.id, proj_ent)
                entidades.setdefault(skill_ent.id, skill_ent)
                self._add(relacoes, vistos, proj_ent.id, "uses", skill_ent.id, ev)

        return Propostas(entities=list(entidades.values()),
                         relations=sanitizar_propostas(relacoes))

    @staticmethod
    def _add(relacoes, vistos, src, rtype, dst, ev):
        rel = Relation(src, rtype, dst, OBSERVED, evidence=[ev], confidence="media",
                       status=PROPOSED)
        if rel.id not in vistos:          # dedup por id determinístico (idempotente)
            vistos.add(rel.id)
            relacoes.append(rel)

    def _skills_presentes(self, texto_norm):
        canonicos = []
        for alias in self.lex.skills_aliases():
            if _regex_token(alias).search(texto_norm):
                c = self.lex.skill_de(alias)
                if c and c not in canonicos:
                    canonicos.append(c)
        return canonicos

    def _uses_explicitos(self, texto_norm):
        """Casa <projAlias> ... <verbo> ... <skillAlias> na ORDEM, dentro de _JANELA_USES.
        Verbos casam por FRONTEIRA DE PALAVRA (não substring — 'because' não conta como 'use').
        Sem verbo explícito entre projeto e skill → nada."""
        achados, vistos = [], set()
        for pa in self.lex.projects_aliases():
            proj_canon = self.lex.projeto_de(pa)
            if not proj_canon:
                continue
            for pm in _regex_token(pa).finditer(texto_norm):
                janela = texto_norm[pm.end():pm.end() + _JANELA_USES]
                verbo_pos = [m.start() for v in self.lex.uses_verbos
                             for m in [_regex_token(v).search(janela)] if m]
                if not verbo_pos:
                    continue
                primeiro_verbo = min(verbo_pos)
                for sa in self.lex.skills_aliases():
                    sm = _regex_token(sa).search(janela)
                    if sm and primeiro_verbo < sm.start():   # verbo ANTES do skill
                        skill_canon = self.lex.skill_de(sa)
                        if skill_canon and (proj_canon, skill_canon) not in vistos:
                            vistos.add((proj_canon, skill_canon))
                            achados.append((proj_canon, skill_canon))
        return achados


def resolver_trecho(store, evidence, prefixo: int = 240):
    """Resolve o TEXTO da evidência SOB DEMANDA a partir de `source_chunk` (fonte canônica) —
    nunca duplicado no grafo. Devolve None se a fonte/chunk foi tombstoned/apagada (histórico
    da evidência sobrevive; a referência é lógica). Aceita Evidence ou dict."""
    src = getattr(evidence, "source_id", None) or (evidence.get("source_id")
                                                   if isinstance(evidence, dict) else None)
    cid = getattr(evidence, "chunk_id", None) or (evidence.get("chunk_id")
                                                  if isinstance(evidence, dict) else None)
    if not src or not cid:
        return None
    for ch in store.chunks_de(src):
        if ch.get("id") == cid:
            return (ch.get("texto") or "")[:prefixo]
    return None
