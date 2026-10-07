"""Validação do dist/Jarvis.app (Sprint 9.7).

Duas camadas:
1. ESTRUTURAL (sem abrir o app): `Contents/MacOS/python`, `Info.plist`/`LSUIElement`,
   pacote `core`, extensão nativa `_sqlite3` e a resolução da libsqlite3.
2. FUNCIONAL (`import_chain`): roda o PYTHON DO BUNDLE para importar a cadeia real do app
   (`core.contract`, `core.jarvis_core`, `app.menubar`, …). Assim um bundle
   estruturalmente OK NÃO é aprovado se o import chain não inicia — foi o que pegou o
   crash `No module named 'dataclasses'` (9.7). No macOS o python do bundle roda e a
   checagem vale; em outra arquitetura (VM Linux) ele não executa e a checagem é
   PULADA (não reprova à toa).

Puro e testável. Também roda como CLI:

    python3 app/validar_bundle.py dist/Jarvis.app
"""
import glob
import os
import subprocess
import sys
import zipfile

# Cadeia de import que reproduz o startup do app (inclui o módulo do crash 9.7 e a
# dependência GUI `rumps`, que o menubar importa de forma PREGUIÇOSA dentro de `main()` —
# logo `import app.menubar` NÃO a exercia e o smoke passava cego a um bundle sem rumps
# (bloqueio real do QA no Mac, Sprint 1). Exercendo `rumps` diretamente + isolando o smoke
# do host (ver smoke_importa), um bundle a que falte rumps é REPROVADO.
MODULOS_SMOKE = ["sqlite3", "core.contract", "core.jarvis_core", "core.specialists",
                 "app.launcher", "app.menubar", "rumps",
                 # Sprint 5 — leitores de documento empacotados: se não estiverem no bundle,
                 # o import_chain do validate REPROVA (PDF/XLSX precisam funcionar no app).
                 "pypdf", "openpyxl",
                 # M1A.4 — parser XML seguro: `core.exigir_xml_seguro` falha no import se o
                 # defusedxml não for o 0.7.1 ou se o openpyxl do bundle não estiver nele
                 # (DEFUSEDXML True, LXML False) — bundle inseguro é REPROVADO, não instalado.
                 "defusedxml", "defusedxml.ElementTree", "core.exigir_xml_seguro"]

# Load path que o py2app grava no helper e que resolve para FORA do bundle (Sprint 1).
LOAD_PATH_PYTHON3_QUEBRADO = "@executable_path/../../../../Python3"


def _caminhos_framework_internos(contents: str):
    """[(load_path_esperado, caminho_real_no_bundle)] para cada Python3.framework/Versions/
    <ver>/Python3 presente (ignora 'Current'). O load_path é relativo ao helper em
    Contents/MacOS/."""
    out = []
    for p in glob.glob(os.path.join(contents, "Frameworks", "Python3.framework",
                                    "Versions", "*", "Python3")):
        ver = os.path.basename(os.path.dirname(p))
        if ver == "Current":
            continue
        lp = f"@executable_path/../Frameworks/Python3.framework/Versions/{ver}/Python3"
        out.append((lp, p))
    return out


def _walk_caminhos(raiz: str):
    """Gera os caminhos de arquivos sob `raiz`, ENTRANDO também nos .zip encontrados
    (o py2app pode guardar os módulos em `site-packages.zip` OU expandidos em pastas)."""
    for base, _dirs, files in os.walk(raiz):
        for nome in files:
            full = os.path.join(base, nome)
            yield full
            if nome.endswith(".zip"):
                try:
                    with zipfile.ZipFile(full) as z:
                        for n in z.namelist():
                            yield n
                except (OSError, zipfile.BadZipFile):
                    pass


def validar(app_path: str, smoke: bool = True, modulos_smoke: list = None,
            python_exe: str = None) -> dict:
    """Devolve {ok: bool, problemas: [str], checagens: {nome: bool}}. Com `smoke`, roda o
    python do bundle para importar a cadeia real do app (pula se não for executável neste
    host). `modulos_smoke`/`python_exe` são injetáveis para teste."""
    problemas, checagens = [], {}

    def chk(nome, ok, msg):
        checagens[nome] = bool(ok)
        if not ok:
            problemas.append(msg)

    contents = os.path.join(app_path, "Contents")
    info = os.path.join(contents, "Info.plist")

    chk("app_existe", os.path.isdir(app_path), f"{app_path} não existe (rode o build antes)")
    chk("macos_python", os.path.exists(os.path.join(contents, "MacOS", "python")),
        "Contents/MacOS/python ausente (interpretador dos subprocessos)")
    chk("info_plist", os.path.exists(info), "Contents/Info.plist ausente")

    lsui = False
    try:
        with open(info, "r", encoding="utf-8", errors="replace") as f:
            lsui = "LSUIElement" in f.read()
    except OSError:
        pass
    chk("lsuielement", lsui, "Info.plist sem LSUIElement (app de menu bar)")

    caminhos = ([c.replace("\\", "/") for c in _walk_caminhos(contents)]
                if os.path.isdir(contents) else [])
    chk("core", any("core/runtime_manager.py" in c for c in caminhos),
        "pacote core/ não encontrado no bundle")

    so_path = next((c for c in caminhos
                    if os.path.basename(c).startswith("_sqlite3")
                    and c.endswith(".so") and os.path.isfile(c)), None)
    chk("_sqlite3", so_path is not None,
        "extensão nativa _sqlite3*.so ausente")

    # SQLite resolvível: o `_sqlite3.so` precisa linkar uma libsqlite3 — do SISTEMA
    # (`/usr/lib/libsqlite3.dylib`, servida pelo dyld shared cache; NÃO copiada para o
    # bundle) OU embutida (`@rpath`/dylib presente no bundle). Contrato descoberto no Mac
    # via load commands do Mach-O (equivalente a `otool -L`): o py2app linka a do sistema,
    # então exigir a dylib embutida era ERRADO (9.7).
    libsqlite_embutida = any("libsqlite3" in os.path.basename(c) and c.endswith(".dylib")
                             for c in caminhos)
    libsqlite_sistema = _linka_sqlite_do_sistema(so_path) if so_path else False
    chk("sqlite3_link", bool(so_path) and (libsqlite_sistema or libsqlite_embutida),
        "SQLite não resolvível: _sqlite3 não linka libsqlite3 (nem do sistema em "
        "/usr/lib nem embutida no bundle)")

    # --- helper Contents/MacOS/python: LC_LOAD_DYLIB do Python3 aponta DENTRO do bundle? ---
    # O py2app copia o helper com `@executable_path/../../../../Python3` (correto na origem,
    # mas resolve para FORA do bundle na nova posição → `dyld: Library not loaded`). Deve
    # apontar ao Python3.framework interno. Lido do Mach-O (sem otool), então vale no Linux.
    # Só avaliamos quando o helper é um Mach-O PARSEÁVEL (deps != []). No bundle real do
    # macOS o helper é sempre um Mach-O com o LC_LOAD_DYLIB do Python3 → o load path
    # quebrado é detectado. Num host onde o "python" é um stub vazio/ELF (fixtures, Linux),
    # deps=[] e a checagem é pulada — igual ao import_chain, que não crava o que não pode ler.
    helper = os.path.join(contents, "MacOS", "python")
    deps_h = dylibs_de(helper) if os.path.exists(helper) else []
    if deps_h:
        internos = {c: alvo for c, alvo in _caminhos_framework_internos(contents)}
        aponta_interno = any(c in deps_h and os.path.exists(alvo)
                             for c, alvo in internos.items())
        ok_link = (LOAD_PATH_PYTHON3_QUEBRADO not in deps_h) and aponta_interno
        chk("python_link", ok_link,
            "helper Contents/MacOS/python com load path do Python3 INVÁLIDO: "
            f"{'ainda contém ' + LOAD_PATH_PYTHON3_QUEBRADO if LOAD_PATH_PYTHON3_QUEBRADO in deps_h else 'não aponta ao Python3.framework interno'}"
            f" (deps={deps_h})")

    # --- FUNCIONAL: o import chain do app realmente inicia no python do bundle? ---
    py = python_exe or os.path.join(contents, "MacOS", "python")
    if smoke and os.path.exists(py):
        ok, saida = smoke_importa(py, raizes_import_bundle(contents),
                                  modulos_smoke or MODULOS_SMOKE,
                                  cwd=_raiz_import_bundle(contents))
        if ok is False:
            chk("import_chain", False,
                "o import chain do app FALHOU no python do bundle "
                "(bundle estruturalmente OK mas não inicia): " + saida[:400])
        elif ok is True:
            checagens["import_chain"] = True
        # ok is None → interpretador não executável neste host → checagem pulada

    return {"ok": not problemas, "problemas": problemas, "checagens": checagens}


def _raiz_import_bundle(contents: str) -> str:
    """Diretório do bundle que contém o pacote `core` (usado como cwd do smoke, p/ ISOLAR a
    resolução de `core`/`app` no BUNDLE). No layout py2app é `Contents/Resources/lib/python3.X/`."""
    for libdir in glob.glob(os.path.join(contents, "Resources", "lib", "python*")):
        if os.path.isdir(libdir) and os.path.isdir(os.path.join(libdir, "core")):
            return libdir
    # fallback: qualquer lib/python* (o core pode estar no zip irmão)
    libs = glob.glob(os.path.join(contents, "Resources", "lib", "python*"))
    dirs = [p for p in libs if os.path.isdir(p)]
    return dirs[0] if dirs else (os.path.join(contents, "Resources", "lib"))


def raizes_import_bundle(contents: str) -> list:
    """As MESMAS raízes de import que o PRODUTO fornece aos subprocessos do Jarvis (via
    `app.launcher.preparar_pythonpath`, que exporta o `sys.path` inteiro do app). O py2app
    DIVIDE o runtime entre a stdlib congelada (`Resources/lib/pythonXY.zip` — onde vivem
    `encodings`/`os`), o diretório de código+config (`Resources/lib/pythonX.Y/`, com `core`/
    `app`) e as extensões C (`.../pythonX.Y/lib-dynload`). Sem o zip, o interpretador do
    bundle nem inicia (`ModuleNotFoundError: encodings`). Ordem DETERMINÍSTICA (zip → dir →
    lib-dynload); só inclui o que EXISTE — centraliza o conhecimento de layout p/ o smoke
    reproduzir o ambiente REAL, não um artificial. NÃO usa PYTHONHOME nem mexe em prefix."""
    lib = os.path.join(contents, "Resources", "lib")
    roots = []
    for z in sorted(glob.glob(os.path.join(lib, "python*.zip"))):   # 1) stdlib congelada
        roots.append(z)
    for d in sorted(glob.glob(os.path.join(lib, "python*"))):       # 2) dir + 3) lib-dynload
        if os.path.isdir(d):
            roots.append(d)
            dyn = os.path.join(d, "lib-dynload")
            if os.path.isdir(dyn):
                roots.append(dyn)
    vistos, final = set(), []
    for r in roots:
        if r not in vistos:
            vistos.add(r)
            final.append(r)
    return final


def smoke_importa(python_exe: str, raizes, modulos: list, timeout: int = 90, cwd: str = None):
    """Roda `python_exe -c 'import <modulos>'` ISOLADO do host, com PYTHONPATH = EXATAMENTE
    `raizes` — as MESMAS raízes que o produto fornece aos subprocessos (ver
    `raizes_import_bundle`). `raizes` é uma lista (ou None). Devolve (ok, saida): ok=True/False
    conforme o import; ok=None se o interpretador NÃO pôde ser executado neste host (Mach-O em
    VM Linux → no macOS real roda). `cwd` ISOLA a resolução de `core`/`app` no bundle.

    Isolamento (Sprint 1): o launcher py2app roda com sys.path SÓ do bundle. Se o smoke
    herdasse o ambiente do host, uma dependência instalada só no host (ex.: `rumps` via
    `pip install`) seria importada do site-packages do host mesmo AUSENTE do `.app` — falso
    positivo. Por isso: (1) `-S` desliga o `site` (nada de site-packages do host, para onde o
    `prefix` do interpretador do bundle cai por fallback); (2) PYTHONPATH é setado EXATAMENTE
    com as raízes do bundle, sem herdar o PYTHONPATH do ambiente; (3) PYTHONHOME do host é
    removido. NÃO usamos PYTHONHOME nem mexemos em prefix — só provamos o produto."""
    codigo = "import " + ", ".join(modulos)
    env = dict(os.environ)
    env.pop("PYTHONHOME", None)                        # isolamento: não herda PYTHONHOME do host
    partes = [r for r in (raizes or []) if r]
    if partes:
        env["PYTHONPATH"] = os.pathsep.join(partes)   # EXATAMENTE as raízes (não herda ambiente)
    else:
        env.pop("PYTHONPATH", None)
    try:
        # `-S`: sem site-packages do host → imports críticos vêm SÓ do bundle/PYTHONPATH.
        p = subprocess.run([python_exe, "-S", "-c", codigo], capture_output=True, text=True,
                           timeout=timeout, env=env, cwd=(cwd or None))
    except (OSError, subprocess.SubprocessError):
        return (None, "interpretador não executável neste host")
    return (p.returncode == 0, (p.stderr or p.stdout or "").strip())


def dylibs_de(caminho_so: str) -> list:
    """Caminhos de instalação das dylibs linkadas por um Mach-O (equivalente ao
    `otool -L`), lidos direto dos load commands LC_*_DYLIB — sem depender do `otool`
    (indisponível fora do macOS). Suporta binários fat (universal) e thin. Devolve [] se
    o arquivo não for um Mach-O legível."""
    import struct
    _LC_DYLIB = {0xc, 0xd, 0x80000018, 0x8000001f, 0x80000023}  # load/id/weak/reexport/upward
    try:
        with open(caminho_so, "rb") as fh:
            data = fh.read()
    except OSError:
        return []
    if len(data) < 8:
        return []

    def _thin(base):
        try:
            magic = struct.unpack_from("<I", data, base)[0]
        except struct.error:
            return []
        if magic == 0xfeedfacf:          # 64-bit LE
            endian, hsize, nfield = "<", 32, 8
        elif magic == 0xfeedface:        # 32-bit LE
            endian, hsize, nfield = "<", 28, 7
        elif magic == 0xcffaedfe:        # 64-bit BE-swapped
            endian, hsize, nfield = ">", 32, 8
        elif magic == 0xcefaedfe:        # 32-bit BE-swapped
            endian, hsize, nfield = ">", 28, 7
        else:
            return []
        try:
            hdr = struct.unpack_from(endian + "I" * nfield, data, base)
        except struct.error:
            return []
        ncmds, off, out = hdr[4], base + hsize, []
        for _ in range(ncmds):
            try:
                cmd, cmdsize = struct.unpack_from(endian + "II", data, off)
            except struct.error:
                break
            if cmdsize <= 0:
                break
            if cmd in _LC_DYLIB:
                try:
                    nameoff = struct.unpack_from(endian + "I", data, off + 8)[0]
                    nome = data[off + nameoff:off + cmdsize].split(b"\x00", 1)[0]
                    out.append(nome.decode("utf-8", "replace"))
                except (struct.error, ValueError):
                    pass
            off += cmdsize
        return out

    magic_be = struct.unpack_from(">I", data, 0)[0]
    if magic_be in (0xcafebabe, 0xbebafeca):     # fat (universal)
        try:
            nfat = struct.unpack_from(">I", data, 4)[0]
            bases = [struct.unpack_from(">IIIII", data, 8 + i * 20)[2] for i in range(nfat)]
        except struct.error:
            bases = [0]
    else:
        bases = [0]
    nomes = []
    for b in bases:
        nomes.extend(_thin(b))
    return nomes


def _linka_sqlite_do_sistema(caminho_so: str) -> bool:
    """True se o `_sqlite3.so` linka uma libsqlite3 do SISTEMA (caminho absoluto em
    `/usr/lib` ou `/System/`) — o caso normal no macOS."""
    for dep in dylibs_de(caminho_so):
        base = os.path.basename(dep)
        if base.startswith("libsqlite3") and (dep.startswith("/usr/lib")
                                              or dep.startswith("/System/")):
            return True
    return False


def formatar(res: dict) -> str:
    """Relatório legível para o terminal."""
    linhas = [("✓" if v else "✗") + f" {k}" for k, v in res["checagens"].items()]
    cabec = "BUNDLE OK" if res["ok"] else "BUNDLE COM PROBLEMAS"
    corpo = "\n".join(linhas)
    if res["problemas"]:
        corpo += "\n\nProblemas:\n- " + "\n- ".join(res["problemas"])
    return f"{cabec}\n{corpo}"


def main(argv: list) -> int:
    app_path = argv[1] if len(argv) > 1 else os.path.join("dist", "Jarvis.app")
    res = validar(app_path)
    print(formatar(res))
    return 0 if res["ok"] else 1


if __name__ == "__main__":   # pragma: no cover
    raise SystemExit(main(sys.argv))
