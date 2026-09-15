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


# ---------------------------------------------------------------------------
# Política ESTRITA de somente-leitura por programa/subcomando/opção (hardening do terminal).
# ---------------------------------------------------------------------------
# `classificar_comando` rotula por BINÁRIO (e, no git, por SUBCOMANDO): é necessário, mas não
# suficiente — `git branch -D`, `git diff --output=/x`, `rg --pre=sh` e `find -fprint0` são
# classificados READ_ONLY e mesmo assim escrevem ou executam. Esta política decide pela forma
# COMPLETA do argv: cada programa tem uma allowlist explícita de opções e de tipos de valor; opção
# ausente da allowlist → negada (fail-closed). Não depende do tradutor a montante, do texto do
# usuário nem de a implementação instalada (BSD/GNU) conhecer ou não uma opção. Pura, sem I/O.
# Caminhos que chegam por VALOR de opção (ex.: `find -newer X`, pathspec após `--`) são devolvidos
# para o boundary de execução aplicar a mesma contenção dos posicionais.

import re as _re

_NUM = _re.compile(r"^[+-]?\d+[kKmMgGbB]?$")
_INT = _re.compile(r"^\d+$")
_LISTA = _re.compile(r"^[\d,\-]+$")
_TAMANHO_FIND = _re.compile(r"^[+-]?\d+[ckbwMG]?$")
_TEMPO_FIND = _re.compile(r"^[+-]?\d+$")
_PERM_FIND = _re.compile(r"^[-/+]?[0-7]{3,4}$")


def _valor_ok(tipo, valor: str) -> bool:
    if isinstance(tipo, frozenset):
        return valor in tipo
    if tipo == "num":
        return bool(_NUM.match(valor))
    if tipo == "int":
        return bool(_INT.match(valor))
    if tipo == "lista":
        return bool(_LISTA.match(valor))
    if tipo in ("texto", "caminho"):
        return valor != ""
    return False                                  # tipo desconhecido → fail-closed


@dataclass(frozen=True)
class _Spec:
    curtas: str = ""                  # flags curtas SEM valor (agrupáveis: `-la`)
    longas: frozenset = frozenset()   # flags longas SEM valor (forma exata)
    valor: dict = field(default_factory=dict)   # opção COM valor → tipo
    posicionais: bool = True          # aceita operandos (sempre sujeitos à contenção de caminho)
    numerica: bool = False            # aceita `-<n>` (ex.: `git log -1`)
    sem_dois_pontos: bool = False     # operando com ':' negado (pathspec mágico / rev:path do git)


_E_COR = frozenset({"never", "auto", "always"})

_PROGRAMAS = {
    "pwd": _Spec(curtas="LP", posicionais=False),
    "ls": _Spec(curtas="aAlhRtrS1dFpi"),
    "cat": _Spec(curtas="nbsv"),
    "head": _Spec(curtas="qv", valor={"-n": "num", "-c": "num"}),
    "tail": _Spec(curtas="qv", valor={"-n": "num", "-c": "num"}),        # sem -f/-F/--follow
    "wc": _Spec(curtas="lwcmL"),
    "stat": _Spec(),
    "file": _Spec(curtas="bi", longas=frozenset({"--brief", "--mime", "--mime-type"})),
    "diff": _Spec(curtas="uqNwbBiya", valor={"-U": "int", "--unified": "int"},
                  longas=frozenset({"--brief", "--ignore-case", "--text"})),
    "cut": _Spec(curtas="sn", valor={"-d": "texto", "-f": "lista", "-c": "lista",
                                     "-b": "lista"}),
    "grep": _Spec(curtas="ivnclLrhHowxEFsq",
                  valor={"-e": "texto", "-m": "int", "-A": "int", "-B": "int", "-C": "int",
                         "--include": "texto", "--exclude": "texto", "--exclude-dir": "texto",
                         "--color": _E_COR}),
    "rg": _Spec(curtas="iSsvnNclwxFuH",
                longas=frozenset({"--files", "--hidden", "--no-ignore", "--json", "--count",
                                  "--files-with-matches"}),
                valor={"-e": "texto", "-g": "texto", "--glob": "texto", "-t": "texto",
                       "--type": "texto", "-T": "texto", "--type-not": "texto", "-m": "int",
                       "-A": "int", "-B": "int", "-C": "int", "-d": "int",
                       "--max-depth": "int", "--color": _E_COR}),
}
_PROGRAMAS["egrep"] = _PROGRAMAS["grep"]

# git: SÓ estes subcomandos, e SÓ nestas formas. `branch` apenas lista (sem operandos).
_GIT = {
    "status": _Spec(curtas="sb", longas=frozenset({"--porcelain", "--branch", "--short",
                                                   "--long"}),
                    valor={"--porcelain": frozenset({"v1", "v2"}),
                           "--untracked-files": frozenset({"no", "normal", "all"}),
                           "-u": frozenset({"no", "normal", "all"})},
                    sem_dois_pontos=True),
    "rev-parse": _Spec(curtas="q", longas=frozenset({"--is-inside-work-tree", "--abbrev-ref",
                                                     "--short", "--verify", "--quiet",
                                                     "--show-toplevel", "--git-dir"}),
                       sem_dois_pontos=True),
    "log": _Spec(longas=frozenset({"--oneline", "--decorate", "--no-merges", "--reverse",
                                   "--name-only", "--name-status", "--stat", "--no-color"}),
                 valor={"-n": "int", "--max-count": "int", "--pretty": "texto",
                        "--format": "texto", "--since": "texto", "--until": "texto",
                        "--author": "texto", "--grep": "texto"},
                 numerica=True, sem_dois_pontos=True),
    "diff": _Spec(longas=frozenset({"--stat", "--name-only", "--name-status", "--cached",
                                    "--staged", "--numstat", "--shortstat", "--no-color",
                                    "--quiet", "--exit-code"}),
                  valor={"-U": "int", "--unified": "int"}, sem_dois_pontos=True),
    "show": _Spec(curtas="s", longas=frozenset({"--stat", "--name-only", "--name-status",
                                                "--oneline", "--no-patch", "--no-color"}),
                  valor={"--pretty": "texto", "--format": "texto"}, sem_dois_pontos=True),
    "ls-files": _Spec(curtas="cmodt", longas=frozenset({"--cached", "--modified", "--others",
                                                        "--deleted", "--exclude-standard"}),
                      sem_dois_pontos=True),
    "branch": _Spec(curtas="arv", longas=frozenset({"--list", "--show-current", "--all",
                                                    "--remotes", "--verbose", "--no-color"}),
                    posicionais=False),
}
# Subcomandos git que geram diff: o boundary injeta `--no-ext-diff --no-textconv` para que um
# driver externo/textconv configurado no repositório não rode programa secundário.
GIT_SUBCOMANDOS_COM_DIFF = frozenset({"diff", "log", "show"})

# find: expressão restrita a primárias de SELEÇÃO. Sem ação/escrita/execução, portável BSD+GNU.
_FIND_SEM_ARG = frozenset({"-print", "-print0", "-prune", "-empty", "-true", "-false", "-not",
                           "!", "-a", "-and", "-o", "-or", "-depth", "-xdev", "-mount"})
_FIND_COM_ARG = {"-name": "texto", "-iname": "texto", "-path": "texto", "-ipath": "texto",
                 "-type": frozenset("bcdpfls"), "-maxdepth": "int", "-mindepth": "int",
                 "-size": "tamanho", "-mtime": "tempo", "-atime": "tempo", "-ctime": "tempo",
                 "-mmin": "tempo", "-amin": "tempo", "-cmin": "tempo", "-newer": "caminho",
                 "-perm": "perm", "-user": "texto", "-group": "texto", "-links": "int"}


@dataclass(frozen=True)
class DecisaoSomenteLeitura:
    ok: bool
    motivo: str = ""
    caminhos: tuple = ()     # valores de opção / operandos pós-`--` que DEVEM passar pela contenção


def _neg(motivo) -> DecisaoSomenteLeitura:
    return DecisaoSomenteLeitura(False, motivo)


def _validar_opcoes(nome: str, spec: _Spec, args: list) -> DecisaoSomenteLeitura:
    caminhos = []
    i = 0
    while i < len(args):
        tok = args[i]
        if tok == "--":
            if not spec.sem_dois_pontos:          # só o git usa `--` (pathspecs)
                return _neg("separador_nao_permitido:%s" % nome)
            for resto in args[i + 1:]:
                if ":" in resto:
                    return _neg("pathspec_magico:%s" % nome)
                caminhos.append(resto)
            break
        if tok.startswith("--"):
            chave, igual, valor = tok.partition("=")
            if igual:
                tipo = spec.valor.get(chave)
                if tipo is None or not _valor_ok(tipo, valor):
                    return _neg("opcao_nao_permitida:%s:%s" % (nome, chave))
                if tipo == "caminho":
                    caminhos.append(valor)
            elif tok not in spec.longas:          # longa com valor só na forma `--x=v`
                return _neg("opcao_nao_permitida:%s:%s" % (nome, tok))
            i += 1
            continue
        if tok.startswith("-"):
            if spec.numerica and _INT.match(tok[1:]):
                i += 1
                continue
            if len(tok) < 2:
                return _neg("opcao_nao_permitida:%s:-" % nome)   # `-` = stdin
            j = 1
            while j < len(tok):
                op = "-" + tok[j]
                if op in spec.valor:
                    valor = tok[j + 1:]
                    if not valor:
                        if i + 1 >= len(args):
                            return _neg("opcao_sem_valor:%s:%s" % (nome, op))
                        i += 1
                        valor = args[i]
                    tipo = spec.valor[op]
                    if not _valor_ok(tipo, valor):
                        return _neg("valor_invalido:%s:%s" % (nome, op))
                    if tipo == "caminho":
                        caminhos.append(valor)
                    break
                if tok[j] not in spec.curtas:
                    return _neg("opcao_nao_permitida:%s:%s" % (nome, op))
                j += 1
            i += 1
            continue
        if not spec.posicionais:
            return _neg("operando_nao_permitido:%s" % nome)
        if spec.sem_dois_pontos and ":" in tok:
            return _neg("pathspec_magico:%s" % nome)
        i += 1
    return DecisaoSomenteLeitura(True, caminhos=tuple(caminhos))


def _validar_find(args: list) -> DecisaoSomenteLeitura:
    i = 0
    if args and args[0] == "-P":                  # único modo global: NUNCA seguir symlinks
        i = 1
    inicio = i
    while i < len(args) and not (args[i].startswith("-") or args[i] in ("!", "(", ")")):
        i += 1
    if i == inicio:
        return _neg("find_sem_caminho")           # BSD exige; GNU assumiria '.': explícito
    caminhos = []
    while i < len(args):
        tok = args[i]
        if tok in _FIND_SEM_ARG:
            i += 1
            continue
        tipo = _FIND_COM_ARG.get(tok)
        if tipo is None:
            return _neg("find_primaria_nao_permitida:%s" % tok)
        if i + 1 >= len(args):
            return _neg("find_primaria_sem_valor:%s" % tok)
        valor = args[i + 1]
        if tipo == "tamanho":
            ok = bool(_TAMANHO_FIND.match(valor))
        elif tipo == "tempo":
            ok = bool(_TEMPO_FIND.match(valor))
        elif tipo == "perm":
            ok = bool(_PERM_FIND.match(valor))
        else:
            ok = _valor_ok(tipo, valor)
        if not ok:
            return _neg("find_valor_invalido:%s" % tok)
        if tipo == "caminho":
            caminhos.append(valor)
        i += 2
    return DecisaoSomenteLeitura(True, caminhos=tuple(caminhos))


def validar_somente_leitura(cmd) -> DecisaoSomenteLeitura:
    """Decide se o argv COMPLETO é inequivocamente somente leitura. Fail-closed: programa,
    subcomando, opção, valor ou forma fora da allowlist explícita → negado."""
    argv = _argv(cmd)
    if not argv:
        return _neg("argv_vazio")
    if classificar_comando(argv) != READ_ONLY:
        return _neg("classe_nao_read_only")
    if argv[0] != os.path.basename(argv[0]):
        return _neg("binario_com_caminho")
    nome, args = argv[0], argv[1:]
    if nome == "find":
        return _validar_find(args)
    if nome == "git":
        sub = args[0] if args else ""
        spec = _GIT.get(sub)
        if spec is None:
            return _neg("git_subcomando_nao_permitido:%s" % (sub or "-"))
        return _validar_opcoes("git " + sub, spec, args[1:])
    spec = _PROGRAMAS.get(nome)
    if spec is None:
        return _neg("programa_sem_politica:%s" % nome)
    return _validar_opcoes(nome, spec, args)


PROGRAMAS_SOMENTE_LEITURA = frozenset(_PROGRAMAS) | frozenset({"find", "git"})


def env_git_somente_leitura(base) -> dict:
    """Ambiente para qualquer execução git read-only: sem locks opcionais (o `git status` não
    reescreve o cache de stat do `.git/index`), sem fsmonitor configurado no repositório (programa
    secundário) e sem variáveis que redirecionem repositório/índice/diff externo."""
    env = dict(base or {})
    for chave in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_EXTERNAL_DIFF"):
        env.pop(chave, None)
    env.update({"GIT_OPTIONAL_LOCKS": "0", "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "core.fsmonitor", "GIT_CONFIG_VALUE_0": "false"})
    return env
