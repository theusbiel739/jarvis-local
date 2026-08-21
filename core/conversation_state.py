"""Estado conversacional tipado — Artifact reutilizável de resultados (Sprint 8.6.1).

Primeiro incremento da Sprint 8.6 (Contexto Conversacional e Reuso de Resultados).
Escopo ESTRITO desta etapa: **contrato + derivação + testes**. NÃO há aqui reference
resolver ("essas vagas", "os links", "a primeira", "1 de cada site"), política
REUSE/TRANSFORM, short-circuit no `MemoryEngine`, integração no `JarvisCore`,
persistência, freshness/TTL nem comparação "combina comigo" — tudo isso pertence aos
próximos incrementos (8.6.2+).

Um `Artifact` é o SNAPSHOT imutável e determinístico do conjunto estruturado produzido
por UM turno homologado. Ele é derivado EXCLUSIVAMENTE de uma `Resposta` real do
caminho vivo atual (`JobHunter.atender(...) -> Resposta -> Resposta.resultado`), NUNCA
de payload reconstruído pela UI. Nesta primeira implementação só existe um tipo:

    kind == "vagas"   (itens vêm de `resultado["vagas"]`)

Aditivo e isolado:
  - NÃO altera `Resposta`/`resultado`/vagas (apenas lê e copia defensivamente);
  - NÃO importa nem toca `MemoryEngine`/`WorkingMemory`/`conversation_memory`/persistence;
  - NÃO cria schema, migration nem persistência (`SCHEMA_VERSION` permanece 7);
  - NÃO migra o Core para `SpecialistResult` (o SDK da Sprint 8 fica intacto).

Imutabilidade REAL (não só `frozen=True`): os campos internos das vagas contêm listas
(`tecnologias`) — um `dict`/`list` mutável dentro de um dataclass frozen ainda seria
mutável. Por isso o snapshot é CONGELADO em profundidade (`MappingProxyType` + tuplas),
garantindo que nem a mutação do input original nem um consumidor descuidado alterem o
estado interno compartilhado.

Somente biblioteca padrão. Determinístico, sem IA. Python 3.9 / stdlib.
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Optional

from .contract import Resposta

# Único kind suportado na 8.6.1 (itens derivados de resultado["vagas"]).
ARTIFACT_KIND_VAGAS = "vagas"


class ConversationStateError(ValueError):
    """Violação de contrato do estado conversacional (construção inválida)."""


# ---------------------------------------------------------------------------
# Helpers determinísticos (mesmos idiomas já usados no projeto).
# ---------------------------------------------------------------------------
def _hash12(*partes: str) -> str:
    """SHA-256 truncado — MESMO padrão de `graph_contract._hash12`. Identificador
    TÉCNICO e determinístico (não é mecanismo de segurança). Sem timestamp."""
    return hashlib.sha256("\0".join(partes).encode("utf-8")).hexdigest()[:12]


def _norm_link(link) -> str:
    """Normaliza o link para servir de IDENTIDADE estável (trim + minúsculas +
    colapso de espaços). Não valida URL e não altera o valor guardado na vaga."""
    return " ".join(str(link or "").strip().lower().split())


def _congelar(valor):
    """Snapshot defensivo PROFUNDO e read-only: dict -> MappingProxyType, list/tuple
    -> tuple, escalares (str/int/float/bool/None) inalterados. Cada container é NOVO
    (desacopla do input) e imutável (bloqueia mutação por consumidores)."""
    if isinstance(valor, Mapping):
        return MappingProxyType({str(k): _congelar(v) for k, v in valor.items()})
    if isinstance(valor, (list, tuple)):
        return tuple(_congelar(v) for v in valor)
    return valor


def _descongelar(valor):
    """Inverso de `_congelar`: devolve uma cópia MUTÁVEL e independente (para consumo
    externo via `to_dict`), sem expor nem compartilhar o estado interno."""
    if isinstance(valor, MappingProxyType):
        return {k: _descongelar(v) for k, v in valor.items()}
    if isinstance(valor, tuple):
        return [_descongelar(v) for v in valor]
    return valor


# ---------------------------------------------------------------------------
# ArtifactItem — um item do conjunto (uma vaga), com snapshot imutável.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class ArtifactItem:
    """Item tipado e imutável. `item_id` é a identidade determinística; `dados` é o
    snapshot congelado da vaga original (todos os campos reais preservados)."""

    item_id: str
    identidade: str                       # "link" | "posicao" — como o id foi derivado
    dados: Mapping = field(compare=False)  # MappingProxyType profundo; fora de eq/hash

    def __post_init__(self) -> None:
        if not isinstance(self.item_id, str) or not self.item_id:
            raise ConversationStateError("item_id é obrigatório (string não vazia)")
        if self.identidade not in ("link", "posicao"):
            raise ConversationStateError(f"identidade inválida: {self.identidade!r}")
        if not isinstance(self.dados, MappingProxyType):
            raise ConversationStateError("dados deve ser MappingProxyType (snapshot imutável)")

    @property
    def link(self) -> str:
        v = self.dados.get("link")
        return v if isinstance(v, str) else ""

    def to_dict(self) -> dict:
        """Cópia mutável e independente da vaga (não compartilha estado interno)."""
        return _descongelar(self.dados)


# ---------------------------------------------------------------------------
# Artifact — conjunto estruturado imutável, com identidade determinística.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Artifact:
    """Snapshot imutável e determinístico de um conjunto produzido por um turno.

    Identidade (`artifact_id`) é função APENAS de (kind, item_ids em ordem) — o mesmo
    conjunto ordenado/normalizado reproduz o mesmo id, independentemente do turno de
    origem e sem timestamp. `origem_request_id` é proveniência mínima (não entra na
    identidade)."""

    artifact_id: str
    kind: str
    itens: tuple                                   # tuple[ArtifactItem], ordem preservada
    origem_request_id: str = field(compare=False)  # proveniência: Resposta.id

    def __post_init__(self) -> None:
        if self.kind != ARTIFACT_KIND_VAGAS:
            raise ConversationStateError(f"kind não suportado na 8.6.1: {self.kind!r}")
        if not isinstance(self.itens, tuple) or not self.itens:
            raise ConversationStateError("itens deve ser uma tupla não vazia")
        for it in self.itens:
            if not isinstance(it, ArtifactItem):
                raise ConversationStateError("itens deve conter apenas ArtifactItem")
        ids = [it.item_id for it in self.itens]
        # Fail-closed: item_id repetido (ex.: dois itens com o MESMO link) faria um índice
        # ambíguo apontar silenciosamente para a vaga errada. O contrato RECUSA a construção
        # em vez de escolher first-wins ou mascarar a colisão — a inconsistência é sinalizada.
        if len(set(ids)) != len(ids):
            raise ConversationStateError("colisão de item_id: índice ambíguo não é permitido")
        object.__setattr__(self, "_indice", MappingProxyType({it.item_id: it for it in self.itens}))

    def __len__(self) -> int:
        return len(self.itens)

    def por_id(self, item_id: str) -> Optional[ArtifactItem]:
        """Lookup determinístico por identidade (índice sem colisão)."""
        return self._indice.get(item_id)

    def links(self) -> tuple:
        """Links dos itens na ordem do conjunto (vazio quando o item não tem link)."""
        return tuple(it.link for it in self.itens)

    def to_dict(self) -> dict:
        return {
            "artifact_id": self.artifact_id,
            "kind": self.kind,
            "origem_request_id": self.origem_request_id,
            "itens": [it.to_dict() for it in self.itens],
        }


# ---------------------------------------------------------------------------
# Derivação — a ÚNICA porta de entrada: de uma `Resposta` homologada para um Artifact.
# ---------------------------------------------------------------------------
def _item_id(*partes: str) -> str:
    return "vaga-" + _hash12(*partes)


def artifact_de_resposta(resposta) -> Optional[Artifact]:
    """Deriva um `Artifact(kind="vagas")` de uma `Resposta` REAL do caminho vivo.

    Devolve `None` (sem levantar) quando não há resultado reutilizável:
      - `resposta` não é uma `Resposta` homologada (ex.: dict/payload da UI) → None,
        pois a autoridade é a `Resposta` do servidor, nunca estado arbitrário da UI;
      - sem `resultado` (None/não-dict) → None;
      - `resultado["tipo"] != "vagas"` → None;
      - `resultado["vagas"]` ausente/vazia/não-lista → None;
      - nenhum item aproveitável (todos malformados) → None.

    Identidade dos itens:
      - `link` presente → identidade natural pelo link normalizado (identidade="link");
      - `link` ausente/vazio → identidade posicional determinística (identidade="posicao").

    Fronteira de confiança — link DUPLICADO é FAIL-CLOSED: a saída homologada do
    servidor (`JobHunter._estruturar` deduplica por url) nunca produz links repetidos;
    uma duplicata que chegue aqui é uma INCONSISTÊNCIA, não um caso normal. Em vez de
    escolher silenciosamente (first-wins) e arriscar apontar um id para a vaga errada,
    o construtor do `Artifact` RECUSA (levanta `ConversationStateError`). Sinalizar >
    mascarar.

    `origem_request_id` = `Resposta.id`, que no caminho vivo é sempre o `Solicitacao.id`
    original (id de request/correlação; ver contrato). Proveniência mínima, reusando um
    identificador que já existe — sem inventar novo id nem criar auditoria paralela.

    Não modifica `resposta`, `resultado` nem as vagas: cada vaga vira um snapshot
    congelado em profundidade."""
    if not isinstance(resposta, Resposta):
        return None
    resultado = resposta.resultado
    if not isinstance(resultado, dict):
        return None
    if resultado.get("tipo") != ARTIFACT_KIND_VAGAS:
        return None
    vagas = resultado.get("vagas")
    if not isinstance(vagas, list) or not vagas:
        return None

    itens = []
    for posicao, vaga in enumerate(vagas):
        if not isinstance(vaga, dict):
            continue                       # item malformado: ignorado deterministicamente
        norm = _norm_link(vaga.get("link"))
        if norm:
            iid, identidade = _item_id("link", norm), "link"
        else:
            iid, identidade = _item_id("posicao", str(posicao)), "posicao"
        itens.append(ArtifactItem(item_id=iid, identidade=identidade, dados=_congelar(vaga)))

    if not itens:
        return None
    artifact_id = "art-" + _hash12(ARTIFACT_KIND_VAGAS, *[it.item_id for it in itens])
    # Sem dedup silencioso aqui: se houver link duplicado, o construtor rejeita (fail-closed).
    return Artifact(artifact_id=artifact_id, kind=ARTIFACT_KIND_VAGAS,
                    itens=tuple(itens), origem_request_id=resposta.id)
