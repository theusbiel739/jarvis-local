"""Ponto de entrada do Jarvis.app (Sprint 9.6). O py2app empacota ESTE script.

Abre o menu bar. Os serviços (Runtime/Dashboard) são subprocessos `python -m core.<...>`
lançados pelo RuntimeManager — no bundle, `sys.executable` é um Python real, então é o
MESMO comando do headless (9.6.6); o app só exporta `PYTHONPATH` para o subprocesso achar
`core`.

Também roda em desenvolvimento, a partir da raiz do projeto:
    python3 -m app.jarvis_app                     # menu bar (requer rumps no macOS)
"""
import os
import sys

# Garante que a raiz do projeto (que contém core/ e app/) esteja no sys.path,
# mesmo executado como script solto dentro do bundle .app.
_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _RAIZ not in sys.path:
    sys.path.insert(0, _RAIZ)


def main() -> int:
    from app.menubar import main as menubar_main   # import tardio (rumps só aqui)
    return menubar_main()


if __name__ == "__main__":
    raise SystemExit(main())
