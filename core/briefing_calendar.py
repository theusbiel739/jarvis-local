"""Agenda do Morning Briefing pelo Google Calendar, somente leitura (Sprint 2.3A — DEC-057).

`GoogleCalendarSource` alimenta a seção `agenda` com uma única operação: listar os eventos da
agenda PRINCIPAL do usuário (`GET /calendar/v3/calendars/primary/events`) entre hoje 00:00 e o
fim da janela (padrão: hoje + amanhã), no fuso local. Não há criar, editar, excluir, mover,
responder convite nem assinar notificações: o módulo não conhece outro endpoint nem outro verbo.
Sem SDK (o SDK expõe escrita por padrão); HTTP pela stdlib.

Escopo OAuth previsto: `calendar.events.owned.readonly`. O token vem de um `TokenProvider`
injetado (só `access_token`); nesta Sprint não existe provider real nem fluxo de login — só fakes
nos testes. Sem provider configurado, a seção fica `not_configured` (o Runtime não registra a
fonte).

Minimização: o pedido usa `fields` e recebe só id, título, status, início e fim dos eventos, o
`updated` da agenda e o marcador de próxima página. Nada de descrição, convidados, local,
anexos, Meet, notas ou histórico. Cada item: título (ou "(sem título)" quando o evento não tem
um), horário de início em `at` (eventos com hora), fim ou "dia inteiro" no detalhe e
`google-calendar:<id>` como referência técnica.

Estados: eventos → `ok`; sem eventos → `empty`; token ausente, expirado, revogado, HTTP 401 ou
403 de permissão → `unavailable/auth_required`; rede, 429, 5xx e 403 de cota → `unavailable`;
timeout → `error/timeout`; outro 4xx → `error/source_error`; resposta inválida →
`error/invalid_output`. Timeout próprio de I/O (4 s), resposta limitada a 256 KiB, cache de 5 min
só de sucesso. `urllib` só é importado na consulta real.
"""
from __future__ import annotations

import json
import time
from datetime import date, datetime, time as hora, timedelta, timezone
from typing import Callable, Optional, Protocol, Tuple
from urllib.parse import urlencode

from .briefing_contract import (MAX_REF_CHARS, MAX_TITLE_CHARS, SECTION_AGENDA,
                                BriefingContractError, BriefingItem, BriefingQuery,
                                BriefingSourceAuthRequired, BriefingSourceData,
                                BriefingSourceTimeout, BriefingSourceUnavailable)

SCOPE = "https://www.googleapis.com/auth/calendar.events.owned.readonly"
ORIGIN_GOOGLE_CALENDAR = "google-calendar"
EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
FIELDS = "items(id,summary,status,start(date,dateTime),end(date,dateTime)),updated,nextPageToken"
USER_AGENT = "JarvisLocal/2.3 (uso pessoal; briefing)"
DIAS_PADRAO = 2          # hoje + amanhã
DIAS_MAX = 7
TIMEOUT_S = 4.0
CACHE_TTL_S = 300.0
MAX_BYTES = 256 * 1024
SEM_TITULO = "(sem título)"
_COTA = {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded", "dailyLimitExceeded"}


class TokenProvider(Protocol):
    """Fornece um access token válido (só em memória). Falhas: `BriefingSourceAuthRequired`
    (sem token, expirado ou revogado), `TimeoutError`, `OSError` (rede)."""

    def access_token(self, timeout: float) -> str: ...


class _HTTPError(Exception):
    """HTTP 4xx sem relação com autorização ou cota (vira `source_error`)."""


def _http_get(url: str, token: str, timeout: float) -> Tuple[int, bytes]:
    """GET com timeout de socket. (status, corpo); em erro HTTP, o corpo (até 8 KiB) serve só
    para ler o motivo. Timeout → `TimeoutError`; outra falha de rede → `OSError`."""
    import socket
    import urllib.error
    import urllib.request
    pedido = urllib.request.Request(url, method="GET", headers={
        "Authorization": "Bearer " + token, "Accept": "application/json",
        "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
            return resposta.status, resposta.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        try:
            corpo = exc.read(8192)
        except Exception:  # noqa: BLE001
            corpo = b""
        return exc.code, corpo
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise TimeoutError("timeout") from None
        raise OSError("rede indisponível") from None
    except (socket.timeout, TimeoutError):
        raise TimeoutError("timeout") from None


def _texto(valor, limite: int) -> Optional[str]:
    texto = " ".join(str(valor).split()) if isinstance(valor, str) else ""
    if not texto:
        return None
    return texto if len(texto) <= limite else texto[:limite - 1].rstrip() + "…"


def _rfc3339(valor) -> Optional[datetime]:
    """Instante RFC 3339 com fuso; sem fuso ou inválido → None."""
    if not isinstance(valor, str):
        return None
    try:
        instante = datetime.fromisoformat(valor.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return instante if instante.utcoffset() is not None else None


def _dia(valor) -> Optional[date]:
    try:
        return date.fromisoformat(valor) if isinstance(valor, str) else None
    except ValueError:
        return None


def _hm(instante: datetime, fuso, dia: date) -> str:
    local = instante.astimezone(fuso)
    return local.strftime("%H:%M" if local.date() == dia else "%d/%m %H:%M")


def _evento(ev: dict, dia: date, fuso) -> Optional[tuple]:
    """(chave de ordenação, item) ou None se cancelado. ValueError se malformado."""
    if ev.get("status") == "cancelled":
        return None
    inicio, fim = ev.get("start"), ev.get("end") or {}
    if not isinstance(inicio, dict) or not isinstance(fim, dict):
        raise ValueError("evento sem início")
    ident = ev.get("id")
    ref = ("google-calendar:" + ident if isinstance(ident, str) and ident
           and len("google-calendar:" + ident) <= MAX_REF_CHARS else None)
    titulo = _texto(ev.get("summary"), MAX_TITLE_CHARS) or SEM_TITULO
    if "dateTime" in inicio:
        comeco = _rfc3339(inicio.get("dateTime"))
        if comeco is None:
            raise ValueError("início inválido")
        termino = _rfc3339(fim.get("dateTime"))
        dia_local = comeco.astimezone(fuso).date()
        detalhe = "até " + _hm(termino, fuso, dia_local) if termino else None
        return (max(dia_local, dia), 1, comeco.timestamp()), BriefingItem(
            titulo, detail=detalhe, at=comeco, ref=ref)
    primeiro = _dia(inicio.get("date"))
    if primeiro is None:
        raise ValueError("evento sem data")
    ultimo = _dia(fim.get("date"))
    # `end.date` do Google é exclusivo: o último dia do evento é o anterior
    ultimo = ultimo - timedelta(days=1) if ultimo and ultimo > primeiro else primeiro
    partes = ["dia inteiro"]
    if primeiro != dia:
        partes.append(primeiro.strftime("%d/%m"))
    if ultimo > primeiro:
        partes.append("até " + ultimo.strftime("%d/%m"))
    marco = datetime.combine(primeiro, hora.min, fuso).timestamp()
    return (max(primeiro, dia), 0, marco), BriefingItem(titulo, detail=" · ".join(partes), ref=ref)


def interpretar(payload, dia: date, fuso, limite: int) -> BriefingSourceData:
    """Resposta de `events.list` → itens do briefing, em ordem cronológica (no mesmo dia, os de
    dia inteiro primeiro). Devolve até `limite + 1` itens para o engine marcar `truncated`."""
    if not isinstance(payload, dict):
        raise BriefingContractError("agenda: payload não é objeto")
    eventos = payload.get("items", [])
    if not isinstance(eventos, list) or ("items" not in payload and "updated" not in payload):
        raise BriefingContractError("agenda: payload sem eventos nem atualização")
    candidatos, ruins = [], 0
    for ev in eventos:
        try:
            if not isinstance(ev, dict):
                raise ValueError("evento não é objeto")
            convertido = _evento(ev, dia, fuso)
        except (ValueError, BriefingContractError):
            ruins += 1                                 # malformado: fica de fora, resultado parcial
            continue
        if convertido is not None:                     # None = cancelado
            candidatos.append(convertido)
    if ruins and not candidatos:
        raise BriefingContractError("agenda: nenhum evento válido")
    candidatos.sort(key=lambda c: c[0])
    return BriefingSourceData(items=tuple(i for _, i in candidatos[:limite + 1]),
                              as_of=_rfc3339(payload.get("updated")), partial=bool(ruins))


def _motivo_403(corpo: bytes) -> str:
    try:
        erro = json.loads(corpo.decode("utf-8")).get("error", {})
        motivos = {e.get("reason") for e in erro.get("errors", []) if isinstance(e, dict)}
    except Exception:  # noqa: BLE001 — corpo ilegível: trata como permissão
        return "permissao"
    return "cota" if motivos & _COTA or erro.get("status") == "RESOURCE_EXHAUSTED" else "permissao"


class GoogleCalendarSource:
    """Eventos da agenda principal, read-only. `tokens` e `http_get` são injetáveis."""

    def __init__(self, tokens: TokenProvider, *, http_get: Optional[Callable] = None,
                 dias: int = DIAS_PADRAO, fuso=None, timeout_s: float = TIMEOUT_S,
                 cache_ttl_s: float = CACHE_TTL_S, relogio: Optional[Callable] = None) -> None:
        if not callable(getattr(tokens, "access_token", None)):
            raise BriefingContractError("agenda exige um provider de token")
        if isinstance(dias, bool) or not isinstance(dias, int) or not 1 <= dias <= DIAS_MAX:
            raise BriefingContractError("janela da agenda deve ter de 1 a %d dias" % DIAS_MAX)
        self.section = SECTION_AGENDA
        self.origin = ORIGIN_GOOGLE_CALENDAR
        self._tokens = tokens
        self._http_get = http_get or _http_get
        self._dias = dias
        self._fuso = fuso
        self._timeout_s = timeout_s
        self._cache_ttl_s = cache_ttl_s
        self._relogio = relogio or time.monotonic
        self._cache = None   # (expira_em, dia, dados) — só sucesso, só em memória

    def _url(self, dia: date, fuso, limite: int) -> str:
        inicio = datetime.combine(dia, hora.min, fuso)
        fim = datetime.combine(dia + timedelta(days=self._dias), hora.min, fuso)
        return EVENTS_URL + "?" + urlencode((
            ("timeMin", inicio.isoformat()), ("timeMax", fim.isoformat()),
            ("singleEvents", "true"), ("orderBy", "startTime"),
            ("maxResults", str(limite + 1)), ("fields", FIELDS)))

    def fetch(self, query: BriefingQuery) -> BriefingSourceData:
        cache = self._cache
        if cache is not None and cache[1] == query.day and self._relogio() < cache[0]:
            return cache[2]
        fuso = self._fuso or datetime.now().astimezone().tzinfo or timezone.utc
        try:
            token = self._tokens.access_token(self._timeout_s)
            status, corpo = self._http_get(self._url(query.day, fuso, query.max_items), token,
                                           self._timeout_s)
        except BriefingSourceUnavailable:
            raise                                       # inclui auth_required do provider
        except TimeoutError:
            raise BriefingSourceTimeout("agenda: timeout") from None
        except OSError:
            raise BriefingSourceUnavailable("agenda: rede indisponível") from None
        if status == 401 or (status == 403 and _motivo_403(corpo) == "permissao"):
            raise BriefingSourceAuthRequired("agenda: autorização necessária")
        if status in (403, 429) or status >= 500:
            raise BriefingSourceUnavailable("agenda: provider indisponível")
        if status != 200:
            raise _HTTPError("agenda: HTTP %d" % status)
        if not isinstance(corpo, bytes) or len(corpo) > MAX_BYTES:
            raise BriefingContractError("agenda: resposta grande demais ou inválida")
        try:
            payload = json.loads(corpo.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise BriefingContractError("agenda: JSON inválido") from None
        dados = interpretar(payload, query.day, fuso, query.max_items)
        self._cache = (self._relogio() + self._cache_ttl_s, query.day, dados)
        return dados
