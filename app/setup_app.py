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

# 9.7 — stdlib de NÍVEL SUPERIOR usada pelo projeto que o py2app pode NÃO congelar no
# `python39.zip`: os módulos de `core/` são copiados via `packages=["core"]` mas o
# modulegraph NÃO scaneia seus imports para puxar deps da stdlib. Quando um módulo é
# importado só por um `core/*` copiado (ex.: `dataclasses` só em `core/contract.py`,
# importado em runtime por jarvis_core/specialists) e não pela cadeia estática do
# entrypoint, ele fica de FORA — e o app quebra com ModuleNotFoundError ao abrir
# (`No module named 'dataclasses'`, 9.7). Declaramos explicitamente o conjunto EXATO que
# `core/`+`app/` importam (auditado por AST) — não a stdlib inteira.
STDLIB_PROJETO = [
    "collections", "contextlib", "dataclasses", "datetime",
    "fcntl",      # DEC-078: trava de processo "um Runtime por banco" (`core.runtime_lock`)
    "hashlib", "json",
    "pathlib", "re", "shutil", "signal", "socket", "struct", "subprocess",
    "threading", "time", "types", "typing", "unicodedata", "uuid", "webbrowser",
    "zipfile", "xml",
]

# Extensão NATIVA da stdlib (C). `sqlite3` é importado de forma LAZY (dentro de
# `RuntimeManager.verificar_dependencias`), então o modulegraph do py2app não o vê e não
# empacota — e `sqlite3` depende de `_sqlite3` (C: `sqlite3 → dbapi2 → from _sqlite3
# import *`), que no macOS linka contra `libsqlite3.dylib`. Por isso declaramos os DOIS
# explicitamente: `sqlite3` (pacote Python, via PACKAGES) e `_sqlite3` (a extensão
# nativa, via INCLUDES) — o py2app/macholib copia o `.so` e a `libsqlite3.dylib` que ele
# usa. Sem isso, o app falha com "Dependência obrigatória ausente: sqlite3." (9.6.4).
NATIVOS_INCLUDES = ["_sqlite3"]

# dedup preservando ordem.
INCLUDES = list(dict.fromkeys(
    STDLIB_INCLUDES + STDLIB_PROJETO + NATIVOS_INCLUDES))
# `rumps` (menu bar) é um PACOTE de TERCEIROS. Sprint 1: com `includes=["rumps"]` o
# modulegraph do py2app NÃO o copiou para o bundle (nem `rumps` nem o PyObjC que ele puxa —
# o app instalado quebrava com `ModuleNotFoundError: No module named 'rumps'` no launcher).
# Vai para `packages` (cópia da árvore inteira, igual a core/app/sqlite3 — o mecanismo que
# comprovadamente empacota). Ao escanear `rumps`, o py2app puxa o PyObjC (Foundation/AppKit/
# objc) pelas suas recipes. Sem trocar de biblioteca nem redesenhar a menubar.
# Sprint 5 — leitores de documento de TERCEIROS empacotados via `packages` (cópia da árvore,
# mecanismo comprovado): `pypdf` (PDF; precisa funcionar no app instalado, não só no build) e
# `openpyxl` + `et_xmlfile` (XLSX, read-only). Puros-Python, compatíveis com 3.9. `pypdf` usa
# `cryptography` só para PDFs AES (opcional): sem ela, cai em fallback — não empacotamos crypto.
# M1A.4 (DEC-068/DEC-074) — `defusedxml` 0.7.1 (requirements-security.txt): o parser XML seguro
# de DOCX/XLSX. Sem ele no bundle não há fallback: o `validate` reprova (core.exigir_xml_seguro).
PACKAGES = ["core", "app", "sqlite3", "rumps", "pypdf", "openpyxl", "et_xmlfile", "defusedxml"]

PLIST = {
    "CFBundleName": "Jarvis",
    "CFBundleDisplayName": "Jarvis Local",
    "CFBundleIdentifier": "com.jarvislocal.app",
    "CFBundleShortVersionString": "9.7.0",
    "LSUIElement": True,        # menu bar app: sem ícone no Dock
    "NSHighResolutionCapable": True,
    # Product Slice 01: o Runtime lê (só leitura) a lista "Jarvis" do Lembretes via osascript; o
    # macOS mostra este texto no pedido de permissão de Automação.
    "NSAppleEventsUsageDescription": "O Jarvis lê a lista “Jarvis” do Lembretes para trazer as "
                                     "anotações do seu iPhone. Ele nunca altera seus lembretes.",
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
