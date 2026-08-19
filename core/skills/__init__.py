"""Subsistema de skills/plugins do Jarvis/MKB (Sprint 7).

Incremento interno 1 — apenas manifesto + validador puro. Sem SkillContext, sem
SkillRegistry, sem lifecycle/SkillManager, sem descoberta, sem hooks executáveis,
sem integração com o Core e sem persistência de registry (incrementos futuros).
"""
from __future__ import annotations

from .manifest import (
    SKILL_API_VERSION,
    SKILL_CAPABILITIES,
    SKILL_HOOKS,
    SkillManifest,
    SkillDependency,
    ManifestoInvalido,
    validar_manifesto,
    versao_valida,
    api_compativel,
    # códigos de erro estruturados
    CAMPO_AUSENTE,
    CAMPO_TIPO,
    CAMPO_VAZIO,
    CAMPO_DESCONHECIDO,
    NOME_INVALIDO,
    VERSAO_INVALIDA,
    API_INCOMPATIVEL,
    ENTRYPOINT_INVALIDO,
    CAPABILITY_DESCONHECIDA,
    HOOK_DESCONHECIDO,
    DEPENDENCIA_MALFORMADA,
)

__all__ = [
    "SKILL_API_VERSION",
    "SKILL_CAPABILITIES",
    "SKILL_HOOKS",
    "SkillManifest",
    "SkillDependency",
    "ManifestoInvalido",
    "validar_manifesto",
    "versao_valida",
    "api_compativel",
    "CAMPO_AUSENTE",
    "CAMPO_TIPO",
    "CAMPO_VAZIO",
    "CAMPO_DESCONHECIDO",
    "NOME_INVALIDO",
    "VERSAO_INVALIDA",
    "API_INCOMPATIVEL",
    "ENTRYPOINT_INVALIDO",
    "CAPABILITY_DESCONHECIDA",
    "HOOK_DESCONHECIDO",
    "DEPENDENCIA_MALFORMADA",
]
