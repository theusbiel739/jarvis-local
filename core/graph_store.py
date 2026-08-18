"""GraphStore — persistência e consulta do Knowledge Graph (Sprint 6.2).

Camada PEQUENA sobre `PersistenceStore` (SQLite v7) que consome os dataclasses homologados
da Sprint 6.1 (`Entity`/`Relation`/`Evidence`) — SEM duplicar modelo e SEM SQL próprio.
Responsabilidade única: PERSISTIR e CONSULTAR. Não aprova, não escreve na MKB, não promove
nada a `official`.

Garantias (derivadas dos ajustes aprovados):
  - `created_at` do contrato é preservado verbatim (write-once); só `atualizado_em` usa _agora();
  - upsert CONSERVADOR: idempotente se igual; evidência nova é aditiva; a ÚNICA transição
    de campos aceita é a aprovação já produzida pelo contrato (`proposed` observed/inferred →
    `active` approved, mesmo id); qualquer outra mudança de campo → `GraphStoreConflito`
    (fail-closed); mudança semântica real usa `supersede()`;
  - persistência ≠ aprovação (persistir uma `proposed` a mantém `proposed`);
  - nunca promove a `official` (official só nasce pela porta MKB da 6.1, com id próprio);
  - `supersede()` é atômico (transação única na persistência).
"""
from __future__ import annotations

from .graph_contract import (Entity, Relation, Evidence, OBSERVED, INFERRED, APPROVED,
                             OFFICIAL, PROPOSED, ACTIVE)


class GraphStoreConflito(Exception):
    """Conflito de upsert (fail-closed): mudança incompatível não pode sobrescrever nem
    degradar silenciosamente uma relação existente. Use `supersede()` para troca explícita."""


# Campos cuja mudança caracteriza alteração SEMÂNTICA da relação (exige supersede, salvo a
# transição de aprovação tratada explicitamente). `correlation_id` é metadado de fluxo, não
# entra aqui (re-upsert com outro correlation_id não é conflito; preserva-se o original).
_CAMPOS_SEMANTICOS = ("origin", "status", "confidence", "valid_from", "valid_until",
                      "supersedes")


class GraphStore:
    def __init__(self, store) -> None:
        self.store = store

    # -- entidades --------------------------------------------------------
    def upsert_entity(self, e: Entity) -> Entity:
        row = self.store.graph_entity_upsert(
            id=e.id, type=e.type, name=e.name, ref=e.ref,
            ontology_version=e.ontology_version, created_at=e.created_at)
        return Entity.from_dict(row)

    def get_entity(self, entity_id) -> Entity:
        row = self.store.graph_entity_obter(entity_id)
        return Entity.from_dict(row) if row else None

    # -- relações ---------------------------------------------------------
    def _montar_relacao(self, row) -> Relation:
        evid = self.store.graph_evidencias_de(row["id"])
        return Relation.from_dict({**row, "evidence": evid})

    def get_relation(self, rel_id) -> Relation:
        row = self.store.graph_relation_obter(rel_id)
        return self._montar_relacao(row) if row else None

    def _exigir_entidades(self, r: Relation) -> None:
        if self.store.graph_entity_obter(r.src) is None:
            raise GraphStoreConflito(f"entidade src inexistente: {r.src} (faça upsert_entity antes)")
        if self.store.graph_entity_obter(r.dst) is None:
            raise GraphStoreConflito(f"entidade dst inexistente: {r.dst} (faça upsert_entity antes)")

    @staticmethod
    def _e_transicao_aprovacao(existente: dict, r: Relation) -> bool:
        """A ÚNICA transição de campos aceita no upsert: a aprovação já produzida pelo
        contrato 6.1 (`aprovar_relacao`): proposed observed/inferred → active approved,
        mesmo núcleo, sem outras mudanças incompatíveis."""
        return (existente["status"] == PROPOSED
                and existente["origin"] in (OBSERVED, INFERRED)
                and r.status == ACTIVE and r.origin == APPROVED)

    def upsert_relation(self, r: Relation) -> Relation:
        self._exigir_entidades(r)
        existente = self.store.graph_relation_obter(r.id)
        evid = [ev.to_dict() for ev in r.evidence]

        if existente is None:
            self.store.graph_relation_inserir(r.to_dict(), evid)   # relação nova (persist ≠ aprovar)
            return self.get_relation(r.id)

        # id determinístico já garante mesmo núcleo; guarda defensiva mesmo assim.
        if (existente["src"], existente["relation_type"], existente["dst"]) != (r.src, r.relation_type, r.dst):
            raise GraphStoreConflito(
                f"colisão de id {r.id} com núcleo semântico diferente — não sobrescrevo")

        # nunca promover a official via upsert (official tem porta e id próprios na 6.1).
        if r.origin == OFFICIAL and existente["origin"] != OFFICIAL:
            raise GraphStoreConflito(
                "upsert não promove relação a 'official' — use a porta oficial da MKB (6.1)")

        igual = all(existente.get(c) == getattr(r, c) for c in _CAMPOS_SEMANTICOS)
        if igual:
            # idempotente: nada muda além de eventual evidência NOVA (aditiva, INSERT OR IGNORE).
            self.store.graph_relation_aplicar(r.id, {}, evid)
            return self.get_relation(r.id)

        if self._e_transicao_aprovacao(existente, r):
            # aprovação vinda do contrato: aplica origin/status/confidence/validade; evidência aditiva.
            self.store.graph_relation_aplicar(r.id, {
                "origin": APPROVED, "status": ACTIVE, "confidence": r.confidence,
                "valid_from": r.valid_from, "valid_until": r.valid_until}, evid)
            return self.get_relation(r.id)

        # qualquer outra mudança de campo semântico → fail-closed; troca real usa supersede().
        raise GraphStoreConflito(
            "mudança semântica incompatível em relação existente — nada foi sobrescrito; "
            "use supersede() para versionamento explícito")

    def supersede(self, old_id, novo: Relation) -> Relation:
        """Troca explícita e ATÔMICA: marca a antiga 'superseded' e grava a nova com
        supersedes=old_id, numa única transação (rollback integral em falha)."""
        self._exigir_entidades(novo)
        self.store.graph_supersede(old_id, novo.to_dict(),
                                   [ev.to_dict() for ev in novo.evidence])
        return self.get_relation(novo.id)

    def remover_relacao_derivada(self, rel_id) -> bool:
        """Remove uma relação SOMENTE se ela for comprovadamente derivada-owned pelo pipeline
        (Sprint 6.5). Valida o ownership INTEGRAL antes de chamar o DELETE cru; recusa
        (GraphStoreConflito) approved/official/superseded/rejected, proposed sem namespace
        `derived:`, marcador malformado, ou sem evidência de fonte. `graph_evidence` some por
        CASCADE; `source_chunk` permanece independente. Devolve False se a relação não existe."""
        from .graph_extractor import e_derivada_owned
        rel = self.get_relation(rel_id)
        if rel is None:
            return False
        if not e_derivada_owned(rel):
            raise GraphStoreConflito(
                f"recusa remover {rel_id}: não é derivada-owned "
                f"(origin={rel.origin}, status={rel.status}) — protegida")
        self.store.graph_relation_apagar(rel_id)
        return True

    # -- consultas --------------------------------------------------------
    def _filtrar(self, rows, status=None, origin=None):
        out = []
        for row in rows:
            if status is not None and row["status"] != status:
                continue
            if origin is not None and row["origin"] != origin:
                continue
            out.append(self._montar_relacao(row))
        return out

    def outgoing(self, entity_id, relation_type=None, status=None, origin=None) -> list:
        return self._filtrar(self.store.graph_relacoes(src=entity_id, relation_type=relation_type),
                             status=status, origin=origin)

    def incoming(self, entity_id, relation_type=None, status=None, origin=None) -> list:
        return self._filtrar(self.store.graph_relacoes(dst=entity_id, relation_type=relation_type),
                             status=status, origin=origin)

    def neighbors(self, entity_id, relation_type=None) -> list:
        vizinhos, vistos = [], set()
        for r in self.outgoing(entity_id, relation_type=relation_type):
            if r.dst not in vistos:
                vistos.add(r.dst)
                e = self.get_entity(r.dst)
                if e is not None:
                    vizinhos.append(e)
        for r in self.incoming(entity_id, relation_type=relation_type):
            if r.src not in vistos:
                vistos.add(r.src)
                e = self.get_entity(r.src)
                if e is not None:
                    vizinhos.append(e)
        return vizinhos

    def evidence_of(self, rel_id) -> list:
        return [Evidence.from_dict(d) for d in self.store.graph_evidencias_de(rel_id)]
