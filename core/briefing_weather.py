"""Fonte real de clima do Morning Briefing (Sprint 2.2.1 — DEC-055).

`OpenMeteoSource` alimenta a seção `clima` com uma consulta HTTP GET read-only ao Open-Meteo
(`/v1/forecast`): sem chave, sem conta, uso pessoal não comercial, dados CC BY 4.0 (a origem
`open-meteo` aparece na seção). Só sai da máquina o mínimo: latitude e longitude ARREDONDADAS
para 2 casas (~1 km) e os nomes das variáveis pedidas. Nada de nome, e-mail, MKB, histórico,
planos ou qualquer conteúdo do Jarvis; o User-Agent identifica só o aplicativo.

Localização: configuração explícita por ambiente (`JARVIS_BRIEFING_WEATHER_LAT` e
`JARVIS_BRIEFING_WEATHER_LON`); sem as duas, ou inválidas, não há fonte (`clima` fica
`not_configured`). Nenhuma descoberta de localização.

Resiliência: timeout próprio de I/O (4 s por operação de socket, abaixo do prazo de 5 s do
engine), resposta limitada a 64 KiB. Timeout → `error/timeout`; DNS, rede, HTTP 429 e 5xx →
`unavailable`; outro 4xx → `error/source_error`; JSON inválido, grande demais ou sem nenhum dado
útil → `error/invalid_output`. `empty` não se aplica: clima sempre existe, e uma resposta sem
dados é defeito do provider, não ausência. Campo ausente ou nulo é omitido, nunca preenchido.

Cache curto em memória (10 min, só sucesso, por dia) para não repetir a consulta durante o QA;
a resposta bruta do provider nunca é guardada. `urllib` só é importado na consulta real.
"""
from __future__ import annotations

import json
import math
import time
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional, Tuple

from .briefing_contract import (SECTION_WEATHER, BriefingContractError, BriefingItem,
                                BriefingQuery, BriefingSourceData, BriefingSourceTimeout,
                                BriefingSourceUnavailable)

ORIGIN_OPEN_METEO = "open-meteo"
ENDPOINT = "https://api.open-meteo.com/v1/forecast"
USER_AGENT = "JarvisLocal/2.2 (uso pessoal; briefing)"
ENV_LAT = "JARVIS_BRIEFING_WEATHER_LAT"
ENV_LON = "JARVIS_BRIEFING_WEATHER_LON"
REASON_LOCATION_MISSING = "location_missing"
REASON_LOCATION_INVALID = "location_invalid"
TIMEOUT_S = 4.0
CACHE_TTL_S = 600.0
MAX_BYTES = 64 * 1024
_CASAS = 2   # precisão enviada: ~1,1 km, suficiente para a grade do modelo

# Códigos WMO documentados pelo Open-Meteo. Código fora da tabela → sem texto de condição.
WMO_PT = {
    0: "céu limpo", 1: "predominantemente limpo", 2: "parcialmente nublado", 3: "nublado",
    45: "nevoeiro", 48: "nevoeiro com geada", 51: "garoa fraca", 53: "garoa moderada",
    55: "garoa intensa", 56: "garoa congelante fraca", 57: "garoa congelante intensa",
    61: "chuva fraca", 63: "chuva moderada", 65: "chuva forte", 66: "chuva congelante fraca",
    67: "chuva congelante forte", 71: "neve fraca", 73: "neve moderada", 75: "neve forte",
    77: "grãos de neve", 80: "pancadas de chuva fracas", 81: "pancadas de chuva moderadas",
    82: "pancadas de chuva violentas", 85: "pancadas de neve fracas",
    86: "pancadas de neve fortes", 95: "trovoada", 96: "trovoada com granizo fraco",
    99: "trovoada com granizo forte",
}


class _HTTPError(Exception):
    """HTTP 4xx que não é limite de uso: pedido recusado pelo provider (vira `source_error`)."""


def _http_get(url: str, timeout: float) -> Tuple[int, bytes]:
    """GET com timeout de socket. Devolve (status, corpo); timeout vira `TimeoutError` e
    qualquer outra falha de rede vira `OSError` — sem detalhes (nunca expostos)."""
    import socket
    import urllib.error
    import urllib.request
    pedido = urllib.request.Request(url, method="GET", headers={
        "User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
            return resposta.status, resposta.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as exc:
        return exc.code, b""
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (socket.timeout, TimeoutError)):
            raise TimeoutError("timeout") from None
        raise OSError("rede indisponível") from None
    except (socket.timeout, TimeoutError):
        raise TimeoutError("timeout") from None


def _numero(valor) -> Optional[float]:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor):
        return None
    return float(valor)


def _graus(valor: float) -> str:
    return ("%g" % valor).replace(".", ",") + " °C"


def _instante(texto, fuso) -> Optional[datetime]:
    """Horário do provider com o deslocamento informado por ele; sem fuso conhecido → None."""
    if not isinstance(texto, str):
        return None
    try:
        local = datetime.fromisoformat(texto)
    except ValueError:
        return None
    if local.tzinfo is not None:
        return local
    return local.replace(tzinfo=fuso) if fuso is not None else None


def _primeiro(diario: dict, chave: str):
    serie = diario.get(chave)
    return serie[0] if isinstance(serie, list) and serie else None


def interpretar(payload, dia: date) -> BriefingSourceData:
    """Resposta do Open-Meteo → dados do briefing. Só o que veio, nada inventado."""
    if not isinstance(payload, dict):
        raise BriefingContractError("payload não é objeto")
    deslocamento = payload.get("utc_offset_seconds")
    fuso = (timezone(timedelta(seconds=deslocamento))
            if isinstance(deslocamento, int) and not isinstance(deslocamento, bool)
            and abs(deslocamento) <= 18 * 3600 else None)
    itens, faltas = [], 0 if fuso is not None else 1
    atual = payload.get("current") if isinstance(payload.get("current"), dict) else None
    as_of = None
    if atual is None:
        faltas += 1
    else:
        temp = _numero(atual.get("temperature_2m"))
        codigo = atual.get("weather_code")
        condicao = WMO_PT.get(codigo) if isinstance(codigo, int) else None
        faltas += (temp is None) + (condicao is None)
        as_of = _instante(atual.get("time"), fuso)
        partes = [p for p in (temp is not None and _graus(temp), condicao) if p]
        if partes:
            itens.append(BriefingItem("Agora: " + ", ".join(partes), at=as_of,
                                      ref="open-meteo:current"))
    diario = payload.get("daily") if isinstance(payload.get("daily"), dict) else None
    if diario is None:
        faltas += 1
    else:
        minima = _numero(_primeiro(diario, "temperature_2m_min"))
        maxima = _numero(_primeiro(diario, "temperature_2m_max"))
        chuva = _numero(_primeiro(diario, "precipitation_probability_max"))
        faltas += (minima is None) + (maxima is None) + (chuva is None)
        partes = [p for p in (minima is not None and "mín " + _graus(minima),
                              maxima is not None and "máx " + _graus(maxima),
                              chuva is not None and "chance de chuva %g%%" % chuva) if p]
        quando = _primeiro(diario, "time")
        try:
            data = date.fromisoformat(quando) if isinstance(quando, str) else None
        except ValueError:
            data = None
        if partes and data is not None:
            rotulo = "Hoje" if data == dia else "Previsão de " + data.strftime("%d/%m")
            itens.append(BriefingItem(rotulo + ": " + " · ".join(partes),
                                      ref="open-meteo:daily:" + data.isoformat()))
        elif partes:
            faltas += 1                              # sem a data, não dá para dizer de quando é
    if not itens:
        raise BriefingContractError("resposta sem dados úteis")
    return BriefingSourceData(items=tuple(itens), as_of=as_of, partial=faltas > 0)


class OpenMeteoSource:
    """Clima do dia pelo Open-Meteo, read-only. `http_get` é injetável (testes usam fake)."""

    def __init__(self, latitude: float, longitude: float, *,
                 http_get: Optional[Callable] = None, timeout_s: float = TIMEOUT_S,
                 cache_ttl_s: float = CACHE_TTL_S, relogio: Optional[Callable] = None) -> None:
        lat, lon = _numero(latitude), _numero(longitude)
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise BriefingContractError("localização inválida")
        self.section = SECTION_WEATHER
        self.origin = ORIGIN_OPEN_METEO
        self._url = ENDPOINT + "?" + "&".join((
            "latitude=%.*f" % (_CASAS, lat), "longitude=%.*f" % (_CASAS, lon),
            "current=temperature_2m,weather_code",
            "daily=temperature_2m_min,temperature_2m_max,precipitation_probability_max",
            "timezone=auto", "forecast_days=1", "temperature_unit=celsius"))
        self._http_get = http_get or _http_get
        self._timeout_s = timeout_s
        self._cache_ttl_s = cache_ttl_s
        self._relogio = relogio or time.monotonic
        self._cache = None   # (expira_em, dia, dados) — só sucesso, só em memória

    def fetch(self, query: BriefingQuery) -> BriefingSourceData:
        cache = self._cache
        if cache is not None and cache[1] == query.day and self._relogio() < cache[0]:
            return cache[2]
        try:
            status, corpo = self._http_get(self._url, self._timeout_s)
        except TimeoutError:
            raise BriefingSourceTimeout("clima: timeout") from None
        except OSError:
            raise BriefingSourceUnavailable("clima: rede indisponível") from None
        if status == 429 or status >= 500:
            raise BriefingSourceUnavailable("clima: provider indisponível")
        if status != 200:
            raise _HTTPError("clima: HTTP %d" % status)
        if not isinstance(corpo, bytes) or len(corpo) > MAX_BYTES:
            raise BriefingContractError("clima: resposta grande demais ou inválida")
        try:
            payload = json.loads(corpo.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            raise BriefingContractError("clima: JSON inválido") from None
        dados = interpretar(payload, query.day)
        self._cache = (self._relogio() + self._cache_ttl_s, query.day, dados)
        return dados


def configuracao_clima(env) -> Tuple[Optional[Tuple[float, float]], Optional[str]]:
    """((lat, lon), None) ou (None, motivo). Só lê as duas variáveis explícitas."""
    lat, lon = (env.get(ENV_LAT, "").strip(), env.get(ENV_LON, "").strip())
    if not lat and not lon:
        return None, REASON_LOCATION_MISSING
    try:
        coords = (float(lat), float(lon))
    except ValueError:
        return None, REASON_LOCATION_INVALID
    if not all(math.isfinite(c) for c in coords) or not (
            -90 <= coords[0] <= 90 and -180 <= coords[1] <= 180):
        return None, REASON_LOCATION_INVALID
    return coords, None


def fonte_clima(env) -> Tuple[Optional[OpenMeteoSource], Optional[str]]:
    """Fonte de clima configurada por ambiente, ou (None, motivo)."""
    coords, motivo = configuracao_clima(env)
    if coords is None:
        return None, motivo
    return OpenMeteoSource(*coords), None
