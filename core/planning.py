"""Jarvis Developer / Autonomous Workspace — Fase 4 (CHANGE PLANNING / PATCH PROPOSAL).

A partir de `ProjectIdentity` (F1) + `CodebaseIndex` (F2) + `InvestigationReport` (F3), produz
um `ChangePlan` — uma PROPOSTA estruturada de mudança. Termina em PROPOR; NÃO entra em
APROVAR/EXECUTAR. Não modifica arquivo, não aplica patch, não executa comando/terminal, não
roda build/testes de projeto, não instala, não faz Git mutável/commit/push/deploy, não lê
secrets e não ativa nenhuma capability mutável. A saída é plano/evidência, nunca ação.

Reutiliza (sem duplicar nem herdar mutação):
  - `developer_contract`: CAPABILITY_MATRIX/CapabilitySpec/constantes de capability, NIVEIS_RISCO
    e o padrão de assinatura (sha256 de JSON canônico). Commit≠push e write≠network/install/…
    vêm da matriz da Fase 0.
  - `investigation.InvestigationReport` (findings/evidências/freshness/confiança) como entrada.
  - `codebase.CodebaseIndex` (freshness + sha256 por arquivo) para TOCTOU.
  - `workspace.ProjectIdentity` (boundary/PathPolicy da Fase 1).
  - `audit.AuditTrail`/`redigir`.

NOTA: o `code_agent` (Sprint 10) propõe E aplica patches em worktree/sandbox e roda testes;
é outra trilha. A Fase 4 NÃO o reutiliza para não herdar escrita/execução.

Fora de escopo (Fase 5+): aplicar patch, executar, aprovar, Git mutável, rede, secrets.
"""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

from .audit import AuditTrail, NEGADO, PERMITIDO, redigir
from .codebase import CodebaseIndex
from .contract import NIVEIS_RISCO
from .developer_contract import (CAPABILITY_MATRIX, INSTALL, NETWORK, PROCESS_EXEC, PUBLISH,
                                 SECRETS, WRITE, GIT_COMMIT, GIT_PUSH)
from .investigation import (CONF_ALTA, CONF_BAIXA, CONF_MEDIA, EV_ANNOTATION, EV_DEFINITION,
                            EV_IMPORT, FRESH_CURRENT, FRESH_PARTIAL, FRESH_STALE, FRESH_UNKNOWN,
                            InvestigationReport)
from .workspace import ProjectIdentity, WorkspaceError

PLANNING_PHASE = "4"

# -- Limites explícitos -------------------------------------------------------
MAX_PLAN_FILES = 20
MAX_OPERATIONS = 20
MAX_VALIDATIONS = 12
MAX_CONTEXT_FILES = 20
MAX_ASSUMPTIONS = 12
MAX_IMPACT = 40

# -- Tipos de operação proposta ----------------------------------------------
ADD_FILE = "ADD_FILE"
MODIFY_FILE = "MODIFY_FILE"
DELETE_FILE = "DELETE_FILE"
ADD_TEST = "ADD_TEST"
MODIFY_TEST = "MODIFY_TEST"
UPDATE_DOC = "UPDATE_DOC"

# Cada operação futura mapeia a UMA capability do contrato (Fase 0). Escrever é WRITE —
# independente de network/install/git/publish/secrets. Nenhuma é concedida aqui.
CAPABILITY_POR_OPERACAO = {
    ADD_FILE: WRITE, MODIFY_FILE: WRITE, DELETE_FILE: WRITE,
    ADD_TEST: WRITE, MODIFY_TEST: WRITE, UPDATE_DOC: WRITE,
}

# -- Espécie do arquivo na proposta ------------------------------------------
FC_EXISTENTE = "existente"
FC_NOVO = "novo"
FC_MODIFICACAO = "modificacao"
FC_REMOCAO = "remocao"
FC_CONTEXTO = "contexto"        # somente leitura/relacionado

# -- Classificação epistêmica da proposta ------------------------------------
EVID_OBSERVADO = "OBSERVADO"
EVID_INFERIDO = "INFERIDO"
EVID_ASSUMIDO = "ASSUMIDO"
EVID_NAO_CONFIRMADO = "NAO_CONFIRMADO"

# -- Reversibilidade ----------------------------------------------------------
REV_REVERSIVEL = "reversivel"
REV_PARCIAL = "parcialmente_reversivel"
REV_IRREVERSIVEL = "potencialmente_irreversivel"

# -- Status do plano ----------------------------------------------------------
PLAN_READY = "ready_for_approval"
PLAN_NEEDS_INVESTIGATION = "needs_more_investigation"
PLAN_STALE = "not_ready_stale"


class PlanningError(WorkspaceError):
    """Falha fail-closed do planejador (herda WorkspaceError)."""


def _id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:12]


def _is_test(rel: str) -> bool:
    base = rel.replace("\\", "/").lower()
    return ("test" in base.rsplit("/", 1)[-1]) or "/tests/" in ("/" + base) or "/test/" in ("/" + base)


def _is_doc(rel: str) -> bool:
    b = rel.lower()
    return b.endswith((".md", ".rst", ".txt")) or b.rsplit("/", 1)[-1] in (
        "readme", "contributing", "changelog")


def _risco_max(riscos) -> str:
    idx = max((NIVEIS_RISCO.index(r) for r in riscos), default=0)
    return NIVEIS_RISCO[idx]


def _rebaixar(conf: str) -> str:
    return {CONF_ALTA: CONF_MEDIA, CONF_MEDIA: CONF_BAIXA, CONF_BAIXA: CONF_BAIXA}[conf]


# ===========================================================================
# Modelo
# ===========================================================================
@dataclass(frozen=True)
class ProposedOperation:
    operation_id: str
    tipo: str
    target: str
    rationale: str
    evidencias: tuple
    pre_condicoes: tuple
    resultado_esperado: str
    risco: str
    capability_futura: str
    reversibilidade: str
    classificacao: str          # EVID_*
    confianca: str

    def assinatura(self) -> str:
        raw = json.dumps({"tipo": self.tipo, "target": self.target,
                          "capability": self.capability_futura}, sort_keys=True,
                         separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict:
        return {"operation_id": self.operation_id, "tipo": self.tipo, "target": self.target,
                "rationale": self.rationale, "evidencias": list(self.evidencias),
                "pre_condicoes": list(self.pre_condicoes),
                "resultado_esperado": self.resultado_esperado, "risco": self.risco,
                "capability_futura": self.capability_futura,
                "reversibilidade": self.reversibilidade, "classificacao": self.classificacao,
                "confianca": self.confianca}


@dataclass(frozen=True)
class ProposedFileChange:
    caminho_rel: str
    especie: str                # FC_*
    hash_atual: Optional[str]
    motivo: str
    classificacao: str          # EVID_*
    simbolos_afetados: tuple
    impacto: str
    risco: str
    confianca: str

    def to_dict(self) -> dict:
        return {"caminho_rel": self.caminho_rel, "especie": self.especie,
                "hash_atual": self.hash_atual, "motivo": self.motivo,
                "classificacao": self.classificacao,
                "simbolos_afetados": list(self.simbolos_afetados), "impacto": self.impacto,
                "risco": self.risco, "confianca": self.confianca}


@dataclass(frozen=True)
class ValidationStep:
    objetivo: str
    comando: str                # apenas DADO de plano; NÃO executado
    requer_execucao: bool
    capability_futura: str
    risco: str

    def to_dict(self) -> dict:
        return {"objetivo": self.objetivo, "comando": self.comando,
                "requer_execucao": self.requer_execucao,
                "capability_futura": self.capability_futura, "risco": self.risco}


@dataclass(frozen=True)
class RollbackRec:
    operation_id: str
    estrategia: str
    reversibilidade: str
    garantido: bool = False     # rollback NUNCA é afirmado como garantido

    def to_dict(self) -> dict:
        return {"operation_id": self.operation_id, "estrategia": self.estrategia,
                "reversibilidade": self.reversibilidade, "garantido": self.garantido}


@dataclass(frozen=True)
class ChangePlan:
    plan_id: str
    project_id: str
    timestamp: float
    problema: str
    objetivo: str
    evidencias_usadas: tuple
    assumptions: tuple
    arquivos_afetados: tuple      # ProposedFileChange (mutáveis)
    arquivos_contextuais: tuple   # ProposedFileChange (FC_CONTEXTO)
    operacoes: tuple
    impacto: dict
    riscos: dict
    validacoes: tuple
    rollback: tuple
    limitacoes: tuple
    confianca: str
    freshness: str
    provenance: dict
    status: str
    file_hashes: dict             # rel -> sha256 no momento do plano (TOCTOU)
    capabilities_futuras: tuple
    warnings: tuple

    def assinatura(self) -> str:
        """Assinatura determinística: project + hashes relevantes + operações + targets +
        capabilities + validações. Mudar qualquer um muda a assinatura."""
        raw = json.dumps({
            "project_id": self.project_id,
            "file_hashes": self.file_hashes,
            "operacoes": sorted([o.tipo + "|" + o.target + "|" + o.capability_futura
                                 for o in self.operacoes]),
            "capabilities": sorted(self.capabilities_futuras),
            "validacoes": sorted([v.comando for v in self.validacoes]),
        }, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def ready(self) -> bool:
        return self.status == PLAN_READY

    def verificar_alvos(self, identidade: ProjectIdentity) -> dict:
        """TOCTOU: recompara os hashes vinculados ao plano com o disco atual (via boundary).
        Retorna {rel: 'atual'|'stale'|'indisponivel'} — um plano só deve ser aplicado se
        continuar 'atual' em todos os alvos."""
        from .codebase import _hash_streaming
        import os
        pol = identidade.politica()
        estado = {}
        for rel, sha in self.file_hashes.items():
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
            "plan_id": self.plan_id, "project_id": self.project_id, "timestamp": self.timestamp,
            "problema": self.problema, "objetivo": self.objetivo,
            "evidencias_usadas": list(self.evidencias_usadas),
            "assumptions": list(self.assumptions),
            "arquivos_afetados": [f.to_dict() for f in self.arquivos_afetados],
            "arquivos_contextuais": [f.to_dict() for f in self.arquivos_contextuais],
            "operacoes": [o.to_dict() for o in self.operacoes], "impacto": self.impacto,
            "riscos": self.riscos, "validacoes": [v.to_dict() for v in self.validacoes],
            "rollback": [r.to_dict() for r in self.rollback], "limitacoes": list(self.limitacoes),
            "confianca": self.confianca, "freshness": self.freshness,
            "provenance": self.provenance, "status": self.status,
            "file_hashes": self.file_hashes,
            "capabilities_futuras": list(self.capabilities_futuras),
            "warnings": list(self.warnings), "assinatura": self.assinatura()}

    def render(self) -> str:
        L = ["PROPOSTA DE MUDANÇA — NÃO EXECUTADA, NÃO APLICADA, NÃO APROVADA",
             "plan_id=%s status=%s freshness=%s confiança=%s" % (
                 self.plan_id, self.status, self.freshness, self.confianca),
             "problema: %s" % self.problema, "objetivo: %s" % self.objetivo, ""]
        L.append("OPERAÇÕES PROPOSTAS (futuras; exigem aprovação):")
        for o in self.operacoes:
            L.append("  - [%s] %s → cap FUTURA=%s, risco=%s, %s (%s)" % (
                o.tipo, o.target, o.capability_futura, o.risco, o.reversibilidade,
                o.classificacao))
        L.append("capabilities futuras necessárias: %s (NENHUMA concedida)"
                 % ", ".join(self.capabilities_futuras))
        L.append("risco total: %s" % self.riscos.get("total"))
        if self.assumptions:
            L.append("assumptions: " + "; ".join(self.assumptions))
        L.append("validações recomendadas (NÃO executadas): "
                 + "; ".join(v.comando for v in self.validacoes))
        L.append("rollback (NÃO garantido): "
                 + "; ".join("%s=%s" % (r.operation_id[:8], r.reversibilidade)
                             for r in self.rollback))
        if self.warnings:
            L.append("warnings: " + "; ".join(self.warnings))
        return "\n".join(L)


# ===========================================================================
# Freshness
# ===========================================================================
def _freshness(index: CodebaseIndex, identidade: ProjectIdentity):
    estado = index.verificar_frescor(identidade)
    if not estado:
        return FRESH_UNKNOWN, estado
    valores = set(estado.values())
    if "indisponivel" in valores:
        return FRESH_PARTIAL, estado
    if "stale" in valores:
        return FRESH_STALE, estado
    return FRESH_CURRENT, estado


def _evidencia_forte(report: InvestigationReport, rel: str) -> bool:
    return any(e.caminho_rel == rel and e.tipo in (EV_DEFINITION, EV_IMPORT, EV_ANNOTATION)
               for e in report.evidencias)


def _classificar(report: InvestigationReport, rel: str, especie: str) -> str:
    if especie == FC_NOVO:
        return EVID_ASSUMIDO
    if _evidencia_forte(report, rel):
        return EVID_OBSERVADO
    if any(e.caminho_rel == rel for e in report.evidencias):
        return EVID_INFERIDO
    return EVID_NAO_CONFIRMADO


def _tipo_modificacao(rel: str) -> str:
    if _is_test(rel):
        return MODIFY_TEST
    if _is_doc(rel):
        return UPDATE_DOC
    return MODIFY_FILE


def _tipo_novo(rel: str) -> str:
    if _is_test(rel):
        return ADD_TEST
    if _is_doc(rel):
        return UPDATE_DOC
    return ADD_FILE


# ===========================================================================
# Planejador
# ===========================================================================
def planejar(identidade: ProjectIdentity, index: CodebaseIndex, report: InvestigationReport, *,
             objetivo: str = "", alvos=(), novos=(), remover=(), incluir_teste: bool = False,
             clock=time.time, audit: Optional[AuditTrail] = None) -> ChangePlan:
    """Produz um ChangePlan (PROPOSTA). Somente leitura; não aplica nada."""
    if index.project_id != identidade.project_id or report.project_id != identidade.project_id:
        _audit(audit, identidade.project_id, "denied", NEGADO, "entrada_de_outro_projeto")
        raise PlanningError("índice/investigação não pertencem ao ProjectIdentity autorizado")

    ts = clock()
    _audit(audit, identidade.project_id, "start", PERMITIDO, None)
    pol = identidade.politica()
    freshness, _estado = _freshness(index, identidade)
    warnings, assumptions, negados = [], [], []
    operacoes, afetados, file_hashes = [], [], {}

    def _add_change(rel, especie, motivo):
        contido = pol.resolver_leitura(rel)
        if contido is None:                                   # boundary DENY (fora do projeto)
            negados.append(rel)
            return None
        sf = index.arquivos.get(rel)
        if especie in (FC_MODIFICACAO, FC_REMOCAO) and sf is None:
            warnings.append("alvo %s não está no índice; ignorado" % redigir(rel))
            return None
        if especie == FC_NOVO and rel in index.arquivos:
            warnings.append("'novo' %s já existe; ignorado (use alvos)" % redigir(rel))
            return None
        if especie == FC_NOVO:
            tipo = _tipo_novo(rel)
        elif especie == FC_REMOCAO:
            tipo = DELETE_FILE
        else:
            tipo = _tipo_modificacao(rel)
        classe = _classificar(report, rel, especie)
        cap = CAPABILITY_POR_OPERACAO[tipo]
        risco = CAPABILITY_MATRIX[cap].risco
        rev = (REV_PARCIAL if tipo == DELETE_FILE else REV_REVERSIVEL)
        simbolos = tuple(s.nome for s in index.simbolos_de(rel)[:8]) if sf else ()
        conf = _conf_arquivo(report, sf, freshness, classe)
        if sf is not None:
            file_hashes[rel] = sf.sha256
        afetados.append(ProposedFileChange(
            rel, especie, (sf.sha256 if sf else None), motivo, classe, simbolos,
            _impacto_texto(index, rel), risco, conf))
        op = ProposedOperation(
            operation_id=_id("op-"), tipo=tipo, target=rel, rationale=motivo,
            evidencias=tuple("%s:%s" % (e.caminho_rel, ",".join(map(str, e.linhas)))
                             for e in report.evidencias if e.caminho_rel == rel)[:6],
            pre_condicoes=("índice CURRENT para %s" % rel, "aprovação humana da capability %s" % cap),
            resultado_esperado="arquivo %s conforme objetivo (aplicação FUTURA)" % rel,
            risco=risco, capability_futura=cap, reversibilidade=rev, classificacao=classe,
            confianca=conf)
        operacoes.append(op)
        return op

    for rel in list(alvos)[:MAX_OPERATIONS]:
        _add_change(rel, FC_MODIFICACAO, "alvo de modificação (objetivo: %s)" % (objetivo or "n/d"))
    for rel in list(novos)[:MAX_OPERATIONS]:
        _add_change(rel, FC_NOVO, "arquivo novo proposto (objetivo: %s)" % (objetivo or "n/d"))
        assumptions.append("arquivo novo proposto (não existe hoje): %s" % rel)
    for rel in list(remover)[:MAX_OPERATIONS]:
        _add_change(rel, FC_REMOCAO, "remoção proposta (objetivo: %s)" % (objetivo or "n/d"))

    # Minimal change: se nada foi pedido, deriva UM alvo de maior evidência (ou nada).
    if not operacoes and not negados:
        alvo = _melhor_alvo(report, index)
        if alvo:
            _add_change(alvo, FC_MODIFICACAO, "único alvo de maior evidência (mudança mínima)")

    if incluir_teste and operacoes:
        base = operacoes[0].target
        teste_rel = _propor_teste(base)
        if teste_rel and teste_rel not in index.arquivos and len(operacoes) < MAX_OPERATIONS:
            _add_change(teste_rel, FC_NOVO, "cobertura de teste proposta para %s" % base)
            assumptions.append("novo teste proposto: %s" % teste_rel)

    operacoes = operacoes[:MAX_OPERATIONS]
    afetados = afetados[:MAX_PLAN_FILES]

    # contexto: candidatos da investigação que NÃO viraram operação (relacionados)
    alvos_set = {o.target for o in operacoes}
    contextuais = []
    for rel in report.arquivos_considerados:
        if rel in alvos_set or rel not in index.arquivos:
            continue
        sf = index.arquivos[rel]
        contextuais.append(ProposedFileChange(
            rel, FC_CONTEXTO, sf.sha256, "relacionado por evidência (não será alterado)",
            _classificar(report, rel, FC_CONTEXTO),
            tuple(s.nome for s in index.simbolos_de(rel)[:5]),
            "pode afetar / relacionado por import ou referência textual", "baixo",
            report.confianca_geral))
        if len(contextuais) >= MAX_CONTEXT_FILES:
            break

    validacoes = _validacoes(operacoes)
    rollback = tuple(RollbackRec(
        o.operation_id,
        {DELETE_FILE: "restaurar do Git se versionado; irreversível se não versionado",
         ADD_FILE: "remover o arquivo criado", ADD_TEST: "remover o teste criado"}.get(
            o.tipo, "restaurar conteúdo anterior (ex.: git checkout -- %s após aprovação)"
            % o.target),
        o.reversibilidade, garantido=False) for o in operacoes)

    capabilities = tuple(sorted({o.capability_futura for o in operacoes}))
    riscos = {"por_operacao": [(o.operation_id, o.risco) for o in operacoes],
              "total": _risco_max([o.risco for o in operacoes]) if operacoes else "baixo",
              "capabilities_futuras": list(capabilities),
              "nota": "capabilities são independentes: write≠network/install/git/publish/secrets; "
                      "git.commit≠git.push. Nenhuma concedida nesta fase."}

    # status + confiança
    if not operacoes:
        status = PLAN_NEEDS_INVESTIGATION
    elif freshness != FRESH_CURRENT:
        status = PLAN_STALE
    else:
        status = PLAN_READY
    confianca = _conf_plano(report, freshness, status, afetados)

    limitacoes = ("proposta estática somente leitura; nenhuma aplicação/execução/aprovação",
                  "relações são 'pode afetar'/import/textual, não chamada garantida em runtime",
                  "rollback recomendado, nunca garantido")
    if freshness != FRESH_CURRENT:
        warnings.append("freshness=%s: plano NÃO elegível para aprovação até reindexar" % freshness)
    if negados:
        warnings.append("targets fora do boundary negados: %d" % len(negados))

    provenance = {"identidade": identidade.project_id, "index_indexado_em": index.indexado_em,
                  "report_pergunta": report.pergunta, "freshness_fonte": "codebase.verificar_frescor"}
    evid_usadas = tuple("%s:%s [%s/%s]" % (e.caminho_rel, ",".join(map(str, e.linhas)),
                                           e.tipo, e.confianca) for e in report.evidencias)[:MAX_IMPACT]

    plano = ChangePlan(
        plan_id=_id("plan-"), project_id=identidade.project_id, timestamp=ts,
        problema=report.pergunta, objetivo=(objetivo or "resolver o problema investigado"),
        evidencias_usadas=evid_usadas, assumptions=tuple(assumptions[:MAX_ASSUMPTIONS]),
        arquivos_afetados=tuple(afetados), arquivos_contextuais=tuple(contextuais),
        operacoes=tuple(operacoes), impacto=_impacto_dict(index, alvos_set),
        riscos=riscos, validacoes=validacoes, rollback=rollback, limitacoes=limitacoes,
        confianca=confianca, freshness=freshness, provenance=provenance, status=status,
        file_hashes=dict(sorted(file_hashes.items())), capabilities_futuras=capabilities,
        warnings=tuple(warnings))
    _audit(audit, identidade.project_id, "complete", PERMITIDO, None)
    return plano


# ---------------------------------------------------------------------------
def _melhor_alvo(report: InvestigationReport, index: CodebaseIndex):
    # Mudança de bug mira o ARQUIVO-FONTE que DEFINE o símbolo — não o teste que o importa.
    # 1ª passada: fonte (não teste/doc) com evidência de DEFINIÇÃO; 2ª: qualquer fonte forte.
    for exigir_definicao in (True, False):
        for rel in report.arquivos_considerados:          # já ordenado por evidência
            sf = index.arquivos.get(rel)
            if not sf or _is_doc(rel) or _is_test(rel):
                continue
            if exigir_definicao:
                if any(e.caminho_rel == rel and e.tipo == EV_DEFINITION
                       for e in report.evidencias):
                    return rel
            elif _evidencia_forte(report, rel):
                return rel
    return None


def _termos_do_alvo(index: CodebaseIndex, rel: str) -> list:
    """Termos de busca de impacto: nome-base do arquivo + nomes de símbolos definidos nele."""
    import os
    termos = [os.path.splitext(os.path.basename(rel))[0]]
    sf = index.arquivos.get(rel)
    if sf:
        from .codebase import SYM_CLASS, SYM_FUNCTION, SYM_ASYNC, SYM_INTERFACE, SYM_ENUM
        for s in sf.simbolos:
            if s.kind in (SYM_CLASS, SYM_FUNCTION, SYM_ASYNC, SYM_INTERFACE, SYM_ENUM):
                termos.append(s.nome)
    # dedup preservando ordem, termos com >=4 chars (reduz ruído de substring)
    out = []
    for t in termos:
        if len(t) >= 4 and t not in out:
            out.append(t)
    return out[:8]


def _propor_teste(base_rel: str):
    import os
    if _is_test(base_rel) or _is_doc(base_rel) or not base_rel.endswith(".py"):
        return None
    d, nome = os.path.split(base_rel)
    return os.path.join(d or ".", "test_%s" % nome).replace("./", "")


def _validacoes(operacoes) -> tuple:
    vs = []
    tipos = {o.tipo for o in operacoes}
    if tipos & {MODIFY_FILE, ADD_FILE, MODIFY_TEST, ADD_TEST}:
        vs.append(ValidationStep("rodar testes relacionados (regressão)",
                                 "python -m core.tests.suite unit", True, PROCESS_EXEC, "medio"))
        vs.append(ValidationStep("verificação de compilação",
                                 "python -m compileall core/", True, PROCESS_EXEC, "medio"))
        vs.append(ValidationStep("build do projeto conforme a stack (não executado)",
                                 "(depende da stack: ex. gradle build / python -m build)",
                                 True, PROCESS_EXEC, "medio"))
    if tipos & {UPDATE_DOC}:
        vs.append(ValidationStep("revisão manual de documentação (sem execução)",
                                 "(revisão humana)", False, "", "baixo"))
    if tipos & {DELETE_FILE}:
        vs.append(ValidationStep("confirmar ausência de referências ao arquivo removido",
                                 "grep -r <símbolo> (análise)", False, "", "baixo"))
    return tuple(vs[:MAX_VALIDATIONS])


def _impacto_texto(index: CodebaseIndex, rel: str) -> str:
    outros = set()
    for termo in _termos_do_alvo(index, rel):
        for r in index.buscar_texto(termo, max_resultados=5):
            if r.caminho_rel != rel:
                outros.add(r.caminho_rel)
    if outros:
        return "pode afetar (referência textual em): %s" % ", ".join(sorted(outros)[:3])
    return "sem referências textuais adicionais detectadas"


def _impacto_dict(index: CodebaseIndex, alvos_set) -> dict:
    diretamente = sorted(alvos_set)
    relacionados, testes, config = set(), set(), set()
    for rel in alvos_set:
        for termo in _termos_do_alvo(index, rel):
            for r in index.buscar_texto(termo, max_resultados=20):
                if r.caminho_rel == rel:
                    continue
                if _is_test(r.caminho_rel):
                    testes.add(r.caminho_rel)
                elif index.arquivos.get(r.caminho_rel) and index.arquivos[r.caminho_rel].linguagem == "config":
                    config.add(r.caminho_rel)
                else:
                    relacionados.add(r.caminho_rel)
    corte = MAX_IMPACT
    return {"diretamente_afetados": diretamente,
            "relacionados_por_referencia_textual": sorted(relacionados)[:corte],
            "testes_relacionados": sorted(testes)[:corte],
            "config_relacionada": sorted(config)[:corte],
            "nota": "relações conservadoras: 'pode afetar' / referência textual / import; "
                    "não é grafo de chamadas de runtime"}


def _conf_arquivo(report, sf, freshness, classe) -> str:
    conf = CONF_ALTA if classe == EVID_OBSERVADO else (
        CONF_MEDIA if classe == EVID_INFERIDO else CONF_BAIXA)
    if freshness != FRESH_CURRENT:
        conf = _rebaixar(conf)
    if sf is not None and sf.truncado:
        conf = _rebaixar(conf)
    return conf


def _conf_plano(report, freshness, status, afetados) -> str:
    conf = report.confianca_geral
    if status == PLAN_NEEDS_INVESTIGATION:
        return CONF_BAIXA
    if freshness == FRESH_PARTIAL:
        conf = _rebaixar(_rebaixar(conf))
    elif freshness != FRESH_CURRENT:
        conf = _rebaixar(conf)
    if any(f.confianca == CONF_BAIXA for f in afetados):
        conf = _rebaixar(conf)
    return conf


def _audit(audit, project_id, op, decision, error) -> None:
    if audit is None:
        return
    audit.registrar(correlation_id=project_id, task_id=project_id, actor="developer_planner",
                    intent="developer.planning." + op, capability="workspace.read", risk="baixo",
                    decision=decision, status="sucesso" if decision == PERMITIDO else "erro",
                    error=(redigir(error) if error else None))
