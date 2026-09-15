"""Jarvis Developer / Autonomous Workspace — Fase 3.1 (TERMINAL SEGURO, SOMENTE LEITURA)
+ Fase 4.2 (VALIDAÇÃO PÓS-PATCH — capability SEPARADA, classe TEST).

Executor de comandos LOCAL, integrado à trilha Developer. Não é um shell: o comando é sempre um
`argv` (lista), executado com `shell=False`, `cwd` preso à raiz do workspace autorizado.
Fail-closed em tudo que não for inequivocamente permitido.

Duas entradas, UM só gate e UM só mecanismo de processo (`_despachar`):
  - `executar`            → classe READ_ONLY + política ESTRITA por programa/subcomando/opção
                            (`code_policy.validar_somente_leitura`) (Developer 6, hardening);
  - `executar_validacao`  → classe TEST + allowlist `_TEST_BINS` (Fase 4.2).
Cada entrada tem capability própria na auditoria; uma NÃO concede a outra, e nenhuma delas
concede escrita, rede, install ou Git mutável.

REUSO (sem duplicar política):
  - `code_policy.classificar_comando` — classe canônica do comando (rejeita `; && | > < &`,
    git mutável, network, install, etc.). NECESSÁRIA, mas não suficiente: a classe é por binário.
  - `code_policy.validar_somente_leitura` — decide pelo argv COMPLETO (allowlist explícita de
    opções e valores por programa; git só em subcomandos/formas de leitura; `find` só com
    primárias de seleção). Opção desconhecida → negada. Independe do tradutor e de BSD/GNU.
    Caminhos que chegam por VALOR de opção passam pela mesma contenção dos posicionais. Git roda
    sem locks opcionais/fsmonitor e, em diff/log/show, com `--no-ext-diff --no-textconv`.
  - `workspace.PathPolicy` (via `ProjectIdentity.politica()`) — contenção real de paths
    (realpath + commonpath), anti-`..` e anti-symlink-escape, para validar argumentos-caminho.
  - `audit.AuditTrail` — auditoria suficiente para reconstruir o que ocorreu.

NÃO conecta `code_agent.py`/`worktree.py` (protótipo antigo, dev-only). NÃO escreve, não aplica
patch, não faz Git mutável, rede, install nem secrets. Roda teste SOMENTE pela entrada de
validação, e só o argv DECLARADO pelo projeto (ver `post_patch_validation`).

Controle de processo: `subprocess.Popen(..., shell=False, start_new_session=True)` coloca o filho
num NOVO process-group; timeout/cancelamento matam o GRUPO inteiro (`os.killpg`), sem deixar
descendentes órfãos. Saída é lida de forma BOUNDED (cap de bytes) para não estourar memória.

Python 3.9 / stdlib.
"""
from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from .audit import AuditTrail, NEGADO, PERMITIDO, redigir
from .code_policy import (GIT_SUBCOMANDOS_COM_DIFF, PROGRAMAS_SOMENTE_LEITURA, READ_ONLY,
                          TEST, classificar_comando, env_git_somente_leitura,
                          validar_somente_leitura)

EXEC_TIMEOUT_PADRAO = 10.0          # segundos
EXEC_TIMEOUT_MAX = 60.0
MAX_STDOUT_BYTES = 64 * 1024
MAX_STDERR_BYTES = 16 * 1024
_GRACE_KILL = 3.0                    # espera após SIGKILL no grupo para reaping

# Binários que o executor aceita em READ_ONLY: DERIVADOS da política estrita por programa
# (`code_policy.validar_somente_leitura`). Binário sem política de opções não executa; `git` é
# tratado por subcomando na mesma política.
_EXEC_BINS = frozenset(PROGRAMAS_SOMENTE_LEITURA - {"git"})
# Flags de `find` que causam execução/escrita → proibidas mesmo em READ_ONLY.
_FIND_PROIBIDAS = frozenset({"-exec", "-execdir", "-delete", "-ok", "-okdir",
                             "-fprint", "-fprintf", "-fls", "-L", "-follow"})
# Flags que fazem grep/rg seguir symlinks recursivamente (escape de boundary) → proibidas.
_GREP_PROIBIDAS = frozenset({"-R", "--dereference-recursive"})
# Fase 4.2 — allowlist de VALIDAÇÃO (capability SEPARADA da read-only): só interpretadores Python
# rodando um runner de teste. A classe canônica exigida é TEST (`python -m unittest|pytest`), o que
# já exclui `-m pip`, `build.py`, rede, install e Git. `rm/curl/npm/git commit/...` continuam fora.
_TEST_BINS = frozenset({"python", "python3"})
VALIDACAO_TIMEOUT_PADRAO = 20.0


@dataclass(frozen=True)
class ExecResult:
    argv: tuple
    classe: str
    permitido: bool
    executado: bool
    rc: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    cancelled: bool = False
    truncado_stdout: bool = False
    truncado_stderr: bool = False
    duracao_ms: int = 0
    motivo: str = ""

    def to_dict(self) -> dict:
        return {"argv": list(self.argv), "classe": self.classe, "permitido": self.permitido,
                "executado": self.executado, "rc": self.rc,
                "stdout": self.stdout, "stderr": self.stderr,
                "timed_out": self.timed_out, "cancelled": self.cancelled,
                "truncado_stdout": self.truncado_stdout, "truncado_stderr": self.truncado_stderr,
                "duracao_ms": self.duracao_ms, "motivo": self.motivo}


class CancelToken:
    """Cancelamento cooperativo: `cancelar()` sinaliza; o executor mata o process-group."""

    def __init__(self) -> None:
        self._ev = threading.Event()

    def cancelar(self) -> None:
        self._ev.set()

    @property
    def cancelado(self) -> bool:
        return self._ev.is_set()


class SafeCommandExecutor:
    """Executa `argv` READ-ONLY dentro de uma raiz autorizada. Fail-closed; sem shell."""

    def __init__(self, audit: Optional[AuditTrail] = None,
                 timeout_padrao: float = EXEC_TIMEOUT_PADRAO,
                 runner=None) -> None:
        self.audit = audit if audit is not None else AuditTrail()
        self.timeout_padrao = float(timeout_padrao)
        # `runner` injetável SOMENTE para o mecanismo de processo (testes podem substituir o
        # baixo nível); por padrão usa o controlador real de process-group.
        self._runner = runner or self._executar_processo

    # -- gate + execução -------------------------------------------------------
    def executar(self, root: str, argv, *, timeout: Optional[float] = None,
                 cancel: Optional[CancelToken] = None, correlation_id: str = "developer.terminal"
                 ) -> ExecResult:
        """Valida (classe READ_ONLY + allowlist + boundary) e executa. Tudo que não for
        inequivocamente read-only e contido falha FECHADO (não executa)."""
        return self._despachar(root, argv, classe_exigida=READ_ONLY, bins=_EXEC_BINS,
                               permite_git=True, resolver_interpretador=False,
                               actor="developer_terminal", intent="developer.terminal",
                               capability="process.execute.readonly",
                               timeout=timeout, cancel=cancel, correlation_id=correlation_id)

    def executar_validacao(self, root: str, argv, *, timeout: Optional[float] = None,
                           cancel: Optional[CancelToken] = None,
                           correlation_id: str = "developer.validacao") -> ExecResult:
        """Fase 4.2 — executa um comando de TESTE (classe TEST) declarado pelo projeto, com a
        MESMA mecânica do terminal read-only (shell=False, cwd preso à raiz, process-group,
        timeout, cancelamento, saída bounded, auditoria). Capability SEPARADA: aprovar uma
        escrita NÃO autoriza isto, e isto não autoriza escrita alguma.

        Fail-closed extra em relação ao read-only: `argv[0]` precisa ser um NOME de binário
        (sem `/`), e um `python`/`python3` nu é resolvido para o interpretador CORRENTE
        (`sys.executable`) — não se confia no PATH para decidir o que será executado."""
        return self._despachar(root, argv, classe_exigida=TEST, bins=_TEST_BINS,
                               permite_git=False, resolver_interpretador=True,
                               actor="developer_validacao", intent="developer.validacao",
                               capability="process.execute.test",
                               timeout=timeout if timeout is not None else VALIDACAO_TIMEOUT_PADRAO,
                               cancel=cancel, correlation_id=correlation_id)

    def _despachar(self, root, argv, *, classe_exigida, bins, permite_git,
                   resolver_interpretador, actor, intent, capability,
                   timeout, cancel, correlation_id) -> ExecResult:
        """Gate único (classe + allowlist + boundary) + execução. Um só caminho de processo para
        todas as capabilities: não existe segundo executor nem segunda política."""
        t0 = time.monotonic()
        neg = lambda a, c, m: self._negar(a, c, m, correlation_id, actor, intent, capability)
        if not isinstance(argv, (list, tuple)) or not argv or not all(isinstance(x, str) for x in argv):
            return neg(argv, "desconhecido", "argv_invalido")
        argv = [str(x) for x in argv]
        classe = classificar_comando(argv)
        if classe != classe_exigida:
            return neg(argv, classe, "classe_nao_%s" % classe_exigida.lower())
        bin0 = os.path.basename(argv[0])
        if not (permite_git and bin0 == "git") and bin0 not in bins:
            return neg(argv, classe, "binario_nao_permitido")
        if resolver_interpretador and ("/" in argv[0] or "\\" in argv[0]):
            return neg(argv, classe, "binario_com_caminho")     # só nome de binário
        extras = ()
        if classe_exigida == READ_ONLY:
            # BOUNDARY DE SOMENTE-LEITURA: decide pelo argv COMPLETO (programa + subcomando +
            # opções + valores), independentemente de quem montou o argv (tradutor, LLM futuro,
            # texto do usuário) e de o binário instalado (BSD/GNU) conhecer ou não a opção.
            dec = validar_somente_leitura(argv)
            if not dec.ok:
                return neg(argv, classe, dec.motivo)
            extras = dec.caminhos
        ok, motivo = self._argv_seguro(argv, root, extras)
        if not ok:
            return neg(argv, classe, motivo)
        real_root = os.path.realpath(root)
        if not os.path.isdir(real_root):
            return neg(argv, classe, "workspace_inacessivel")
        efetivo = list(argv)
        env = None
        cache_isolado = None
        if classe_exigida == READ_ONLY and bin0 == "git":
            # sem locks opcionais (status não reescreve .git/index), sem fsmonitor do repositório
            # e, em subcomandos que geram diff, sem driver externo/textconv (programa secundário).
            env = env_git_somente_leitura(os.environ)
            if efetivo[1] in GIT_SUBCOMANDOS_COM_DIFF:
                efetivo[2:2] = ["--no-ext-diff", "--no-textconv"]
        if resolver_interpretador and bin0 in ("python", "python3"):
            efetivo[0] = sys.executable or argv[0]   # não depende do PATH
            # CORRETUDE (Developer 9 / DEC-028): o CPython invalida `.pyc` por mtime em SEGUNDOS +
            # tamanho. Uma escrita atômica no mesmo segundo e com o mesmo tamanho (ex.: desfazer
            # `n + 2` → `n * 2`) reaproveitaria bytecode STALE e a validação julgaria código que
            # não está no disco. Cada validação usa um cache de bytecode NOVO e vazio, descartado
            # ao final: sempre compila o conteúdo atual e não suja o workspace com __pycache__.
            cache_isolado = tempfile.mkdtemp(prefix="jarvis-pyc-")
            env = dict(os.environ, PYTHONPYCACHEPREFIX=cache_isolado)
        tmo = self._clamp_timeout(timeout)
        try:
            if env is None:
                rc, out, err, timed, canc, to_out, to_err = self._runner(
                    efetivo, real_root, tmo, cancel)
            else:
                rc, out, err, timed, canc, to_out, to_err = self._runner(
                    efetivo, real_root, tmo, cancel, env=env)
        finally:
            if cache_isolado:
                shutil.rmtree(cache_isolado, ignore_errors=True)
        dur = int((time.monotonic() - t0) * 1000)
        status = "sucesso" if (rc == 0 and not timed and not canc) else "erro"
        self.audit.registrar(correlation_id=correlation_id, task_id=None,
                             actor=actor, intent="%s.exec" % intent,
                             capability=capability, risk="baixo",
                             decision=PERMITIDO, status=status,
                             error=None if status == "sucesso" else
                             ("timeout" if timed else "cancelado" if canc else "rc!=0"))
        return ExecResult(argv=tuple(efetivo), classe=classe, permitido=True, executado=True,
                          rc=rc, stdout=out, stderr=err, timed_out=timed, cancelled=canc,
                          truncado_stdout=to_out, truncado_stderr=to_err, duracao_ms=dur,
                          motivo="timeout" if timed else "cancelado" if canc else "")

    def _negar(self, argv, classe, motivo, correlation_id, actor="developer_terminal",
               intent="developer.terminal", capability="process.execute.readonly") -> ExecResult:
        self.audit.registrar(correlation_id=correlation_id, task_id=None,
                             actor=actor, intent="%s.denied" % intent,
                             capability=capability, risk="baixo",
                             decision=NEGADO, status="erro", error=redigir(motivo))
        argv_t = tuple(argv) if isinstance(argv, (list, tuple)) else (str(argv),)
        return ExecResult(argv=argv_t, classe=classe, permitido=False, executado=False,
                          motivo=motivo)

    def _clamp_timeout(self, timeout) -> float:
        t = self.timeout_padrao if timeout is None else float(timeout)
        return max(0.1, min(t, EXEC_TIMEOUT_MAX))

    # -- validação de argumentos (boundary + flags perigosas) ------------------
    # Metacaracteres de shell: mesmo com shell=False (onde seriam literais inofensivos), um token
    # contendo-os não tem uso legítimo num comando read-only e é recusado (fail-closed explícito
    # contra tentativas de `$(...)`, crase, `;`, `|`, `&`, `<`, `>`).
    _META = frozenset(";|&<>$`()\n\r")

    def _argv_seguro(self, argv, root, extras=()):
        bin0 = os.path.basename(argv[0])
        args = argv[1:]
        for tok in argv:
            if any(c in self._META for c in tok):
                return False, "metacaractere_shell"
        if bin0 == "find":
            for a in args:
                if a in _FIND_PROIBIDAS:
                    return False, "find_flag_perigosa"
        if bin0 in ("grep", "egrep", "rg"):
            for a in args:
                if a in _GREP_PROIBIDAS:
                    return False, "grep_segue_symlink"
        real_root = os.path.realpath(root)
        # argumentos posicionais (não-flag) que referenciam caminhos: contidos na raiz. `extras` =
        # caminhos que chegam por VALOR de opção ou após `--` (podem começar com '-'): mesma regra.
        start = 2 if bin0 == "git" else 1          # git: pula o subcomando
        candidatos = [a for a in argv[start:] if not a.startswith("-")] + list(extras)
        for a in candidatos:
            if a.startswith("/") or a.startswith("~"):
                return False, "caminho_absoluto_ou_home"
            partes = a.replace("\\", "/").split("/")
            if ".." in partes:
                return False, "traversal"
            alvo = os.path.join(real_root, a)
            if os.path.lexists(alvo):                # é um caminho real → precisa estar contido
                realp = os.path.realpath(alvo)
                try:
                    if os.path.commonpath([real_root, realp]) != real_root:
                        return False, "escape_boundary"
                except ValueError:
                    return False, "fora_boundary"
        return True, None

    # -- mecanismo de processo (process-group, timeout, cancelamento) ----------
    def _executar_processo(self, argv, cwd, timeout, cancel, env=None):
        """Roda o processo em NOVO process-group; timeout/cancel matam o GRUPO (sem órfãos).
        Lê stdout/stderr de forma BOUNDED. Retorna (rc, out, err, timed_out, cancelled,
        trunc_out, trunc_err)."""
        try:
            proc = subprocess.Popen(argv, cwd=cwd, shell=False, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    start_new_session=True)
        except FileNotFoundError:
            return 127, "", "binário ausente", False, False, False, False
        except OSError as exc:
            return 126, "", "falha ao iniciar: %s" % exc, False, False, False, False

        box_out: dict = {}
        box_err: dict = {}
        t_out = threading.Thread(target=self._drenar, args=(proc.stdout, MAX_STDOUT_BYTES, box_out),
                                 daemon=True)
        t_err = threading.Thread(target=self._drenar, args=(proc.stderr, MAX_STDERR_BYTES, box_err),
                                 daemon=True)
        t_out.start(); t_err.start()

        timed_out = False
        cancelled = False
        deadline = time.monotonic() + timeout
        while True:
            if proc.poll() is not None:
                break
            if cancel is not None and cancel.cancelado:
                cancelled = True
                self._matar_grupo(proc)
                break
            if time.monotonic() >= deadline:
                timed_out = True
                self._matar_grupo(proc)
                break
            time.sleep(0.02)

        # Garante reaping do processo e do grupo (idempotente) — sem descendentes órfãos.
        try:
            proc.wait(timeout=_GRACE_KILL)
        except subprocess.TimeoutExpired:
            self._matar_grupo(proc)
            try:
                proc.wait(timeout=_GRACE_KILL)
            except subprocess.TimeoutExpired:
                pass
        t_out.join(timeout=_GRACE_KILL); t_err.join(timeout=_GRACE_KILL)

        rc = proc.returncode
        out = (box_out.get("data") or b"").decode("utf-8", "replace")
        err = (box_err.get("data") or b"").decode("utf-8", "replace")
        return (rc, out, err, timed_out, cancelled,
                bool(box_out.get("trunc")), bool(box_err.get("trunc")))

    @staticmethod
    def _drenar(stream, cap, box) -> None:
        """Lê um stream até EOF, guardando no máximo `cap` bytes (resto é contado como truncado)."""
        data = bytearray()
        trunc = False
        try:
            while True:
                chunk = stream.read(4096)
                if not chunk:
                    break
                if len(data) < cap:
                    data.extend(chunk[:cap - len(data)])
                if len(data) >= cap and len(chunk) > 0:
                    trunc = trunc or (len(data) >= cap)
        except (OSError, ValueError):
            pass
        finally:
            try:
                stream.close()
            except OSError:
                pass
        box["data"] = bytes(data)
        box["trunc"] = trunc

    @staticmethod
    def _matar_grupo(proc) -> None:
        """Mata o PROCESS-GROUP do filho (inclui descendentes). Idempotente e best-effort."""
        try:
            pgid = os.getpgid(proc.pid)
        except (ProcessLookupError, OSError):
            return
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(pgid, sig)
            except (ProcessLookupError, OSError):
                return
            # breve espera entre TERM e KILL
            for _ in range(10):
                if proc.poll() is not None:
                    return
                time.sleep(0.02)


# ===========================================================================
# Tradução de INTENÇÃO → argv READ-ONLY seguro (NUNCA texto do usuário ao shell).
# ===========================================================================
import re as _re

_TOKEN_ARQ = r"([\w.\-/]+\.\w{1,8})"       # nome de arquivo seguro (sem espaço, sem '..' aqui)
_TOKEN_DIR = r"([\w.\-/]{1,60})"


def _seguro_token(tok: str) -> bool:
    if not tok or tok.startswith("/") or tok.startswith("~"):
        return False
    return ".." not in tok.replace("\\", "/").split("/")


def traduzir_intencao(texto: str):
    """Mapeia uma intenção NATURAL de leitura para um `argv` read-only FIXO (sem interpolar texto
    livre no comando). Retorna `argv` (lista) ou None. Só emite comandos da allowlist do executor;
    qualquer caminho/extensão é um token validado. Não cobre comandos determinísticos que já
    têm caminho próprio — é um complemento, não um substituto."""
    if not texto:
        return None
    I = _re.IGNORECASE
    # status do Git (read-only) — capta tokens do texto ORIGINAL (preserva caixa de caminhos).
    if _re.search(r"\bgit\b", texto, I) and _re.search(r"\bstatus\b", texto, I):
        return ["git", "status", "--porcelain", "--branch"]
    # primeiras/últimas linhas de um arquivo
    cue_ht = r"(primeir\w+|últim\w+|ultim\w+|\bhead\b|\btail\b)"
    m = _re.search(cue_ht + r".{0,40}?" + _TOKEN_ARQ, texto, I)
    if not m:   # arquivos sem extensão conhecidos (README, Makefile, …)
        m = _re.search(cue_ht + r".{0,40}?\b(README|Makefile|Dockerfile|LICENSE|CHANGELOG|"
                       r"CONTRIBUTING)\b", texto, I)
    if m and _seguro_token(m.group(2)):
        prog = "tail" if _re.search(r"últim|ultim|tail", m.group(1), I) else "head"
        return [prog, "-n", "20", m.group(2)]
    # procurar arquivos por extensão/linguagem (opcionalmente num diretório)
    m = _re.search(r"(procur\w+|encontr\w+|ache|buscar?|list\w+|lista\w*|mostr\w+)\b.{0,40}?"
                   r"\barquivos?\b.{0,20}?"
                   r"(python|\.py|javascript|\.js|typescript|\.ts|html|css|markdown|\.md|json)\b",
                   texto, I)
    if m:
        ext = {"python": "*.py", ".py": "*.py", "javascript": "*.js", ".js": "*.js",
               "typescript": "*.ts", ".ts": "*.ts", "html": "*.html", "css": "*.css",
               "markdown": "*.md", ".md": "*.md", "json": "*.json"}[m.group(2).lower()]
        md = _re.search(r"\b(?:em|dentro d[eo]|pasta|diret[óo]rio)\s+" + _TOKEN_DIR, texto, I)
        alvo = md.group(1).rstrip("./,;:") if md else None       # tira pontuação final
        # ignora palavras genéricas (o projeto inteiro = raiz '.') e tokens inseguros
        if (not alvo or not _seguro_token(alvo)
                or alvo.lower() in ("projeto", "projetos", "diretorio", "diretório", "pasta",
                                    "repo", "repositorio", "repositório", "aqui")):
            alvo = "."
        return ["find", alvo, "-type", "f", "-name", ext]
    return None
