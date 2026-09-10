"""Jarvis Developer — Fase 5 (PATCH PROPOSAL / DIFF PREVIEW SEGURO).

Transforma um `ChangePlan` (Fase 4) + transformações DETERMINÍSTICAS em uma `PatchProposal`:
o diff unificado EXATO de como a mudança ficaria, calculado EM MEMÓRIA a partir do conteúdo
REAL dos arquivos do workspace autorizado. NÃO é executor.

Proibições absolutas desta fase (mesmo se o usuário pedir "aplique/edite/commit/push"):
  - não escreve arquivo, não aplica patch (`git apply`/`patch`), não cria worktree;
  - não executa comando/subprocess/testes/código do projeto, não usa rede/secrets;
  - não faz Git mutável/commit/push; não fabrica ApprovalProof nem PolicyDecision.

Fluxo: INVESTIGAR → PLANEJAR → PROPOR PATCH → PARA. Saída = PROPOSTA, nunca EXECUÇÃO.

Reutiliza (sem herdar mutação): `planning.ChangePlan`/operações/capabilities/plan_signature,
`developer_contract.CAPABILITY_MATRIX`, boundary `workspace.ProjectIdentity.politica()`,
`codebase._hash_streaming`, `audit`. Diff via `difflib.unified_diff` (stdlib). Deliberadamente
NÃO reutiliza `code_agent`/`worktree` (trilha mutável: escrita/sandbox/subprocess).
"""
from __future__ import annotations

import difflib
import hashlib
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

from .audit import AuditTrail, NEGADO, PERMITIDO, redigir
from .codebase import CodebaseIndex, _hash_streaming
from .developer_contract import CAPABILITY_MATRIX
from .investigation import CONF_ALTA, CONF_BAIXA, CONF_MEDIA, InvestigationReport
from .planning import (ADD_FILE, ADD_TEST, CAPABILITY_POR_OPERACAO, ChangePlan, DELETE_FILE,
                       MODIFY_FILE, MODIFY_TEST, REV_PARCIAL, REV_REVERSIVEL, UPDATE_DOC)
from .workspace import ProjectIdentity, WorkspaceError

PATCH_PHASE = "5"

# -- Limites explícitos -------------------------------------------------------
MAX_PATCH_FILES = 10
MAX_OPERATIONS = 10
MAX_DIFF_CHARS = 20_000
MAX_PROPOSED_CONTENT_BYTES = 200_000

# -- Status do arquivo/proposta ----------------------------------------------
FS_READY = "ready"
FS_STALE = "stale"
FS_UNAVAILABLE = "unavailable"
FS_NEEDS = "needs_more_investigation"
FS_DENIED = "denied_boundary"
FS_LIMIT = "limit_reached"

PATCH_READY = "READY_FOR_REVIEW"
PATCH_NEEDS = "NEEDS_MORE_INVESTIGATION"
PATCH_STALE = "STALE"
PATCH_UNAVAILABLE = "UNAVAILABLE"
PATCH_LIMIT = "LIMIT_REACHED"
PATCH_DENIED = "DENIED_BOUNDARY"


class PatchProposalError(WorkspaceError):
    """Falha fail-closed do gerador de proposta de patch (herda WorkspaceError)."""


def _id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:12]


# ===========================================================================
# Transformações DETERMINÍSTICAS (entrada). Sem LLM: o alvo é evidência estrutural.
# ===========================================================================
@dataclass(frozen=True)
class SubstituirTexto:
    """MODIFY_FILE: troca literal de `de` por `para` no conteúdo REAL. Se `de` não existir,
    a proposta é NEEDS_MORE (nunca inventa)."""
    target: str
    de: str
    para: str
    max_ocorrencias: int = 0     # 0 = todas


@dataclass(frozen=True)
class NovoArquivo:
    """ADD_FILE/ADD_TEST: só permitido se DECLARADO no ChangePlan (target existente no plano)."""
    target: str
    conteudo: str


@dataclass(frozen=True)
class RemoverArquivo:
    """DELETE_FILE: alto risco, rollback não garantido; representado, nunca executado."""
    target: str


# ===========================================================================
# Modelo de proposta
# ===========================================================================
@dataclass(frozen=True)
class PatchFileProposal:
    caminho_rel: str
    operation: str
    source_sha256: Optional[str]
    source_exists: bool
    proposed_content_hash: Optional[str]
    diff: str
    evidence: tuple
    confidence: str
    risco: str
    capability_futura: str
    reversibilidade: str
    status: str                  # FS_*
    warnings: tuple = ()

    def to_dict(self) -> dict:
        return {"caminho_rel": self.caminho_rel, "operation": self.operation,
                "source_sha256": self.source_sha256, "source_exists": self.source_exists,
                "proposed_content_hash": self.proposed_content_hash, "diff": self.diff,
                "evidence": list(self.evidence), "confidence": self.confidence,
                "risco": self.risco, "capability_futura": self.capability_futura,
                "reversibilidade": self.reversibilidade, "status": self.status,
                "warnings": list(self.warnings)}


@dataclass(frozen=True)
class PatchProposal:
    proposal_id: str
    plan_id: str
    project_id: str
    timestamp: float
    objetivo: str
    status: str                  # PATCH_*
    freshness: str
    confidence: str
    files: tuple                 # PatchFileProposal
    evidence: tuple
    assumptions: tuple
    risks: dict
    validation_plan: tuple
    rollback: tuple
    capabilities_required: tuple
    warnings: tuple
    limitations: tuple
    provenance: dict
    source_hashes: dict          # caminho_rel -> sha256 lido no momento da proposta
    plan_signature: str

    def ready(self) -> bool:
        return self.status == PATCH_READY

    def proposal_signature(self) -> str:
        """Determinística: muda com arquivo/source_hash/operação/diff(conteúdo proposto)/
        capability/plan_signature. Exclui UUID/timestamp (voláteis)."""
        corpo = {
            "project_id": self.project_id, "plan_signature": self.plan_signature,
            "files": sorted([[f.caminho_rel, f.operation, f.source_sha256 or "",
                              f.proposed_content_hash or "", f.capability_futura]
                             for f in self.files]),
            "capabilities": sorted(self.capabilities_required),
        }
        raw = json.dumps(corpo, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def verificar_frescor(self, identidade: ProjectIdentity) -> dict:
        """TOCTOU futuro: recompara os source_hashes com o disco. Um patch só pode ser aplicado
        (fase futura) se continuar 'atual'."""
        pol = identidade.politica()
        estado = {}
        for rel, sha in self.source_hashes.items():
            alvo = pol.resolver_leitura(rel)
            if alvo is None or not os.path.isfile(alvo) or os.path.islink(alvo):
                estado[rel] = "indisponivel"
                continue
            try:
                estado[rel] = "atual" if _hash_streaming(alvo) == sha else "stale"
            except OSError:
                estado[rel] = "indisponivel"
        return estado

    def to_dict(self) -> dict:
        return {
            "proposal_id": self.proposal_id, "plan_id": self.plan_id,
            "project_id": self.project_id, "timestamp": self.timestamp,
            "objetivo": self.objetivo, "status": self.status, "freshness": self.freshness,
            "confidence": self.confidence, "files": [f.to_dict() for f in self.files],
            "evidence": list(self.evidence), "assumptions": list(self.assumptions),
            "risks": self.risks, "validation_plan": list(self.validation_plan),
            "rollback": list(self.rollback),
            "capabilities_required": list(self.capabilities_required),
            "warnings": list(self.warnings), "limitations": list(self.limitations),
            "provenance": self.provenance, "source_hashes": self.source_hashes,
            "plan_signature": self.plan_signature,
            "proposal_signature": self.proposal_signature()}

    def render(self) -> str:
        L = ["PATCH PROPOSAL — PROPOSTA, NÃO APLICADA (nenhum arquivo modificado)",
             "proposal_id=%s status=%s freshness=%s confiança=%s" % (
                 self.proposal_id, self.status, self.freshness, self.confidence),
             "objetivo: %s" % self.objetivo,
             "capabilities FUTURAS necessárias: %s (NENHUMA concedida)"
             % ", ".join(self.capabilities_required or ["(nenhuma)"])]
        for f in self.files:
            L.append("")
            L.append("Arquivo: %s" % f.caminho_rel)
            L.append("Operação: %s | status: %s | risco: %s | cap futura: %s | %s" % (
                f.operation, f.status, f.risco, f.capability_futura, f.reversibilidade))
            L.append("Source SHA-256: %s" % (f.source_sha256 or "(novo/inexistente)"))
            if f.diff:
                L.append("Diff:")
                L.append(f.diff.rstrip("\n"))
            if f.warnings:
                L.append("Avisos: " + "; ".join(f.warnings))
        if self.warnings:
            L.append("")
            L.append("WARNINGS: " + "; ".join(self.warnings))
        L.append("")
        L.append("PROPOSTA — NÃO APLICADA. Execução/aprovação NÃO disponíveis nesta fase.")
        return "\n".join(L)


# ===========================================================================
# Leitura real (bounded, read-only)
# ===========================================================================
def _ler_conteudo(identidade: ProjectIdentity, rel: str):
    """Retorna (existe, symlink, source_sha256, texto|None, limite_excedido, aviso)."""
    pol = identidade.politica()
    alvo = pol.resolver_leitura(rel)
    if alvo is None:
        return None                                   # boundary DENY
    if os.path.islink(alvo):
        return (False, True, None, None, False, "symlink não seguido")
    if not os.path.isfile(alvo):
        return (False, False, None, None, False, "arquivo inexistente")
    try:
        tam = os.path.getsize(alvo)
        sha = _hash_streaming(alvo)
        if tam > MAX_PROPOSED_CONTENT_BYTES:
            return (True, False, sha, None, True, "arquivo excede MAX_PROPOSED_CONTENT_BYTES")
        with open(alvo, "rb") as fh:
            bruto = fh.read(MAX_PROPOSED_CONTENT_BYTES + 1)
        if b"\x00" in bruto[:8192]:
            return (True, False, sha, None, False, "arquivo binário")
        try:
            return (True, False, sha, bruto.decode("utf-8"), False, "")
        except UnicodeDecodeError:
            return (True, False, sha, None, False, "encoding inválido (não utf-8)")
    except OSError as exc:
        return (True, False, None, None, False, "ilegível: %s" % redigir(str(exc)))


def _unified(rel: str, antigo: str, novo: str) -> str:
    diff = difflib.unified_diff(antigo.splitlines(keepends=True), novo.splitlines(keepends=True),
                                fromfile="a/" + rel, tofile="b/" + rel)
    return "".join(diff)


def _esperado(plan: ChangePlan, hashes_esperados, rel: str):
    if hashes_esperados and rel in hashes_esperados:
        return hashes_esperados[rel]
    return plan.file_hashes.get(rel)


def _op_meta(tipo: str):
    cap = CAPABILITY_POR_OPERACAO.get(tipo, CAPABILITY_POR_OPERACAO[MODIFY_FILE])
    risco = CAPABILITY_MATRIX[cap].risco
    rev = REV_PARCIAL if tipo == DELETE_FILE else REV_REVERSIVEL
    return cap, risco, rev


# ===========================================================================
# Geração da proposta (read-only, determinística, fail-closed)
# ===========================================================================
def propor_patch(identidade: ProjectIdentity, index: CodebaseIndex,
                 report: InvestigationReport, change_plan: ChangePlan, transformacoes, *,
                 objetivo: str = "", hashes_esperados: Optional[dict] = None,
                 clock=time.time, audit: Optional[AuditTrail] = None) -> PatchProposal:
    """Gera uma PatchProposal (diff real em memória). Somente leitura; nunca aplica/executa."""
    if not (index.project_id == identidade.project_id == report.project_id
            == change_plan.project_id):
        _audit(audit, identidade.project_id, "denied", NEGADO, "entrada_de_outro_projeto")
        raise PatchProposalError("índice/investigação/plano não pertencem ao projeto autorizado")

    ts = clock()
    _audit(audit, identidade.project_id, "start", PERMITIDO, None)
    transformacoes = list(transformacoes)[:MAX_OPERATIONS]
    novos_declarados = {op.target for op in change_plan.operacoes
                        if op.tipo in (ADD_FILE, ADD_TEST)}
    files, source_hashes, warnings = [], {}, []
    if len(list(transformacoes)) > MAX_PATCH_FILES:
        warnings.append("transformações excedem MAX_PATCH_FILES; extras ignoradas")

    for t in transformacoes[:MAX_PATCH_FILES]:
        rel = getattr(t, "target", None)
        if not rel:
            continue
        # ADD_FILE / ADD_TEST
        if isinstance(t, NovoArquivo):
            if rel not in novos_declarados:
                files.append(_pf(rel, ADD_FILE, None, False, None, "", FS_NEEDS,
                                 ("ADD_FILE não declarado no ChangePlan — não proposto",)))
                continue
            lido = _ler_conteudo(identidade, rel)
            if lido is None:
                files.append(_pf(rel, ADD_FILE, None, False, None, "", FS_DENIED,
                                 ("fora do boundary autorizado",)))
                continue
            existe = lido[0]
            if existe:
                files.append(_pf(rel, ADD_FILE, lido[2], True, None, "", FS_NEEDS,
                                 ("arquivo já existe; ADD_FILE inválido",)))
                continue
            tipo = ADD_TEST if any(op.target == rel and op.tipo == ADD_TEST
                                   for op in change_plan.operacoes) else ADD_FILE
            proposto = t.conteudo
            ph = hashlib.sha256(proposto.encode("utf-8")).hexdigest()
            diff = _unified(rel, "", proposto)
            st, av = _limite_diff(diff)
            files.append(_pf(rel, tipo, None, False, ph, diff if st == FS_READY else "",
                             st, av, evid=("plano declara %s" % tipo,)))
            continue
        # DELETE_FILE
        if isinstance(t, RemoverArquivo):
            lido = _ler_conteudo(identidade, rel)
            if lido is None:
                files.append(_pf(rel, DELETE_FILE, None, False, None, "", FS_DENIED,
                                 ("fora do boundary autorizado",)))
                continue
            existe, _sl, sha, texto = lido[0], lido[1], lido[2], lido[3]
            if not existe or texto is None:
                files.append(_pf(rel, DELETE_FILE, sha, existe, None, "", FS_UNAVAILABLE,
                                 (lido[5] or "conteúdo indisponível",)))
                continue
            source_hashes[rel] = sha
            esp = _esperado(change_plan, hashes_esperados, rel)
            if esp is not None and esp != sha:
                files.append(_pf(rel, DELETE_FILE, sha, True, None, "", FS_STALE,
                                 ("hash difere do plano (TOCTOU)",)))
                continue
            diff = _unified(rel, texto, "")
            st, av = _limite_diff(diff)
            files.append(_pf(rel, DELETE_FILE, sha, True, hashlib.sha256(b"").hexdigest(),
                             diff if st == FS_READY else "", st,
                             av + ("remoção: alto risco; rollback NÃO garantido",),
                             risco="alto", rev=REV_PARCIAL))
            continue
        # MODIFY_FILE (SubstituirTexto)
        if isinstance(t, SubstituirTexto):
            lido = _ler_conteudo(identidade, rel)
            if lido is None:
                files.append(_pf(rel, MODIFY_FILE, None, False, None, "", FS_DENIED,
                                 ("fora do boundary autorizado",)))
                continue
            existe, _sl, sha, texto, limite, aviso = lido
            if not existe or texto is None:
                files.append(_pf(rel, MODIFY_FILE, sha, existe, None, "",
                                 FS_LIMIT if limite else FS_UNAVAILABLE,
                                 (aviso or "conteúdo indisponível; não inventado",)))
                continue
            source_hashes[rel] = sha
            esp = _esperado(change_plan, hashes_esperados, rel)
            if esp is not None and esp != sha:
                files.append(_pf(rel, MODIFY_FILE, sha, True, None, "", FS_STALE,
                                 ("hash atual difere do plano (TOCTOU) — não é atual",)))
                continue
            if t.de == "" or t.de not in texto:
                files.append(_pf(rel, MODIFY_FILE, sha, True, None, "", FS_NEEDS,
                                 ("texto-alvo não encontrado no arquivo real — não inventado",)))
                continue
            proposto = texto.replace(t.de, t.para,
                                     t.max_ocorrencias if t.max_ocorrencias > 0 else -1)
            ph = hashlib.sha256(proposto.encode("utf-8")).hexdigest()
            diff = _unified(rel, texto, proposto)
            st, av = _limite_diff(diff)
            cobertura = () if _esperado(change_plan, hashes_esperados, rel) is not None else \
                ("arquivo não coberto pelos hashes do plano (não indexado como código)",)
            files.append(_pf(rel, MODIFY_FILE, sha, True, ph, diff if st == FS_READY else "",
                             st, av + cobertura, evid=("substituição literal deterministica",)))
            continue
        warnings.append("transformação de tipo desconhecido ignorada")

    index_label = _fresh_label(index.verificar_frescor(identidade))
    if index_label not in ("CURRENT", "UNKNOWN"):
        warnings.append("índice de código %s no momento da proposta" % index_label)

    status = _status_geral(files)
    fresh_label = _patch_freshness(files, index_label)   # freshness dos ALVOS, não do índice
    confidence = _confianca(change_plan, files, status)
    proposal = PatchProposal(
        proposal_id=_id("patch-"), plan_id=change_plan.plan_id,
        project_id=identidade.project_id, timestamp=ts,
        objetivo=(objetivo or change_plan.objetivo), status=status, freshness=fresh_label,
        confidence=confidence, files=tuple(files),
        evidence=change_plan.evidencias_usadas[:20], assumptions=change_plan.assumptions,
        risks={"total": _risco_total(files), "por_arquivo":
               [(f.caminho_rel, f.risco) for f in files],
               "nota": "capabilities independentes: write≠network/install/publish/secrets; "
                       "git.commit≠git.push. Nenhuma concedida."},
        validation_plan=tuple(v.to_dict() for v in change_plan.validacoes),
        rollback=tuple(r.to_dict() for r in change_plan.rollback),
        capabilities_required=tuple(sorted({f.capability_futura for f in files
                                            if f.status == FS_READY})),
        warnings=tuple(warnings),
        limitations=("proposta somente leitura; nenhuma aplicação/execução/aprovação",
                     "diff em memória (difflib); nada gravado",
                     "conteúdo só do arquivo REAL; nada inventado"),
        provenance={"plan_signature": change_plan.assinatura(),
                    "index_indexado_em": index.indexado_em,
                    "report_pergunta": report.pergunta, "capability": "workspace.read"},
        source_hashes=dict(sorted(source_hashes.items())),
        plan_signature=change_plan.assinatura())
    _audit(audit, identidade.project_id, "complete", PERMITIDO, None)
    return proposal


def _pf(rel, op, sha, existe, ph, diff, status, warnings=(), evid=(), risco=None, rev=None):
    cap, risco_padrao, rev_padrao = _op_meta(op)
    return PatchFileProposal(
        caminho_rel=rel, operation=op, source_sha256=sha, source_exists=existe,
        proposed_content_hash=ph, diff=diff, evidence=tuple(evid),
        confidence=CONF_ALTA if status == FS_READY else CONF_BAIXA,
        risco=risco or risco_padrao, capability_futura=cap,
        reversibilidade=rev or rev_padrao, status=status, warnings=tuple(warnings))


def _limite_diff(diff: str):
    if len(diff) > MAX_DIFF_CHARS:
        return FS_LIMIT, ("diff excede MAX_DIFF_CHARS (%d) — não READY" % MAX_DIFF_CHARS,)
    return FS_READY, ()


def _status_geral(files) -> str:
    """Status derivado dos ARQUIVOS-alvo (não do índice de código). Precedência fail-closed."""
    if not files:
        return PATCH_NEEDS
    st = {f.status for f in files}
    if FS_DENIED in st:
        return PATCH_DENIED
    if FS_STALE in st:
        return PATCH_STALE
    if FS_LIMIT in st:
        return PATCH_LIMIT
    if FS_UNAVAILABLE in st:
        return PATCH_UNAVAILABLE
    if FS_NEEDS in st:
        return PATCH_NEEDS
    return PATCH_READY if st == {FS_READY} else PATCH_NEEDS


def _patch_freshness(files, index_label: str) -> str:
    if any(f.status == FS_STALE for f in files):
        return "STALE"
    return "CURRENT" if any(f.status == FS_READY for f in files) else index_label


def _risco_total(files) -> str:
    from .contract import NIVEIS_RISCO
    idx = max((NIVEIS_RISCO.index(f.risco) for f in files), default=0)
    return NIVEIS_RISCO[idx]


def _fresh_label(estado: dict) -> str:
    if not estado:
        return "UNKNOWN"
    v = set(estado.values())
    if "indisponivel" in v:
        return "PARTIAL"
    if "stale" in v:
        return "STALE"
    return "CURRENT"


def _confianca(plan, files, status) -> str:
    if status != PATCH_READY:
        return CONF_BAIXA
    return plan.confianca if plan.confianca in (CONF_ALTA, CONF_MEDIA, CONF_BAIXA) else CONF_MEDIA


def _audit(audit, project_id, op, decision, error) -> None:
    if audit is None:
        return
    audit.registrar(correlation_id=project_id, task_id=project_id, actor="developer_patch",
                    intent="developer.patch." + op, capability="workspace.read", risk="baixo",
                    decision=decision, status="sucesso" if decision == PERMITIDO else "erro",
                    error=(redigir(error) if error else None))
