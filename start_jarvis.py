#!/usr/bin/env python3
"""Launcher de um clique do Jarvis Local (Sprint 9.5).

Abre a janela do Runtime Manager (Tkinter), que sobe/derruba o Runtime e o
Dashboard com segurança. Equivale a `python3 -m core.runtime_manager`.

    python3 start_jarvis.py            # abre a janela
    python3 start_jarvis.py --headless start|stop|status   # sem janela (scripts)
"""
import sys

from core.runtime_manager import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
