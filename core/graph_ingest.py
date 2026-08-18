"""Orquestrador fino fonte → proposta → (opcionalmente) persistência (Sprint 6.4).

Compõe o `SourceRelationExtractor` (extração determinística, pura) com o `GraphStore` (6.2).
Regras:
  - `persistir=False` por padrão (menor superfície): só devolve as propostas em memória;
  - `persistir=True` grava as entidades e as relações como `proposed` — persistir NÃO aprova;
  - conflito com relação já existente (`GraphStoreConflito`) → SKIP/fail-closed, NUNCA rebaixa
    conhecimento approved/official/superseded;
  - nenhuma fila paralela ao GraphStore; nenhum Approval Gate/Audit (não há aprovação aqui);
  - nada é escrito na MKB.

Rebuild-from-sources NÃO faz parte desta sprint (fica para a 6.5, com política explícita de
preservação de approved/official/superseded).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .graph_extractor import SourceRelationExtractor, Lexicon, marcador_derivado
from .graph_store import GraphStore, GraphStoreConflito


@dataclass
class ResultadoProposicao:
    source_id: str
    entities: list = field(default_factory=list)     # Entity propostas (deduplicadas)
    relations: list = field(default_factory=list)    # Relation proposed
    persistidas: int = 0                              # relações efetivamente gravadas
    puladas: int = 0                                  # relações puladas por conflito (não rebaixa)


def propor_do_source(store, source_id, lexicon: Lexicon = None, graph_store: GraphStore = None,
                     persistir: bool = False) -> ResultadoProposicao:
    """Extrai propostas de UMA fonte já ingerida. `persistir=False` = só devolve (default)."""
    fonte = store.fonte_obter(source_id)
    if not fonte:
        return ResultadoProposicao(source_id=source_id)
    chunks = store.chunks_de(source_id)
    props = SourceRelationExtractor(lexicon).propor(fonte, chunks)
    res = ResultadoProposicao(source_id=source_id, entities=props.entities,
                              relations=props.relations)
    if persistir:
        gs = graph_store or GraphStore(store)
        marca = marcador_derivado(source_id)          # nasce identificável como derivada (6.5)
        for e in props.entities:
            gs.upsert_entity(e)                       # entidades primeiro (FK RESTRICT)
        for r in props.relations:
            r.correlation_id = marca                  # não muda id (cid fora do hash); marca ownership
            try:
                gs.upsert_relation(r)                 # mantém 'proposed' (persistir ≠ aprovar)
                res.persistidas += 1
            except GraphStoreConflito:
                res.puladas += 1                      # já existe (ex.: approved) → não rebaixa
    return res
