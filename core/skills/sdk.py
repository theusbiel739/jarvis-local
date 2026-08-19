"""Plugin SDK mínimo do Jarvis/MKB (Sprint 7 — Incremento interno 4).

Contrato ESTÁVEL que uma skill local implementa. Reutiliza integralmente os contratos já
homologados (não duplica capabilities nem validação): `SkillManifest` descreve a skill,
`SkillContext` entrega os recursos efetivos, `SKILL_API_VERSION` fixa a versão da API.

Uma skill é uma subclasse de `Skill` com um método `executar(ctx, entrada) -> dict`. O
entrypoint do manifesto (`pacote.modulo:Classe`) deve resolver para essa subclasse. O SDK
não é um framework: é só o mínimo necessário para o SkillManager carregar e executar.
"""
from __future__ import annotations

import abc

from .manifest import SKILL_API_VERSION, SkillManifest   # noqa: F401 (reexport do contrato)
from .host import SkillContext                            # noqa: F401 (reexport do contrato)

__all__ = ["Skill", "SKILL_API_VERSION", "e_classe_skill"]


class Skill(abc.ABC):
    """Contrato mínimo de uma skill executável.

    A implementação recebe um `SkillContext` (com apenas as capabilities efetivas) e uma
    `entrada` (dict serializável) e devolve um resultado (dict serializável). Não deve pedir
    recursos fora das capabilities concedidas — o acesso indevido levanta `CapabilityNegada`.
    """

    api_version = SKILL_API_VERSION
    manifest = None   # preenchido pelo Manager ao instanciar (SkillManifest ativo)

    @abc.abstractmethod
    def executar(self, ctx: "SkillContext", entrada: dict) -> dict:
        """Executa a skill. DEVE ser determinística quanto ao contrato de erro do host."""
        raise NotImplementedError


def e_classe_skill(obj) -> bool:
    """True se `obj` é uma CLASSE de skill válida (subclasse concreta de Skill)."""
    return isinstance(obj, type) and issubclass(obj, Skill) and obj is not Skill
