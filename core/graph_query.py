"""GraphNavigator — navegação e explicação de caminhos do Knowledge Graph (Sprint 6.3).

Camada READ-ONLY sobre o `GraphStore` (6.2): consulta vizinhança e explica o caminho entre
dois conceitos. NÃO muta nada (sem upsert/approve/supersede/delete) — logo, sem Approval
Gate/AuditTrail aqui. Preserva a distinção observed/inferred/approved/official: cada salto
carrega `origin`, `status`, `status_efetivo`, `confidence` e a proveniência (evidências).

Regras de `path()` (ajustes homologados):
  - percorre SOMENTE relações com `status_efetivo() == "active"` (uma proposta/inferência
    continua acessível por consulta direta, mas não entra silenciosamente num caminho
    navegável do segundo cérebro); não há flag pública p/ incluir proposed nesta etapa;
  - BFS com conjunto de visitados; ordenação estável de vizinhos → resultado determinístico;
  - `max_hops` limitado a uma faixa pequena e explícita; parâmetro inválido → erro estruturado;
  - ciclos nunca geram loop; havendo vários caminhos mínimos, devolve UM deterministicamente
    (não é "o único caminho").
"""
from __future__ import annotations

from collections import deque

from .graph_contract import ACTIVE

MAX_HOPS_MIN = 1
MAX_HOPS_MAX = 6          # faixa pequena e explícita (limite duro anti-expansão)
MAX_HOPS_PADRAO = 4


class GraphQueryError(ValueError):
    """Parâmetro inválido de navegação (ex.: max_hops fora da faixa) — erro estruturado,
    nunca expansão descontrolada."""


def validar_max_hops(max_hops) -> int:
    """Normaliza/valida max_hops para a faixa [MAX_HOPS_MIN, MAX_HOPS_MAX]. Inválido → erro."""
    if max_hops is None:
        return MAX_HOPS_PADRAO
    try:
        n = int(max_hops)
    except (TypeError, ValueError):
        raise GraphQueryError(f"max_hops inválido: {max_hops!r} (inteiro esperado)")
    if n < MAX_HOPS_MIN or n > MAX_HOPS_MAX:
        raise GraphQueryError(
            f"max_hops fora da faixa [{MAX_HOPS_MIN}, {MAX_HOPS_MAX}]: {n}")
    return n


class GraphNavigator:
    def __init__(self, graph_store) -> None:
        self.gs = graph_store

    # -- vizinhança (relações ATIVAS, ordenação estável) -----------------
    def _arestas_ativas(self, entity_id, relation_type=None):
        """(direcao, relacao) de todas as relações ATIVAS incidentes na entidade, em ordem
        determinística: primeiro 'out' depois 'in'; dentro de cada, ordenado por id."""
        saida = [("out", r) for r in self.gs.outgoing(entity_id, relation_type=relation_type)
                 if r.status_efetivo() == ACTIVE]
        entrada = [("in", r) for r in self.gs.incoming(entity_id, relation_type=relation_type)
                   if r.status_efetivo() == ACTIVE]
        saida.sort(key=lambda dr: dr[1].id)
        entrada.sort(key=lambda dr: dr[1].id)
        return saida + entrada

    @staticmethod
    def _outro_lado(direcao, rel):
        return rel.dst if direcao == "out" else rel.src

    def _salto(self, origem_id, direcao, rel) -> dict:
        """Explicação de UM salto, com proveniência completa (distingue as 4 origens)."""
        destino_id = self._outro_lado(direcao, rel)
        return {
            "src_entity": origem_id,
            "relation_id": rel.id,
            "relation_type": rel.relation_type,
            "direction": direcao,                 # 'out' = origem→destino; 'in' = destino→origem
            "dst_entity": destino_id,
            "origin": rel.origin,                 # observed | inferred | approved | official
            "status": rel.status,
            "status_efetivo": rel.status_efetivo(),
            "confidence": rel.confidence,
            "evidence": [e.to_dict() for e in rel.evidence],
        }

    def path(self, src_id, dst_id, max_hops=None) -> dict:
        """BFS determinístico e limitado sobre arestas ATIVAS. Devolve um caminho mínimo
        (um deles, deterministicamente) com explicação/proveniência por salto, ou found=False.
        NÃO é 'o único caminho' — apenas um caminho mínimo estável."""
        limite = validar_max_hops(max_hops)
        if not src_id or not dst_id:
            raise GraphQueryError("from/to obrigatórios")

        if src_id == dst_id:
            existe = self.gs.get_entity(src_id) is not None
            return {"found": existe, "from": src_id, "to": dst_id, "hops": 0,
                    "max_hops": limite, "path": [], "minimal": True,
                    "nota": "origem e destino são a mesma entidade" if existe else "entidade inexistente"}

        # BFS por camadas; predecessores p/ reconstruir; visitados evita loop/ciclo.
        visitados = {src_id}
        pred = {}                       # entity_id -> (prev_entity_id, salto_dict)
        fila = deque([(src_id, 0)])
        while fila:
            atual, dist = fila.popleft()
            if dist >= limite:
                continue
            for direcao, rel in self._arestas_ativas(atual):
                viz = self._outro_lado(direcao, rel)
                if viz in visitados:
                    continue
                visitados.add(viz)
                pred[viz] = (atual, self._salto(atual, direcao, rel))
                if viz == dst_id:
                    return self._reconstruir(src_id, dst_id, pred, limite)
                fila.append((viz, dist + 1))

        return {"found": False, "from": src_id, "to": dst_id, "hops": None,
                "max_hops": limite, "path": [],
                "nota": f"nenhum caminho ativo em até {limite} saltos"}

    @staticmethod
    def _reconstruir(src_id, dst_id, pred, limite) -> dict:
        saltos = []
        cur = dst_id
        while cur != src_id:
            prev, salto = pred[cur]
            saltos.append(salto)
            cur = prev
        saltos.reverse()
        return {"found": True, "from": src_id, "to": dst_id, "hops": len(saltos),
                "max_hops": limite, "path": saltos, "minimal": True,
                "nota": "um caminho mínimo (pode haver outros de mesmo comprimento)"}
