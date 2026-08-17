"""Instalação local repetível e diagnosticável do Jarvis.app (Sprint 2).

Endurece o `install` (antes: `ditto dist/Jarvis.app /Applications` cru, que deixava
arquivos órfãos de builds anteriores e podia sobrescrever o instalado com um bundle
quebrado). Agora:

  1. VALIDA o `dist/Jarvis.app` antes de tocar no instalado (não instala bundle inválido);
  2. checa se o app instalado está EM EXECUÇÃO (recusa com mensagem acionável — sobrescrever
     um `.app` aberto é comportamento indefinido no macOS);
  3. copia para um destino TEMPORÁRIO (`.new`) — cópia fresca, SEM órfãos/stale;
  4. VERIFICA a cópia temporária antes de trocar (o instalado nunca fica quebrado);
  5. troca atômico-ish: guarda o instalado atual como `.bak` (rollback MANUAL) e renomeia
     `.new` -> destino.

NUNCA toca em `~/Library/Application Support/Jarvis` (banco, logs, configs, estado do
manager são EXTERNOS ao bundle). Rollback é manual e documentado: restaurar o `.bak`.
Tudo é injetável (`copiar`/`validar_fn`/`ps`/`fs_*`) para teste — sem `/Applications` nem
macOS real."""
import os
import shutil
import subprocess
import sys

_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST_APP = os.path.join(_RAIZ, "dist", "Jarvis.app")
EXEC_PRINCIPAL = os.path.join("Contents", "MacOS", "Jarvis")   # o stub py2app (não o `python`)


class InstalacaoErro(Exception):
    """Falha acionável da instalação. NUNCA deixa o app instalado em estado quebrado."""


def _run(cmd: list):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True)
        return (p.returncode, p.stdout, p.stderr)
    except OSError as e:
        return (127, "", str(e))


def _copiar_ditto(src: str, dst: str):
    """Cópia padrão (macOS): `ditto` preserva metadados/assinatura. Devolve (rc, out, err)."""
    return _run(["/usr/bin/ditto", src, dst])


def _ps_padrao():
    """Snapshot dos comandos em execução (macOS e Linux). Vazio se `ps` indisponível."""
    rc, out, err = _run(["ps", "-A", "-o", "command="])
    return out if rc == 0 else ""


def app_em_execucao(app_path: str, ps=None) -> bool:
    """True se o executável principal do `.app` instalado está rodando. Prova por caminho do
    executável (não por nome genérico) — não confunde com outro processo 'Jarvis'."""
    alvo = os.path.join(app_path, EXEC_PRINCIPAL)
    linhas = (ps or _ps_padrao)()
    return alvo in linhas


def _validar_ok(app_path, validar_fn):
    res = validar_fn(app_path)
    return bool(res.get("ok")), res.get("problemas", [])


def instalar(dist_app: str = None, destino_dir: str = "/Applications", *,
             copiar=None, validar_fn=None, ps=None, checar_aberto: bool = True) -> dict:
    """Instala `dist_app` em `destino_dir/Jarvis.app` de forma repetível e segura.
    Injeções: `copiar(src,dst)->(rc,out,err)` (padrão ditto); `validar_fn(path)->dict`
    (padrão validar_bundle.validar); `ps()->str` (snapshot de processos). Levanta
    `InstalacaoErro` (acionável) sem deixar o instalado quebrado. NÃO toca em dados externos."""
    from app.validar_bundle import validar as _validar_real
    dist_app = dist_app or DIST_APP
    copiar = copiar or _copiar_ditto
    validar_fn = validar_fn or _validar_real
    destino = os.path.join(destino_dir, "Jarvis.app")
    novo = destino + ".new"
    bak = destino + ".bak"

    if not os.path.isdir(dist_app):
        raise InstalacaoErro(
            f"bundle de origem não existe: {dist_app} — rode o build antes (build.py build).")

    # 1) valida a ORIGEM antes de tocar no instalado (não instala bundle quebrado)
    ok, probs = _validar_ok(dist_app, validar_fn)
    if not ok:
        raise InstalacaoErro("o bundle a instalar está INVÁLIDO (não instalo por cima do "
                             "funcional): " + "; ".join(probs)[:400])

    # 2) app instalado aberto? sobrescrever é indefinido no macOS → recusa acionável
    reinstalacao = os.path.isdir(destino)
    if checar_aberto and reinstalacao and app_em_execucao(destino, ps=ps):
        raise InstalacaoErro(
            f"o Jarvis instalado está ABERTO ({os.path.join(destino, EXEC_PRINCIPAL)}). "
            "Saia do app (menu → Sair) e rode de novo. Nenhuma alteração foi feita.")

    # 3) cópia FRESCA num destino temporário (sem órfãos de uma build anterior)
    if os.path.isdir(novo):
        shutil.rmtree(novo, ignore_errors=True)
    rc, out, err = copiar(dist_app, novo)
    if rc != 0:
        shutil.rmtree(novo, ignore_errors=True)
        raise InstalacaoErro(f"falha ao copiar o bundle (rc={rc}): {(err or out).strip()[:300]} "
                             "— instalado atual PRESERVADO.")

    # 4) verifica a CÓPIA antes de trocar (o instalado nunca fica quebrado)
    ok, probs = _validar_ok(novo, validar_fn)
    if not ok:
        shutil.rmtree(novo, ignore_errors=True)
        raise InstalacaoErro("a cópia recém-instalada falhou na validação (troca abortada, "
                             "instalado atual PRESERVADO): " + "; ".join(probs)[:300])

    # 5) troca: backup do instalado atual (.bak) e swap do .new -> destino
    if reinstalacao:
        if os.path.isdir(bak):
            shutil.rmtree(bak, ignore_errors=True)
        os.rename(destino, bak)          # backup para rollback MANUAL
    try:
        os.rename(novo, destino)
    except OSError as e:
        # swap falhou: restaura o backup para não deixar sem app instalado
        if reinstalacao and os.path.isdir(bak) and not os.path.isdir(destino):
            os.rename(bak, destino)
        shutil.rmtree(novo, ignore_errors=True)
        raise InstalacaoErro(f"falha ao efetivar a troca ({e}) — instalado restaurado.")

    return {"ok": True, "acao": "reinstalado" if reinstalacao else "instalado",
            "destino": destino, "backup": bak if reinstalacao else None}


def smoke_instalado(app_path: str = None, *, validar_fn=None, versao_exec=None) -> dict:
    """Smoke do app INSTALADO, proporcional ao risco e SEM subir GUI/Runtime:
    (1) `.app` existe; (2) o executável principal `Contents/MacOS/Jarvis` existe;
    (3) `validar()` aprova (reusa python_link + import_chain isolado); (4) opcional macOS:
    `versao_exec()` confirma Python 3.9 no helper. Devolve {ok, checagens, problemas}."""
    from app.validar_bundle import validar as _validar_real
    app_path = app_path or "/Applications/Jarvis.app"
    validar_fn = validar_fn or _validar_real
    checagens, problemas = {}, []

    def chk(nome, ok, msg):
        checagens[nome] = bool(ok)
        if not ok:
            problemas.append(msg)

    chk("app_instalado", os.path.isdir(app_path), f"{app_path} não existe (rode o install).")
    if os.path.isdir(app_path):
        chk("executavel_principal", os.path.exists(os.path.join(app_path, EXEC_PRINCIPAL)),
            f"executável principal ausente: {os.path.join(app_path, EXEC_PRINCIPAL)}")
        res = validar_fn(app_path)
        chk("bundle_valido", res.get("ok"),
            "bundle instalado inválido: " + "; ".join(res.get("problemas", []))[:300])
        if versao_exec is not None:   # macOS-only; pulado onde não dá para executar
            v = versao_exec(app_path)
            chk("python39", "3.9" in (v or ""), f"helper não reporta Python 3.9: {v!r}")
    return {"ok": not problemas, "checagens": checagens, "problemas": problemas}
