"""Code Agent assistido (Sprint 10 — Estágio 1 READ-ONLY). DEV-ONLY: não integra ao runtime
distribuído do `Jarvis.app` e não expõe endpoint/UI ao usuário final.

Fluxo: `inspect → plan → propose patch → (sandbox/worktree) → tests → diff/evidências → review`.
No Estágio 1 o repositório REAL nunca é escrito: leitura só de paths allowlisted; patches são
DIFFS propostos (não aplicados no real); escrita só dentro de um worktree/sandbox.

Reuso (sem duplicar): Specialist SDK (`SpecialistBase`/`SpecialistResult`); `code_policy`
(allowlist de paths com contenção real + classificador de comandos, que reusa `core.policy`);
`worktree` (isolamento); Lease/Fencing da Sprint 9 (`orchestrator.LeaseManager`) para o lock por
arquivo; Approval Gate/`operational_events`/`AuditTrail` existentes. Sem segundo Supervisor/
Approval/registry/persistência.

Python 3.9 / stdlib.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
from dataclasses import dataclass
from typing import Optional

from . import code_policy as cp
from .audit import redigir
from .specialist_contract import (
    SpecialistBase, SpecialistRequest, SpecialistResult, Evidencia, Limite,
)

CODE_AGENT_CAPABILITY = "code_agent"

# Estados do resultado de código.
PROPOSED = "PROPOSED"
APPLIED_SANDBOX = "APPLIED_SANDBOX"
REJECTED = "REJECTED"
ROLLED_BACK = "ROLLED_BACK"

# Kinds de evento (auditáveis em operational_events).
EV_INSPECT = "code.inspect"
EV_PLAN = "code.plan"
EV_PATCH_PROPOSED = "code.patch_proposed"
EV_PATCH_APPLIED_SANDBOX = "code.patch_applied_sandbox"
EV_PATCH_DENIED = "code.patch_denied"
EV_COMMAND_DENIED = "code.command_denied"
EV_TEST = "code.test"
EV_ROLLBACK = "code.rollback"
EV_HUMAN_ACTION = "code.human_action_required"


@dataclass(frozen=True)
class PatchProposal:
    """Proposta de patch IMUTÁVEL: diff unificado + conteúdo novo. Identidade determinística
    por (path, diff). `aplicado` distingue proposta (real intocado) de aplicação em sandbox."""
    path: str
    diff: str
    conteudo_novo: str
    aplicado: bool = False

    @property
    def patch_id(self) -> str:
        return "patch-" + hashlib.sha256(
            (self.path + "\0" + self.diff).encode("utf-8")).hexdigest()[:12]

    def to_dict(self) -> dict:
        return {"patch_id": self.patch_id, "path": self.path, "diff": self.diff,
                "aplicado": self.aplicado}


class CodeAgent(SpecialistBase):
    """Especialista programador assistido (Estágio 1 read-only)."""

    capability = CODE_AGENT_CAPABILITY
    capabilities = ("code_agent.inspect", "code_agent.plan", "code_agent.propose_patch",
                    "code_agent.sandbox_apply", "code_agent.run_tests")

    def __init__(self, path_policy: cp.PathPolicy, store=None, auditoria=None,
                 lease_manager=None, actor: str = "code_agent") -> None:
        self.pp = path_policy
        self.store = store
        self.auditoria = auditoria
        self.leases = lease_manager        # orchestrator.LeaseManager (Sprint 9), opcional
        self.actor = actor

    # -- eventos / auditoria (reuso; nunca derruba a operação) -----------
    def _emit(self, kind: str, detalhe: dict = None) -> None:
        det = redigir(json.dumps(detalhe or {}, ensure_ascii=False, default=str))
        if self.store is not None:
            try:
                self.store.salvar_evento(request_id=None, solicitacao_id=None,
                                         modulo="code_agent", evento=kind, detalhe=det)
            except Exception:   # noqa: BLE001
                pass
        if self.auditoria is not None:
            try:
                self.auditoria.registrar(correlation_id="code", actor=self.actor, intent=kind,
                                         capability=self.capability, risk="baixo",
                                         decision="code", status="ok")
            except Exception:   # noqa: BLE001
                pass

    # -- inspect (read-only, allowlist) ----------------------------------
    def inspecionar(self, paths: list) -> dict:
        """Lê SÓ paths allowlisted (contenção real). Path fora do allowlist/escape → negado,
        sem levantar e sem vazar conteúdo."""
        arquivos, negados = {}, []
        for p in paths or []:
            alvo = self.pp.resolver_leitura(p)
            if alvo is None or not os.path.isfile(alvo):
                negados.append(p)
                self._emit(EV_COMMAND_DENIED, {"acao": "read", "path": p})
                continue
            try:
                with open(alvo, "r", encoding="utf-8", errors="replace") as fh:
                    arquivos[p] = fh.read()
            except OSError:
                negados.append(p)
        self._emit(EV_INSPECT, {"lidos": list(arquivos), "negados": negados})
        return {"arquivos": arquivos, "negados": negados}

    # -- plan -------------------------------------------------------------
    def planejar(self, objetivo: str, passos: list) -> dict:
        plano = {"objetivo": objetivo, "passos": list(passos or [])}
        self._emit(EV_PLAN, {"objetivo": objetivo, "n_passos": len(plano["passos"])})
        return plano

    # -- propose patch (NÃO aplica no real) ------------------------------
    def propor_patch(self, path: str, conteudo_novo: str) -> Optional[PatchProposal]:
        """Gera um diff unificado do arquivo allowlisted vs conteúdo novo, SEM aplicar no repo
        real. Requer leitura permitida; se o path não for gravável pela allowlist de escrita,
        recusa (não propõe patch para o que não poderia ser escrito nem no sandbox)."""
        if not self.pp.pode_escrever(path):
            self._emit(EV_PATCH_DENIED, {"path": path, "motivo": "fora_da_allowlist_escrita"})
            return None
        alvo = self.pp.resolver_leitura(path)
        atual = ""
        if alvo is not None and os.path.isfile(alvo):
            with open(alvo, "r", encoding="utf-8", errors="replace") as fh:
                atual = fh.read()
        diff = "".join(difflib.unified_diff(
            atual.splitlines(keepends=True), (conteudo_novo or "").splitlines(keepends=True),
            fromfile="a/" + path, tofile="b/" + path))
        prop = PatchProposal(path=path, diff=diff, conteudo_novo=conteudo_novo or "", aplicado=False)
        self._emit(EV_PATCH_PROPOSED, {"path": path, "patch_id": prop.patch_id})
        return prop

    # -- command policy (Approval / nunca-automático / fail-closed) ------
    def avaliar_comando(self, cmd) -> dict:
        d = cp.decidir_comando(cmd)
        if not d.permitido_auto:
            kind = EV_HUMAN_ACTION if d.nunca_automatico else EV_COMMAND_DENIED
            self._emit(kind, {"cmd": cmd, "classe": d.classe, "motivo": d.motivo})
        return d.to_dict()

    # -- sandbox apply (com Lease/Fencing da Sprint 9) -------------------
    def escrever_com_fencing(self, worktree, rel: str, conteudo: str,
                             resource_id: str, fencing_token: int) -> bool:
        """Escreve NO WORKTREE somente se o lease/token ainda é válido (write-fencing da Sprint 9).
        Token velho/expirado → rejeitado (não grava)."""
        if self.leases is not None and not self.leases.pode_escrever(resource_id, fencing_token):
            self._emit(EV_PATCH_DENIED, {"path": rel, "motivo": "fencing_rejeitado",
                                         "fencing_token": fencing_token})
            return False
        worktree.escrever(rel, conteudo)
        return True

    def aplicar_em_sandbox(self, worktree, prop: PatchProposal, task_id: str,
                           ttl: float = None) -> dict:
        """Aplica um patch SÓ no worktree, adquirindo o lease `file:<path>` (single-writer da
        Sprint 9). Recusa (sem escrever) se o arquivo estiver possuído por outra Task."""
        if not self.pp.pode_escrever(prop.path):
            self._emit(EV_PATCH_DENIED, {"path": prop.path, "motivo": "fora_da_allowlist_escrita"})
            return {"aplicado": False, "motivo": "fora_da_allowlist_escrita", "path": prop.path}
        rid = "file:" + prop.path
        lease = None
        if self.leases is not None:
            lease = self.leases.acquire(rid, task_id, ttl=ttl)
            if lease is None:
                self._emit(EV_PATCH_DENIED, {"path": prop.path, "motivo": "lease_ocupado",
                                             "resource_id": rid})
                return {"aplicado": False, "motivo": "lease_ocupado", "resource_id": rid}
        try:
            token = lease["fencing_token"] if lease else None
            if lease is not None and not self.escrever_com_fencing(
                    worktree, prop.path, prop.conteudo_novo, rid, token):
                return {"aplicado": False, "motivo": "fencing_rejeitado", "resource_id": rid}
            if lease is None:
                worktree.escrever(prop.path, prop.conteudo_novo)
        finally:
            if lease is not None:
                self.leases.release(lease)
        self._emit(EV_PATCH_APPLIED_SANDBOX, {"path": prop.path, "patch_id": prop.patch_id,
                                              "resource_id": rid})
        return {"aplicado": True, "path": prop.path, "resource_id": rid,
                "fencing_token": (lease["fencing_token"] if lease else None)}

    # -- tests (proporcionais; só no sandbox) ----------------------------
    def rodar_testes(self, worktree, cmd) -> dict:
        d = cp.decidir_comando(cmd)
        if d.classe != cp.TEST:
            self._emit(EV_COMMAND_DENIED, {"cmd": cmd, "classe": d.classe,
                                           "motivo": "nao_e_comando_de_teste"})
            return {"executado": False, "classe": d.classe, "motivo": "nao_e_comando_de_teste"}
        rc, out, err = worktree.rodar(cp._argv(cmd))
        self._emit(EV_TEST, {"cmd": cmd, "rc": rc})
        return {"executado": True, "rc": rc, "ok": rc == 0,
                "stdout_tail": (out or "")[-2000:], "stderr_tail": (err or "")[-2000:]}

    # -- rollback ---------------------------------------------------------
    def rollback(self, worktree, motivo: str = "falha") -> dict:
        try:
            worktree.descartar()
        finally:
            self._emit(EV_ROLLBACK, {"motivo": motivo})
        return {"rolled_back": True, "motivo": motivo}

    # -- relatório final (SpecialistResult) ------------------------------
    def relatorio(self, plano: dict, patches: list, testes: list, estado: str,
                  evidencias_extra: list = None, negados: list = None) -> SpecialistResult:
        evid = [Evidencia(fonte="patch:" + p["patch_id"], localizador=p["path"]) for p in patches]
        for e in (evidencias_extra or []):
            evid.append(Evidencia(fonte=str(e)))
        limites = [
            Limite("Estágio 1 READ-ONLY: o repositório real não é modificado"),
            Limite("commit/push/tag/deploy exigem ação humana (nunca automáticos)"),
            Limite("escrita ocorre apenas no worktree/sandbox e sob allowlist"),
        ]
        conteudo = {
            "tipo": "code_agent", "estado": estado, "plano": plano,
            "patches": patches, "testes": testes, "negados": list(negados or []),
        }
        return SpecialistResult.sucesso(conteudo, evidencias=evid, limites=limites,
                                        confianca="media", metadata={"stage": 1})

    # -- interface Specialist SDK (pipeline read-only a partir do request) --
    def executar(self, request: SpecialistRequest) -> SpecialistResult:
        """Pipeline READ-ONLY: inspeciona, planeja, propõe patches (diffs, sem aplicar no real)
        e classifica comandos (sem executar os não-automáticos). Não escreve no repo real."""
        ctx = request.contexto if isinstance(request.contexto, dict) else {}
        insp = self.inspecionar(ctx.get("inspecionar") or [])
        plano = self.planejar(request.texto_usuario or ctx.get("objetivo", ""),
                              ctx.get("passos") or [])
        patches = []
        for pp in ctx.get("propor") or []:
            prop = self.propor_patch(pp.get("path"), pp.get("conteudo_novo"))
            if prop is not None:
                patches.append(prop.to_dict())
        comandos = [dict(cp.decidir_comando(c).to_dict(), cmd=c) for c in (ctx.get("comandos") or [])]
        conteudo_extra = {"comandos_avaliados": comandos, "inspecionados": list(insp["arquivos"])}
        res = self.relatorio(plano, patches, [], PROPOSED, negados=insp["negados"])
        # anexa avaliação de comandos ao conteúdo (sem novo contrato)
        novo = dict(res.conteudo); novo.update(conteudo_extra)
        return SpecialistResult.sucesso(novo, evidencias=list(res.evidencias),
                                        limites=list(res.limites), confianca=res.confianca,
                                        metadata=dict(res.metadata))
