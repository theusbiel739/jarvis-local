"""Morning Briefing no Runtime — execução manual e read-only (Sprint 2.1; DEC-053).

Uma instância por servidor (`criar_servidor` → `servidor.jarvis_briefing`). `run()` executa o
`BriefingEngine` sob um lock NÃO bloqueante: uma execução por vez, e a segunda recebe
`already_running` na hora, sem fila e sem espera. Grava em `operational_events` só o resumo
operacional da execução (`BriefingResult.to_diagnostics()`: horários, duração, estados,
códigos, origens e contagens) e devolve o briefing completo apenas ao chamador. Nunca persiste
o corpo do briefing; sem scheduler, notificação, modelo, rede, Approval Gate, Developer ou
mutação.

Produção (Sprints 2.2 a 2.2.2, DEC-054 a DEC-056): `fontes_de_producao` registra só fontes
reais, disponíveis e válidas — pendências locais (`tarefas_pendencias`), clima do Open-Meteo com
localização configurada (`clima`) e notícias da Agência Brasil com opt-in (`noticias`); as demais
seções saem `not_configured`, com o motivo no diagnostics. Fonte falsa (`FakeBriefingSource` ou
origem `fake:`) é recusada por esta classe sempre, também nos testes: o Runtime nunca serve dado
falso.

Requisito para a primeira fonte real: o próprio adapter precisa de timeout e cancelamento de
I/O. O engine abandona a consulta no prazo, mas não interrompe a thread.
"""
from __future__ import annotations

import json
import os
import threading
from typing import Optional, Tuple

from .briefing_contract import (DEFAULT_MAX_ITEMS, DEFAULT_SOURCE_TIMEOUT_S, MAX_ITEMS,
                                RUN_PARTIAL, BriefingContractError, BriefingRequest,
                                BriefingResult)
from .briefing_engine import (FAKE_ORIGIN_PREFIX, SECTION_LABELS, BriefingEngine,
                              FakeBriefingSource, render_text)
from .briefing_news import fonte_noticias
from .briefing_sources import fonte_pendencias_local
from .briefing_weather import fonte_clima

EVENT = "briefing_run"
MODULE = "briefing"
RUN_OK = "ok"
RUN_ALREADY_RUNNING = "already_running"

# Limite de itens por seção no Runtime (1..MAX_ITEMS); inválido ou ausente → padrão.
ENV_MAX_ITEMS = "JARVIS_BRIEFING_MAX_ITEMS"

# Por que uma seção não tem fonte no Runtime (códigos curtos para o diagnostics).
# Agenda (Sprint 2.3A) e e-mails (2.3B): cada uma só com o JSON do PRÓPRIO cliente OAuth
# indicado explicitamente. O módulo OAuth (e o Keychain) só é carregado quando a variável existe.
ENV_GOOGLE_CLIENT = "JARVIS_GOOGLE_OAUTH_CLIENT_FILE"
ENV_GOOGLE_GMAIL_CLIENT = "JARVIS_GOOGLE_GMAIL_OAUTH_CLIENT_FILE"
REASON_OAUTH_CLIENT_MISSING = "oauth_client_missing"
REASON_NO_STRUCTURED_SOURCE = "no_structured_source"  # MKB: sem estrutura de "hoje" (DEC-054)
REASON_STORE_UNAVAILABLE = "store_unavailable"      # pendências: Runtime sem persistência


def _recusar_fonte_falsa(source) -> None:
    origin = getattr(source, "origin", None)
    if isinstance(source, FakeBriefingSource) or (
            isinstance(origin, str) and origin.startswith(FAKE_ORIGIN_PREFIX)):
        raise BriefingContractError("fonte falsa não é permitida no Runtime")


def briefing_payload(result: BriefingResult) -> dict:
    """Briefing para o chamador: texto, seções, estados, origens, horários e itens."""
    return {
        "request_id": result.request_id,
        "day": result.day.isoformat(),
        "started_at": result.started_at.isoformat(),
        "finished_at": result.finished_at.isoformat(),
        "duration_ms": result.duration_ms,
        "overall": result.overall,
        "partial": result.overall == RUN_PARTIAL,
        "cloud_used": False,
        "text": render_text(result),
        "sections": [{
            "section": s.section, "label": SECTION_LABELS[s.section], "status": s.status,
            "error_code": s.error_code, "message": s.message, "origin": s.origin,
            "fetched_at": s.fetched_at.isoformat(),
            "as_of": s.as_of.isoformat() if s.as_of else None,
            "duration_ms": s.duration_ms, "partial": s.partial, "truncated": s.truncated,
            "items": [{"title": i.title, "detail": i.detail,
                       "at": i.at.isoformat() if i.at else None, "ref": i.ref}
                      for i in s.items],
        } for s in result.sections],
    }


class BriefingRuntime:
    """Engine + lock de execução + resumo da última execução (RAM, sem conteúdo)."""

    def __init__(self, sources=(), *, store=None,
                 source_timeout_s: float = DEFAULT_SOURCE_TIMEOUT_S,
                 max_items: int = DEFAULT_MAX_ITEMS, unconfigured_reasons=None,
                 clock=None, timer=None) -> None:
        sources = tuple(sources)
        for source in sources:
            _recusar_fonte_falsa(source)
        self._engine = BriefingEngine(sources, clock=clock, timer=timer)
        self._request = BriefingRequest(source_timeout_s=source_timeout_s, max_items=max_items)
        self._store = store
        self._lock = threading.Lock()
        self._last: Optional[dict] = None
        self._sections = tuple(s.section for s in sources)
        self._motivos = {k: v for k, v in dict(unconfigured_reasons or {}).items()
                         if k not in self._sections and v}
        self.configured_sources = len(sources)

    def run(self) -> Tuple[str, Optional[dict]]:
        """(`ok`, briefing) ou (`already_running`, None) se outra execução está em curso."""
        if not self._lock.acquire(blocking=False):
            return RUN_ALREADY_RUNNING, None
        try:
            result = self._engine.run(self._request)
            resumo = result.to_diagnostics()
            persisted = self._registrar(result.request_id, resumo)
            self._last = dict(resumo, persisted=persisted)
            return RUN_OK, dict(briefing_payload(result), persisted=persisted)
        finally:
            self._lock.release()

    def _registrar(self, request_id: str, resumo: dict) -> bool:
        if self._store is None:
            return False
        try:
            self._store.salvar_evento(request_id, modulo=MODULE, evento=EVENT,
                                      detalhe=json.dumps(resumo, sort_keys=True))
        except Exception:  # noqa: BLE001 — sem registro o briefing segue; nunca derruba a execução
            return False
        return True

    def diagnostics(self) -> dict:
        """Só metadados: nunca item, título, texto, prompt ou MKB."""
        last = self._last
        return {
            "enabled": True,
            "configured_sources": self.configured_sources,
            "configured_sections": list(self._sections),
            "not_configured_reasons": dict(self._motivos),
            "max_items": self._request.max_items,
            "running": self._lock.locked(),
            "last_run_at": last["started_at"] if last else None,
            "last_duration_ms": last["duration_ms"] if last else None,
            "last_overall_status": last["overall"] if last else None,
            "last_partial": last["overall"] == RUN_PARTIAL if last else None,
            "last_sections": ({s["section"]: s["status"] for s in last["sections"]}
                              if last else {}),
            "last_degraded_sections": last["degraded_sections"] if last else [],
            # por seção: estado, erro seguro, validade dos dados e latência (sem conteúdo)
            "last_section_details": ({s["section"]: {
                "status": s["status"], "error_code": s["error_code"], "as_of": s["as_of"],
                "latency_ms": s["duration_ms"], "items": s["items"]}
                for s in last["sections"]} if last else {}),
            "last_persisted": last["persisted"] if last else None,
            "cloud_used": False,
        }


def _ambiente(env=None):
    return os.environ if env is None else env


def _agenda(env=None):
    """(fonte, None) ou (None, motivo). Sem a variável, nada de OAuth é carregado."""
    if not _ambiente(env).get(ENV_GOOGLE_CLIENT, "").strip():
        return None, REASON_OAUTH_CLIENT_MISSING
    from .google_oauth import fonte_agenda
    return fonte_agenda(_ambiente(env))


def _emails(env=None):
    """(fonte, None) ou (None, motivo). Sem a variável do Gmail, nada de OAuth é carregado."""
    if not _ambiente(env).get(ENV_GOOGLE_GMAIL_CLIENT, "").strip():
        return None, REASON_OAUTH_CLIENT_MISSING
    from .google_oauth import fonte_emails
    return fonte_emails(_ambiente(env))


def fontes_de_producao(store, memory=None, env=None) -> tuple:
    """Fontes reais do Runtime, só se disponíveis e válidas: pendências locais (Sprint 2.2),
    clima do Open-Meteo com localização configurada (2.2.1) e notícias da Agência Brasil com
    opt-in explícito (2.2.2), agenda do Google Calendar (2.3A) e e-mails do Gmail só com
    metadados (2.3B), cada uma com o próprio cliente OAuth configurado. `mkb` fica
    `not_configured` (sem estrutura de "hoje")."""
    pendencias = fonte_pendencias_local(store, memory)
    clima, _ = fonte_clima(_ambiente(env))
    noticias, _ = fonte_noticias(_ambiente(env))
    agenda, _ = _agenda(env)
    emails, _ = _emails(env)
    return tuple(f for f in (pendencias, clima, noticias, agenda, emails) if f is not None)


def motivos_sem_fonte(store, env=None) -> dict:
    """Código do motivo por seção sem fonte (só metadado; nunca a localização)."""
    _, motivo_clima = fonte_clima(_ambiente(env))
    _, motivo_noticias = fonte_noticias(_ambiente(env))
    _, motivo_agenda = _agenda(env)
    _, motivo_emails = _emails(env)
    motivos = {"agenda": motivo_agenda, "emails_relevantes": motivo_emails,
               "noticias": motivo_noticias, "mkb": REASON_NO_STRUCTURED_SOURCE,
               "clima": motivo_clima}
    if store is None:
        motivos["tarefas_pendencias"] = REASON_STORE_UNAVAILABLE
    return motivos


def _max_items(env=None) -> int:
    valor = _ambiente(env).get(ENV_MAX_ITEMS, "")
    try:
        n = int(str(valor).strip())
    except ValueError:
        return DEFAULT_MAX_ITEMS
    return n if 1 <= n <= MAX_ITEMS else DEFAULT_MAX_ITEMS


def criar_briefing_producao(store, memory=None, env=None) -> BriefingRuntime:
    """Instância do Runtime produtivo: só `fontes_de_producao` e o limite configurado."""
    return BriefingRuntime(fontes_de_producao(store, memory, env), store=store,
                           max_items=_max_items(env),
                           unconfigured_reasons=motivos_sem_fonte(store, env))
