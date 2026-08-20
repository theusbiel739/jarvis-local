"""Harness de avaliação determinístico de especialistas e roteamento (Sprint 8 — Inc. 8.5).

Avalia, de forma REPETÍVEL e ESTRUTURADA (nunca "qualidade subjetiva de IA"), os contratos da
Sprint 8: se uma entrada roteia para o domínio esperado (reusa 8.2), se a explicação é coerente,
se o Job Hunter devolve `SpecialistResult` válido com evidências/limites (8.3), se especialistas
legados devolvem `Resposta` compatível sem traceback, e se a falha de um especialista vira
fallback seguro no Core (8.4).

Determinístico e HERMÉTICO: sem rede real, sem Ollama real, sem I/O, sem estado global mutável,
sem persistência. Usa fakes injetados internos. NÃO migra os legados ao novo contrato, NÃO cria
segundo classificador nem segundo mecanismo de fallback, e NÃO altera contratos anteriores.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .contract import Solicitacao, Resposta, STATUS_RESPOSTA, CONFIANCA
from .intent import (RuleBasedIntentClassifier, REASON_KEYWORD_MATCH,
                     REASON_GENERAL_CONVERSATION, REASON_NO_SPECIALIST_MATCH, _REGRAS)
from .specialist_catalog import explicar_roteamento
from .specialist_contract import (SpecialistRequest, SpecialistResult, resultado_para_resposta)

# ---------------------------------------------------------------------------
# Fakes HERMÉTICOS (sem rede/Ollama reais). Determinísticos.
# ---------------------------------------------------------------------------
def _fontes_vagas_eval():
    from .web_search import Fonte
    return [
        Fonte("Analista de BI - Empresa X", "https://vagas.eval/1", "vagas.eval",
              "Vaga de Analista de BI remoto com Power BI."),
        Fonte("Desenvolvedor Python", "https://gupy.eval/2", "gupy.eval",
              "Desenvolvedor Python remoto."),
    ]


class _FakeSearcherEval:
    """Searcher determinístico: modo 'ok' (2 fontes), 'vazio' (0) ou 'erro' (WebSearchError)."""

    def __init__(self, modo: str = "ok") -> None:
        self.modo = modo
        self.consultas = []

    def buscar(self, consulta, max_resultados=5):
        from .web_search import WebSearchError
        self.consultas.append(consulta)
        if self.modo == "erro":
            raise WebSearchError("busca indisponível (fixture)")
        if self.modo == "vazio":
            return []
        return list(_fontes_vagas_eval())


class _FakeOllamaEval:
    def __init__(self, texto: str = "sintese deterministica de fixture", erro=None) -> None:
        self._texto = texto
        self._erro = erro

    def generate(self, prompt: str) -> str:
        if self._erro:
            raise self._erro
        return self._texto


class _EspecialistaQueExplode:
    """Especialista de fixture que LEVANTA — para avaliar o fallback seguro do Core (8.4)."""

    def __init__(self, modulo: str = "job_hunter") -> None:
        self.modulo = modulo

    def atender(self, solicitacao, texto_usuario=""):
        raise RuntimeError("falha de fixture com /caminho/interno/secreto")


# fábricas herméticas por domínio (constroem especialistas REAIS com fakes injetados).
def _fabrica_job_hunter(fixture):
    from .specialists import JobHunterSpecialist
    return JobHunterSpecialist(searcher=_FakeSearcherEval(fixture.get("searcher", "ok")))


def _fabrica_study(fixture):
    from .specialists import StudySpecialist
    return StudySpecialist(ollama=_FakeOllamaEval())


def _fabrica_research(fixture):
    from .specialists import ResearchSpecialist
    return ResearchSpecialist(ollama=_FakeOllamaEval(), searcher=_FakeSearcherEval("ok"))


def _fabrica_career(fixture):
    from .specialists import CareerSpecialist
    return CareerSpecialist(ollama=_FakeOllamaEval())


_FABRICAS_PADRAO = {
    "job_hunter": _fabrica_job_hunter,
    "study": _fabrica_study,
    "research": _fabrica_research,
    "career": _fabrica_career,
}


# ---------------------------------------------------------------------------
# Contratos do harness (imutáveis, serializáveis).
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SpecialistEvalCase:
    id: str
    texto: str
    kind: str                                  # "routing" | "specialist" | "legacy" | "fallback"
    expected_module: Optional[str] = None      # None em geral/desconhecida
    expected_reason_code: Optional[str] = None
    expected_status: Optional[str] = None      # "sucesso" | "erro" | None
    require_evidence: bool = False
    require_limits: bool = False
    fixture: dict = field(default_factory=dict)

    def __post_init__(self):
        object.__setattr__(self, "fixture", dict(self.fixture))   # cópia defensiva


@dataclass(frozen=True)
class SpecialistCheck:
    nome: str
    passed: bool
    detalhe: str = ""

    def to_dict(self):
        return {"nome": self.nome, "passed": self.passed, "detalhe": self.detalhe}


@dataclass(frozen=True)
class SpecialistEvalResult:
    case_id: str
    kind: str
    passed: bool
    checks: tuple = ()
    failures: tuple = ()
    routing: Optional[dict] = None
    status: Optional[str] = None

    def to_dict(self):
        return {"case_id": self.case_id, "kind": self.kind, "passed": self.passed,
                "checks": [c.to_dict() for c in self.checks], "failures": list(self.failures),
                "routing": self.routing, "status": self.status}


def _resultado(case, checks, routing=None, status=None) -> SpecialistEvalResult:
    checks = tuple(checks)
    failures = tuple(c.nome for c in checks if not c.passed)
    return SpecialistEvalResult(case.id, case.kind, len(failures) == 0, checks,
                                failures, routing, status)


def _sem_traceback(texto: str) -> bool:
    t = texto or ""
    return "Traceback" not in t and "/caminho/interno" not in t and "secreto" not in t


# ---------------------------------------------------------------------------
# Avaliação por tipo de caso.
# ---------------------------------------------------------------------------
def _sinais_do_modulo(modulo):
    return {t.strip() for t in _REGRAS.get(modulo, [])}


def _checks_routing(case, clf) -> tuple:
    exp = explicar_roteamento(case.texto, clf)
    checks = [
        SpecialistCheck("routing_selected_expected", exp.selected == case.expected_module,
                        f"selected={exp.selected} esperado={case.expected_module}"),
        SpecialistCheck("confidence_present", exp.confidence in CONFIANCA, exp.confidence),
    ]
    if case.expected_reason_code is not None:
        checks.append(SpecialistCheck("reason_code_expected",
                                      exp.reason_code == case.expected_reason_code,
                                      f"{exp.reason_code} esperado={case.expected_reason_code}"))
    # signals coerentes: se há especialista, todo sinal é keyword real do módulo escolhido.
    if exp.selected is not None:
        reais = _sinais_do_modulo(exp.selected)
        coerentes = all(s in reais for s in exp.signals)
        checks.append(SpecialistCheck("signals_coherent", coerentes, ",".join(exp.signals)))
    else:
        checks.append(SpecialistCheck("signals_coherent", exp.signals == (), "sem sinais"))
    return exp.to_dict(), checks


def _sol(case) -> Solicitacao:
    modulo = case.expected_module or "core"
    return Solicitacao("avaliacao", {}, modulo, [], "baixo", False)


def _checks_specialist(case, provedores) -> tuple:
    """Job Hunter no novo contrato (SpecialistResult)."""
    fabrica = provedores.get(case.expected_module) or _FABRICAS_PADRAO.get(case.expected_module)
    spec = fabrica(case.fixture)
    req = SpecialistRequest.da_solicitacao(_sol(case), case.texto)
    res = spec.executar(req)
    checks = [
        SpecialistCheck("specialist_result_valid", isinstance(res, SpecialistResult), type(res).__name__),
        SpecialistCheck("no_traceback_public", _sem_traceback(repr(res.to_dict()))),
    ]
    if case.expected_status == "sucesso":
        checks.append(SpecialistCheck("status_expected", res.ok, f"ok={res.ok}"))
        if case.require_evidence:
            checks.append(SpecialistCheck("evidence_present", bool(res.evidencias),
                                          f"n={len(res.evidencias)}"))
        if case.require_limits:
            checks.append(SpecialistCheck("limits_present", bool(res.limites),
                                          f"n={len(res.limites)}"))
        # adapter legado compatível
        resp = resultado_para_resposta(res, req)
        checks.append(SpecialistCheck("legacy_response_compatible",
                                      isinstance(resp, Resposta) and resp.status in STATUS_RESPOSTA,
                                      resp.status))
    elif case.expected_status == "erro":
        checks.append(SpecialistCheck("status_expected", (not res.ok) and bool(res.error_code),
                                      f"error_code={res.error_code}"))
    return _resultado(case, checks, status=("sucesso" if res.ok else "erro"))


def _checks_legacy(case, provedores) -> tuple:
    fabrica = provedores.get(case.expected_module) or _FABRICAS_PADRAO.get(case.expected_module)
    spec = fabrica(case.fixture)
    resp = spec.atender(_sol(case), case.texto)
    checks = [
        SpecialistCheck("legacy_response_compatible",
                        isinstance(resp, Resposta) and resp.status in STATUS_RESPOSTA, resp.status),
        SpecialistCheck("no_traceback_public", _sem_traceback(repr(resp.to_dict()))),
    ]
    return _resultado(case, checks, status=resp.status)


def _checks_fallback(case) -> tuple:
    """Falha de especialista → fallback seguro do Core (reusa a fronteira do 8.4)."""
    from .jarvis_core import JarvisCore
    modulo = case.expected_module or "job_hunter"
    core = JarvisCore(especialistas={modulo: _EspecialistaQueExplode(modulo)})
    inter = core.processar(case.texto)
    resp = inter.resposta
    seguro = (resp.status == "erro" and f"especialista_falhou:{modulo}" in resp.lacunas)
    usavel = core.processar("oi").resposta.status == "sucesso"
    checks = [
        SpecialistCheck("fallback_safe", seguro, resp.status),
        SpecialistCheck("no_traceback_public", _sem_traceback(repr(resp.to_dict()))),
        SpecialistCheck("core_still_usable", usavel),
    ]
    return _resultado(case, checks, status=resp.status)


def avaliar_caso(case: SpecialistEvalCase, classificador: RuleBasedIntentClassifier = None,
                 provedores: dict = None) -> SpecialistEvalResult:
    """Avalia UM caso. Nunca levanta: erro inesperado vira resultado reprovado, com o NOME do
    tipo do erro (sem traceback). Não muta a entrada."""
    clf = classificador or RuleBasedIntentClassifier()
    provedores = dict(provedores or {})
    try:
        if case.kind == "routing":
            routing, checks = _checks_routing(case, clf)
            return _resultado(case, checks, routing=routing)
        if case.kind == "specialist":
            return _checks_specialist(case, provedores)
        if case.kind == "legacy":
            return _checks_legacy(case, provedores)
        if case.kind == "fallback":
            return _checks_fallback(case)
        return _resultado(case, [SpecialistCheck("kind_conhecido", False, case.kind)])
    except Exception as exc:   # noqa: BLE001 — falha do caso não interrompe a suíte
        return _resultado(case, [SpecialistCheck("harness_sem_excecao", False, type(exc).__name__)])


def avaliar_suite(cases, classificador: RuleBasedIntentClassifier = None,
                  provedores: dict = None) -> tuple:
    """Avalia todos os casos em ORDEM determinística. Falha de um caso não interrompe os demais."""
    clf = classificador or RuleBasedIntentClassifier()
    return tuple(avaliar_caso(c, clf, provedores) for c in cases)


def resumo_suite(resultados) -> dict:
    """Agrega pass/fail de forma determinística."""
    resultados = tuple(resultados)
    passados = sum(1 for r in resultados if r.passed)
    return {"total": len(resultados), "passed": passados,
            "failed": len(resultados) - passados,
            "reprovados": [r.case_id for r in resultados if not r.passed]}


# ---------------------------------------------------------------------------
# Fixtures por domínio (suite padrão determinística).
# ---------------------------------------------------------------------------
CASOS_PADRAO = (
    # routing por domínio + fallback de roteamento
    SpecialistEvalCase("rt_job_hunter", "ache vagas de python remotas", "routing",
                       "job_hunter", REASON_KEYWORD_MATCH),
    SpecialistEvalCase("rt_study", "explique o que é SQL", "routing", "study", REASON_KEYWORD_MATCH),
    SpecialistEvalCase("rt_research", "pesquise as novidades sobre inteligência artificial",
                       "routing", "research", REASON_KEYWORD_MATCH),
    SpecialistEvalCase("rt_career", "analise minha aderência à vaga de dados", "routing",
                       "career", REASON_KEYWORD_MATCH),
    SpecialistEvalCase("rt_document", "resumir documento em pdf", "routing", "document",
                       REASON_KEYWORD_MATCH),
    SpecialistEvalCase("rt_geral", "o que você sabe sobre mim?", "routing", None,
                       REASON_GENERAL_CONVERSATION),
    SpecialistEvalCase("rt_desconhecida", "qwerty zxcvb plft", "routing", None,
                       REASON_NO_SPECIALIST_MATCH),
    # Job Hunter no novo contrato
    SpecialistEvalCase("jh_sucesso", "ache vagas de python", "specialist", "job_hunter",
                       expected_status="sucesso", require_evidence=True, require_limits=True,
                       fixture={"searcher": "ok"}),
    SpecialistEvalCase("jh_vazio", "ache vagas de xyzinexistente", "specialist", "job_hunter",
                       expected_status="erro", fixture={"searcher": "vazio"}),
    SpecialistEvalCase("jh_erro_busca", "ache vagas de dados", "specialist", "job_hunter",
                       expected_status="erro", fixture={"searcher": "erro"}),
    # legados (sem migração, sem Ollama real)
    SpecialistEvalCase("lg_study", "explique o que é SQL", "legacy", "study"),
    SpecialistEvalCase("lg_research", "pesquise sobre mercado de dados", "legacy", "research"),
    SpecialistEvalCase("lg_career", "analise minha aderência à vaga de dados", "legacy", "career"),
    # fallback seguro (especialista que levanta)
    SpecialistEvalCase("fb_job_hunter", "ache vagas de python", "fallback", "job_hunter"),
)
