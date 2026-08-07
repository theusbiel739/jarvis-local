"""py2app — empacota o Jarvis.app (Sprint 9.6; includes corrigidos na 9.6.1).

REQUER macOS (py2app/rumps/pyobjc não existem no Linux). Uso, uma vez, a partir da
RAIZ do projeto:

    python3 -m pip install rumps py2app
    python3 app/resources/gerar_icone.py        # (opcional) regenera o ícone .icns
    python3 app/setup_app.py py2app
    open dist/Jarvis.app

Gera `dist/Jarvis.app`. É um app de menu bar (LSUIElement=True → sem ícone no Dock).
Nenhuma lógica do Jarvis vive aqui: o app só chama o RuntimeManager (Sprint 9.5).

9.6.1 — o modulegraph do py2app NÃO detecta sozinho os `pacote.submódulo` da stdlib
cujo `__init__` do pai não os reexporta (`html.parser`, `http.server`, `urllib.*`).
Eles são incluídos EXPLICITAMENTE abaixo (só os que o projeto realmente usa — não a
stdlib inteira)."""
import os

from setuptools import setup

_AQUI = os.path.dirname(os.path.abspath(__file__))

APP = [os.path.join(_AQUI, "jarvis_app.py")]
DATA_FILES = []

# Submódulos de stdlib que o py2app perde porque o __init__ do pacote-pai não os
# reexporta (hasattr(html, 'parser') == False, idem http/urllib). São EXATAMENTE os
# `pacote.submódulo` da stdlib usados pelo projeto:
#   - html.parser  → core/web_search.py (HTMLParser)
#   - urllib.*     → core/web_search.py, core/dashboard.py (proxy HTTP)
#   - http.server  → core/runtime.py e core/dashboard.py, que sobem como SUBPROCESSOS
#                    dentro do bundle (senão o Runtime/Dashboard falha ao iniciar)
# Não é a stdlib inteira: os módulos de nível superior importados no topo (json, os,
# socket, subprocess, threading, uuid, …) o modulegraph já detecta.
STDLIB_INCLUDES = [
    "html", "html.parser",
    "http", "http.server",
    "urllib", "urllib.request", "urllib.parse", "urllib.error",
]

# Extensão NATIVA da stdlib (C). `sqlite3` é importado de forma LAZY (dentro de
# `RuntimeManager.verificar_dependencias`), então o modulegraph do py2app não o vê e não
# empacota — e `sqlite3` depende de `_sqlite3` (C: `sqlite3 → dbapi2 → from _sqlite3
# import *`), que no macOS linka contra `libsqlite3.dylib`. Por isso declaramos os DOIS
# explicitamente: `sqlite3` (pacote Python, via PACKAGES) e `_sqlite3` (a extensão
# nativa, via INCLUDES) — o py2app/macholib copia o `.so` e a `libsqlite3.dylib` que ele
# usa. Sem isso, o app falha com "Dependência obrigatória ausente: sqlite3." (9.6.4).
NATIVOS_INCLUDES = ["_sqlite3"]

# O menu bar (rumps) puxa o PyObjC (Foundation/AppKit/objc) pela análise do py2app.
INCLUDES = ["rumps"] + STDLIB_INCLUDES + NATIVOS_INCLUDES
PACKAGES = ["core", "app", "sqlite3"]   # Core, launcher e o pacote Python do sqlite3

PLIST = {
    "CFBundleName": "Jarvis",
    "CFBundleDisplayName": "Jarvis Local",
    "CFBundleIdentifier": "com.jarvislocal.app",
    "CFBundleShortVersionString": "9.6.4",
    "LSUIElement": True,        # menu bar app: sem ícone no Dock
    "NSHighResolutionCapable": True,
}

OPTIONS = {
    "argv_emulation": False,
    "packages": PACKAGES,
    "includes": INCLUDES,
    "resources": [os.path.join(_AQUI, "resources")],
    "plist": PLIST,
}

# Ícone .icns só se já foi gerado (senão o py2app usa o ícone padrão).
_ICNS = os.path.join(_AQUI, "resources", "jarvis.icns")
if os.path.exists(_ICNS):
    OPTIONS["iconfile"] = _ICNS


def main() -> None:
    setup(
        app=APP,
        name="Jarvis",
        data_files=DATA_FILES,
        options={"py2app": OPTIONS},
        setup_requires=["py2app"],
    )


# setup() só roda ao invocar como script (`python3 app/setup_app.py py2app`); assim o
# módulo pode ser IMPORTADO pelos testes sem disparar o build.
if __name__ == "__main__":
    main()
