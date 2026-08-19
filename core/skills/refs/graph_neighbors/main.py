"""graph_neighbors — vizinhança de uma entidade do grafo (read-only) via facade graph.read.

NUNCA acessa o GraphStore/Core diretamente: usa apenas a facade concedida pelo SkillContext.
Não faz upsert/supersede/remover/aprovar/rebuild. Saída determinística.
"""
from __future__ import annotations

from core.skills.sdk import Skill

_DIRECOES = ("out", "in", "both")


class GraphNeighborsSkill(Skill):
    def executar(self, ctx, entrada) -> dict:
        entrada = entrada or {}
        entity_id = entrada.get("entity_id")
        direction = entrada.get("direction", "both")
        if not entity_id or not isinstance(entity_id, str):
            return {"status": "erro", "erro": "entity_id_ausente", "relations": []}
        if direction not in _DIRECOES:
            return {"status": "erro", "erro": "direction_invalida", "relations": []}

        grafo = ctx.require("graph.read")           # CapabilityNegada se não concedida
        entidade = grafo.get_entity(entity_id)
        if entidade is None:
            return {"status": "nao_encontrada", "entity_id": entity_id,
                    "direction": direction, "count": 0, "relations": []}

        arestas = []
        if direction in ("out", "both"):
            arestas += [("out", r) for r in grafo.outgoing(entity_id)]
        if direction in ("in", "both"):
            arestas += [("in", r) for r in grafo.incoming(entity_id)]
        arestas.sort(key=lambda dr: (dr[0], dr[1].id))   # determinístico

        relations = []
        for direc, r in arestas:
            relations.append({
                "direction": direc,
                "relation_id": r.id,
                "relation_type": r.relation_type,
                "src": r.src,
                "dst": r.dst,
                "origin": r.origin,
                "status": r.status,
                "status_efetivo": r.status_efetivo(),
                "confidence": r.confidence,
                "evidence": [ev.to_dict() for ev in r.evidence],
            })
        return {"status": "ok", "entity_id": entity_id, "direction": direction,
                "count": len(relations), "relations": relations}
