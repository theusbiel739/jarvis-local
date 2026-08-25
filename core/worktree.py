"""Isolamento por tarefa via `git worktree` (Sprint 10 — Estágio 1).

Cria uma cópia de trabalho ISOLADA a partir de um ref autorizado, num diretório temporário.
Patches e testes acontecem SÓ dentro do worktree; a working tree e o branch do repositório de
origem NÃO são alterados. Descartável (rollback = remover o worktree). stdlib + Git.

Segurança do Estágio 1: nada aqui grava no repositório REAL do Jarvis — o Code Agent usa esta
sandbox (worktree de um repo sintético/de teste) para propor/aplicar/testar. `subprocess` é
injetável para testes determinísticos.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile


class WorktreeError(Exception):
    """Falha ao criar/operar/descartar um worktree."""


class Worktree:
    """Worktree Git efêmero. Use como context manager (descarta ao sair) ou manualmente
    (`criar()` / `descartar()`). Todos os comandos rodam com cwd = diretório do worktree."""

    def __init__(self, repo_root: str, ref: str = "HEAD", runner=subprocess.run) -> None:
        self.repo_root = os.path.realpath(repo_root)
        self.ref = ref
        self._runner = runner
        self.path = None
        self._parent = None

    # -- ciclo de vida ----------------------------------------------------
    def _git(self, args, cwd=None, check=True):
        cmd = ["git", "-C", cwd or self.repo_root] + list(args)
        r = self._runner(cmd, capture_output=True, text=True)
        rc = getattr(r, "returncode", 1)
        if check and rc != 0:
            raise WorktreeError(f"git {' '.join(args)} falhou (rc={rc}): "
                                f"{(getattr(r, 'stderr', '') or '').strip()}")
        return r

    def criar(self) -> "Worktree":
        self._parent = tempfile.mkdtemp(prefix="jarvis-wt-")
        self.path = os.path.join(self._parent, "wt")
        # cria um worktree DETACHED do ref (não mexe no branch de origem).
        self._git(["worktree", "add", "--detach", self.path, self.ref])
        return self

    def descartar(self) -> None:
        """Remove o worktree e o diretório temporário. Idempotente e best-effort."""
        try:
            if self.path and os.path.isdir(self.path):
                self._git(["worktree", "remove", "--force", self.path], check=False)
        except Exception:   # noqa: BLE001 — descarte nunca deve levantar
            pass
        try:
            self._git(["worktree", "prune"], check=False)
        except Exception:   # noqa: BLE001
            pass
        if self._parent and os.path.isdir(self._parent):
            shutil.rmtree(self._parent, ignore_errors=True)
        self.path = None
        self._parent = None

    def __enter__(self):
        return self.criar()

    def __exit__(self, *exc):
        self.descartar()
        return False

    # -- operações DENTRO do worktree ------------------------------------
    def caminho_de(self, rel: str) -> str:
        return os.path.join(self.path, rel)

    def escrever(self, rel: str, conteudo: str) -> None:
        """Escreve um arquivo DENTRO do worktree (cria dirs). Uso restrito ao sandbox."""
        alvo = self.caminho_de(rel)
        os.makedirs(os.path.dirname(alvo) or self.path, exist_ok=True)
        with open(alvo, "w", encoding="utf-8") as fh:
            fh.write(conteudo)

    def ler(self, rel: str) -> str:
        with open(self.caminho_de(rel), "r", encoding="utf-8") as fh:
            return fh.read()

    def rodar(self, argv, check: bool = False):
        """Executa um comando com cwd = worktree. Devolve (rc, stdout, stderr)."""
        r = self._runner(list(argv), cwd=self.path, capture_output=True, text=True)
        rc = getattr(r, "returncode", 1)
        if check and rc != 0:
            raise WorktreeError(f"comando falhou (rc={rc})")
        return rc, (getattr(r, "stdout", "") or ""), (getattr(r, "stderr", "") or "")

    def git_diff(self) -> str:
        r = self._git(["diff"], cwd=self.path, check=False)
        return getattr(r, "stdout", "") or ""

    def git_status_limpo(self) -> bool:
        r = self._git(["status", "--porcelain"], cwd=self.path, check=False)
        return not (getattr(r, "stdout", "") or "").strip()


def snapshot_repo(repo_root: str, runner=subprocess.run) -> dict:
    """Assinatura do estado de um repo (HEAD + status) — para provar que o repo REAL não mudou."""
    def _g(args):
        r = runner(["git", "-C", repo_root] + args, capture_output=True, text=True)
        return (getattr(r, "stdout", "") or "").strip()
    return {"head": _g(["rev-parse", "HEAD"]), "status": _g(["status", "--porcelain"])}
