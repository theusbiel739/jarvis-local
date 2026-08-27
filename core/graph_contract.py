"""Knowledge Graph — contratos e ontologia mínima (Sprint 6.1).

O grafo COMPLEMENTA a MKB; NÃO a substitui. A MKB continua a fonte oficial/autoritativa de
fatos pessoais. Cada relação carrega SEMPRE sua origem, e é inválido (levanta erro) confundir:

  - observed → extraída de EVIDÊNCIA concreta (source/chunk/locator da Sprint 5, memória
               aprovada da Sprint 4, ou MKB);
  - inferred → INFERIDA/proposta pelo raciocínio — nunca é fato oficial e nunca fica "active"
               sozinha (precisa passar pelo gate de aprovação);
  - approved → aprovada por humano via gate (policy.pode_executar, risco médio) — é decisão
               LOCAL e NÃO escreve na MKB;
  - official → fato oficial ANCORADO na MKB, só criável com referência explícita e validável
               (evidence kind=mkb). O grafo NUNCA promove inferred/approved para official nem
               escreve em 02_MKB.

Esta etapa (6.1) é SÓ contrato + testes: sem persistência, sem runtime, sem alteração de
schema. Reusa `CONFIANCA` e o estilo de validação do core/contract.py, o gate fail-closed do
core/policy.py e o padrão de proveniência/expiração-não-destrutiva das Sprints 3–5.
"""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass, field
from typing import Optional

from .contract import CONFIANCA            # ("alta","media","baixa") — reuso, não duplicar
from . import policy                       # gate fail-closed (risco médio) — reuso

# Versão da ontologia (independente de CONTRACT_VERSION e SCHEMA_VERSION). Só cresce por bump.
ONTOLOGY_VERSION = "0.1"

# Ontologia mínima e FECHADA (estende-se apenas via bump de ONTOLOGY_VERSION).
ENTITY_TYPES = ("person", "project", "skill", "study", "goal", "source", "decision",
                "conceito")   # Sprint 11: conceito de documento (coexiste com skills/projects)
# MÍNIMO exigido pelos casos reais desta fundação (TechBridge --uses--> React; TechBridge
# --evidences--> Web Development Skill). Não cristalizar cedo: cresce só quando um caso real exigir.
RELATION_TYPES = ("uses", "evidences")

# -- origem (proveniência semântica) — a distinção central da Sprint 6 ---------
OBSERVED = "observed"
INFERRED = "inferred"
APPROVED = "approved"
OFFICIAL = "official"
ORIGINS = (OBSERVED, INFERRED, APPROVED, OFFICIAL)

# -- estado (ciclo de vida; expiração é DERIVADA, não destrutiva) --------------
PROPOSED = "proposed"
ACTIVE = "active"
REJECTED = "rejected"
SUPERSEDED = "superseded"
STATUSES = (PROPOSED, ACTIVE, REJECTED, SUPERSEDED)

# -- tipos de evidência e o ponteiro concreto que cada um EXIGE -----------------
EV_MKB = "mkb"                        # referência à MKB (arquivo/trecho) — fonte oficial
EV_APPROVED_MEMORY = "approved_memory"  # proposta de memória aceita (Sprint 4)
EV_SOURCE = "source"                 # fonte ingerida (Sprint 5): source_id (+chunk/locator)
EV_DECISION = "decision"             # decisão registrada
EV_EDGE = "edge"                     # outra aresta persistente
EVIDENCE_KINDS = (EV_MKB, EV_APPROVED_MEMORY, EV_SOURCE, EV_DECISION, EV_EDGE)

RISCO_PROPOR = "baixo"
RISCO_APROVAR = "medio"      # aprovar relação → exige aprovação humana + auditoria (gate)


class GraphContractError(ValueError):
    """Violação de contrato do grafo (tipo/origem/evidência/validade/gate inválidos)."""


def _hash12(*partes) -> str:
    return hashlib.sha256("\0".join(partes).encode("utf-8")).hexdigest()[:12]


def _norm(s: str) -> str:
    return " ".join((s or "").strip().lower().split())


def _agora_iso() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def novo_entity_id(tipo: str, nome: str) -> str:
    """Determinístico: rebuild/dedup reproduz o mesmo id para (tipo, nome normalizado)."""
    return "ent-" + _hash12(tipo, _norm(nome))


def novo_evidence_id(kind: str, ponteiro: str) -> str:
    return "ev-" + _hash12(kind, ponteiro)


# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Evidence:
    """Ponteiro IMUTÁVEL a algo concreto que sustenta uma relação. `kind` define qual campo
    é obrigatório — sem ponteiro concreto a evidência é inválida."""
    kind: str
    mkb_ref: Optional[str] = None
    proposal_id: Optional[str] = None
    source_id: Optional[str] = None
    chunk_id: Optional[str] = None
    locator: Optional[dict] = None
    decision_id: Optional[str] = None
    edge_id: Optional[str] = None
    id: str = ""

    def __post_init__(self) -> None:
        if self.kind not in EVIDENCE_KINDS:
            raise GraphContractError(f"evidence kind inválido: {self.kind!r}")
        ponteiro = self._ponteiro()
        if not ponteiro:
            raise GraphContractError(
                f"evidência {self.kind} sem ponteiro concreto obrigatório")
        if not self.id:
            object.__setattr__(self, "id", novo_evidence_id(self.kind, ponteiro))

    def _ponteiro(self) -> str:
        return {
            EV_MKB: self.mkb_ref,
            EV_APPROVED_MEMORY: self.proposal_id,
            EV_SOURCE: self.source_id,
            EV_DECISION: self.decision_id,
            EV_EDGE: self.edge_id,
        }.get(self.kind) or ""

    def aponta_para_mkb(self) -> bool:
        """True só se ancorar explicitamente na MKB (única base p/ relação official)."""
        return self.kind == EV_MKB and bool(self.mkb_ref and str(self.mkb_ref).strip())

    def to_dict(self) -> dict:
        d = {"id": self.id, "kind": self.kind}
        for k in ("mkb_ref", "proposal_id", "source_id", "chunk_id", "locator",
                  "decision_id", "edge_id"):
            v = getattr(self, k)
            if v is not None:
                d[k] = v
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Evidence":
        return cls(kind=d.get("kind"), mkb_ref=d.get("mkb_ref"),
                   proposal_id=d.get("proposal_id"), source_id=d.get("source_id"),
                   chunk_id=d.get("chunk_id"), locator=d.get("locator"),
                   decision_id=d.get("decision_id"), edge_id=d.get("edge_id"),
                   id=d.get("id", ""))


# ---------------------------------------------------------------------------
@dataclass
class Entity:
    """Nó do grafo. `type` é fechado (ENTITY_TYPES); `ref` (opcional) liga a algo existente
    (ex.: um source_id da Sprint 5). Id determinístico p/ dedup/rebuild."""
    type: str
    name: str
    ref: Optional[str] = None
    id: str = ""
    ontology_version: str = ONTOLOGY_VERSION
    created_at: Optional[str] = None

    def __post_init__(self) -> None:
        if self.type not in ENTITY_TYPES:
            raise GraphContractError(f"entity type inválido: {self.type!r}")
        if not (self.name and self.name.strip()):
            raise GraphContractError("entity name é obrigatório")
        if not self.id:
            self.id = novo_entity_id(self.type, self.name)

    def to_dict(self) -> dict:
        return {"id": self.id, "type": self.type, "name": self.name, "ref": self.ref,
                "ontology_version": self.ontology_version, "created_at": self.created_at}

    @classmethod
    def from_dict(cls, d: dict) -> "Entity":
        return cls(type=d["type"], name=d["name"], ref=d.get("ref"), id=d.get("id", ""),
                   ontology_version=d.get("ontology_version", ONTOLOGY_VERSION),
                   created_at=d.get("created_at"))


# ---------------------------------------------------------------------------
@dataclass
class Relation:
    """Aresta tipada A --relation_type--> B com proveniência, confiança, validade e estado.

    Invariantes de contrato (levantam GraphContractError):
      - tipos/origem/estado/confiança dentro dos conjuntos permitidos;
      - src/dst obrigatórios; validade temporal coerente (valid_until >= valid_from);
      - observed EXIGE ao menos uma evidência concreta;
      - official EXIGE evidência kind=mkb (ancoragem explícita e validável na MKB);
      - inferred NUNCA fica `active` sozinha (só via gate → vira approved);
      - toda aresta `active` tem evidência OU é approved (critério: evidência ou aprovação).
    """
    src: str
    relation_type: str
    dst: str
    origin: str
    evidence: list = field(default_factory=list)
    confidence: str = "media"
    status: str = PROPOSED
    valid_from: Optional[str] = None
    valid_until: Optional[str] = None
    supersedes: Optional[str] = None
    correlation_id: Optional[str] = None
    id: str = ""
    ontology_version: str = ONTOLOGY_VERSION
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    def __post_init__(self) -> None:
        if self.relation_type not in RELATION_TYPES:
            raise GraphContractError(f"relation_type inválido: {self.relation_type!r}")
        if self.origin not in ORIGINS:
            raise GraphContractError(f"origin inválida: {self.origin!r}")
        if self.status not in STATUSES:
            raise GraphContractError(f"status inválido: {self.status!r}")
        if not self.src or not self.dst:
            raise GraphContractError("relação exige src e dst (ids de entidade)")
        if self.confidence not in CONFIANCA:
            raise GraphContractError(f"confidence fora do intervalo: {self.confidence!r}")
        if self.valid_from and self.valid_until and str(self.valid_until) < str(self.valid_from):
            raise GraphContractError("validade temporal incoerente: valid_until < valid_from")

        evs = [e if isinstance(e, Evidence) else Evidence.from_dict(e) for e in self.evidence]
        self.evidence = evs

        # --- proveniência: o núcleo da Sprint 6 ---
        if self.origin == OBSERVED and not evs:
            raise GraphContractError("origin=observed exige ao menos uma evidência concreta")
        if self.origin == OFFICIAL and not any(e.aponta_para_mkb() for e in evs):
            raise GraphContractError(
                "origin=official só existe com referência explícita e validável à MKB "
                "(evidence kind=mkb) — o grafo nunca promove inferred/approved para official")
        if self.origin == INFERRED and self.status == ACTIVE:
            raise GraphContractError(
                "inferred nunca fica 'active' sozinha: inferência não vira fato "
                "sem passar pelo gate de aprovação")
        if self.status == ACTIVE and not evs and self.origin != APPROVED:
            raise GraphContractError(
                "aresta 'active' exige evidência OU aprovação (nenhuma presente)")

        if not self.id:
            self.id = self._id_deterministico()

    def _id_deterministico(self) -> str:
        # Com evidência, o id é reproduzível em rebuild (dedup); inclui a origem para separar
        # observed/inferred de mesma tripla+evidência. Sem evidência (proposta pura), aleatório.
        if self.evidence:
            return "rel-" + _hash12(self.src, self.relation_type, self.dst,
                                    self.origin, self.evidence[0].id)
        return "rel-" + uuid.uuid4().hex[:12]

    def status_efetivo(self, agora_iso: str = None) -> str:
        """Derivado, NÃO destrutivo: uma aresta `active` com `valid_until` vencido é vista como
        SUPERSEDED, sem apagar o registro (histórico preservado)."""
        agora = agora_iso or _agora_iso()
        if self.status == ACTIVE and self.valid_until and str(self.valid_until) <= str(agora):
            return SUPERSEDED
        return self.status

    def to_dict(self) -> dict:
        return {"id": self.id, "src": self.src, "relation_type": self.relation_type,
                "dst": self.dst, "origin": self.origin, "status": self.status,
                "confidence": self.confidence, "evidence": [e.to_dict() for e in self.evidence],
                "valid_from": self.valid_from, "valid_until": self.valid_until,
                "supersedes": self.supersedes, "correlation_id": self.correlation_id,
                "ontology_version": self.ontology_version,
                "created_at": self.created_at, "updated_at": self.updated_at}

    @classmethod
    def from_dict(cls, d: dict) -> "Relation":
        return cls(src=d["src"], relation_type=d["relation_type"], dst=d["dst"],
                   origin=d["origin"],
                   evidence=[Evidence.from_dict(e) for e in d.get("evidence", [])],
                   confidence=d.get("confidence", "media"), status=d.get("status", PROPOSED),
                   valid_from=d.get("valid_from"), valid_until=d.get("valid_until"),
                   supersedes=d.get("supersedes"), correlation_id=d.get("correlation_id"),
                   id=d.get("id", ""), ontology_version=d.get("ontology_version", ONTOLOGY_VERSION),
                   created_at=d.get("created_at"), updated_at=d.get("updated_at"))


# ---------------------------------------------------------------------------
# Gate de aprovação e ancoragem oficial (as ÚNICAS portas para elevar autoridade).
def aprovar_relacao(rel: Relation, aprovado: bool, auditoria_ok: bool = True,
                    agora_iso: str = None) -> Relation:
    """Promove uma relação a `approved`/`active` — SÓ via gate fail-closed (risco médio).
    Nunca produz `official` e NÃO escreve na MKB. Devolve uma NOVA Relation (não muta o
    histórico); a original permanece como registro."""
    if rel.origin == OFFICIAL:
        raise GraphContractError("relação official não passa pelo gate de aprovação local")
    if not policy.pode_executar(RISCO_APROVAR, aprovado=aprovado, auditoria_ok=auditoria_ok):
        raise GraphContractError(
            "aprovação de relação (risco médio) exige aprovação humana e auditoria — "
            "nada foi alterado")
    d = rel.to_dict()
    d.update(origin=APPROVED, status=ACTIVE, updated_at=agora_iso or _agora_iso())
    return Relation.from_dict(d)


def relacao_oficial_da_mkb(src: str, relation_type: str, dst: str, mkb_ref: str,
                           confidence: str = "alta", correlation_id: str = None,
                           agora_iso: str = None) -> Relation:
    """ÚNICA porta para criar uma relação `official`: exige uma referência explícita e
    validável à MKB (`mkb_ref`). Não há promoção de inferred/approved para official."""
    if not (mkb_ref and str(mkb_ref).strip()):
        raise GraphContractError("relação official exige mkb_ref explícito e não-vazio")
    ev = Evidence(kind=EV_MKB, mkb_ref=mkb_ref)
    return Relation(src=src, relation_type=relation_type, dst=dst, origin=OFFICIAL,
                    evidence=[ev], confidence=confidence, status=ACTIVE,
                    correlation_id=correlation_id, created_at=agora_iso or _agora_iso())


# ---------------------------------------------------------------------------
# Extrator: por contrato, APENAS PROPÕE (nunca aprova, nunca oficializa, nunca escreve MKB).
def sanitizar_propostas(relacoes: list) -> list:
    """Blindagem do contrato do extrator: toda proposta deve ser `proposed` + observed/inferred.
    Qualquer approved/official recebido é rejeitado — o extrator não pode cunhar autoridade."""
    saida = []
    for r in relacoes:
        if r.status != PROPOSED or r.origin not in (OBSERVED, INFERRED):
            raise GraphContractError(
                "extrator só propõe (proposed + observed/inferred); recebido "
                f"origin={r.origin!r} status={r.status!r}")
        saida.append(r)
    return saida


class RelationExtractor:
    """Interface do extrator (Sprint 6.1). A implementação real (regras/LLM) entra em sprints
    seguintes; aqui fica só o CONTRATO: `propor()` devolve relações `proposed` observed/inferred."""

    def propor(self, *args, **kwargs) -> list:   # pragma: no cover - interface
        raise NotImplementedError


class StubRelationExtractor(RelationExtractor):
    """Stub determinístico que PROVA a garantia: propõe (origem --relation_type--> destino)
    como proposta, com a evidência dada. Não decide, não aprova, não oficializa."""

    def propor(self, origem: Entity, destino: Entity, relation_type: str,
               evidencia: Evidence, origin: str = INFERRED, confidence: str = "baixa") -> list:
        if origin not in (OBSERVED, INFERRED):
            raise GraphContractError("extrator só propõe origin observed/inferred")
        rel = Relation(src=origem.id, relation_type=relation_type, dst=destino.id,
                       origin=origin, evidence=[evidencia], confidence=confidence,
                       status=PROPOSED)
        return sanitizar_propostas([rel])
