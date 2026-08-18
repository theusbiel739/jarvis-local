"""Rebuild determinístico do conhecimento DERIVADO das fontes (Sprint 6.5).

Reconstrói APENAS relações derivadas-owned (produzidas pelo pipeline determinístico e marcadas
no namespace `derived:` do `correlation_id`). NUNCA toca conhecimento protegido — approved,
official, superseded, rejected, relações sem marcador (legadas/manuais) — nem a MKB.

Fluxo:
  - conjunto-ALVO = re-extração das fontes `ready` (determinística, com marcador namespaced);
  - diff do alvo contra o subconjunto OWNED do grafo;
  - dry-run por padrão (puro, não muta);
  - aplicar: inserir novas `proposed` derivadas = operação interna de BAIXO risco (sem gate);
             remover stale derivada = risco MÉDIO → exige `remover_stale=True` E
             `policy.pode_executar`+`AuditTrail` (fail-closed: sem aprovação/auditoria → nada é
             removido). A aprovação é da LIMPEZA de derivados, não vira `Relation.origin=approved`.
  - falha por source é isolada; a aplicação é idempotente/reexecutável.

Reusa `policy`/`AuditTrail` (não cria segundo gate). Não altera schema (v7). Sem endpoint HTTP.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import policy
from .audit import AuditTrail, APROVADO, NEGADO
from .graph_store import GraphStore, GraphStoreConflito
from .graph_extractor import (SourceRelationExtractor, Lexicon, EXTRACTOR_VERSION,
                              marcador_derivado, e_derivada_owned, EV_SOURCE)
from .graph_contract import OBSERVED, PROPOSED, APPROVED, OFFICIAL, SUPERSEDED, REJECTED

RISCO_LIMPEZA = "medio"          # remover derivados stale é mutação de risco médio (fail-closed)


@dataclass
class RebuildResult:
    extractor_version: str = EXTRACTOR_VERSION
    lexicon_fingerprint: str = ""
    dry_run: bool = True
    sources_scanned: int = 0
    sources_skipped_nao_ready: int = 0
    proposals_generated: int = 0
    entities_upserted: int = 0
    inserted: int = 0
    unchanged: int = 0
    preserved_approved: int = 0
    preserved_official: int = 0
    preserved_superseded: int = 0
    preserved_rejected: int = 0
    conflicts: int = 0
    stale_derived: list = field(default_factory=list)      # ids owned ausentes do alvo (removíveis)
    stale_candidates: list = field(default_factory=list)   # observed+proposed sem marcador (só reporta)
    removed: int = 0
    limpeza_bloqueada: bool = False                        # remoção pedida mas negada pelo gate
    aprovado_limpeza: bool = False
    auditoria_ok: bool = False
    errors: list = field(default_factory=list)             # [{source_id, erro}] — falha isolada

    def to_dict(self) -> dict:
        return dict(self.__dict__)


class GraphRebuilder:
    def __init__(self, store, graph_store: GraphStore = None, lexicon: Lexicon = None,
                 auditoria: AuditTrail = None, actor: str = "usuario_local") -> None:
        self.store = store
        self.gs = graph_store or GraphStore(store)
        self.lexicon = lexicon or Lexicon()
        self.auditoria = auditoria if auditoria is not None else AuditTrail()
        self.actor = actor

    # -- auditoria (reuso Sprint 3) --------------------------------------
    def _auditar(self, correlation_id, intent, decision, status, risk) -> bool:
        try:
            self.auditoria.registrar(correlation_id=correlation_id, actor=self.actor,
                                     intent=intent, capability="graph", risk=risk,
                                     decision=decision, status=status)
            return True
        except Exception:   # noqa: BLE001 — auditoria indisponível → fail-closed
            return False

    # -- alvo determinístico (fontes ready) ------------------------------
    def _alvo(self, res: RebuildResult):
        alvo_rel, alvo_ent = {}, {}
        todas = self.store.fontes_listar(status=None, limite=1_000_000)
        ready = [f for f in todas if f.get("status") == "ready"]
        res.sources_skipped_nao_ready = len(todas) - len(ready)
        ext = SourceRelationExtractor(self.lexicon)
        for fonte in ready:
            try:
                chunks = self.store.chunks_de(fonte["id"])
                props = ext.propor(fonte, chunks)
                marca = marcador_derivado(fonte["id"])
                for e in props.entities:
                    alvo_ent[e.id] = e
                for r in props.relations:
                    r.correlation_id = marca           # nasce derivada-owned (cid fora do id)
                    alvo_rel[r.id] = r
                res.proposals_generated += len(props.relations)
                res.sources_scanned += 1
            except Exception as ex:   # noqa: BLE001 — falha por source é ISOLADA
                res.errors.append({"source_id": fonte.get("id"), "erro": type(ex).__name__})
        return alvo_rel, alvo_ent

    # -- subconjunto OWNED + candidatos do grafo -------------------------
    def _owned_e_candidatos(self):
        owned, candidatos = {}, []
        for row in self.store.graph_relacoes(limite=1_000_000):
            rel = self.gs.get_relation(row["id"])
            if rel is None:
                continue
            if e_derivada_owned(rel):
                owned[rel.id] = rel
            elif (rel.origin == OBSERVED and rel.status == PROPOSED
                  and any(getattr(e, "kind", None) == EV_SOURCE and getattr(e, "source_id", None)
                          for e in rel.evidence)):
                candidatos.append(rel.id)   # observed+proposed+source SEM marcador válido
        return owned, candidatos

    # -- diff puro (não muta) --------------------------------------------
    def _computar(self):
        res = RebuildResult(lexicon_fingerprint=self.lexicon.fingerprint())
        alvo_rel, alvo_ent = self._alvo(res)
        plano_insert = []
        for rid, _tr in alvo_rel.items():
            existente = self.gs.get_relation(rid)
            if existente is None:
                plano_insert.append(rid)
            elif existente.origin == APPROVED:
                res.preserved_approved += 1
            elif existente.origin == OFFICIAL:
                res.preserved_official += 1
            elif existente.status == SUPERSEDED:
                res.preserved_superseded += 1
            elif existente.status == REJECTED:
                res.preserved_rejected += 1
            elif existente.origin == OBSERVED and existente.status == PROPOSED:
                res.unchanged += 1
            else:
                res.conflicts += 1
        owned, candidatos = self._owned_e_candidatos()
        alvo_ids = set(alvo_rel)
        res.stale_derived = sorted(rid for rid in owned if rid not in alvo_ids)
        res.stale_candidates = sorted(rid for rid in candidatos if rid not in alvo_ids)
        return res, alvo_rel, alvo_ent, plano_insert

    def planejar(self) -> RebuildResult:
        """Dry-run puro: calcula o diff/RebuildResult SEM mutar nada."""
        res, _r, _e, _p = self._computar()
        res.dry_run = True
        return res

    def executar(self, dry_run: bool = True, remover_stale: bool = False,
                 aprovado: bool = False, correlation_id: str = None) -> RebuildResult:
        """dry_run=True (default) = só planeja. dry_run=False aplica: insere novas proposed
        derivadas (baixo risco); se `remover_stale=True`, remove stale derivada SOMENTE com
        aprovação+auditoria (fail-closed)."""
        res, alvo_rel, alvo_ent, plano_insert = self._computar()
        res.dry_run = dry_run
        if dry_run:
            return res

        # (1) inserir novas relações derivadas — operação interna de BAIXO risco (sem gate)
        for e in alvo_ent.values():
            try:
                self.gs.upsert_entity(e); res.entities_upserted += 1
            except Exception:   # noqa: BLE001
                pass
        for rid in plano_insert:
            try:
                self.gs.upsert_relation(alvo_rel[rid]); res.inserted += 1
            except GraphStoreConflito:
                res.conflicts += 1
            except Exception as ex:   # noqa: BLE001
                res.errors.append({"source_id": None, "erro": type(ex).__name__})

        # (2) remover stale derivada — RISCO MÉDIO: exige intenção explícita + autorização
        if remover_stale and res.stale_derived:
            cid = correlation_id or "graph-rebuild-cleanup"
            decision = APROVADO if aprovado else NEGADO
            audit_ok = self._auditar(cid, "graph_rebuild_cleanup", decision,
                                     "sucesso" if aprovado else "erro", RISCO_LIMPEZA)
            res.aprovado_limpeza = aprovado
            res.auditoria_ok = audit_ok
            if not policy.pode_executar(RISCO_LIMPEZA, aprovado=aprovado, auditoria_ok=audit_ok):
                res.limpeza_bloqueada = True          # fail-closed: NADA é removido
            else:
                for rid in res.stale_derived:
                    try:
                        if self.gs.remover_relacao_derivada(rid):
                            res.removed += 1
                    except GraphStoreConflito:
                        res.conflicts += 1            # deixou de ser owned no meio → não remove
        return res
