"""Política capability × risco × aprovação (Sprint 3).

Fonte única da decisão de PERMISSÃO/APROVAÇÃO, alinhada ao Approval Gate existente
(`core/approval.py`) e aos níveis de risco do contrato (`core/contract.NIVEIS_RISCO`).

Regras:
- risco `baixo` → permitido, sem aprovação;
- risco `medio` e `alto` → exigem aprovação (fecha o gap: antes o médio executava sem gate);
- capability desconhecida/desabilitada → NEGADA (nunca vira execução);
- FAIL-CLOSED: uma ação de risco (médio/alto) só executa com aprovação E auditoria registrada.
"""
from __future__ import annotations

from dataclasses import dataclass

from .contract import NIVEIS_RISCO

# Riscos que exigem aprovação humana antes de qualquer execução.
RISCOS_EXIGEM_APROVACAO = ("medio", "alto")

# Capabilities CONHECIDAS (habilitadas). Espelha os módulos/roteamento do Core.
CAPABILITIES = ("study", "research", "career", "job_hunter",
                "document", "personal_organization", "core")


def exige_aprovacao(risco: str) -> bool:
    """True se o nível de risco exige aprovação humana (médio/alto)."""
    return risco in RISCOS_EXIGEM_APROVACAO


def capability_conhecida(capability: str) -> bool:
    return capability in CAPABILITIES


@dataclass
class Decisao:
    capability: str
    risco: str
    permitido: bool             # a capability é conhecida/habilitada
    aprovacao_necessaria: bool  # médio/alto
    motivo: str

    def to_dict(self) -> dict:
        return {
            "capability": self.capability,
            "risco": self.risco,
            "permitido": self.permitido,
            "aprovacao_necessaria": self.aprovacao_necessaria,
            "motivo": self.motivo,
        }


def decidir(capability: str, risco: str) -> Decisao:
    """Decisão da matriz para uma (capability, risco). Não executa nada."""
    if risco not in NIVEIS_RISCO:
        raise ValueError(f"risco inválido: {risco!r}")
    conhecida = capability_conhecida(capability)
    aprova = exige_aprovacao(risco)
    if not conhecida:
        motivo = "capability desconhecida/desabilitada — negada"
    elif aprova:
        motivo = f"risco {risco} exige aprovação humana"
    else:
        motivo = "risco baixo — permitido sem aprovação"
    return Decisao(capability, risco, conhecida, aprova, motivo)


def pode_executar(risco: str, aprovado: bool, auditoria_ok: bool = True) -> bool:
    """FAIL-CLOSED. Ação de risco (médio/alto) só executa se APROVADA e com auditoria
    registrada. Risco baixo é permitido (auditoria falha não bloqueia o que não é arriscado)."""
    if exige_aprovacao(risco):
        return bool(aprovado) and bool(auditoria_ok)
    return True
