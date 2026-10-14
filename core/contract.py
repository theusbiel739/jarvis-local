"""Estruturas do CORE_CONTRACT (Solicitação e Resposta).

Fonte oficial: 01_DOCUMENTATION/CORE_CONTRACT.md (versão 1.0).
Este módulo apenas materializa o contrato em código; não define
tecnologia de transporte nem lógica de negócio.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional
import uuid

CONTRACT_VERSION = "1.0"

# Valores permitidos pelo contrato.
NIVEIS_RISCO = ("baixo", "medio", "alto")
STATUS_RESPOSTA = ("sucesso", "parcial", "erro", "pendente_aprovacao")
# O contrato admite enum OU número; a Fase 2 usa o enum.
CONFIANCA = ("alta", "media", "baixa")


def novo_id() -> str:
    """Gera um id único e rastreável para a solicitação."""
    return "req-" + uuid.uuid4().hex[:12]


@dataclass
class Solicitacao:
    """Solicitação encaminhada pelo Core a um especialista (ou ao n8n)."""

    intencao: str
    contexto_autorizado: dict
    modulo: str
    restricoes: list
    nivel_risco: str
    necessidade_aprovacao: bool
    id: str = field(default_factory=novo_id)

    def __post_init__(self) -> None:
        if not self.intencao:
            raise ValueError("intencao é obrigatória")
        if not self.modulo:
            raise ValueError("modulo é obrigatório")
        if self.nivel_risco not in NIVEIS_RISCO:
            raise ValueError(f"nivel_risco inválido: {self.nivel_risco!r}")
        if not isinstance(self.necessidade_aprovacao, bool):
            raise ValueError("necessidade_aprovacao deve ser booleano")
        if not isinstance(self.contexto_autorizado, dict):
            raise ValueError("contexto_autorizado deve ser objeto")
        if not isinstance(self.restricoes, list):
            raise ValueError("restricoes deve ser lista")

    def to_dict(self) -> dict:
        # Ordem espelha a tabela do CORE_CONTRACT.
        return {
            "id": self.id,
            "intencao": self.intencao,
            "contexto_autorizado": self.contexto_autorizado,
            "modulo": self.modulo,
            "restricoes": self.restricoes,
            "nivel_risco": self.nivel_risco,
            "necessidade_aprovacao": self.necessidade_aprovacao,
        }


@dataclass
class Resposta:
    """Resposta estruturada produzida por um especialista e consolidada pelo Core."""

    id: str
    status: str
    confianca: str
    fontes: list
    lacunas: list
    proxima_acao_sugerida: dict
    resultado: Optional[dict] = None
    evidencias: list = field(default_factory=list)
    # DEC-081 — linhagem DECLARADA pelo caminho que produziu a resposta (`core.proveniencia`).
    # Interna: fora de `to_dict`, da comparação e do repr; nunca sai em API.
    linhagem: Optional[object] = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.status not in STATUS_RESPOSTA:
            raise ValueError(f"status inválido: {self.status!r}")
        if self.confianca not in CONFIANCA:
            raise ValueError(f"confianca inválida: {self.confianca!r}")
        # resultado é obrigatório quando o processamento produziu saída.
        if self.status in ("sucesso", "parcial") and self.resultado is None:
            raise ValueError("resultado é obrigatório quando status é sucesso/parcial")
        for campo, valor in (("fontes", self.fontes), ("lacunas", self.lacunas), ("evidencias", self.evidencias)):
            if not isinstance(valor, list):
                raise ValueError(f"{campo} deve ser lista")
        if not isinstance(self.proxima_acao_sugerida, dict):
            raise ValueError("proxima_acao_sugerida deve ser objeto")

    def to_dict(self) -> dict:
        # Ordem espelha a tabela do CORE_CONTRACT.
        return {
            "id": self.id,
            "status": self.status,
            "resultado": self.resultado,
            "confianca": self.confianca,
            "fontes": self.fontes,
            "evidencias": self.evidencias,
            "lacunas": self.lacunas,
            "proxima_acao_sugerida": self.proxima_acao_sugerida,
        }
