"""Camada de contratos comuns de ESPECIALISTAS (Sprint 8 — Incremento interno 8.1).

ADITIVA e isolada: NÃO altera `Solicitacao`/`Resposta` (CORE_CONTRACT), NÃO muda o fluxo do
Jarvis e NÃO mexe em `core/specialists.py`. Fornece os tipos que os próximos incrementos
(8.2 roteamento explicável, 8.3 Job Hunter, 8.4 fallback/isolamento, 8.5 harness) vão usar:

  - `SpecialistRequest`  — pedido estruturado e imutável a um especialista;
  - `SpecialistResult`   — resultado estruturado com EVIDÊNCIAS e LIMITES como parte real do
    contrato (requisito do roadmap: "Resultados trazem evidências e limites");
  - `Evidencia` / `Limite` — itens tipados e validados (não texto livre solto);
  - `SpecialistBase`     — SDK/base comum: identificação, capabilities declaradas e método de
    execução `executar(request) -> SpecialistResult`;
  - `resultado_para_resposta(...)` — adapter que prova coexistência com o Core atual, mapeando
    um `SpecialistResult` para a `Resposta` homologada SEM alterá-la.

Specialist ≠ Skill: este módulo NÃO importa nem depende do subsistema `core/skills/` (registry,
manifesto, host). Reutiliza apenas o PADRÃO (base ABC + capabilities declaradas + resultado
estruturado + adapter), não o código, porque a responsabilidade é diferente.

Sem I/O, sem persistência, sem registry, sem schema novo. Python 3.9 / stdlib.
"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Optional

from .contract import Resposta, Solicitacao, CONFIANCA

# Versão da API de especialistas (independente da SKILL_API_VERSION; contratos distintos).
SPECIALIST_API_VERSION = "1"

# Códigos de erro estruturados (nunca carregam traceback cru).
ERRO_ESPECIALISTA = "erro_especialista"
ERRO_SEM_ESPECIALISTA = "sem_especialista_adequado"
ERRO_ENTRADA_INVALIDA = "entrada_invalida"


class SpecialistContractError(ValueError):
    """Violação do contrato de especialista (construção inválida)."""


# ---------------------------------------------------------------------------
# Itens tipados de evidência e limite (parte REAL do contrato, validados).
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Evidencia:
    """Uma evidência concreta que sustenta o resultado (proveniência)."""

    fonte: str            # de onde veio: ex. "web:<url>", "mkb:<arquivo>", "graph:<rel-id>"
    localizador: str = ""  # página/trecho/id opcional

    def __post_init__(self) -> None:
        if not isinstance(self.fonte, str) or not self.fonte.strip():
            raise SpecialistContractError("Evidencia.fonte é obrigatória (string não vazia)")
        if not isinstance(self.localizador, str):
            raise SpecialistContractError("Evidencia.localizador deve ser string")

    def to_dict(self) -> dict:
        d = {"fonte": self.fonte}
        if self.localizador:
            d["localizador"] = self.localizador
        return d


@dataclass(frozen=True)
class Limite:
    """Um limite/fronteira declarado do resultado (o que ele NÃO cobre/garante)."""

    descricao: str

    def __post_init__(self) -> None:
        if not isinstance(self.descricao, str) or not self.descricao.strip():
            raise SpecialistContractError("Limite.descricao é obrigatória (string não vazia)")

    def to_dict(self) -> dict:
        return {"descricao": self.descricao}


def _tupla_de(itens, tipo, campo):
    itens = tuple(itens)
    for it in itens:
        if not isinstance(it, tipo):
            raise SpecialistContractError(f"{campo} deve conter apenas {tipo.__name__}")
    return itens


# ---------------------------------------------------------------------------
# SpecialistRequest — pedido imutável e mínimo (sem planner/follow-up/previous_result).
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SpecialistRequest:
    request_id: str                 # correlation/request id (reusa Solicitacao.id)
    capability: str                 # especialista/capacidade alvo
    texto_usuario: str
    contexto: dict = field(default_factory=dict)    # contexto READ-ONLY (cópia defensiva)
    metadata: dict = field(default_factory=dict)
    solicitacao: Optional[Solicitacao] = None       # referência à Solicitacao original

    def __post_init__(self) -> None:
        if not isinstance(self.request_id, str) or not self.request_id:
            raise SpecialistContractError("request_id é obrigatório")
        if not isinstance(self.capability, str) or not self.capability:
            raise SpecialistContractError("capability é obrigatória")
        if not isinstance(self.texto_usuario, str):
            raise SpecialistContractError("texto_usuario deve ser string")
        if not isinstance(self.contexto, dict):
            raise SpecialistContractError("contexto deve ser objeto/dict")
        if not isinstance(self.metadata, dict):
            raise SpecialistContractError("metadata deve ser objeto/dict")
        # cópias defensivas (imutabilidade prática do request).
        object.__setattr__(self, "contexto", dict(self.contexto))
        object.__setattr__(self, "metadata", dict(self.metadata))

    @classmethod
    def da_solicitacao(cls, solicitacao: Solicitacao, texto_usuario: str,
                       capability: str = None, metadata: dict = None) -> "SpecialistRequest":
        """Deriva um request da Solicitacao homologada (sem alterá-la)."""
        return cls(
            request_id=solicitacao.id,
            capability=capability or solicitacao.modulo,
            texto_usuario=texto_usuario,
            contexto=dict(solicitacao.contexto_autorizado),
            metadata=dict(metadata or {}),
            solicitacao=solicitacao,
        )

    def to_dict(self) -> dict:
        return {
            "request_id": self.request_id,
            "capability": self.capability,
            "texto_usuario": self.texto_usuario,
            "contexto": dict(self.contexto),
            "metadata": dict(self.metadata),
        }


# ---------------------------------------------------------------------------
# SpecialistResult — resultado estruturado com evidências e limites obrigatórios no sucesso.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SpecialistResult:
    ok: bool
    conteudo: Optional[dict] = None
    evidencias: tuple = ()
    limites: tuple = ()
    confianca: str = "media"
    error_code: Optional[str] = None
    error_detail: Optional[str] = None
    metadata: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.confianca not in CONFIANCA:
            raise SpecialistContractError(f"confianca inválida: {self.confianca!r}")
        object.__setattr__(self, "evidencias", _tupla_de(self.evidencias, Evidencia, "evidencias"))
        object.__setattr__(self, "limites", _tupla_de(self.limites, Limite, "limites"))
        if not isinstance(self.metadata, dict):
            raise SpecialistContractError("metadata deve ser objeto/dict")
        object.__setattr__(self, "metadata", dict(self.metadata))
        if self.ok:
            if not isinstance(self.conteudo, dict):
                raise SpecialistContractError("resultado de sucesso exige conteudo (dict)")
        else:
            if not self.error_code:
                raise SpecialistContractError("resultado de erro exige error_code")

    # -- fábricas que tornam evidências/limites parte REAL do contrato -----
    @classmethod
    def sucesso(cls, conteudo: dict, evidencias, limites, confianca: str = "media",
                metadata: dict = None) -> "SpecialistResult":
        """Sucesso: `evidencias` e `limites` são OBRIGATÓRIOS (podem ser vazios, mas explícitos)."""
        return cls(ok=True, conteudo=conteudo, evidencias=tuple(evidencias),
                   limites=tuple(limites), confianca=confianca, metadata=dict(metadata or {}))

    @classmethod
    def erro(cls, error_code: str, error_detail: str = "", limites=(), evidencias=(),
             confianca: str = "baixa", metadata: dict = None) -> "SpecialistResult":
        return cls(ok=False, error_code=error_code, error_detail=str(error_detail or ""),
                   evidencias=tuple(evidencias), limites=tuple(limites),
                   confianca=confianca, metadata=dict(metadata or {}))

    @classmethod
    def de_excecao(cls, exc: BaseException, error_code: str = ERRO_ESPECIALISTA,
                   confianca: str = "baixa") -> "SpecialistResult":
        """Erro a partir de uma exceção SEM vazar traceback: detalhe = nome do tipo apenas."""
        return cls.erro(error_code=error_code, error_detail=type(exc).__name__, confianca=confianca)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "conteudo": self.conteudo,
            "evidencias": [e.to_dict() for e in self.evidencias],
            "limites": [l.to_dict() for l in self.limites],
            "confianca": self.confianca,
            "error_code": self.error_code,
            "error_detail": self.error_detail,
            "metadata": dict(self.metadata),
        }


# ---------------------------------------------------------------------------
# Adapter para o CORE_CONTRACT (prova de coexistência; NÃO altera Resposta).
# ---------------------------------------------------------------------------
def resultado_para_resposta(result: SpecialistResult, request: SpecialistRequest) -> Resposta:
    """Mapeia um SpecialistResult para uma `Resposta` homologada, sem modificar a classe.
    evidências → Resposta.evidencias/fontes; limites (+erro) → Resposta.lacunas."""
    status = "sucesso" if result.ok else "erro"
    fontes = list(dict.fromkeys(e.fonte for e in result.evidencias))   # ordem estável, dedup
    evidencias = [e.to_dict() for e in result.evidencias]
    lacunas = [l.descricao for l in result.limites]
    if not result.ok and result.error_code:
        lacunas = [f"erro:{result.error_code}"] + lacunas
    return Resposta(
        id=request.request_id,
        status=status,
        confianca=result.confianca,
        fontes=fontes,
        lacunas=lacunas,
        proxima_acao_sugerida={},
        resultado=result.conteudo,            # None é aceito por Resposta quando status=erro
        evidencias=evidencias,
    )


# ---------------------------------------------------------------------------
# Specialist SDK — base comum (aditiva; NÃO substitui o Protocol `Specialist` atual).
# ---------------------------------------------------------------------------
class SpecialistBase(abc.ABC):
    """Contrato/base de um especialista da Sprint 8.

    Subclasses declaram `capability` (principal) e `capabilities` (tupla imutável de
    capacidades) e implementam `executar(request) -> SpecialistResult`. `responder()` é uma
    conveniência que já adapta para `Resposta` — os incrementos futuros decidem quando usá-la;
    este incremento NÃO integra ao Core.
    """

    specialist_api_version = SPECIALIST_API_VERSION
    capability: str = ""
    capabilities: tuple = ()

    @classmethod
    def capacidades(cls) -> tuple:
        """Capabilities declaradas, DETERMINÍSTICAS e imutáveis (ordenadas, deduplicadas)."""
        base = tuple(cls.capabilities) or ((cls.capability,) if cls.capability else ())
        return tuple(sorted({c for c in base if c}))

    @abc.abstractmethod
    def executar(self, request: SpecialistRequest) -> SpecialistResult:
        """Executa o pedido no domínio do especialista e devolve um resultado estruturado."""
        raise NotImplementedError

    def responder(self, request: SpecialistRequest) -> Resposta:
        """Executa e adapta para o CORE_CONTRACT (conveniência para integração futura)."""
        return resultado_para_resposta(self.executar(request), request)


def e_especialista_valido(obj) -> bool:
    """True se `obj` é uma CLASSE de especialista concreta (subclasse de SpecialistBase)."""
    return isinstance(obj, type) and issubclass(obj, SpecialistBase) and obj is not SpecialistBase
