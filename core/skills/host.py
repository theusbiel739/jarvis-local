"""Fronteira host↔skill (Sprint 7 — Incremento interno 2).

Confinamento de capabilities + isolamento de falha para skills LOCAIS e COOPERATIVAS.
NÃO é sandbox contra código Python hostil (imports, introspection, acesso a disco/SO por
código malicioso estão FORA do escopo desta sprint — ver roadmap). Aqui garantimos que uma
skill cooperativa:
  - só enxerga os recursos concedidos (facades read-only), nunca o Core/store crus;
  - falha de forma explícita (`CapabilityNegada`) ao pedir algo fora do seu conjunto efetivo;
  - não derruba o host quando lança exceção (a execução é isolada num resultado estruturado).

Três conceitos DISTINTOS (fail-closed):
  DECLARED  — capabilities pedidas no manifesto da skill.
  GRANTED   — capabilities que o host concedeu àquela skill.
  EFFECTIVE — o que de fato pode ser usado = DECLARED ∩ GRANTED ∩ SKILL_CAPABILITIES.

Nada é concedido implicitamente; capability desconhecida é sempre inacessível.
Este incremento NÃO inclui registry, lifecycle, descoberta, import dinâmico, hooks reais,
integração com o JarvisCore, endpoint ou persistência — apenas a fronteira e sua prova.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .manifest import SKILL_CAPABILITIES, SkillManifest

_CAPABILITIES_SET = frozenset(SKILL_CAPABILITIES)

# -- códigos de erro estruturados (determinísticos) --------------------------
ERRO_CAPABILITY = "capability_negada"   # skill pediu recurso fora do efetivo
ERRO_INTERNO = "erro_interno"           # exceção comum dentro da skill (host sobrevive)

# motivos de CapabilityNegada (semântica própria, distinguível de erro interno)
MOTIVO_DESCONHECIDA = "capability_desconhecida"
MOTIVO_NAO_CONCEDIDA = "capability_nao_concedida"
MOTIVO_INDISPONIVEL = "recurso_indisponivel"


class CapabilityNegada(Exception):
    """Recurso fora do conjunto efetivo da skill (fail-closed). Tipo próprio, distinguível
    de um erro interno comum. Carrega a capability e o motivo estruturado."""

    def __init__(self, capability: str, motivo: str) -> None:
        self.capability = capability
        self.motivo = motivo
        super().__init__("capability negada: %s (%s)" % (capability, motivo))


# ---------------------------------------------------------------------------
# Facades read-only — expõem SOMENTE leitura das APIs públicas já homologadas.
# O backend cru fica em atributo "privado" (_backend) e nenhuma facade oferece
# escrever/excluir/aprovar/persistir/ingerir/atualizar status/rebuild/gravar MKB.
# ---------------------------------------------------------------------------
class GraphReadFacade:
    """Leitura do Knowledge Graph via GraphStore (nunca upsert/supersede/remover)."""

    __slots__ = ("_backend",)

    def __init__(self, graph_store) -> None:
        self._backend = graph_store

    def get_entity(self, entity_id):
        return self._backend.get_entity(entity_id)

    def get_relation(self, rel_id):
        return self._backend.get_relation(rel_id)

    def outgoing(self, entity_id, relation_type=None, status=None, origin=None):
        return self._backend.outgoing(entity_id, relation_type=relation_type,
                                      status=status, origin=origin)

    def incoming(self, entity_id, relation_type=None, status=None, origin=None):
        return self._backend.incoming(entity_id, relation_type=relation_type,
                                      status=status, origin=origin)

    def neighbors(self, entity_id, relation_type=None):
        return self._backend.neighbors(entity_id, relation_type=relation_type)

    def evidence_of(self, rel_id):
        return self._backend.evidence_of(rel_id)


class HybridSearchFacade:
    """Busca híbrida texto+grafo (read-only) via HybridSearch.buscar."""

    __slots__ = ("_backend",)

    def __init__(self, hybrid_search) -> None:
        self._backend = hybrid_search

    def buscar(self, q, depth=1, include_proposed=False,
               limite_texto=None, limite_resultados=None):
        kwargs = {"depth": depth, "include_proposed": include_proposed}
        if limite_texto is not None:
            kwargs["limite_texto"] = limite_texto
        if limite_resultados is not None:
            kwargs["limite_resultados"] = limite_resultados
        return self._backend.buscar(q, **kwargs)


class SourceReadFacade:
    """Leitura de fontes ingeridas e seu conteúdo/proveniência (read-only)."""

    __slots__ = ("_backend",)

    def __init__(self, store) -> None:
        self._backend = store

    def fonte_obter(self, id):
        return self._backend.fonte_obter(id)

    def fontes_listar(self, status=None, media_type=None, limite=500):
        return self._backend.fontes_listar(status=status, media_type=media_type, limite=limite)

    def chunks_de(self, source_id):
        return self._backend.chunks_de(source_id)

    def buscar_conteudo(self, q, media_type=None, source_id=None, limite=20):
        return self._backend.buscar_conteudo(q, media_type=media_type,
                                             source_id=source_id, limite=limite)


class MemoryReadFacade:
    """Leitura da memória/contexto homologado da MKB via MKBAccess.buscar (read-only)."""

    __slots__ = ("_backend",)

    def __init__(self, mkb_access) -> None:
        self._backend = mkb_access

    def buscar(self, termo, max_resultados=5):
        return self._backend.buscar(termo, max_resultados=max_resultados)


# capability → classe de facade (única fonte do mapeamento host↔recurso).
_FACADE_DE_CAPABILITY = {
    "graph.read": GraphReadFacade,
    "search.hybrid": HybridSearchFacade,
    "source.read": SourceReadFacade,
    "memory.read": MemoryReadFacade,
}


def calcular_effective(declared, granted):
    """effective = declared ∩ granted ∩ SKILL_CAPABILITIES. Retorna tupla ORDENADA (imutável)."""
    efetivo = frozenset(declared) & frozenset(granted) & _CAPABILITIES_SET
    return tuple(sorted(efetivo))


class SkillContext:
    """Contexto entregue a uma skill. Só expõe facades autorizadas; nunca o store/Core crus.

    Sem `__getattr__` mágico, sem fuzzy matching, sem concessão implícita: pedir algo fora do
    conjunto efetivo levanta `CapabilityNegada`.
    """

    __slots__ = ("_declared", "_granted", "_effective", "_facades")

    def __init__(self, declared, granted, facades: Optional[dict] = None) -> None:
        self._declared = tuple(sorted(frozenset(declared)))
        self._granted = tuple(sorted(frozenset(granted)))
        self._effective = calcular_effective(self._declared, self._granted)
        # só guarda facades cujo recurso está no conjunto efetivo (defensivo/fail-closed).
        efetivo = frozenset(self._effective)
        self._facades = {cap: f for cap, f in (facades or {}).items() if cap in efetivo}

    @property
    def declared(self) -> tuple:
        return self._declared

    @property
    def granted(self) -> tuple:
        return self._granted

    @property
    def effective(self) -> tuple:
        return self._effective          # tupla imutável e determinística (ordenada)

    def tem(self, capability: str) -> bool:
        """True se a capability está no conjunto efetivo (sem efeitos colaterais)."""
        return capability in self._effective

    def require(self, capability: str):
        """Devolve a facade da capability efetiva ou levanta CapabilityNegada (fail-closed)."""
        if capability not in _CAPABILITIES_SET:
            raise CapabilityNegada(capability, MOTIVO_DESCONHECIDA)
        if capability not in self._effective:
            raise CapabilityNegada(capability, MOTIVO_NAO_CONCEDIDA)
        facade = self._facades.get(capability)
        if facade is None:
            raise CapabilityNegada(capability, MOTIVO_INDISPONIVEL)
        return facade


@dataclass(frozen=True)
class SkillExecutionResult:
    """Resultado estruturado e determinístico de executar uma skill sob isolamento de falha."""

    ok: bool
    output: object = None
    error_code: Optional[str] = None
    error_detail: Optional[str] = None

    def to_dict(self) -> dict:
        return {"ok": self.ok, "output": self.output,
                "error_code": self.error_code, "error_detail": self.error_detail}


def executar_skill(fn, context: SkillContext) -> SkillExecutionResult:
    """Fronteira MÍNIMA de execução isolada de uma callable cooperativa `fn(context)`.

    Captura qualquer exceção (o host permanece vivo e a próxima execução funciona). O erro
    público é estruturado: `CapabilityNegada` vira `ERRO_CAPABILITY` (distinguível), qualquer
    outra exceção vira `ERRO_INTERNO` com o NOME do tipo apenas — nunca traceback nem mensagem
    crua — mantendo o formato determinístico para a mesma entrada/erro.
    """
    try:
        saida = fn(context)
    except CapabilityNegada as ex:
        return SkillExecutionResult(False, None, ERRO_CAPABILITY, ex.motivo)
    except Exception as ex:   # noqa: BLE001 — isolamento: host não pode cair por causa da skill
        return SkillExecutionResult(False, None, ERRO_INTERNO, type(ex).__name__)
    return SkillExecutionResult(True, saida, None, None)


class SkillHost:
    """Provisiona `SkillContext`s ligando cada capability efetiva à sua facade read-only.

    Recebe apenas os backends realmente disponíveis; capability efetiva sem backend provisionado
    permanece inacessível (require → CapabilityNegada). NÃO é registry, lifecycle nem manager.
    """

    def __init__(self, *, graph_store=None, hybrid_search=None, store=None,
                 mkb_access=None) -> None:
        self._backends = {
            "graph.read": graph_store,
            "search.hybrid": hybrid_search,
            "source.read": store,
            "memory.read": mkb_access,
        }

    def _facades_para(self, effective) -> dict:
        facades = {}
        for cap in effective:
            backend = self._backends.get(cap)
            ctor = _FACADE_DE_CAPABILITY.get(cap)
            if backend is not None and ctor is not None:
                facades[cap] = ctor(backend)
        return facades

    def build_context(self, declared, granted) -> SkillContext:
        effective = calcular_effective(declared, granted)
        return SkillContext(declared, granted, facades=self._facades_para(effective))

    def context_for_manifest(self, manifest, granted) -> SkillContext:
        """Conveniência: declared vem do manifesto (SkillManifest ou dict de capabilities)."""
        if isinstance(manifest, SkillManifest):
            declared = manifest.capabilities
        elif isinstance(manifest, dict):
            declared = manifest.get("capabilities", ())
        else:
            declared = getattr(manifest, "capabilities", ())
        return self.build_context(declared, granted)

    def executar(self, fn, context: SkillContext) -> SkillExecutionResult:
        return executar_skill(fn, context)
