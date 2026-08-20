"""Catálogo de capacidades + roteamento EXPLICÁVEL (Sprint 8 — Incremento interno 8.2).

Torna a decisão de roteamento ATUAL explicável — sem torná-la "mais inteligente" e sem alterar
o que o classificador escolhe. Duas peças, ambas read-only e determinísticas:

  - `catalogo()` — catálogo mínimo das capacidades que o Jarvis conhece PARA ROTEAMENTO. NÃO é
    registry de plugins (não duplica SkillRegistry/ModuleRegistry/Specialist SDK/lifecycle).
    Deriva da FONTE ÚNICA de verdade das regras (`core.intent._REGRAS`/`_INTENCAO_LABEL`), para
    não criar uma segunda lista divergente das keywords.
  - `RoutingExplanation` + `explicar_roteamento()` — explicação estruturada de UMA decisão,
    baseada nos sinais REAIS que o classificador já computa (`RuleBasedIntentClassifier.pontuar`):
    especialista escolhido, capacidade, confiança, sinais/termos, reason_code, alternativas e
    fallback. Nada de texto inventado, planner, LLM, embeddings ou memória conversacional.

Sem I/O, sem persistência, sem import dinâmico, sem estado global mutável. Python 3.9 / stdlib.
Não integra ao JarvisCore (a explicação fica disponível programaticamente; a UI decide depois).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .intent import (RuleBasedIntentClassifier, _REGRAS, _INTENCAO_LABEL,
                     REASON_KEYWORD_MATCH, REASON_GENERAL_CONVERSATION,
                     REASON_NO_SPECIALIST_MATCH)

__all__ = ["CapacidadeEspecialista", "catalogo", "RoutingExplanation", "explicar_roteamento",
           "REASON_KEYWORD_MATCH", "REASON_GENERAL_CONVERSATION", "REASON_NO_SPECIALIST_MATCH"]


@dataclass(frozen=True)
class CapacidadeEspecialista:
    """Entrada de catálogo: o que o Jarvis conhece para rotear a um especialista."""

    especialista: str      # identificador do especialista (= módulo de rota atual)
    capability: str        # capability declarada (compatível com o Specialist SDK 8.1)
    modulo: str            # rota/módulo atual
    descricao: str         # descrição curta (rótulo homologado)
    sinais: tuple          # keywords/aliases REAIS usados pelo classificador (fonte única)

    def to_dict(self) -> dict:
        return {"especialista": self.especialista, "capability": self.capability,
                "modulo": self.modulo, "descricao": self.descricao, "sinais": list(self.sinais)}


def catalogo() -> tuple:
    """Catálogo determinístico (ordenado por módulo) das capacidades roteáveis. Read-only:
    deriva de `core.intent._REGRAS`/`_INTENCAO_LABEL` — fonte única, sem segunda lista."""
    entradas = []
    for modulo in sorted(_REGRAS):
        entradas.append(CapacidadeEspecialista(
            especialista=modulo,
            capability=modulo,
            modulo=modulo,
            descricao=_INTENCAO_LABEL.get(modulo, modulo),
            sinais=tuple(_REGRAS[modulo]),
        ))
    return tuple(entradas)


@dataclass(frozen=True)
class RoutingExplanation:
    """Explicação estruturada e imutável de uma decisão de roteamento (sinais reais)."""

    selected: Optional[str]   # especialista/módulo escolhido (None em geral/desconhecida)
    category: str             # "especialista" | "geral" | "desconhecida"
    capability: str           # intenção/capacidade (rótulo)
    confidence: str           # "alta" | "media" | "baixa"
    signals: tuple            # termos que contribuíram para a escolha (do especialista escolhido)
    reason_code: str          # keyword_match | general_conversation | no_specialist_match
    alternatives: tuple       # ((modulo, n_sinais), ...) — concorrentes, ordem determinística
    fallback: bool            # True quando NÃO houve especialista (geral/desconhecida)

    def to_dict(self) -> dict:
        return {"selected": self.selected, "category": self.category,
                "capability": self.capability, "confidence": self.confidence,
                "signals": list(self.signals), "reason_code": self.reason_code,
                "alternatives": [list(a) for a in self.alternatives], "fallback": self.fallback}


def explicar_roteamento(texto: str, classificador: RuleBasedIntentClassifier = None
                        ) -> RoutingExplanation:
    """Explica a decisão de roteamento do MESMO classificador que o Core usa. Determinístico;
    reflete a escolha real (não a altera). Reutiliza `classificador.pontuar(texto)`."""
    clf = classificador or RuleBasedIntentClassifier()
    a = clf.pontuar(texto)
    categoria = a["categoria"]
    if categoria == "especialista":
        alternativas = tuple((modulo, len(termos)) for modulo, termos in a["ordenado"][1:])
        return RoutingExplanation(
            selected=a["modulo"], category=categoria, capability=a["intencao"],
            confidence=a["confianca"], signals=tuple(a["termos"]),
            reason_code=a["reason_code"], alternatives=alternativas, fallback=False)
    # geral / desconhecida — fallback explicável, sem especialista
    return RoutingExplanation(
        selected=None, category=categoria, capability=a["intencao"],
        confidence=a["confianca"], signals=(), reason_code=a["reason_code"],
        alternatives=(), fallback=True)
