"""hybrid_query — busca híbrida texto+grafo (read-only) via facade search.hybrid.

NUNCA instancia HybridSearch diretamente: usa apenas a facade concedida pelo SkillContext.
Não promove `proposed`, não muta nada. Preserva integralmente a estrutura de resultado do
HybridSearch (relevance/authority/origin/status/text_evidence/graph_evidence/proveniência) e a
ordem determinística já produzida por ele.
"""
from __future__ import annotations

from core.skills.sdk import Skill

_PARAMS_READONLY = ("depth", "include_proposed", "limite_resultados")


class HybridQuerySkill(Skill):
    def executar(self, ctx, entrada) -> dict:
        entrada = entrada or {}
        q = entrada.get("q")
        if not q or not str(q).strip():
            return {"status": "vazio", "query": q, "results": [], "count": 0}

        busca = ctx.require("search.hybrid")        # CapabilityNegada se não concedida
        kwargs = {p: entrada[p] for p in _PARAMS_READONLY if p in entrada}
        resultado = busca.buscar(q, **kwargs)       # read-only, determinístico, com proveniência
        # preserva a estrutura original; só anexa status/count sem alterar a semântica existente.
        resultado["status"] = "ok"
        resultado["count"] = len(resultado.get("results", []))
        return resultado
