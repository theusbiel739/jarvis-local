"""Políticas do Code Agent (Sprint 10 — Estágio 1 READ-ONLY).

Duas políticas determinísticas e FAIL-CLOSED, no mesmo espírito do allowlist das Skills
(Sprint 7) e reusando a decisão de aprovação da Sprint 3 (`core.policy`):

  - `PathPolicy` — contenção REAL de paths (não textual): `realpath` + `commonpath`,
    bloqueio de `..` e de symlink escape; allowlists SEPARADAS de leitura e escrita; o que
    não estiver explicitamente autorizado é NEGADO.
  - classificador de COMANDOS — rotula um comando em classes fixas; só READ_ONLY/TEST/
    WRITE_SANDBOX podem executar automaticamente no Estágio 1; DESTRUCTIVE/NETWORK/INSTALL
    exigem Approval; VCS_PUBLISH/DEPLOY NUNCA executam automaticamente (mesmo com aprovação);
    UNKNOWN é fail-closed.

Sem I/O de rede, sem dependência externa. Python 3.9 / stdlib.
"""
from __future__ import annotations

import fnmatch
import os
import shlex
from dataclasses import dataclass, field

from . import policy as _policy


class PathPolicyError(ValueError):
    """Violação de contrato da política de paths."""


# ---------------------------------------------------------------------------
# PathPolicy — allowlist com contenção real (realpath + commonpath).
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PathPolicy:
    """Allowlist de paths CONTIDA numa raiz. `root` é a fronteira absoluta; nenhum acesso
    resolve para fora dela (symlink/`..`/absoluto). `read_globs`/`write_globs` são padrões
    (fnmatch) sobre o caminho RELATIVO à raiz. Fail-closed: fora do allowlist → negado."""

    root: str
    read_globs: tuple = ()
    write_globs: tuple = ()

    def __post_init__(self) -> None:
        if not self.root or not isinstance(self.root, str):
            raise PathPolicyError("root é obrigatório")
        object.__setattr__(self, "root", os.path.realpath(self.root))
        object.__setattr__(self, "read_globs", tuple(self.read_globs))
        object.__setattr__(self, "write_globs", tuple(self.write_globs))

    def _resolver_contido(self, path: str):
        """Resolve `path` (relativo à raiz ou absoluto) para um realpath CONTIDO na raiz.
        Devolve (abs_real, rel) ou None se escapar (symlink/`..`/fora)."""
        if path is None or path == "":
            return None
        base = self.root
        alvo = os.path.realpath(os.path.join(base, path))
        try:
            comum = os.path.commonpath([base, alvo])
        except ValueError:                       # drives/roots diferentes
            return None
        if comum != base:
            return None                          # escapou da raiz → NEGADO
        rel = os.path.relpath(alvo, base)
        if rel == "." or rel.startswith(".."):
            return None
        return alvo, rel

    def _casa(self, rel: str, globs: tuple) -> bool:
        return any(fnmatch.fnmatch(rel, g) for g in globs)

    def resolver_leitura(self, path: str):
        """Caminho absoluto real se LEITURA permitida (contido + na allowlist read); senão None."""
        r = self._resolver_contido(path)
        if r is None:
            return None
        alvo, rel = r
        return alvo if self._casa(rel, self.read_globs) else None

    def resolver_escrita(self, path: str):
        """Caminho absoluto real se ESCRITA permitida (contido + na allowlist write); senão None."""
        r = self._resolver_contido(path)
        if r is None:
            return None
        alvo, rel = r
        return alvo if self._casa(rel, self.write_globs) else None

    def pode_ler(self, path: str) -> bool:
        return self.resolver_leitura(path) is not None

    def pode_escrever(self, path: str) -> bool:
        return self.resolver_escrita(path) is not None


# ---------------------------------------------------------------------------
# Classificador de comandos.
# ---------------------------------------------------------------------------
READ_ONLY = "READ_ONLY"
TEST = "TEST"
WRITE_SANDBOX = "WRITE_SANDBOX"
DESTRUCTIVE = "DESTRUCTIVE"
NETWORK = "NETWORK"
INSTALL = "INSTALL"
VCS_PUBLISH = "VCS_PUBLISH"
DEPLOY = "DEPLOY"
UNKNOWN = "UNKNOWN"

# Classes que só podem rodar automaticamente no Estágio 1.
_AUTO = frozenset({READ_ONLY, TEST, WRITE_SANDBOX})
# Classes que exigem Approval (mas podem, com aprovação, ser liberadas no futuro).
_APROVACAO = frozenset({DESTRUCTIVE, NETWORK, INSTALL})
# Classes que NUNCA executam automaticamente nesta Sprint (mesmo com aprovação).
_NUNCA_AUTOMATICO = frozenset({VCS_PUBLISH, DEPLOY})

_BIN_READ_ONLY = frozenset({"cat", "ls", "head", "tail", "grep", "egrep", "rg", "find",
                            "wc", "diff", "stat", "file", "pwd", "echo", "sed", "awk", "cut"})
_BIN_INSTALL = frozenset({"pip", "pip3", "npm", "yarn", "pnpm", "brew", "apt", "apt-get",
                          "gem", "poetry", "pipenv", "conda"})
_BIN_NETWORK = frozenset({"curl", "wget", "ssh", "scp", "nc", "ncat", "ping", "telnet",
                          "rsync", "http", "httpie"})
_BIN_DESTRUCTIVE = frozenset({"rm", "rmdir", "shred", "dd", "mkfs", "truncate"})
_BIN_DEPLOY = frozenset({"docker", "kubectl", "fly", "heroku", "vercel", "netlify", "scp"})
# git subcomandos por classe.
_GIT_READ = frozenset({"status", "diff", "log", "show", "rev-parse", "cat-file", "ls-files",
                       "blame", "branch", "describe"})
_GIT_NETWORK = frozenset({"fetch", "pull", "clone", "remote", "ls-remote", "submodule"})
_GIT_PUBLISH = frozenset({"push", "commit", "tag", "merge", "rebase", "cherry-pick",
                          "am", "format-patch"})
_GIT_DESTRUCTIVE = frozenset({"reset", "clean", "gc", "prune", "reflog"})
# python -m … de teste; e app/build.py alvos.
_TESTE_MODULOS = ("unittest", "pytest")
_BUILD_TARGETS_DEPLOY = frozenset({"build", "ship", "all", "install", "relink"})


def _argv(cmd) -> list:
    if isinstance(cmd, (list, tuple)):
        return [str(x) for x in cmd]
    try:
        return shlex.split(str(cmd or ""))
    except ValueError:
        return str(cmd or "").split()


def classificar_comando(cmd) -> str:
    """Rótulo determinístico de um comando. Allowlist-first; desconhecido → UNKNOWN (fail-closed)."""
    argv = _argv(cmd)
    if not argv:
        return UNKNOWN
    # Redirecionamento/pipe/encadeamento → potencial escrita/efeito não isolável → UNKNOWN.
    if any(tok in (">", ">>", "|", "&&", ";", "&", "<") for tok in argv):
        return UNKNOWN
    bin0 = os.path.basename(argv[0])
    resto = argv[1:]

    if bin0 == "git":
        sub = resto[0] if resto else ""
        if sub in _GIT_PUBLISH:
            return VCS_PUBLISH
        if sub in _GIT_DESTRUCTIVE:
            return DESTRUCTIVE
        if sub in _GIT_NETWORK:
            return NETWORK
        if sub in _GIT_READ or (sub == "worktree" and (len(resto) < 2 or resto[1] == "list")):
            return READ_ONLY
        if sub in ("apply", "checkout", "restore", "worktree"):
            return WRITE_SANDBOX      # aplicar patch / criar worktree (só no sandbox)
        return UNKNOWN
    if bin0 in _BIN_DESTRUCTIVE:
        return DESTRUCTIVE
    if bin0 in _BIN_NETWORK:
        return NETWORK
    if bin0 in _BIN_INSTALL:
        return INSTALL
    if bin0 in _BIN_DEPLOY:
        return DEPLOY
    if bin0 in _BIN_READ_ONLY:
        return READ_ONLY
    if bin0 in ("python", "python3"):
        if "-m" in resto:
            mod = resto[resto.index("-m") + 1] if resto.index("-m") + 1 < len(resto) else ""
            if mod in _TESTE_MODULOS:
                return TEST
            if mod in _BIN_INSTALL:            # python -m pip install …
                return INSTALL
        # app/build.py <target>
        alvo = resto[-1] if resto else ""
        if any(a.endswith("build.py") for a in resto):
            if "test" in resto:
                return TEST
            if alvo in _BUILD_TARGETS_DEPLOY:
                return DEPLOY
        return UNKNOWN
    if bin0 in ("mkdir", "touch", "cp"):
        return WRITE_SANDBOX
    return UNKNOWN


@dataclass(frozen=True)
class DecisaoComando:
    classe: str
    permitido_auto: bool          # pode executar automaticamente no Estágio 1
    requer_aprovacao: bool        # precisa passar pelo Approval Gate
    nunca_automatico: bool        # VCS_PUBLISH/DEPLOY: nunca auto nesta Sprint
    risco: str                    # baixo/alto (reusa a matriz da Sprint 3)
    motivo: str

    def to_dict(self) -> dict:
        return {"classe": self.classe, "permitido_auto": self.permitido_auto,
                "requer_aprovacao": self.requer_aprovacao,
                "nunca_automatico": self.nunca_automatico, "risco": self.risco,
                "motivo": self.motivo}


def decidir_comando(cmd) -> DecisaoComando:
    """Decisão FAIL-CLOSED sobre um comando, reusando `core.policy.exige_aprovacao`."""
    classe = classificar_comando(cmd)
    nunca = classe in _NUNCA_AUTOMATICO
    risco = "baixo" if classe in _AUTO else "alto"     # tudo que não é auto é tratado como risco
    requer_aprovacao = _policy.exige_aprovacao(risco) and not nunca  # nunca-auto não é "aprovável" aqui
    permitido_auto = (classe in _AUTO) and not nunca
    if nunca:
        motivo = f"{classe}: nunca executa automaticamente nesta Sprint (requer ação humana)"
    elif classe == UNKNOWN:
        motivo = "comando desconhecido — negado (fail-closed)"
    elif requer_aprovacao:
        motivo = f"{classe}: exige aprovação humana antes de executar"
    else:
        motivo = f"{classe}: permitido automaticamente"
    return DecisaoComando(classe, permitido_auto, requer_aprovacao, nunca, risco, motivo)
