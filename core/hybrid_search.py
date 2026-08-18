"""Busca híbrida texto + grafo (Sprint 6.6) — camada de COMPOSIÇÃO read-only.

Junta a busca textual/FTS da Sprint 5 (`buscar_conteudo` → source/chunk/locator/trecho) com o
Knowledge Graph da Sprint 6 (GraphStore), devolvendo resultados com PROVENIÊNCIA completa e
uma explicação de "por que apareceu", em ordem DETERMINÍSTICA. Não muta nada, não escreve na
MKB, e NUNCA promove conhecimento (busca é recuperação, não aprovação).

Composição pura (sem SQL próprio, sem persistência paralela, sem lógica dentro do GraphStore):
  - texto: `store.buscar_conteudo(q)` (FTS5 ou fallback LIKE já existentes);
  - ponte texto→grafo: `source_entity_id(source_id)` (uma fonte textual vira a Entity `source`);
  - grafo-direto: resolução determinística de termos da query via `Lexicon` → id de skill/project;
  - expansão: vizinhança LIMITADA por `GraphStore.outgoing/incoming` (sem enumerar entidades).

Políticas:
  - `include_proposed=False` por padrão: relações `proposed` (inclui `inferred` proposto) NÃO
    entram no conjunto factual; com `include_proposed=True` aparecem SEMPRE rotuladas como
    `proposed`/origem visível, nunca como fato, nunca promovidas.
  - RELEVÂNCIA (por que casou a query) é separada de AUTORIDADE/STATUS (origin da relação):
    `official`/`approved` NÃO ganham relevância só por serem official/approved.
  - determinismo total: desempate estável por (−relevância, ordem de tipo, id) — nunca pela
    ordem incidental de dict/set/SQLite.
  - limites explícitos e anti-explosão/anti-ciclo.
"""
from __future__ import annotations

import re

from .graph_contract import ENTITY_TYPES, novo_entity_id, ACTIVE, OFFICIAL, APPROVED, OBSERVED
from .graph_extractor import Lexicon, source_entity_id

# -- limites explícitos (nunca ilimitado) ------------------------------------
LIMITE_TEXTO = 20            # máx. de acertos textuais (FTS) considerados
LIMITE_VIZINHOS = 25         # máx. de vizinhos explorados por nó
PROFUNDIDADE_PADRAO = 1
PROFUNDIDADE_MAX = 2         # teto duro de saltos
LIMITE_RESULTADOS = 50       # máx. de itens devolvidos

_ORDEM_ORIGEM = {OFFICIAL: 3, APPROVED: 2, OBSERVED: 1}   # AUTORIDADE (não é relevância)
_ORDEM_TIPO = {t: i for i, t in enumerate(ENTITY_TYPES)}


def _norm(s: str) -> str:
    return " ".join((s or "").strip().lower().split())


def _tok_regex(alias_norm: str):
    return re.compile(r"(?<![\w])" + re.escape(alias_norm) + r"(?![\w])")


class _Item:
    """Acumulador de um resultado (uma Entity), preservando AMBOS os caminhos de explicação."""

    __slots__ = ("entity", "matched_terms", "text_evidence", "graph_evidence", "distance")

    def __init__(self, entity):
        self.entity = entity
        self.matched_terms = []       # termos da query que casaram o nome/alias da entidade
        self.text_evidence = []       # [{source_id, chunk_ord, locator, trecho}]
        self.graph_evidence = []      # [hop...] (relação que conecta ao seed/nível anterior)
        self.distance = None          # menor distância no grafo até um seed (0 = seed)

    def _atualiza_distancia(self, d):
        self.distance = d if self.distance is None else min(self.distance, d)

    @property
    def has_text(self):
        return bool(self.text_evidence)

    @property
    def has_graph(self):
        return bool(self.graph_evidence) or bool(self.matched_terms)

    def match(self):
        if self.has_text and self.has_graph:
            return "both"
        return "text" if self.has_text else "graph"

    def authority(self):
        niveis = [_ORDEM_ORIGEM.get(h["origin"], 0) for h in self.graph_evidence]
        if self.has_text:
            niveis.append(_ORDEM_ORIGEM[OBSERVED])   # fonte contém o termo literalmente
        n = max(niveis) if niveis else 0
        return {3: OFFICIAL, 2: APPROVED, 1: OBSERVED, 0: "none"}[n]

    def relevancia(self) -> int:
        """Inteiro DETERMINÍSTICO. Mede por que casou a QUERY — NÃO usa official/approved."""
        r = 0
        if self.text_evidence:
            r += 100 + min(len(self.text_evidence), 5)     # evidência textual direta domina
        if self.matched_terms:
            r += 80                                        # termo da query → entidade (direto)
        if self.has_text and (self.matched_terms or self.graph_evidence):
            r += 30                                        # correspondência texto + grafo
        if self.distance is not None:
            r += max(0, 20 - 10 * self.distance)           # proximidade: d0→+20, d1→+10, d2→0
        r += min(len(self.graph_evidence), 5)              # conectividade (sinal pequeno)
        return r

    def to_dict(self) -> dict:
        e = self.entity
        return {
            "entity": e.to_dict() if hasattr(e, "to_dict") else dict(e),
            "match": self.match(),
            "relevance": self.relevancia(),
            "authority": self.authority(),            # separado da relevância
            "distance": self.distance,
            "matched_terms": list(self.matched_terms),
            "text_evidence": list(self.text_evidence),
            "graph_evidence": list(self.graph_evidence),
        }


class HybridSearch:
    def __init__(self, store, graph_store=None, ingestion=None, lexicon: Lexicon = None) -> None:
        from .graph_store import GraphStore
        self.store = store
        self.gs = graph_store or GraphStore(store)
        self.ingestion = ingestion
        self.lexicon = lexicon or Lexicon()

    # -- camada textual (FTS/S5) -----------------------------------------
    def _texto(self, q, limite_texto):
        hits = self.store.buscar_conteudo(q, limite=limite_texto)
        por_entidade = {}     # source_entity_id -> {display_name, evidence:[...]}
        for h in hits:
            sid = h.get("source_id")
            if not sid:
                continue
            eid = source_entity_id(sid)
            reg = por_entidade.setdefault(eid, {"source_id": sid,
                                                "display_name": h.get("display_name"),
                                                "evidence": []})
            reg["evidence"].append({"source_id": sid, "chunk_ord": h.get("ord"),
                                    "locator": h.get("locator"), "trecho": h.get("trecho")})
        return por_entidade

    # -- grafo-direto (léxico → id determinístico) -----------------------
    def _match_grafo(self, q):
        qn = _norm(q)
        achados = {}      # entity_id -> [termos]
        for tipo, aliases_fn, resolve in (
                ("skill", self.lexicon.skills_aliases, self.lexicon.skill_de),
                ("project", self.lexicon.projects_aliases, self.lexicon.projeto_de)):
            for alias in aliases_fn():
                if _tok_regex(alias).search(qn):
                    canon = resolve(alias)
                    if not canon:
                        continue
                    eid = novo_entity_id(tipo, canon)
                    if self.gs.get_entity(eid) is not None:      # só entidades que existem
                        achados.setdefault(eid, [])
                        if canon not in achados[eid]:
                            achados[eid].append(canon)
        return achados

    # -- expansão de vizinhança LIMITADA (anti-explosão/anti-ciclo) -------
    def _hop(self, direcao, rel, de_id):
        return {"from_entity": de_id, "relation_id": rel.id, "relation_type": rel.relation_type,
                "direction": direcao, "origin": rel.origin, "status": rel.status,
                "status_efetivo": rel.status_efetivo(), "confidence": rel.confidence,
                "evidence": [ev.to_dict() for ev in rel.evidence]}   # ponteiros; texto sob demanda

    def _arestas(self, entity_id, include_proposed):
        saida = []
        for direcao, rels in (("out", self.gs.outgoing(entity_id)),
                              ("in", self.gs.incoming(entity_id))):
            for r in rels:
                if include_proposed or r.status_efetivo() == ACTIVE:
                    saida.append((direcao, r))
        saida.sort(key=lambda dr: (dr[0], dr[1].id))          # ordem estável
        return saida[:LIMITE_VIZINHOS]

    def _expandir(self, seeds, depth, include_proposed, resultados):
        visitados = set(seeds)
        fronteira = [(sid, 0) for sid in sorted(seeds)]        # ordem estável
        for sid, _d in fronteira:
            resultados[sid]._atualiza_distancia(0)
        i = 0
        while i < len(fronteira):
            atual, dist = fronteira[i]; i += 1
            if dist >= depth:
                continue
            for direcao, rel in self._arestas(atual, include_proposed):
                outro = rel.dst if direcao == "out" else rel.src
                ent = self.gs.get_entity(outro)
                if ent is None:
                    continue
                item = resultados.get(outro) or _Item(ent)
                resultados[outro] = item
                item.graph_evidence.append(self._hop(direcao, rel, atual))
                item._atualiza_distancia(dist + 1)
                if outro not in visitados:
                    visitados.add(outro)
                    fronteira.append((outro, dist + 1))

    # -- API pública ------------------------------------------------------
    def buscar(self, q, depth: int = PROFUNDIDADE_PADRAO, include_proposed: bool = False,
               limite_texto: int = LIMITE_TEXTO,
               limite_resultados: int = LIMITE_RESULTADOS) -> dict:
        """Busca híbrida read-only. Devolve resultados ranqueados com proveniência texto+grafo.
        `depth` limitado a [1, PROFUNDIDADE_MAX]. Query vazia → resultado vazio estruturado."""
        depth = max(1, min(int(depth), PROFUNDIDADE_MAX))
        base = {"query": q, "depth": depth, "include_proposed": bool(include_proposed),
                "results": [], "text_only": 0, "graph_only": 0, "both": 0}
        if not q or not str(q).strip():
            return base

        resultados = {}     # entity_id -> _Item
        # 1) textual → itens de fonte (mesmo que a fonte não exista no grafo)
        tev = self._texto(q, limite_texto)
        for eid, info in tev.items():
            ent = self.gs.get_entity(eid)
            if ent is None:                       # fonte textual SEM Entity no grafo → item sintético
                ent = _EntidadeSintetica("source", info.get("display_name") or info["source_id"],
                                         eid, ref=info["source_id"])
            item = _Item(ent)
            item.text_evidence = info["evidence"]
            resultados[eid] = item

        # 2) seeds do grafo = fontes textuais que existem no grafo + termos resolvidos por léxico
        seeds = {eid for eid in tev if self.gs.get_entity(eid) is not None}
        for eid, termos in self._match_grafo(q).items():
            item = resultados.get(eid) or _Item(self.gs.get_entity(eid))
            item.matched_terms = termos
            resultados[eid] = item
            seeds.add(eid)

        # 3) expansão limitada a partir dos seeds
        if seeds:
            self._expandir(seeds, depth, include_proposed, resultados)

        # 4) ranking determinístico + cap (desempate total estável)
        itens = list(resultados.values())
        itens.sort(key=lambda it: (-it.relevancia(), _ORDEM_TIPO.get(it.entity.type, 99),
                                   it.entity.id))
        itens = itens[:limite_resultados]

        base["results"] = [it.to_dict() for it in itens]
        base["text_only"] = sum(1 for it in itens if it.match() == "text")
        base["graph_only"] = sum(1 for it in itens if it.match() == "graph")
        base["both"] = sum(1 for it in itens if it.match() == "both")
        return base


class _EntidadeSintetica:
    """Representa uma fonte textual sem Entity persistida no grafo (só p/ explicar o resultado
    textual; NÃO é gravada em lugar nenhum)."""

    __slots__ = ("type", "name", "id", "ref", "ontology_version", "created_at")

    def __init__(self, type, name, id, ref=None):
        self.type = type; self.name = name; self.id = id; self.ref = ref
        self.ontology_version = None; self.created_at = None

    def to_dict(self) -> dict:
        return {"id": self.id, "type": self.type, "name": self.name, "ref": self.ref,
                "sintetica": True}   # sinaliza que não há Entity persistida
