"""Morning Briefing — agregador read-only (Sprint 2.0 — Contract Gate; DEC-052).

`BriefingEngine.run(BriefingRequest)` consulta, uma por vez, as fontes registradas (uma por
seção) e devolve um `BriefingResult` estruturado, com origem e horário por seção. Falha de uma
fonte fica na própria seção; as demais seguem. Execução manual, sob demanda: sem scheduler, sem
notificação, sem voz, sem persistência, sem modelo (local ou cloud) e sem integração real nesta
Sprint. Não importa Approval Gate, policy, Developer, Brain Gateway, persistência nem rede.

Cada `fetch` roda numa thread daemon com prazo: uma fonte travada vira `error`/`timeout` e o
briefing segue (a thread abandonada não é interrompida; fontes reais devem ter o próprio prazo
de I/O).

`FakeBriefingSource` é a fonte determinística para testes e QA manual: origem sempre
`fake:<seção>`, nenhuma rede, nenhum arquivo.
"""
from __future__ import annotations

import threading
import time
from datetime import date, datetime
from typing import Iterable, Optional

from .briefing_contract import (
    CODE_AUTH_REQUIRED, CODE_INVALID_OUTPUT, CODE_NOT_CONFIGURED, CODE_SOURCE_ERROR,
    CODE_SOURCE_UNAVAILABLE, CODE_TIMEOUT, RUN_COMPLETE, RUN_PARTIAL, RUN_UNAVAILABLE,
    SECTION_AGENDA, SECTION_EMAILS, SECTION_MKB, SECTION_NEWS, SECTION_TASKS, SECTION_WEATHER,
    SECTIONS, STATUS_EMPTY, STATUS_ERROR, STATUS_OK, STATUS_UNAVAILABLE, BriefingContractError,
    BriefingQuery, BriefingRequest,
    BriefingResult, BriefingSection, BriefingSourceAuthRequired, BriefingSourceData,
    BriefingSourceTimeout, BriefingSourceUnavailable, check_read_only_source,
)
from .contract import novo_id


def _ms(segundos: float) -> float:
    return round(max(0.0, segundos) * 1000.0, 3)


class BriefingEngine:
    """Monta o briefing a partir de fontes somente leitura. Única operação pública: `run`."""

    def __init__(self, sources: Iterable = (), *, clock=None, timer=None) -> None:
        self._sources = {}
        for source in sources:
            check_read_only_source(source)
            if source.section in self._sources:
                raise BriefingContractError("mais de uma fonte para %r" % source.section)
            # origem fixada no registro (já validada): a fonte não a altera depois
            self._sources[source.section] = (source, source.origin)
        self._clock = clock or (lambda: datetime.now().astimezone())
        self._timer = timer or time.perf_counter

    def run(self, request: Optional[BriefingRequest] = None) -> BriefingResult:
        request = BriefingRequest() if request is None else request
        if not isinstance(request, BriefingRequest):
            raise BriefingContractError("request deve ser BriefingRequest")
        request_id = request.request_id or novo_id()
        started_at, t0 = self._clock(), self._timer()
        day = request.day or started_at.date()
        sections = tuple(self._section(nome, day, request) for nome in request.sections)
        return BriefingResult(request_id=request_id, day=day, started_at=started_at,
                              finished_at=self._clock(), duration_ms=_ms(self._timer() - t0),
                              sections=sections)

    def _section(self, nome: str, day: date, request: BriefingRequest) -> BriefingSection:
        if nome not in self._sources:
            return BriefingSection(section=nome, status=STATUS_UNAVAILABLE, origin=None,
                                   fetched_at=self._clock(), error_code=CODE_NOT_CONFIGURED)
        source, origin = self._sources[nome]
        query = BriefingQuery(section=nome, day=day, max_items=request.max_items)
        caixa = {}

        def _consultar() -> None:
            try:
                caixa["data"] = source.fetch(query)
            except Exception as exc:  # noqa: BLE001 — isolada na seção; mensagem nunca exposta
                caixa["exc"] = exc

        worker = threading.Thread(target=_consultar, name="briefing-" + nome, daemon=True)
        t0 = self._timer()
        worker.start()
        worker.join(request.source_timeout_s)
        base = dict(section=nome, origin=origin, duration_ms=_ms(self._timer() - t0),
                    fetched_at=self._clock())
        if worker.is_alive():
            return BriefingSection(status=STATUS_ERROR, error_code=CODE_TIMEOUT, **base)
        exc = caixa.get("exc")
        if exc is not None:
            return BriefingSection(**base, **_falha(exc))
        data = caixa.get("data")
        if not isinstance(data, BriefingSourceData):
            return BriefingSection(status=STATUS_ERROR, error_code=CODE_INVALID_OUTPUT, **base)
        items = data.items[:request.max_items]
        try:
            return BriefingSection(status=STATUS_OK if items else STATUS_EMPTY, as_of=data.as_of,
                                   items=items, partial=data.partial,
                                   truncated=len(data.items) > len(items), **base)
        except BriefingContractError:
            return BriefingSection(status=STATUS_ERROR, error_code=CODE_INVALID_OUTPUT, **base)


def _falha(exc: Exception) -> dict:
    if isinstance(exc, BriefingSourceAuthRequired):
        return {"status": STATUS_UNAVAILABLE, "error_code": CODE_AUTH_REQUIRED}
    if isinstance(exc, BriefingSourceUnavailable):
        return {"status": STATUS_UNAVAILABLE, "error_code": CODE_SOURCE_UNAVAILABLE}
    if isinstance(exc, BriefingSourceTimeout):
        return {"status": STATUS_ERROR, "error_code": CODE_TIMEOUT}
    if isinstance(exc, BriefingContractError):
        return {"status": STATUS_ERROR, "error_code": CODE_INVALID_OUTPUT}
    return {"status": STATUS_ERROR, "error_code": CODE_SOURCE_ERROR}


# DEC-069 (exceção A): a fonte traz as mensagens mais recentes da caixa de entrada, sem
# ranking de relevância — "E-mails recentes". O id `emails_relevantes` permanece.
SECTION_LABELS = {SECTION_AGENDA: "Agenda", SECTION_EMAILS: "E-mails recentes",
                  SECTION_WEATHER: "Clima", SECTION_NEWS: "Notícias",
                  SECTION_TASKS: "Tarefas e pendências", SECTION_MKB: "MKB"}
_OVERALL = {RUN_COMPLETE: "completo", RUN_PARTIAL: "parcial", RUN_UNAVAILABLE: "sem dados"}
_STATUS = {STATUS_OK: "ok", STATUS_EMPTY: "vazio", STATUS_UNAVAILABLE: "indisponível",
           STATUS_ERROR: "erro"}


def _hora(valor: datetime, result: BriefingResult) -> str:
    """Horário no fuso da execução (o dado pode vir em UTC); data só se não for o dia."""
    local = valor.astimezone(result.started_at.tzinfo)
    return local.strftime("%H:%M" if local.date() == result.day else "%d/%m %H:%M")


def render_text(result: BriefingResult) -> str:
    """Texto determinístico, sem modelo: só o que está no resultado, com origem e horários."""
    linhas = ["Briefing de %s (%s)" % (result.day.isoformat(), _OVERALL[result.overall])]
    for s in result.sections:
        meta = [_STATUS[s.status]]
        if s.origin:
            meta.append("fonte " + s.origin)
        if s.as_of:
            meta.append("dados de " + _hora(s.as_of, result))
        meta.append("consultado " + _hora(s.fetched_at, result))
        linhas.append("%s [%s]" % (SECTION_LABELS[s.section], " · ".join(meta)))
        if s.message:
            linhas.append("  " + s.message)
        for item in s.items:
            hora = _hora(item.at, result) + " " if item.at else ""
            linhas.append("  - " + hora + item.title + (" — " + item.detail if item.detail else ""))
    return "\n".join(linhas)


FAKE_ORIGIN_PREFIX = "fake:"
FAKE_SCENARIOS = ("ok", "empty", "partial", "unavailable", "timeout", "error", "invalid", "hang")


class FakeBriefingSource:
    """Fonte determinística (sem rede, sem arquivo). Cenários: ok, empty, partial (itens com
    `partial=True`), unavailable, timeout (prazo da própria fonte), error, invalid (saída fora do
    contrato) e hang (bloqueia `hang_s` segundos, além do prazo do engine)."""

    def __init__(self, section: str, scenario: str = "ok", items=(),
                 as_of: Optional[datetime] = None, hang_s: float = 1.0) -> None:
        if section not in SECTIONS:
            raise BriefingContractError("seção desconhecida: %r" % (section,))
        if scenario not in FAKE_SCENARIOS:
            raise BriefingContractError("cenário desconhecido: %r" % (scenario,))
        self._items = tuple(items)
        if scenario in ("ok", "partial") and not self._items:
            raise BriefingContractError("cenário %s exige itens" % scenario)
        self.section = section
        self.origin = FAKE_ORIGIN_PREFIX + section
        self._scenario = scenario
        self._as_of = as_of
        self._hang_s = hang_s
        self._calls = 0

    def fetch(self, query: BriefingQuery) -> BriefingSourceData:
        self._calls += 1
        cenario = self._scenario
        if cenario == "unavailable":
            raise BriefingSourceUnavailable("fake: fonte desligada")
        if cenario == "timeout":
            raise BriefingSourceTimeout("fake: prazo da fonte esgotado")
        if cenario == "error":
            raise RuntimeError("fake: falha interna da fonte")
        if cenario == "invalid":
            return {"items": [item.title for item in self._items]}   # fora do contrato
        if cenario == "hang":
            time.sleep(self._hang_s)
        items = () if cenario == "empty" else self._items
        return BriefingSourceData(items=items, as_of=self._as_of, partial=cenario == "partial")
