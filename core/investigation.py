"""Jarvis Developer / Autonomous Workspace — Fase 3 (INVESTIGATION / SELF-INSPECTION).

Diagnóstico técnico orientado por evidência, SOMENTE LEITURA. Recebe um `ProjectIdentity`
(Fase 1) + `CodebaseIndex` (Fase 2) + uma pergunta e devolve um `InvestigationReport`
estruturado. NÃO corrige, NÃO edita, NÃO executa, NÃO importa código do projeto, NÃO usa
rede/subprocess/Git mutável. A saída é conhecimento/evidência, nunca ação.

Princípio central — distinguir SEMPRE:
  OBSERVADO   → `InvestigationFinding` (sustentado diretamente por evidência; nunca causal).
  HIPÓTESE    → `InvestigationHypothesis` (interpretação marcada, com confiança e o que falta).
  INFERÊNCIA  → aparece apenas dentro de hipótese/lacuna, nunca como fato.
  LACUNA      → `InvestigationGap` (o que a análise estática não prova + próximo passo).

Compõe (não duplica): `codebase.CodebaseIndex` (buscas dirigidas, freshness, proveniência),
`workspace.ProjectIdentity` (boundary/PathPolicy da Fase 1), `audit.AuditTrail`/`redigir`.
Não tem autoridade de execução; self-inspection não concede privilégio algum.

Fora de escopo (fases seguintes): correção/patch, execução, LLM como autoridade, Project
Memory, embeddings/RAG, watcher/daemon, Coding Agent.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

from .audit import AuditTrail, NEGADO, PERMITIDO, redigir
from .codebase import (CONF_AST, CodebaseIndex, REF_DEFINICAO, REF_IMPORT, REF_TEXTUAL,
                       SYM_ANNOTATION, SYM_PACKAGE)
from .workspace import ProjectIdentity, WorkspaceError

INVESTIGATION_PHASE = "3"

# -- Limites explícitos (sem loop ilimitado, sem varredura irrestrita) --------
MAX_ANCHORS = 20                 # termos/âncoras derivados da pergunta
MAX_CANDIDATE_FILES = 12         # arquivos candidatos por investigação
MAX_EVIDENCE = 60                # evidências coletadas
MAX_FINDINGS = 40                # achados (1:1+ com evidência)
MAX_HYPOTHESES = 8               # hipóteses (sempre marcadas)
MAX_GAPS = 12
MAX_CONTEXT_CHARS = 8_000        # contexto anexado ao relatório
MAX_NEXT_STEPS = 12

# -- Confiança (simples: alta/media/baixa) -----------------------------------
CONF_ALTA = "alta"
CONF_MEDIA = "media"
CONF_BAIXA = "baixa"

# -- Tipos de evidência (preservam a proveniência da Fase 2) ------------------
EV_AST = "ast"
EV_DEFINITION = "definition"
EV_IMPORT = "import"
EV_ANNOTATION = "annotation"
EV_PACKAGE = "package"
EV_TEXTUAL = "textual"
EV_STRUCTURAL = "structural"
EV_HEURISTIC = "heuristic"
EV_FRESHNESS = "freshness"

# -- Freshness do relatório ---------------------------------------------------
FRESH_CURRENT = "CURRENT"
FRESH_STALE = "STALE"
FRESH_PARTIAL = "PARTIAL"
FRESH_UNKNOWN = "UNKNOWN"

# Termos que sinalizam pergunta causal/comportamental → exigem lacuna explícita.
_CAUSAIS = ("apaga", "apagar", "delete", "remove", "remover", "falha", "falhar", "erro",
            "causa", "causou", "quebra", "chama", "chamar", "usa", "usar", "executa",
            "executar", "invoca", "roda", "vulnerab", "seguranc", "segur", "bug", "por que",
            "porque", "why")
_STOPWORDS = frozenset({
    "que", "qual", "quais", "onde", "esta", "está", "este", "esse", "com", "sem", "por",
    "para", "dos", "das", "uma", "uns", "the", "and", "for", "está", "como", "está",
    "de", "do", "da", "no", "na", "em", "os", "as", "um", "e", "ou", "a", "o",
})


class InvestigationError(WorkspaceError):
    """Falha fail-closed da camada de investigação (herda WorkspaceError)."""


# ===========================================================================
# Modelo de investigação
# ===========================================================================
@dataclass(frozen=True)
class InvestigationRequest:
    project_id: str
    pergunta: str
    timestamp: float
    anchors: tuple = ()

    def to_dict(self) -> dict:
        return {"project_id": self.project_id, "pergunta": self.pergunta,
                "timestamp": self.timestamp, "anchors": list(self.anchors)}


@dataclass(frozen=True)
class InvestigationEvidence:
    caminho_rel: str
    tipo: str                    # EV_*
    confianca: str               # CONF_ALTA | CONF_MEDIA | CONF_BAIXA
    motivo: str
    linhas: tuple = ()
    simbolo: Optional[str] = None
    sha256: str = ""
    proveniencia: str = ""

    def to_dict(self) -> dict:
        return {"caminho_rel": self.caminho_rel, "tipo": self.tipo, "confianca": self.confianca,
                "motivo": self.motivo, "linhas": list(self.linhas), "simbolo": self.simbolo,
                "sha256": self.sha256, "proveniencia": self.proveniencia}


@dataclass(frozen=True)
class InvestigationFinding:
    """OBSERVADO: sustentado DIRETAMENTE por evidência. Nunca causal."""
    afirmacao: str
    tipo: str
    confianca: str
    evidencias: tuple            # tuple[InvestigationEvidence]

    def to_dict(self) -> dict:
        return {"afirmacao": self.afirmacao, "tipo": self.tipo, "confianca": self.confianca,
                "evidencias": [e.to_dict() for e in self.evidencias]}


@dataclass(frozen=True)
class InvestigationHypothesis:
    """HIPÓTESE: interpretação possível. SEMPRE marcada; nunca apresentada como fato."""
    hipotese: str
    confianca: str
    evidencias_suporte: tuple
    o_que_falta: str
    eh_hipotese: bool = True

    def to_dict(self) -> dict:
        return {"hipotese": self.hipotese, "confianca": self.confianca, "eh_hipotese": True,
                "evidencias_suporte": [e.to_dict() for e in self.evidencias_suporte],
                "o_que_falta": self.o_que_falta}


@dataclass(frozen=True)
class InvestigationGap:
    """LACUNA: o que a análise estática NÃO prova + próxima investigação recomendada."""
    descricao: str
    proxima_investigacao: str

    def to_dict(self) -> dict:
        return {"descricao": self.descricao, "proxima_investigacao": self.proxima_investigacao}


@dataclass(frozen=True)
class InvestigationReport:
    project_id: str
    pergunta: str
    timestamp: float
    escopo: dict                 # anchors, plano, arquivos_considerados
    arquivos_considerados: tuple
    evidencias: tuple
    findings: tuple
    hipoteses: tuple
    lacunas: tuple
    confianca_geral: str
    freshness: str               # FRESH_*
    limitacoes: tuple
    proximos_passos: tuple
    warnings: tuple

    def to_dict(self) -> dict:
        return {
            "project_id": self.project_id, "pergunta": self.pergunta,
            "timestamp": self.timestamp, "escopo": self.escopo,
            "arquivos_considerados": list(self.arquivos_considerados),
            "evidencias": [e.to_dict() for e in self.evidencias],
            "findings": [f.to_dict() for f in self.findings],
            "hipoteses": [h.to_dict() for h in self.hipoteses],
            "lacunas": [g.to_dict() for g in self.lacunas],
            "confianca_geral": self.confianca_geral, "freshness": self.freshness,
            "limitacoes": list(self.limitacoes), "proximos_passos": list(self.proximos_passos),
            "warnings": list(self.warnings)}

    def render(self) -> str:
        """Texto legível separando OBSERVADO / HIPÓTESE / LACUNA / PRÓXIMA INVESTIGAÇÃO."""
        L = ["INVESTIGAÇÃO — %s (%s)" % (self.pergunta, self.project_id),
             "freshness: %s | confiança geral: %s" % (self.freshness, self.confianca_geral), ""]
        L.append("OBSERVADO (%d findings):" % len(self.findings))
        for f in self.findings:
            L.append("  - %s [%s, conf=%s]" % (f.afirmacao, f.tipo, f.confianca))
        if self.hipoteses:
            L.append("\nHIPÓTESE (%d — não são fatos):" % len(self.hipoteses))
            for h in self.hipoteses:
                L.append("  - %s [conf=%s] — falta: %s" % (h.hipotese, h.confianca, h.o_que_falta))
        L.append("\nLACUNA DE EVIDÊNCIA (%d):" % len(self.lacunas))
        for g in self.lacunas:
            L.append("  - %s → próxima investigação: %s" % (g.descricao, g.proxima_investigacao))
        if self.proximos_passos:
            L.append("\nPRÓXIMOS PASSOS RECOMENDADOS (não executados):")
            for p in self.proximos_passos:
                L.append("  - %s" % p)
        if self.warnings:
            L.append("\nWARNINGS: " + "; ".join(self.warnings))
        return "\n".join(L)


# ===========================================================================
# Estratégia determinística
# ===========================================================================
def _anchors(pergunta: str) -> tuple:
    """Deriva âncoras de busca da pergunta: annotations (@X), identificadores e termos.
    Normaliza acentos e filtra stopwords/tokens curtos para reduzir ruído de substring —
    é filtro de ÂNCORA da Fase 3, não alteração do ranking da Fase 2 (dívida P3 preservada)."""
    import re
    import unicodedata
    norm = "".join(c for c in unicodedata.normalize("NFKD", pergunta)
                   if not unicodedata.combining(c))
    brutos = re.findall(r"@\w+|[A-Za-z_][A-Za-z0-9_.]{3,}", norm)
    vistos, out = set(), []
    for t in brutos:
        base = t.lstrip("@")
        if base.lower() in _STOPWORDS or len(base) < 4:
            continue
        if t not in vistos:
            vistos.add(t)
            out.append(t)
        if len(out) >= MAX_ANCHORS:
            break
    return tuple(out)


def _eh_causal(pergunta: str) -> bool:
    p = pergunta.lower()
    return any(termo in p for termo in _CAUSAIS)


def _conf_de(confianca_fase2: str, tipo: str) -> str:
    if confianca_fase2 == CONF_AST:
        return CONF_ALTA
    if tipo in (EV_ANNOTATION, EV_IMPORT, EV_PACKAGE, EV_DEFINITION):
        return CONF_MEDIA
    return CONF_BAIXA


def _freshness(index: CodebaseIndex, identidade: ProjectIdentity):
    estado = index.verificar_frescor(identidade)
    if not estado:
        return FRESH_UNKNOWN, [], estado
    valores = set(estado.values())
    if "indisponivel" in valores:
        return FRESH_PARTIAL, [k for k, v in estado.items() if v == "indisponivel"], estado
    if "stale" in valores:
        return FRESH_STALE, [k for k, v in estado.items() if v == "stale"], estado
    return FRESH_CURRENT, [], estado


# ===========================================================================
# Investigação (passo único, determinístico, read-only)
# ===========================================================================
def investigar(identidade: ProjectIdentity, index: CodebaseIndex, pergunta: str, *,
               clock=time.time, audit: Optional[AuditTrail] = None) -> InvestigationReport:
    """Investiga uma pergunta técnica sobre um projeto autorizado, retornando evidência
    estruturada. Somente leitura: nenhuma ação, execução, rede, subprocess ou Git."""
    if not pergunta or not isinstance(pergunta, str):
        raise InvestigationError("pergunta é obrigatória")
    # Isolamento (Fase 1/2): o índice deve pertencer à MESMA identidade autorizada.
    if index.project_id != identidade.project_id:
        _audit(audit, identidade.project_id, "denied", NEGADO, "indice_de_outro_projeto")
        raise InvestigationError("índice não pertence ao ProjectIdentity autorizado")

    ts = clock()
    anchors = _anchors(pergunta)
    _audit(audit, identidade.project_id, "start", PERMITIDO, None)

    fresh, arquivos_afetados, _estado = _freshness(index, identidade)
    warnings = []
    if fresh != FRESH_CURRENT:
        warnings.append("índice %s; investigação baseada em snapshot anterior (arquivos: %s)"
                        % (fresh, ", ".join(sorted(arquivos_afetados)[:5]) or "-"))

    # -- coleta de evidência por buscas DIRIGIDAS (precisas) da Fase 2 --------
    evidencias = []
    candidatos = {}   # rel -> contagem de evidências (ranking por evidência precisa)

    def _add_ev(res, tipo):
        if len(evidencias) >= MAX_EVIDENCE:
            return
        sf = index.arquivos.get(res.caminho_rel)
        conf = _conf_de(res.confianca, tipo)
        ev = InvestigationEvidence(
            caminho_rel=res.caminho_rel, tipo=tipo, confianca=conf, motivo=res.motivo,
            linhas=tuple(res.linhas), simbolo=None,
            sha256=(sf.sha256 if sf else ""), proveniencia="codebase.%s" % res.tipo_evidencia)
        evidencias.append(ev)
        candidatos[res.caminho_rel] = candidatos.get(res.caminho_rel, 0) + 1
        return ev

    for a in anchors:
        for res in index.buscar_simbolo(a):
            _add_ev(res, EV_DEFINITION if res.tipo_evidencia == REF_DEFINICAO else EV_IMPORT)
        for res in index.buscar_annotation(a):
            _add_ev(res, EV_ANNOTATION)
        for res in index.buscar_import(a):
            _add_ev(res, EV_IMPORT)
        for res in index.buscar_package(a):
            _add_ev(res, EV_PACKAGE)
        for res in index.buscar_texto(a):
            _add_ev(res, EV_TEXTUAL)
        if len(evidencias) >= MAX_EVIDENCE:
            warnings.append("limite de evidências atingido (%d)" % MAX_EVIDENCE)
            break

    arquivos_considerados = tuple(sorted(candidatos, key=lambda r: (-candidatos[r], r))
                                  )[:MAX_CANDIDATE_FILES]
    _audit(audit, identidade.project_id, "evidence", PERMITIDO, None,
           extra="n_evidencias=%d" % len(evidencias))

    # -- FINDINGS: um por evidência distinta (OBSERVADO, nunca causal) --------
    findings = []
    vistos_f = set()
    for ev in evidencias:
        chave = (ev.caminho_rel, ev.tipo, ev.linhas)
        if chave in vistos_f:
            continue
        vistos_f.add(chave)
        rotulo = {EV_DEFINITION: "define", EV_IMPORT: "importa", EV_ANNOTATION: "possui annotation",
                  EV_PACKAGE: "declara package", EV_TEXTUAL: "contém texto"}.get(ev.tipo, "referencia")
        afirmacao = "%s %s (linhas %s): %s" % (ev.caminho_rel, rotulo,
                                               ",".join(map(str, ev.linhas)) or "?", ev.motivo)
        # freshness rebaixa confiança de findings quando o índice não é CURRENT
        conf = ev.confianca
        if fresh != FRESH_CURRENT and conf == CONF_ALTA:
            conf = CONF_MEDIA
        findings.append(InvestigationFinding(afirmacao, ev.tipo, conf, (ev,)))
        if len(findings) >= MAX_FINDINGS:
            warnings.append("limite de findings atingido (%d)" % MAX_FINDINGS)
            break

    # -- HYPOTHESES: conservadoras, marcadas, com o-que-falta -----------------
    hipoteses = []
    causal = _eh_causal(pergunta)
    if arquivos_considerados and anchors:
        tipos_ev = {e.tipo for e in evidencias}
        conf_h = CONF_MEDIA if ({EV_ANNOTATION, EV_IMPORT, EV_DEFINITION} & tipos_ev) else CONF_BAIXA
        sup = tuple(e for e in evidencias if e.caminho_rel in arquivos_considerados)[:8]
        hipoteses.append(InvestigationHypothesis(
            hipotese=("os arquivos %s parecem relacionados ao tema da pergunta (relação de "
                      "runtime NÃO confirmada)" % ", ".join(arquivos_considerados[:4])),
            confianca=conf_h, evidencias_suporte=sup,
            o_que_falta=("confirmar chamadas/fluxo em runtime; a análise é estática e não "
                         "prova execução")))

    # -- GAPS: sempre o limite estático; extras conforme o caso ---------------
    lacunas = [InvestigationGap(
        "Análise estática read-only: import/annotation/texto não provam chamada, causalidade "
        "ou comportamento em runtime.",
        "inspecionar os arquivos candidatos e, em fase autorizada, observar execução/testes/logs")]
    if causal:
        lacunas.append(InvestigationGap(
            "A pergunta sugere causalidade/comportamento; nenhuma evidência de execução foi "
            "coletada (nem poderia, nesta fase somente leitura).",
            "correlacionar com logs/execução autorizada; não executado nesta fase"))
    if not evidencias:
        lacunas.append(InvestigationGap(
            "Nenhuma evidência encontrada para os termos: %s." % (", ".join(anchors) or "(nenhum)"),
            "refinar a pergunta ou registrar/indexar mais do projeto autorizado"))
    if fresh != FRESH_CURRENT:
        lacunas.append(InvestigationGap(
            "Índice %s: parte da evidência pode não refletir o estado atual do disco." % fresh,
            "reindexar o projeto antes de conclusões de alta confiança"))
    lacunas = tuple(lacunas[:MAX_GAPS])

    # -- próximos passos (recomendados, NÃO executados) -----------------------
    proximos = ["inspecionar %s (linhas relevantes)" % rel for rel in arquivos_considerados[:6]]
    if causal:
        proximos.append("em fase autorizada: verificar execução/testes/logs — não executar agora")
    proximos = tuple(proximos[:MAX_NEXT_STEPS])

    # -- confiança geral e limitações -----------------------------------------
    if any(f.confianca == CONF_ALTA for f in findings):
        conf_geral = CONF_ALTA if fresh == FRESH_CURRENT else CONF_MEDIA
    elif findings:
        conf_geral = CONF_MEDIA
    else:
        conf_geral = CONF_BAIXA
    limitacoes = ("somente leitura; sem execução/rede/subprocess",
                  "Java/JS/TS por heurística (confiança reduzida vs AST Python)",
                  "sem prova de runtime; findings são observações estáticas")

    contexto = index.build_context(pergunta, max_files=MAX_CANDIDATE_FILES,
                                   max_chars=MAX_CONTEXT_CHARS)
    escopo = {"anchors": list(anchors),
              "plano": ["buscar_simbolo", "buscar_annotation", "buscar_import",
                        "buscar_package", "buscar_texto", "ranquear_por_evidencia",
                        "build_context", "correlacionar", "findings", "hipoteses", "lacunas"],
              "candidatos": list(arquivos_considerados),
              "context_limite_atingido": contexto.limite_atingido}

    _audit(audit, identidade.project_id, "complete", PERMITIDO, None,
           extra="findings=%d hipoteses=%d lacunas=%d" % (len(findings), len(hipoteses),
                                                          len(lacunas)))
    return InvestigationReport(
        project_id=identidade.project_id, pergunta=pergunta, timestamp=ts, escopo=escopo,
        arquivos_considerados=arquivos_considerados, evidencias=tuple(evidencias),
        findings=tuple(findings), hipoteses=tuple(hipoteses[:MAX_HYPOTHESES]), lacunas=lacunas,
        confianca_geral=conf_geral, freshness=fresh, limitacoes=limitacoes,
        proximos_passos=proximos, warnings=tuple(warnings))


def _audit(audit, project_id, op, decision, error, extra=None) -> None:
    if audit is None:
        return
    # Sucesso não carrega conteúdo no evento; erro carrega apenas o motivo estruturado.
    del extra  # contagens/resumos não entram no evento (evita conteúdo sensível)
    audit.registrar(
        correlation_id=project_id, task_id=project_id, actor="developer_investigator",
        intent="developer.investigation." + op, capability="workspace.read", risk="baixo",
        decision=decision, status="sucesso" if decision == PERMITIDO else "erro",
        error=(redigir(error) if error else None))
