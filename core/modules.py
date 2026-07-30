"""Registro de módulos conhecidos e sua disponibilidade.

Fonte oficial: 00_CONTEXT/MODULES.md.
Na Fase 2 nenhum especialista está integrado ao Core; o registro
declara o estado real (disponível=False) e a fase prevista de integração.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class ModuleInfo:
    nome: str
    descricao: str
    disponivel: bool
    fase_prevista: str
    restricoes_padrao: tuple = ()
    observacao: str = ""


# Especialistas roteáveis. Todos indisponíveis na Fase 2 (não integrados a este repositório).
_REGISTRO = {
    "study": ModuleInfo("study", "Study Assistant", False, "Fase 4"),
    "research": ModuleInfo("research", "Research Assistant", False, "Fase 4"),
    "job_hunter": ModuleInfo(
        "job_hunter",
        "Job Hunter",
        False,
        "Fase 4",
        restricoes_padrao=("nao_enviar_candidatura", "apenas_fontes_autorizadas"),
        observacao="Existe e é validado fora deste repositório; integração por contratos na Fase 4 (DEC-009).",
    ),
    "career": ModuleInfo("career", "Career Assistant", False, "Fase 4"),
    "document": ModuleInfo("document", "Document Assistant", False, "Fase 4"),
    "personal_organization": ModuleInfo(
        "personal_organization", "Personal Organization", False, "Fase 4"
    ),
}


class ModuleRegistry:
    """Consulta de módulos. Reutilizável e substituível conforme os módulos evoluem."""

    def __init__(self, registro: Optional[dict] = None) -> None:
        self._registro = dict(registro) if registro is not None else dict(_REGISTRO)

    def get(self, nome: str) -> Optional[ModuleInfo]:
        return self._registro.get(nome)

    def existe(self, nome: str) -> bool:
        return nome in self._registro

    def disponivel(self, nome: str) -> bool:
        info = self._registro.get(nome)
        return bool(info and info.disponivel)

    def restricoes_padrao(self, nome: str) -> list:
        info = self._registro.get(nome)
        return list(info.restricoes_padrao) if info else []
