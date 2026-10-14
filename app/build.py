"""Build reproduzível do Jarvis.app (Sprint 9.7).

Um único ponto de entrada para o que hoje é manual. Uso (no macOS, da raiz do projeto):

    python3 app/build.py ship       # PIPELINE local: preflight→test→clean→build→validate→install→smoke
    python3 app/build.py all        # preflight -> test -> clean -> build -> validate
    python3 app/build.py preflight  # valida o AMBIENTE de build (Python 3.9 + py2app/PyObjC)
    python3 app/build.py test       # roda o subconjunto de testes do app
    python3 app/build.py clean      # apaga build/ e dist/
    python3 app/build.py build      # py2app + relink do helper (requer Mac)
    python3 app/build.py relink     # só o relink do helper Contents/MacOS/python (Mac)
    python3 app/build.py validate   # valida dist/Jarvis.app (estrutura + import chain)
    python3 app/build.py install    # instala em /Applications (valida, backup .bak, sem órfãos)
    python3 app/build.py smoke      # smoke do app instalado (proporcional ao risco, sem GUI)
    python3 app/build.py diag       # exporta diagnóstico local SEM PII

O ambiente de build (py2app/PyObjC/rumps, Python 3.9) é recriável via
`scripts/bootstrap-build39.sh` (cria a `.venv-build39` e instala
`requirements-app-build-py39.txt`, o `requirements.txt` e, à parte e com `--require-hashes`,
o `requirements-security.txt`). No `all`, o `preflight` roda ANTES do `clean` — um
ambiente incompleto é reprovado SEM apagar o bundle anterior.

`test`, `clean` e `validate` rodam em qualquer lugar; `preflight`/`build`/`relink`/`install`
são macOS-only (usam py2app/PyObjC/install_name_tool/codesign/ditto).
O passo `test` (também dentro de `all` e `ship`) roda sempre no ambiente offline da suíte
oficial (`ambiente_testes`): não depende do que o shell do operador exporta.
Os dados do usuário continuam FORA do bundle (`~/Library/Application Support/Jarvis`)."""
import os
import shutil
import subprocess
import sys

_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST_APP = os.path.join(_RAIZ, "dist", "Jarvis.app")

# Executado como SCRIPT (`python3 app/build.py …`), o sys.path[0] é `.../Jarvis/app`, e
# não a raiz do repo — então `from app.validar_bundle import …` falharia com
# ModuleNotFoundError. Garantimos a RAIZ no path (mesmo padrão de jarvis_app.py); assim o
# entrypoint funciona tanto como script quanto importado como módulo.
if _RAIZ not in sys.path:
    sys.path.insert(0, _RAIZ)

# Subconjunto que cobre o app + a estratégia de bundle + o RuntimeManager, sem os testes
# HTTP pesados (que travam sob carga). Rápido e suficiente como portão do build.
CLASSES_TESTE = (
    "TestSprint95RuntimeManager",
    "TestSprint951LauncherUI", "TestSprint952SyncUI", "TestSprint953UILayout",
    "TestSprint96App", "TestSprint961Build", "TestSprint962Bundle",
    "TestSprint963Status", "TestSprint964Sqlite", "TestSprint965Diagnostico",
    "TestSprint97LoginItem", "TestSprint97Bundle", "TestSprint97Build",
    "TestSprint97ImportChain", "TestSprint1HelperRelink", "TestSprint1PythonLink",
    "TestSprint1ImportRoots", "TestSprint1SmokeIsolamento", "TestSprint1Preflight",
    "TestSprint2Instalador", "TestSprint2Smoke", "TestSprint2Reinstalacao",
    "TestSprint2Diagnostico", "TestSprint2Pipeline",
    "TestSprint3Secrets", "TestSprint3Audit", "TestSprint3Policy",
    "TestSprint3Health", "TestSprint3CoreIntegracao",
    "TestSprint3PainelSaude", "TestSprint3AuditoriaFluxo",
    "TestSprint4Persistencia", "TestSprint4Proveniencia", "TestSprint4Conflito",
    "TestSprint4Estados", "TestSprint4Expiracao", "TestSprint4Busca",
    "TestSprint4NaoInvencao", "TestSprint4Auditoria",
    "TestSprint4Migracao", "TestSprint4RuntimeMemoryAPI",
    "TestSprint5Migracao", "TestSprint5Formatos", "TestSprint5Dedup",
    "TestSprint5BuscaCitacao", "TestSprint5Malformado", "TestSprint5Exclusao",
    "TestSprint5OcrTranscricao", "TestSprint5ACL", "TestSprint5Cancelamento",
    "TestSprint5Auditoria", "TestSprint5Video", "TestSprint5FilaProgresso",
    "TestSprint61Ontologia", "TestSprint61Entity", "TestSprint61Relation",
    "TestSprint61EvidenceInferenciaOficial", "TestSprint61Extrator",
    "TestSprint62Schema", "TestSprint62EntityStore", "TestSprint62RelationStore",
    "TestSprint62Consulta", "TestSprint62UpsertConflito", "TestSprint62Supersede",
    "TestSprint62Isolamento",
    "TestSprint63GraphNavigator", "TestSprint63GraphHTTP",
    "TestSprint64Extractor", "TestSprint64Orchestrator",
    "TestSprint65Marker", "TestSprint65IngestMarker", "TestSprint65RebuildBasico",
    "TestSprint65Protecao", "TestSprint65StaleGate", "TestSprint65Invariantes",
    "TestSprint66TextoGrafo", "TestSprint66Politica", "TestSprint66RankingLimites",
    "TestSprint66Proveniencia",
    "TestSprint6VizGrafo",
    "TestSprint7Manifesto", "TestSprint7Host", "TestSprint7Registry",
    "TestSprint7Manager", "TestSprint7Refs",
    "TestFixOllamaModeloAusente", "TestFixIntentConversaGeral",
    "TestSprint8Contract", "TestSprint8Routing", "TestSprint8JobHunter",
    "TestSprint8Fallback", "TestSprint8EvalHarness",
    "TestSprint86ConversationState", "TestSprint862ReferenceResolver",
    "TestSprint86Fechamento", "TestSprint9Orchestrator", "TestSprint9IntegracaoViva",
    "TestSprint10CodeAgent", "TestSprint11Dashboard", "TestSprint11QAFixes", "TestSprint11QAFixes2",
    "TestSprint11ConceitoGraph", "TestSprint11MatchCategorias", "TestSprint11QAFixes3",
    "TestSprint11QAFixes4", "TestSprint11QAFixes5", "TestSprint11QAFixes6",
    "TestPosSprint11QuestaoAcademica", "TestPosSprint11MultiTurno",
    "TestPosSprint11SinteseResponde", "TestPosSprint11Lifecycle",
    "TestPosSprint11MultiTurno2", "TestPosSprint11Research2", "TestPosSprint11Conversas",
    "TestConversationMode", "TestConversationIsolation", "TestCareerJobSearchLinks",
    "TestCurriculoCabecalhoFormacao",
    "TestBuildAmbienteDeTestesM1C5",
)


def comando_testes() -> list:
    return [sys.executable, "-m", "unittest",
            *[f"core.tests.test_core.{c}" for c in CLASSES_TESTE]]


def ambiente_testes(base=None) -> dict:
    """Ambiente do subprocesso de testes (M1C.5): uma CÓPIA do ambiente do operador com o
    contrato offline da suíte oficial aplicado por cima — `core.tests.suite.aplicar_offline`,
    a mesma função que a suíte usa; nenhum valor é repetido aqui. Assim o passo de testes não
    depende do shell: IA local, Claude, clima, notícias, OAuth e `config.json` reais ficam fora;
    banco, catálogo de projetos, pasta de dados do app, uploads e anexos vão para um espaço
    temporário só desta execução (apagado quando este processo termina), mesmo que o operador
    exporte essas variáveis; e a rede externa é recusada. O que o contrato não cita é herdado
    como está; `base` e `os.environ` não são alterados — as outras etapas (`build`, `validate`,
    `install`) seguem no ambiente de sempre."""
    from core.tests.suite import aplicar_offline
    env = dict(os.environ if base is None else base)
    aplicar_offline(env)
    return env


def comando_build() -> list:
    return [sys.executable, os.path.join("app", "setup_app.py"), "py2app"]


def comando_install(destino: str = "/Applications") -> list:
    return ["/usr/bin/ditto", DIST_APP, os.path.join(destino, "Jarvis.app")]


# ---------------------------------------------------------------------------
# Sprint 1 (hardening 9.7) — PREFLIGHT do ambiente de build.
# O py2app agora empacota `rumps` (packages=), mas o Python 3.9 do build PRECISA ter
# py2app + PyObjC + rumps instalados. Um ambiente incompleto quebrava o build DEPOIS do
# `clean` (destruindo o bundle anterior). O preflight roda ANTES do clean e reprova cedo,
# com mensagem acionável, sem apagar nada. Ambiente recriável: scripts/bootstrap-build39.sh
# (.venv-build39, requirements-app-build-py39.txt).
# ---------------------------------------------------------------------------
# Distribuições de build fixadas (requirements-app-build-py39.txt) — versão esperada.
DEPS_BUILD = {
    "py2app": "0.28.9",
    "rumps": "0.4.0",
    # PyObjC 11.1: última linha com wheel cp39 universal2 (12.x dropou Python 3.9 → compilava
    # do sdist e o clang abortava). Ver requirements-app-build-py39.txt.
    "pyobjc-core": "11.1",
    "pyobjc-framework-Cocoa": "11.1",
}
# Módulos que o build/GUI PRECISA importar (rumps puxa o PyObjC; py2app faz o bundle).
MODULOS_PREFLIGHT = ["py2app", "rumps", "objc", "AppKit", "Foundation", "PyObjCTools"]
# Deps de RUNTIME de TERCEIROS empacotadas no .app (setup_app PACKAGES) e OBRIGATÓRIAS na
# Sprint 5. Se não importarem no venv de build, o py2app falharia DENTRO do bundle
# (`No module named 'openpyxl'` — gap real da Sprint 5). O preflight reprova ANTES do
# clean/build. Versões vêm de requirements.txt (fonte única); aqui só checamos importabilidade.
MODULOS_RUNTIME_BUNDLE = ["pypdf", "openpyxl", "et_xmlfile"]
# M1A.4 (DEC-068/DEC-074) — parser XML SEGURO de DOCX/XLSX. O `defusedxml` vem de
# requirements-security.txt (instalado À PARTE, com --require-hashes, pelo bootstrap) e é
# empacotado (setup_app PACKAGES). Preflight e build reprovam se, no Python de build, ele não
# importar ou não for a versão fixada, ou se o openpyxl não estiver nele (DEFUSEDXML True) ou
# estiver no lxml (LXML True): o bundle não pode sair com DOCX/XLSX em parser inseguro.
VERSAO_DEFUSEDXML = "0.7.1"
_CODIGO_ESTADO_XML = ("import json, sys\n"
                      "sys.path.insert(0, sys.argv[1])\n"
                      "from core import xml_seguro\n"
                      "print(json.dumps(xml_seguro.estado()))\n")


def _versao_dist(nome: str):
    """Versão instalada da distribuição `nome` (ou None). importlib.metadata (stdlib 3.9)."""
    from importlib import metadata
    try:
        return metadata.version(nome)
    except Exception:
        return None


def _estado_xml_seguro() -> dict:
    """`core.xml_seguro.estado()` num processo NOVO do Python de build (o que roda o py2app):
    {defusedxml, openpyxl, openpyxl_defusedxml, openpyxl_lxml}; {"erro": …} se não rodar."""
    import json
    rc, out, err = _run_capturado([sys.executable, "-c", _CODIGO_ESTADO_XML, _RAIZ])
    if rc != 0:
        return {"erro": (err or out or f"rc={rc}").strip()[-300:]}
    try:
        return json.loads(out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return {"erro": f"saída inesperada: {out[-300:]!r}"}


def verificar_xml_seguro(estado=None) -> tuple:
    """(problemas, estado) do parser XML seguro no Python de build (M1A.4). `estado` é
    injetável (teste); sem ele, `_estado_xml_seguro()`."""
    e = (estado or _estado_xml_seguro)()
    if e.get("erro"):
        return [f"não foi possível verificar o parser XML seguro: {e['erro']}"], e
    remedio = (".venv-build39/bin/python -m pip install --require-hashes -r "
               "requirements-security.txt (ou bash scripts/bootstrap-build39.sh)")
    problemas = []
    if e.get("defusedxml") is None:
        problemas.append(f"defusedxml não importa no Python de build — {remedio}")
    elif e["defusedxml"] != VERSAO_DEFUSEDXML:
        problemas.append(f"defusedxml {e['defusedxml']} ≠ esperado {VERSAO_DEFUSEDXML} — "
                         f"{remedio}")
    if e.get("openpyxl") is None:
        problemas.append("openpyxl não importa no Python de build — o XLSX do bundle exige o "
                         "openpyxl no defusedxml (pip install -r requirements.txt)")
        return problemas, e
    if e.get("openpyxl_defusedxml") is not True:
        problemas.append(f"openpyxl fora do parser seguro (DEFUSEDXML="
                         f"{e.get('openpyxl_defusedxml')!r}; confira o defusedxml e a env "
                         "OPENPYXL_DEFUSEDXML)")
    if e.get("openpyxl_lxml") is not False:
        problemas.append(f"openpyxl com LXML={e.get('openpyxl_lxml')!r}: o contrato exige o "
                         "defusedxml, sem lxml (remova o lxml do venv de build)")
    return problemas, e


def verificar_ambiente_build(py_info=None, importar=None, versao=None, pip_check=None,
                             xml_estado=None) -> dict:
    """PREFLIGHT do ambiente de build. Só INSPECIONA (não apaga/instala nada). Injeções
    (`importar`/`versao`/`pip_check`/`py_info`/`xml_estado`) para teste determinístico e
    cross-platform. Devolve {ok, problemas, info}. Exige: Python 3.9; py2app/rumps/PyObjC
    importáveis; versões fixadas conferem; parser XML seguro íntegro; `pip check` limpo."""
    import importlib
    py_info = tuple(py_info or sys.version_info[:3])
    importar = importar or importlib.import_module
    versao = versao or _versao_dist
    problemas, info = [], {}
    info["python"] = ".".join(map(str, py_info))
    info["executable"] = sys.executable

    if tuple(py_info[:2]) != (3, 9):
        problemas.append(
            f"Python de build precisa ser 3.9 (encontrado {info['python']}); NÃO use a "
            ".venv-app (3.12). Rode: bash scripts/bootstrap-build39.sh e use "
            ".venv-build39/bin/python")

    faltando = []
    for m in MODULOS_PREFLIGHT:
        try:
            importar(m)
        except Exception as e:
            faltando.append(f"{m} ({type(e).__name__})")
    info["modulos_ok"] = not faltando
    if faltando:
        problemas.append("módulos de build ausentes: " + ", ".join(faltando) +
                         ". Rode: bash scripts/bootstrap-build39.sh")

    # Deps de runtime empacotadas no .app (Sprint 5): reprova cedo se faltarem no venv de
    # build — senão o py2app quebra dentro do bundle (`No module named 'openpyxl'`).
    faltando_rt = []
    for m in MODULOS_RUNTIME_BUNDLE:
        try:
            importar(m)
        except Exception as e:   # noqa: BLE001
            faltando_rt.append(f"{m} ({type(e).__name__})")
    info["runtime_bundle_ok"] = not faltando_rt
    if faltando_rt:
        problemas.append(
            "deps de runtime da Sprint 5 ausentes no venv de build (seriam empacotadas no "
            ".app): " + ", ".join(faltando_rt) +
            ". Rode: .venv-build39/bin/python -m pip install -r requirements.txt "
            "(ou bash scripts/bootstrap-build39.sh)")

    problemas_xml, info["xml_seguro"] = verificar_xml_seguro(xml_estado)
    info["xml_seguro_ok"] = not problemas_xml
    problemas.extend(problemas_xml)

    for dist, esperado in DEPS_BUILD.items():
        v = versao(dist)
        info[dist] = v
        if v is None:
            problemas.append(f"{dist} não instalado (esperado {esperado}) — "
                             "bash scripts/bootstrap-build39.sh")
        elif v != esperado:
            problemas.append(f"{dist} {v} ≠ esperado {esperado} "
                             "(requirements-app-build-py39.txt)")

    verificador = pip_check or (lambda: _run_capturado([sys.executable, "-m", "pip", "check"]))
    rc, out, err = verificador()
    info["pip_check"] = (out or err or "").strip() or ("OK" if rc == 0 else "(sem saída)")
    if rc != 0:
        problemas.append("pip check falhou (árvore de dependências inconsistente): " +
                         (out or err or "").strip()[:300])

    return {"ok": not problemas, "problemas": problemas, "info": info}


# ---------------------------------------------------------------------------
# Sprint 1 (hardening 9.7) — relink do helper Contents/MacOS/python.
# O py2app copia `Python.app/Contents/MacOS/Python` para `Contents/MacOS/python`, mas o
# LC_LOAD_DYLIB relativo `@executable_path/../../../../Python3` (correto na origem)
# resolve para FORA do bundle na nova posição → `dyld: Library not loaded ... Python3`,
# e o helper nem inicia. Corrigimos determinísticamente esse load command para o framework
# DENTRO do bundle. macOS-only (install_name_tool/codesign); roda no build, após o py2app.
# ---------------------------------------------------------------------------
LOAD_PATH_ANTIGO = "@executable_path/../../../../Python3"


class RelinkErro(Exception):
    """Falha acionável no relink do helper (nunca faz patch cego / silencioso)."""


def _framework_versao(contents: str):
    """(versao, caminho) do Python3.framework embutido (ex.: '3.9'), ignorando 'Current'."""
    import glob
    achados = []
    for p in glob.glob(os.path.join(contents, "Frameworks", "Python3.framework",
                                    "Versions", "*", "Python3")):
        ver = os.path.basename(os.path.dirname(p))
        if ver != "Current" and os.path.exists(p):
            achados.append((ver, p))
    achados.sort()
    return achados[0] if achados else (None, None)


def load_path_correto(versao: str) -> str:
    return f"@executable_path/../Frameworks/Python3.framework/Versions/{versao}/Python3"


def _run_capturado(cmd: list):
    """Executa e devolve (rc, stdout, stderr). rc=127 se o binário não existir no host."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True)
        return (p.returncode, p.stdout, p.stderr)
    except OSError as e:
        return (127, "", str(e))


def corrigir_helper_python(app_path: str = None, runner=None) -> dict:
    """Relink DETERMINÍSTICO do helper `Contents/MacOS/python` para o Python3.framework
    interno. Idempotente (não mexe se já corrigido). Levanta `RelinkErro` em QUALQUER
    estado inesperado — nunca aplica patch cego. `runner` é injetável (testes)."""
    from app.validar_bundle import dylibs_de
    app_path = app_path or DIST_APP
    contents = os.path.join(app_path, "Contents")
    helper = os.path.join(contents, "MacOS", "python")
    run = runner or _run_capturado

    if not os.path.exists(helper):
        raise RelinkErro(f"helper ausente: {helper}")

    versao, framework_alvo = _framework_versao(contents)
    if not versao or not framework_alvo or not os.path.exists(framework_alvo):
        raise RelinkErro("Python3.framework/Versions/<ver>/Python3 não existe no bundle "
                         "(não há alvo interno para o relink)")
    novo = load_path_correto(versao)

    deps = dylibs_de(helper)
    tem_antigo = LOAD_PATH_ANTIGO in deps
    tem_novo = novo in deps
    if tem_novo and not tem_antigo:
        return {"acao": "ja_corrigido", "versao": versao}
    if not tem_antigo:
        raise RelinkErro(
            "estado inesperado do helper: não contém o load path esperado "
            f"({LOAD_PATH_ANTIGO!r}) nem o corrigido ({novo!r}) — NÃO aplico patch cego. "
            f"deps={deps}")

    # 1) troca só ESSE LC_LOAD_DYLIB (in-pipeline; não é edição manual)
    rc, out, err = run(["install_name_tool", "-change", LOAD_PATH_ANTIGO, novo, helper])
    if rc != 0:
        raise RelinkErro(f"install_name_tool -change falhou (rc={rc}): {(err or out).strip()}")

    # 2) o -change invalida a assinatura → re-assina ad hoc
    rc, out, err = run(["codesign", "--force", "--sign", "-", helper])
    if rc != 0:
        raise RelinkErro(f"codesign ad-hoc falhou (rc={rc}): {(err or out).strip()}")

    # 3) prova FUNCIONAL antes de liberar para o validate
    rc, out, err = run([helper, "--version"])
    saida = (out or err or "").strip()
    if rc != 0:
        raise RelinkErro(f"helper não inicia após relink (rc={rc}): {saida}")
    if "3.9" not in saida:
        raise RelinkErro(f"versão inesperada após relink (esperado Python 3.9): {saida!r}")

    # 4) confirma o load path aplicado (lendo o Mach-O de novo)
    deps2 = dylibs_de(helper)
    if LOAD_PATH_ANTIGO in deps2 or novo not in deps2:
        raise RelinkErro(f"o relink não aplicou o load path esperado. deps={deps2}")
    return {"acao": "corrigido", "versao": versao, "version": saida, "load_path": novo}


def limpar(dirs: list = None) -> list:
    """Apaga build/ e dist/ (ou os diretórios dados). Devolve os que existiam e foram removidos."""
    dirs = dirs if dirs is not None else [os.path.join(_RAIZ, "build"),
                                          os.path.join(_RAIZ, "dist")]
    removidos = []
    for d in dirs:
        if os.path.isdir(d):
            shutil.rmtree(d)
            removidos.append(d)
    return removidos


def _rodar(cmd: list, env: dict = None) -> int:
    print("$", " ".join(cmd))
    return subprocess.call(cmd, cwd=_RAIZ, env=env)


def rodar_testes() -> int:
    print("[test] ambiente offline da suíte oficial (core.tests.suite.aplicar_offline)")
    return _rodar(comando_testes(), env=ambiente_testes())


def rodar_build() -> int:
    # M1A.4: nunca empacota DOCX/XLSX em parser inseguro — também quando o `build` roda avulso.
    problemas, _ = verificar_xml_seguro()
    if problemas:
        for p in problemas:
            print(f"  ✗ {p}")
        print("[build] parser XML seguro inválido — build recusado (nada foi empacotado)")
        return 1
    rc = _rodar(comando_build())
    if rc:
        return rc
    return rodar_relink()


def rodar_relink(app_path: str = None) -> int:
    """Aplica o relink do helper (parte do `build`; também exposto como ação avulsa)."""
    try:
        r = corrigir_helper_python(app_path or DIST_APP)
        detalhe = r.get("version") or r.get("versao")
        print(f"[helper] {r['acao']} — Contents/MacOS/python → Python {detalhe}")
        return 0
    except RelinkErro as e:
        print(f"[helper] ERRO no relink de Contents/MacOS/python: {e}")
        return 1


def rodar_preflight() -> int:
    """Valida o AMBIENTE de build ANTES de tocar em build/ ou dist/. Reprova cedo com
    mensagem acionável (não apaga nada)."""
    res = verificar_ambiente_build()
    info = res["info"]
    print(f"[preflight] python {info.get('python')} | {info.get('executable')}")
    for d in DEPS_BUILD:
        print(f"[preflight] {d}: {info.get(d)}")
    print(f"[preflight] parser XML seguro: {info.get('xml_seguro')}")
    print(f"[preflight] pip check: {info.get('pip_check')}")
    if res["ok"]:
        print("[preflight] OK — ambiente de build íntegro (py2app/PyObjC/rumps, Python 3.9).")
        return 0
    for p in res["problemas"]:
        print(f"  ✗ {p}")
    print("[preflight] ambiente de build INVÁLIDO — corrija antes do build "
          "(nenhum bundle foi apagado). Ver scripts/bootstrap-build39.sh")
    return 1


def rodar_clean() -> int:
    print("clean:", ", ".join(limpar()) or "(nada a apagar)")
    return 0


def rodar_validate(app_path: str = None) -> int:
    from app.validar_bundle import validar, formatar
    res = validar(app_path or DIST_APP)
    print(formatar(res))
    return 0 if res["ok"] else 1


def rodar_install(destino: str = "/Applications") -> int:
    """Instala de forma repetível/segura (valida a origem, backup .bak, cópia fresca sem
    órfãos, verifica antes de trocar). NÃO toca em Application Support. Rollback é manual."""
    from app.instalador import instalar, InstalacaoErro
    try:
        r = instalar(DIST_APP, destino)
    except InstalacaoErro as e:
        print(f"[install] ERRO: {e}")
        return 1
    bak = f" (backup: {r['backup']})" if r.get("backup") else ""
    print(f"[install] {r['acao']} → {r['destino']}{bak}")
    return 0


def rodar_smoke(app_path: str = None) -> int:
    """Smoke do app INSTALADO (proporcional ao risco, sem GUI). Reprova com detalhe."""
    from app.instalador import smoke_instalado
    res = smoke_instalado(app_path or "/Applications/Jarvis.app")
    for nome, ok in res["checagens"].items():
        print(f"[smoke] {'✓' if ok else '✗'} {nome}")
    if res["ok"]:
        print("[smoke] OK — app instalado íntegro.")
        return 0
    for p in res["problemas"]:
        print(f"  ✗ {p}")
    print("[smoke] app instalado com PROBLEMAS.")
    return 1


def rodar_diag(destino: str = None) -> int:
    """Exporta um diagnóstico local SEM PII (versões + validate do instalado + últimos
    eventos do log). Não coleta conteúdo do usuário. Imprime o caminho gerado."""
    from app.diagnostico import exportar_diagnostico
    from app.validar_bundle import validar
    app_inst = os.path.join("/Applications", "Jarvis.app")
    ambiente = verificar_ambiente_build().get("info", {})
    validate = validar(app_inst)["checagens"] if os.path.isdir(app_inst) else {}
    eventos = []
    try:
        from app.launcher import base_dados_app
        from app.logs import AppLogger
        logger = AppLogger(dir_logs=os.path.join(base_dados_app(), "app_logs"))
        eventos = [{k: e.get(k) for k in ("evento", "ts", "motivo", "erro")}
                   for e in logger.eventos()[-30:]]
    except Exception:   # noqa: BLE001 — diagnóstico é best-effort
        pass
    alvo = destino or os.path.join(_RAIZ, "diagnostico_jarvis.json")
    caminho = exportar_diagnostico(alvo, ambiente=ambiente, validate=validate, eventos=eventos)
    print(f"[diag] diagnóstico (sem PII) escrito em: {caminho}")
    return 0


def rodar_ship() -> int:
    """Pipeline local COMPLETO e repetível: preflight → test → clean → build → validate →
    install → smoke. Para na primeira etapa que falhar (preflight antes do clean protege o
    bundle instalado). `all` continua sendo só build+validate (sem instalar)."""
    for etapa in (rodar_preflight, rodar_testes, rodar_clean, rodar_build,
                  rodar_validate, rodar_install, rodar_smoke):
        rc = etapa()
        if rc:
            print(f"[ship] parou em {etapa.__name__} (rc={rc})")
            return rc
    print("[ship] OK — build, validado, instalado e smoke aprovado.")
    return 0


def rodar_all() -> int:
    # preflight ANTES do clean: um ambiente incompleto reprova sem destruir o bundle anterior.
    for etapa in (rodar_preflight, rodar_testes, rodar_clean, rodar_build, rodar_validate):
        rc = etapa()
        if rc:
            print(f"[build] parou em {etapa.__name__} (rc={rc})")
            return rc
    print("[build] OK — dist/Jarvis.app pronto e validado.")
    return 0


_ACOES = {
    "preflight": rodar_preflight,
    "test": rodar_testes, "clean": rodar_clean, "build": rodar_build,
    "relink": rodar_relink, "validate": rodar_validate,
    "install": rodar_install, "smoke": rodar_smoke, "diag": rodar_diag,
    "ship": rodar_ship, "all": rodar_all,
}


def main(argv: list) -> int:
    acao = argv[1] if len(argv) > 1 else "all"
    fn = _ACOES.get(acao)
    if fn is None:
        print(f"ação desconhecida: {acao!r}. Use: {', '.join(_ACOES)}")
        return 2
    return fn()


if __name__ == "__main__":   # pragma: no cover
    raise SystemExit(main(sys.argv))
