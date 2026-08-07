"""Jarvis.app (Sprint 9.6) — launcher nativo do macOS.

Camada FINA sobre o RuntimeManager headless (Sprint 9.5). NÃO contém lógica de
orquestração: só decide "conectar ou iniciar", expõe o menu bar e registra eventos.
Todo o ciclo de processos/PID/health/posse continua no `core.runtime_manager`.
"""

__all__ = ["launcher", "logs", "launch_agent", "icon"]
