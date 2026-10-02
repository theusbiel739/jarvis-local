"""Fonte real de notícias do Morning Briefing (Sprint 2.2.2 — DEC-056).

`AgenciaBrasilSource` alimenta a seção `noticias` com o RSS oficial "Últimas notícias" da
Agência Brasil (EBC): um GET read-only a uma URL fixa, sem chave, sem conta e sem parâmetro.
Nada sai da máquina além do próprio pedido; o User-Agent identifica só o aplicativo.

Regra de uso conservadora (sem assumir versão de licença): cada item traz só título, data/hora,
categoria (quando o feed informa), link para a publicação original e a atribuição
"Agência Brasil". Corpo, descrição e resumo da matéria nunca entram. Sem fallback para HTML.

Seleção determinística, sem perfil, histórico ou MKB: itens com título, link do domínio da
Agência Brasil e data válida; publicados no dia do briefing ou no anterior; sem duplicatas (link
normalizado ou título); os mais recentes primeiro; no máximo `LIMITE` itens.

Ligada só por opt-in explícito (`JARVIS_BRIEFING_NEWS=1`). Resiliência: timeout próprio de I/O
(4 s), resposta limitada a 512 KiB, documento com DOCTYPE ou ENTITY recusado antes do parse.
Timeout → `error/timeout`; rede, HTTP 429 e 5xx → `unavailable`; outro 4xx →
`error/source_error`; XML inválido ou só itens inválidos → `error/invalid_output`; feed sem itens
recentes → `empty`. Cache em memória de 15 min, só de sucesso. `urllib` só na consulta real.
"""
from __future__ import annotations

import html
import re
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from typing import Callable, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

from .briefing_contract import (MAX_REF_CHARS, MAX_TITLE_CHARS, SECTION_NEWS,
                                BriefingContractError, BriefingItem, BriefingQuery,
                                BriefingSourceData, BriefingSourceTimeout,
                                BriefingSourceUnavailable)

ORIGIN_AGENCIA_BRASIL = "agencia-brasil"
VEICULO = "Agência Brasil"
FEED_URL = "https://agenciabrasil.ebc.com.br/rss/ultimasnoticias/feed.xml"
DOMINIO = "agenciabrasil.ebc.com.br"
USER_AGENT = "JarvisLocal/2.2 (uso pessoal; briefing)"
ENV_NEWS = "JARVIS_BRIEFING_NEWS"
REASON_NEWS_DISABLED = "news_disabled"
LIMITE = 5
TIMEOUT_S = 4.0
CACHE_TTL_S = 900.0
MAX_BYTES = 512 * 1024
_DECLARACAO = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_TAG = re.compile(r"<[^>]*>")


class _HTTPError(Exception):
    """HTTP 4xx que não é limite de uso (vira `source_error`)."""


def _http_get(url: str, timeout: float) -> Tuple[int, bytes]:
    """GET com timeout de socket. (status, corpo); timeout → `TimeoutError`; outra falha de
    rede → `OSError`, sem detalhes."""
    import socket
    import urllib.error
    import urllib.request
    pedido = urllib.request.Request(url, method="GET", headers={
        "User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, text/xml"})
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


def _texto(valor: Optional[str], limite: int) -> Optional[str]:
    """Uma linha, sem marcação HTML, cortada no limite."""
    texto = " ".join(html.unescape(_TAG.sub(" ", valor or "")).split())
    if not texto:
        return None
    return texto if len(texto) <= limite else texto[:limite - 1].rstrip() + "…"


def _quando(valor: Optional[str]) -> Optional[datetime]:
    """Data RFC 822 do RSS com fuso; sem fuso ou inválida → None (nunca inventada)."""
    from email.utils import parsedate_to_datetime   # aqui: o módulo carrega `socket`
    try:
        data = parsedate_to_datetime((valor or "").strip())
    except (TypeError, ValueError, IndexError):
        return None
    return data if data is not None and data.utcoffset() is not None else None


def _link(valor: Optional[str]) -> Optional[str]:
    """Link https do domínio da Agência Brasil, sem query nem fragmento; senão None."""
    try:
        partes = urlsplit((valor or "").strip())
    except ValueError:
        return None
    if partes.scheme != "https" or (partes.hostname or "").lower() != DOMINIO:
        return None
    link = urlunsplit(("https", DOMINIO, partes.path or "/", "", ""))
    return link if len(link) <= MAX_REF_CHARS else None


def interpretar(corpo: bytes, dia: date, limite: int = LIMITE) -> BriefingSourceData:
    """RSS da Agência Brasil → itens do briefing. Só título, data, categoria, link e veículo."""
    if _DECLARACAO.search(corpo):
        raise BriefingContractError("notícias: DOCTYPE/ENTITY não é aceito")
    try:
        raiz = ET.fromstring(corpo)
    except ET.ParseError:
        raise BriefingContractError("notícias: XML inválido") from None
    canal = raiz.find("channel") if raiz.tag == "rss" else None
    if canal is None:
        raise BriefingContractError("notícias: não é RSS")
    candidatos, invalidos, antigos = [], 0, 0
    for ordem, item in enumerate(canal.findall("item")):
        titulo = _texto(item.findtext("title"), MAX_TITLE_CHARS)
        link = _link(item.findtext("link"))
        quando = _quando(item.findtext("pubDate"))
        if titulo is None or link is None or quando is None:
            invalidos += 1
        elif quando.date() < dia - timedelta(days=1):
            antigos += 1                               # antiga demais para o briefing do dia
        else:
            candidatos.append((quando, ordem, titulo, link,
                               _texto(item.findtext("category"), 40)))
    if invalidos and not candidatos and not antigos:
        raise BriefingContractError("notícias: nenhum item válido")
    candidatos.sort(key=lambda c: (-c[0].timestamp(), c[1]))   # mais recente; empate: ordem
    itens, vistos = [], set()
    for quando, _, titulo, link, categoria in candidatos:
        chaves = {link.lower().rstrip("/"), titulo.casefold()}
        if chaves & vistos:
            continue                                   # duplicata: fica a mais recente
        vistos |= chaves
        itens.append(BriefingItem(titulo, at=quando, ref=link,
                                  detail=VEICULO + (" · " + categoria if categoria else "")))
        if len(itens) == limite:
            break
    return BriefingSourceData(items=tuple(itens), as_of=_quando(canal.findtext("lastBuildDate")),
                              partial=bool(invalidos and itens))


class AgenciaBrasilSource:
    """Notícias recentes da Agência Brasil, read-only. `http_get` injetável (testes: fake)."""

    def __init__(self, *, http_get: Optional[Callable] = None, timeout_s: float = TIMEOUT_S,
                 cache_ttl_s: float = CACHE_TTL_S, relogio: Optional[Callable] = None) -> None:
        self.section = SECTION_NEWS
        self.origin = ORIGIN_AGENCIA_BRASIL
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
            status, corpo = self._http_get(FEED_URL, self._timeout_s)
        except TimeoutError:
            raise BriefingSourceTimeout("notícias: timeout") from None
        except OSError:
            raise BriefingSourceUnavailable("notícias: rede indisponível") from None
        if status == 429 or status >= 500:
            raise BriefingSourceUnavailable("notícias: fonte indisponível")
        if status != 200:
            raise _HTTPError("notícias: HTTP %d" % status)
        if not isinstance(corpo, bytes) or len(corpo) > MAX_BYTES:
            raise BriefingContractError("notícias: resposta grande demais ou inválida")
        dados = interpretar(corpo, query.day, min(LIMITE, query.max_items))
        self._cache = (self._relogio() + self._cache_ttl_s, query.day, dados)
        return dados


def fonte_noticias(env) -> Tuple[Optional[AgenciaBrasilSource], Optional[str]]:
    """Fonte de notícias só com opt-in explícito; senão (None, motivo)."""
    if env.get(ENV_NEWS, "").strip() != "1":
        return None, REASON_NEWS_DISABLED
    return AgenciaBrasilSource(), None
