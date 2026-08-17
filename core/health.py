"""Health local mínimo (Sprint 3) — COMPÕE `RuntimeManager.health()`, sem reescrevê-lo.

Recebe o dict de saúde já produzido pelo manager (5 serviços em verde/amarelo/vermelho) e o
projeta num resumo pequeno `ok|degraded|down` para app/runtime/dashboard/persistence, mais a
última falha relevante (redigida) e seu `correlation_id`. Não toca no RuntimeManager nem na UI.
"""
from __future__ import annotations

from typing import Optional

from .audit import redigir

OK = "ok"
DEGRADED = "degraded"
DOWN = "down"

# Mapa das cores do manager para o estado simples.
_COR = {"verde": OK, "amarelo": DEGRADED, "vermelho": DOWN}


def _estado(cor: str) -> str:
    return _COR.get(cor, DOWN)


def resumir_saude(manager_health: dict, ultimo_erro: Optional[str] = None,
                  correlation_id: Optional[str] = None) -> dict:
    """Resumo mínimo a partir do `health()` do RuntimeManager. `manager_health` deve ter as
    chaves runtime/dashboard/sqlite (e opcionalmente `pronto`). `ultimo_erro` é REDIGIDO."""
    mh = manager_health or {}

    def cor(nome):
        return (mh.get(nome) or {}).get("estado", "vermelho")

    componentes = {
        # 'app' = o processo do launcher está de pé o suficiente para reportar saúde
        "app": OK if mh else DOWN,
        "runtime": _estado(cor("runtime")),
        "dashboard": _estado(cor("dashboard")),
        "persistence": _estado(cor("sqlite")),
    }
    pronto = bool(mh.get("pronto")) if "pronto" in mh else all(
        componentes[c] == OK for c in ("runtime", "dashboard", "persistence"))
    if pronto:
        geral = OK
    elif any(v == DOWN for v in componentes.values()):
        geral = DOWN
    else:
        geral = DEGRADED
    return {
        "estado": geral,
        "componentes": componentes,
        "last_error": {
            "mensagem": redigir(ultimo_erro) if ultimo_erro else None,
            "correlation_id": correlation_id,
        },
    }
