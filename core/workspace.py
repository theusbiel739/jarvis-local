"""Jarvis Developer / Autonomous Workspace — Fase 1 (WORKSPACE DE PROJETOS, SOMENTE LEITURA).

Permite REPRESENTAR e INSPECIONAR um projeto explicitamente autorizado sem NUNCA alterá-lo:
não escreve arquivos, não mexe no Git index/HEAD/branch/worktree, não instala nem executa
build/package manager, não usa rede. Abrir/inspecionar um projeto é evidência do MOMENTO.

Reusa contratos já aprovados (não cria sistema paralelo):
  - `code_policy.PathPolicy` — contenção real de paths (realpath + commonpath, anti-`..` e
    anti-symlink-escape), fail-closed. É a FRONTEIRA de cada projeto.
  - `code_policy.classificar_comando` — garante que SÓ git READ_ONLY seja executado.
  - `audit.AuditTrail`/`redigir` — negação é evento auditável, sem PII/segredos.
  - padrão de `worktree` — git via `subprocess.run(["git","-C",root,...])`, runner injetável.

Fora de escopo (Fase 2+): Project Memory, índice/RAG/embeddings, edição, patch, terminal
genérico, Git mutável, build, instalação, rede, interpretação semântica profunda.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from dataclasses import dataclass, field
from typing import Optional

from .audit import AuditTrail, NEGADO, PERMITIDO, redigir
from .code_policy import (READ_ONLY, PathPolicy, classificar_comando,
                          env_git_somente_leitura, validar_somente_leitura)

WORKSPACE_PHASE = "1"

# -- Limites de varredura (inventário LEVE; não é indexador da Fase 2) --------
MAX_DEPTH = 4                     # profundidade máxima da varredura rasa
MAX_FILES = 2000                  # teto de arquivos visitados por snapshot
MAX_INSTRUCTION_BYTES = 256 * 1024  # instrução acima disso é registrada, não carregada
GIT_TIMEOUT = 10                  # timeout (s) de cada comando git read-only
IGNORE_DIRS = frozenset({
    ".git", "node_modules", ".venv", "venv", "env", "dist", "build", "target",
    "coverage", ".mypy_cache", ".pytest_cache", "__pycache__", ".idea", ".gradle",
    ".next", ".cache", "out", ".tox", ".gettext", "site-packages",
})

# -- Marcadores de stack (evidência objetiva, no diretório raiz) --------------
STACK_MARKERS = {
    "python": ("pyproject.toml", "requirements.txt", "requirements-dev.txt",
               "setup.py", "setup.cfg", "Pipfile", "environment.yml"),
    "javascript/typescript": ("package.json", "tsconfig.json", "jsconfig.json",
                              "vite.config.js", "vite.config.ts", "vite.config.mjs",
                              "next.config.js", "next.config.mjs", "deno.json"),
    "java": ("pom.xml", "build.gradle", "build.gradle.kts", "gradlew",
             "settings.gradle", "settings.gradle.kts"),
}
STACK_MARKER_PREFIX = {"python": ("requirements",)}   # requirements*.txt etc.

# -- Nomes de instrução local relevantes (match por basename, case-insensitive) --
INSTRUCTION_NAMES = frozenset({
    "readme", "readme.md", "readme.rst", "readme.txt",
    "agents.md", "claude.md", "contributing", "contributing.md", "contributing.rst",
    "codeowners", ".cursorrules", "architecture.md", "makefile",
})
INSTRUCTION_PREFIX = ("readme", "contributing")

# -- Nomes candidatos a ponto de entrada, por dica de stack -------------------
ENTRYPOINT_NAMES = {
    "main.py": "python", "__main__.py": "python", "app.py": "python",
    "manage.py": "python", "wsgi.py": "python", "asgi.py": "python", "cli.py": "python",
    "index.js": "javascript/typescript", "index.ts": "javascript/typescript",
    "server.js": "javascript/typescript", "main.js": "javascript/typescript",
    "main.ts": "javascript/typescript",
    "Main.java": "java", "Application.java": "java",
}


class WorkspaceError(Exception):
    """Violação fail-closed do contrato de Workspace (fora do boundary, projeto inválido)."""


def _id_de_caminho(caminho_real: str) -> str:
    """project_id estável e determinístico a partir do caminho canônico (realpath).

    Projetos com nomes parecidos mas caminhos distintos (FinanceAI x FinanceAI-copy) recebem
    ids DIFERENTES; registrar o mesmo caminho de novo reproduz o MESMO id."""
    return "proj-" + hashlib.sha256(caminho_real.encode("utf-8")).hexdigest()[:16]


# ===========================================================================
# Identidade e registro
# ===========================================================================
@dataclass(frozen=True)
class ProjectIdentity:
    """Identidade imutável de um projeto autorizado. `caminho` é canônico (realpath)."""
    project_id: str
    nome: str
    caminho: str
    read_globs: tuple = ("*",)
    ignore_dirs: frozenset = IGNORE_DIRS
    metadados: dict = field(default_factory=dict)

    def politica(self) -> PathPolicy:
        """Fronteira de path deste projeto (allowlist de LEITURA contida na raiz)."""
        return PathPolicy(root=self.caminho, read_globs=self.read_globs, write_globs=())


class WorkspaceRegistry:
    """Registro EXPLÍCITO de projetos autorizados. Sem descoberta irrestrita de disco: um
    projeto só existe aqui se for registrado. Cada projeto é isolado por project_id."""

    def __init__(self, audit: Optional[AuditTrail] = None) -> None:
        self._por_id: dict = {}
        self._ativos: set = set()
        self.audit = audit if audit is not None else AuditTrail()

    def registrar(self, nome: str, caminho: str, *, read_globs=("*",),
                  metadados: Optional[dict] = None) -> ProjectIdentity:
        if not nome or not isinstance(nome, str):
            raise WorkspaceError("nome lógico é obrigatório")
        if not caminho or not isinstance(caminho, str):
            raise WorkspaceError("caminho é obrigatório")
        real = os.path.realpath(caminho)
        if not os.path.isdir(real):
            self._audit("register", real, NEGADO, "projeto_inexistente_ou_nao_diretorio")
            raise WorkspaceError("projeto inexistente ou não é diretório: %s" % redigir(real))
        identidade = ProjectIdentity(
            project_id=_id_de_caminho(real), nome=nome, caminho=real,
            read_globs=tuple(read_globs), metadados=dict(metadados or {}))
        # Isolamento: mesmo caminho reusa id; caminho distinto nunca colide.
        self._por_id[identidade.project_id] = identidade
        self._audit("register", real, PERMITIDO, None, task=identidade.project_id)
        return identidade

    def obter(self, project_id: str) -> ProjectIdentity:
        ident = self._por_id.get(project_id)
        if ident is None:
            raise WorkspaceError("project_id não registrado: %r" % project_id)
        return ident

    def por_nome(self, nome: str) -> tuple:
        return tuple(i for i in self._por_id.values() if i.nome == nome)

    def listar(self) -> tuple:
        return tuple(self._por_id.values())

    def abrir(self, project_id: str) -> ProjectIdentity:
        """Marca o projeto como ativo e devolve sua identidade. NÃO toca em nada no disco."""
        ident = self.obter(project_id)
        self._ativos.add(project_id)
        self._audit("open", ident.caminho, PERMITIDO, None, task=project_id)
        return ident

    def esta_ativo(self, project_id: str) -> bool:
        return project_id in self._ativos

    def _audit(self, op, caminho, decision, error, task=None) -> None:
        self.audit.registrar(
            correlation_id=task or "workspace", task_id=task,
            actor="developer_workspace", intent="developer.workspace." + op,
            capability="workspace.read", risk="baixo", decision=decision,
            status="sucesso" if decision == PERMITIDO else "erro", error=error)


# ===========================================================================
# Git — inspeção SOMENTE LEITURA
# ===========================================================================
@dataclass(frozen=True)
class GitSnapshot:
    is_repo: bool
    branch: Optional[str] = None
    head: Optional[str] = None
    detached: bool = False
    clean: Optional[bool] = None
    staged: tuple = ()
    unstaged: tuple = ()
    untracked: tuple = ()
    commit_subject: Optional[str] = None
    avisos: tuple = ()

    def to_dict(self) -> dict:
        return {"is_repo": self.is_repo, "branch": self.branch, "head": self.head,
                "detached": self.detached, "clean": self.clean,
                "staged": list(self.staged), "unstaged": list(self.unstaged),
                "untracked": list(self.untracked),
                "commit_subject": redigir(self.commit_subject), "avisos": list(self.avisos)}


class GitReader:
    """Executa APENAS git read-only, com cwd fixo na raiz do projeto, argv estruturado, sem
    shell, com timeout e captura limitada. Todo comando passa pelo classificador do
    `code_policy`: se não for READ_ONLY, é recusado (fail-closed). `runner` é injetável."""

    def __init__(self, root: str, runner=subprocess.run) -> None:
        self.root = os.path.realpath(root)
        self._runner = runner

    def _git(self, args):
        # Classifica o comando LÓGICO (`git <subcomando> ...`); `-C <root>` só fixa o cwd.
        if classificar_comando(["git"] + list(args)) != READ_ONLY:   # invariante: só leitura
            raise WorkspaceError("comando git não read-only recusado: %r" % (args,))
        # hardening: mesma política ESTRITA do terminal (subcomando + opções), não só a classe.
        if not validar_somente_leitura(["git"] + list(args)).ok:
            raise WorkspaceError("comando git fora da política somente-leitura: %r" % (args,))
        cmd = ["git", "-C", self.root] + list(args)
        try:
            r = self._runner(cmd, capture_output=True, text=True, timeout=GIT_TIMEOUT,
                             env=env_git_somente_leitura(os.environ))
        except FileNotFoundError:
            return 127, "", "git ausente"
        except subprocess.TimeoutExpired:
            return 124, "", "git timeout"
        rc = getattr(r, "returncode", 1)
        out = (getattr(r, "stdout", "") or "")[:65536]
        err = (getattr(r, "stderr", "") or "")[:4096]
        return rc, out, err

    def snapshot(self) -> GitSnapshot:
        avisos = []
        rc, out, _ = self._git(["rev-parse", "--is-inside-work-tree"])
        if rc != 0 or out.strip() != "true":
            return GitSnapshot(is_repo=False)
        rc_h, head, _ = self._git(["rev-parse", "HEAD"])
        head_val = head.strip() if rc_h == 0 and head.strip() else None
        if head_val is None:
            avisos.append("repositório sem commits (HEAD indefinido)")
        rc_b, abbrev, _ = self._git(["rev-parse", "--abbrev-ref", "HEAD"])
        abbrev = abbrev.strip() if rc_b == 0 else ""
        detached = (abbrev == "HEAD") or (head_val is None and abbrev == "HEAD")
        branch = None if (detached or not abbrev) else abbrev
        subject = None
        if head_val is not None:
            rc_s, subj, _ = self._git(["log", "-1", "--pretty=%s"])
            subject = subj.strip() if rc_s == 0 else None
        staged, unstaged, untracked = self._status()
        clean = not (staged or unstaged or untracked)
        return GitSnapshot(True, branch, head_val, detached, clean,
                           tuple(staged), tuple(unstaged), tuple(untracked), subject,
                           tuple(avisos))

    def _status(self):
        rc, out, _ = self._git(["status", "--porcelain"])
        staged, unstaged, untracked = [], [], []
        if rc != 0:
            return staged, unstaged, untracked
        for linha in out.splitlines():
            if len(linha) < 3:
                continue
            x, y, resto = linha[0], linha[1], linha[3:]
            caminho = resto.split(" -> ")[-1].strip() if " -> " in resto else resto.strip()
            if linha[:2] == "??":
                untracked.append(caminho)
                continue
            if x not in " ?":
                staged.append(caminho)
            if y not in " ?":
                unstaged.append(caminho)
        return staged, unstaged, untracked


# ===========================================================================
# Stack, instruções, pontos de entrada (varredura rasa e contida)
# ===========================================================================
@dataclass(frozen=True)
class StackEvidence:
    tecnologia: str
    evidencias: tuple

    def to_dict(self) -> dict:
        return {"tecnologia": self.tecnologia, "evidencias": list(self.evidencias)}


@dataclass(frozen=True)
class LocalInstruction:
    caminho_rel: str
    tamanho: int
    carregavel: bool          # False quando excede MAX_INSTRUCTION_BYTES (não é carregado)

    def to_dict(self) -> dict:
        return {"caminho_rel": self.caminho_rel, "tamanho": self.tamanho,
                "carregavel": self.carregavel}


def _detectar_stack(root: str) -> list:
    """Detecção heurística e explicável por marcadores no diretório RAIZ. Multi-stack."""
    try:
        entradas = {e.name for e in os.scandir(root) if not e.is_symlink()}
    except OSError:
        return []
    achados = []
    for tec, marcadores in STACK_MARKERS.items():
        evid = sorted(n for n in entradas if n in marcadores)
        for pref in STACK_MARKER_PREFIX.get(tec, ()):
            evid += sorted(n for n in entradas
                           if n.lower().startswith(pref) and n.lower().endswith(".txt")
                           and n not in evid)
        if evid:
            achados.append(StackEvidence(tec, tuple(dict.fromkeys(evid))))
    return achados


def _eh_instrucao(nome: str) -> bool:
    n = nome.lower()
    return n in INSTRUCTION_NAMES or any(n.startswith(p) for p in INSTRUCTION_PREFIX)


def _varrer(identidade: ProjectIdentity):
    """Varredura rasa e contida: coleta instruções e pontos de entrada respeitando limites
    (profundidade, nº de arquivos, ignore_dirs, sem seguir symlinks). Retorna
    (instrucoes, entrypoints, avisos, truncado)."""
    root = identidade.caminho
    politica = identidade.politica()
    ignore = identidade.ignore_dirs
    instrucoes, entrypoints, avisos = [], [], []
    visitados = 0
    truncado = False
    pilha = [(root, 0)]
    while pilha:
        atual, prof = pilha.pop()
        try:
            entradas = list(os.scandir(atual))
        except OSError as exc:
            avisos.append("diretório inacessível: %s" % redigir(str(exc)))
            continue
        for e in entradas:
            if visitados >= MAX_FILES:
                truncado = True
                break
            try:
                if e.is_symlink():                       # nunca segue symlink (anti-escape)
                    continue
                if e.is_dir():
                    if e.name not in ignore and prof < MAX_DEPTH:
                        pilha.append((e.path, prof + 1))
                    continue
                if not e.is_file():
                    continue
            except OSError:
                continue
            visitados += 1
            rel = os.path.relpath(e.path, root)
            if politica.resolver_leitura(rel) is None:    # defesa: precisa estar contido
                continue
            nome = e.name
            if _eh_instrucao(nome):
                try:
                    tam = e.stat(follow_symlinks=False).st_size
                except OSError:
                    tam = -1
                instrucoes.append(LocalInstruction(rel, tam, 0 <= tam <= MAX_INSTRUCTION_BYTES))
            if nome in ENTRYPOINT_NAMES:
                entrypoints.append({"caminho_rel": rel, "stack": ENTRYPOINT_NAMES[nome]})
        if truncado:
            avisos.append("varredura truncada em %d arquivos (limite MAX_FILES)" % MAX_FILES)
            break
    _entrypoints_package_json(root, politica, entrypoints)
    instrucoes.sort(key=lambda i: i.caminho_rel)
    entrypoints.sort(key=lambda d: d["caminho_rel"])
    return instrucoes, entrypoints, avisos, truncado


def _entrypoints_package_json(root: str, politica: PathPolicy, entrypoints: list) -> None:
    """Lê `main`/`bin` de um package.json na raiz (JSON, sem executar nada)."""
    alvo = politica.resolver_leitura("package.json")
    if alvo is None or not os.path.isfile(alvo):
        return
    try:
        if os.path.getsize(alvo) > MAX_INSTRUCTION_BYTES:
            return
        with open(alvo, "r", encoding="utf-8") as fh:
            dados = json.load(fh)
    except (OSError, ValueError):
        return
    for chave in ("main", "bin"):
        val = dados.get(chave) if isinstance(dados, dict) else None
        if isinstance(val, str):
            entrypoints.append({"caminho_rel": val, "stack": "javascript/typescript",
                                "origem": "package.json:%s" % chave})
        elif isinstance(val, dict):
            for v in val.values():
                if isinstance(v, str):
                    entrypoints.append({"caminho_rel": v, "stack": "javascript/typescript",
                                        "origem": "package.json:%s" % chave})


# ===========================================================================
# Snapshot — evidência somente-leitura do momento
# ===========================================================================
@dataclass(frozen=True)
class ProjectSnapshot:
    project_id: str
    nome: str
    caminho: str
    timestamp: float
    existe: bool
    acessivel: bool
    stack: tuple = ()
    git: Optional[GitSnapshot] = None
    instrucoes: tuple = ()
    entrypoints: tuple = ()
    avisos: tuple = ()
    proveniencia: dict = field(default_factory=dict)

    def desatualizado(self, agora: float, ttl_seg: float) -> bool:
        """True se o snapshot for mais velho que `ttl_seg` — um snapshot NÃO se renova
        sozinho; apresentá-lo como estado atual exige checar seu frescor."""
        return (agora - self.timestamp) > ttl_seg

    def to_dict(self) -> dict:
        return {
            "project_id": self.project_id, "nome": self.nome,
            "caminho": redigir(self.caminho), "timestamp": self.timestamp,
            "existe": self.existe, "acessivel": self.acessivel,
            "stack": [s.to_dict() for s in self.stack],
            "git": self.git.to_dict() if self.git else None,
            "instrucoes": [i.to_dict() for i in self.instrucoes],
            "entrypoints": list(self.entrypoints), "avisos": list(self.avisos),
            "proveniencia": dict(self.proveniencia),
        }


def snapshot(identidade: ProjectIdentity, *, clock=time.time,
             git_runner=subprocess.run, audit: Optional[AuditTrail] = None) -> ProjectSnapshot:
    """Captura SOMENTE LEITURA do estado atual do projeto. Nunca escreve, nunca muta Git."""
    ts = clock()
    caminho = identidade.caminho
    avisos = []
    existe = os.path.exists(caminho)
    acessivel = existe and os.path.isdir(caminho) and os.access(caminho, os.R_OK)
    proveniencia = {}
    if not acessivel:
        avisos.append("projeto inexistente ou inacessível no momento do snapshot")
        _audit_snapshot(audit, identidade, NEGADO, "inacessivel")
        return ProjectSnapshot(identidade.project_id, identidade.nome, caminho, ts,
                               existe, False, avisos=tuple(avisos),
                               proveniencia={"acessibilidade": "filesystem (os.access)"})
    stack = tuple(_detectar_stack(caminho))
    proveniencia["stack"] = "marcadores objetivos no diretório raiz"
    git = GitReader(caminho, runner=git_runner).snapshot()
    proveniencia["git"] = "git read-only (rev-parse/status/log), sem rede, sem mutação"
    instrucoes, entrypoints, warn, _trunc = _varrer(identidade)
    avisos.extend(warn)
    proveniencia["instrucoes"] = "varredura rasa e contida do workspace autorizado"
    proveniencia["entrypoints"] = "heurística de nomes + package.json (sem execução)"
    _audit_snapshot(audit, identidade, PERMITIDO, None)
    return ProjectSnapshot(
        identidade.project_id, identidade.nome, caminho, ts, True, True,
        stack=stack, git=git, instrucoes=tuple(instrucoes),
        entrypoints=tuple(entrypoints), avisos=tuple(avisos), proveniencia=proveniencia)


def _audit_snapshot(audit, identidade, decision, error) -> None:
    if audit is None:
        return
    audit.registrar(correlation_id=identidade.project_id, task_id=identidade.project_id,
                    actor="developer_workspace", intent="developer.workspace.snapshot",
                    capability="workspace.read", risk="baixo", decision=decision,
                    status="sucesso" if decision == PERMITIDO else "erro", error=error)


# ===========================================================================
# "Onde paramos?" — SÓ evidência observável, sem inventar histórico
# ===========================================================================
def resumo_onde_paramos(snap: ProjectSnapshot) -> str:
    """Distingue ESTADO ATUAL OBSERVÁVEL de HISTÓRICO/INFERÊNCIA. Nesta fase NÃO há Project
    Memory: a próxima tarefa não é afirmada por inferência fraca."""
    iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(snap.timestamp))
    linhas = ["ESTADO ATUAL OBSERVÁVEL (snapshot %s):" % iso,
              "- Projeto: %s (%s)" % (snap.nome, snap.project_id)]
    if not snap.acessivel:
        linhas.append("- Caminho inacessível no momento do snapshot; sem evidência de estado.")
        linhas.append("")
        linhas.append("HISTÓRICO / INFERÊNCIA:")
        linhas.append("- Sem Project Memory nesta fase e sem evidência atual: nada a afirmar.")
        return "\n".join(linhas)
    linhas.append("- Caminho: %s (acessível)" % snap.caminho)
    g = snap.git
    if g and g.is_repo:
        if g.detached:
            onde = "HEAD destacado em %s" % (g.head or "?")
        else:
            onde = "branch %s, HEAD %s" % (g.branch or "?", (g.head or "?")[:12])
        estado = "limpa" if g.clean else (
            "suja (staged=%d, unstaged=%d, untracked=%d)"
            % (len(g.staged), len(g.unstaged), len(g.untracked)))
        linhas.append("- Git: %s; working tree %s." % (onde, estado))
        if g.commit_subject:
            linhas.append("- Commit atual: %r" % g.commit_subject)
    else:
        linhas.append("- Git: sem repositório detectado.")
    if snap.stack:
        linhas.append("- Stack: %s." % ", ".join(s.tecnologia for s in snap.stack))
    else:
        linhas.append("- Stack: não detectada por evidência objetiva.")
    if snap.instrucoes:
        linhas.append("- Instruções locais: %s."
                      % ", ".join(i.caminho_rel for i in snap.instrucoes))
    else:
        linhas.append("- Instruções locais: nenhuma detectada.")
    linhas.append("")
    linhas.append("HISTÓRICO / INFERÊNCIA:")
    linhas.append("- Não há Project Memory nesta fase. Não há evidência suficiente para "
                  "afirmar qual era a próxima tarefa; o acima é apenas o estado observado agora.")
    return "\n".join(linhas)
