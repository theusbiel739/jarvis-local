"""E-mails do Morning Briefing pelo Gmail, somente leitura e só metadados (Sprint 2.3B — DEC-058).

`GmailMetadataSource` alimenta `emails_relevantes` sem ler corpo, anexo, snippet ou HTML. Scope
previsto: `gmail.metadata` (restricted no Google; vê labels e headers, nunca o corpo). Só duas
operações de leitura, sempre GET:
1. `users/me/messages` com `labelIds=INBOX` e `includeSpamTrash=false` (o scope não permite
   `q`), pedindo só `messages(id,threadId)`;
2. `users/me/messages/{id}` com `format=metadata`, `metadataHeaders` = From, Subject e Date e
   `fields=id,threadId,labelIds,payload/headers` (sem snippet), uma por conversa selecionada.
No máximo 1 + `LIMITE` chamadas por briefing. Sem modificar, marcar, mover, rotular, apagar ou
enviar: o módulo não conhece outro endpoint nem outro verbo.

Seleção determinística, sem IA, MKB, histórico ou perfil: a ordem do Gmail (mais recentes
primeiro); uma mensagem por conversa (a primeira listada); no máximo `LIMITE`; descarta SPAM e
TRASH e mensagens com `Date` anterior a ontem (fuso local). Marca "não lida" e "importante" só se
o label vier na própria mensagem. Item: assunto (ou "(sem assunto)"), "de <nome ou endereço>"
mais as marcas, `Date` em `at` e `gmail:<id>` como referência técnica (só no briefing local).

Estados: mensagens → `ok`; nada recente → `empty`; token ausente/revogado, 401 ou 403 de permissão
→ `unavailable/auth_required`; rede, 429, 5xx e 403 de cota → `unavailable`; timeout →
`error/timeout`; resposta inválida → `error/invalid_output`; mensagem que sumiu entre as chamadas
(404) ou com header faltando → `partial`. Token por `TokenProvider` injetado; HTTP pela stdlib
(o GET do Google é o mesmo da agenda). Cache de 5 min só de sucesso.
"""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta
from typing import Callable, Optional
from urllib.parse import quote, urlencode

from .briefing_calendar import TokenProvider, _http_get as _google_get, _motivo_403
from .briefing_contract import (MAX_DETAIL_CHARS, MAX_REF_CHARS, MAX_TITLE_CHARS,
                                SECTION_EMAILS, BriefingContractError, BriefingItem,
                                BriefingQuery, BriefingSourceAuthRequired, BriefingSourceData,
                                BriefingSourceTimeout, BriefingSourceUnavailable)

SCOPE = "https://www.googleapis.com/auth/gmail.metadata"
ORIGIN_GMAIL = "gmail"
API = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
HEADERS = ("From", "Subject", "Date")
LIST_FIELDS = "messages(id,threadId),nextPageToken"
GET_FIELDS = "id,threadId,labelIds,payload/headers"
LIMITE = 5
TIMEOUT_S = 3.0
CACHE_TTL_S = 300.0
MAX_BYTES = 256 * 1024
SEM_ASSUNTO = "(sem assunto)"
_FORA = {"SPAM", "TRASH"}


class _HTTPError(Exception):
    """HTTP 4xx sem relação com autorização ou cota (vira `source_error`)."""


def _texto(valor, limite: int) -> Optional[str]:
    if not isinstance(valor, str):
        return None
    if "=?" in valor:                                  # header MIME codificado (RFC 2047)
        try:
            from email.header import decode_header, make_header
            valor = str(make_header(decode_header(valor)))
        except Exception:  # noqa: BLE001 — mantém o texto como veio
            pass
    texto = " ".join(valor.split())
    if not texto:
        return None
    return texto if len(texto) <= limite else texto[:limite - 1].rstrip() + "…"


def _remetente(valor) -> Optional[str]:
    """Nome de exibição; sem nome, o endereço."""
    if not isinstance(valor, str):
        return None
    from email.utils import parseaddr                  # aqui: o módulo carrega `socket`
    nome, endereco = parseaddr(valor)
    return _texto(nome, 80) or _texto(endereco, 80)


def _quando(valor) -> Optional[datetime]:
    if not isinstance(valor, str):
        return None
    from email.utils import parsedate_to_datetime
    try:
        data = parsedate_to_datetime(valor.strip())
    except (TypeError, ValueError, IndexError):
        return None
    return data if data is not None and data.utcoffset() is not None else None


def _json(corpo) -> object:
    if not isinstance(corpo, bytes) or len(corpo) > MAX_BYTES:
        raise BriefingContractError("gmail: resposta grande demais ou inválida")
    try:
        return json.loads(corpo.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise BriefingContractError("gmail: JSON inválido") from None


def item_de(mensagem, dia: date, fuso) -> Optional[BriefingItem]:
    """Mensagem (metadados) → item, ou None se fica fora (SPAM/TRASH ou antiga).
    ValueError se malformada."""
    if not isinstance(mensagem, dict) or not isinstance(mensagem.get("id"), str):
        raise ValueError("mensagem sem id")
    rotulos = mensagem.get("labelIds") or []
    if not isinstance(rotulos, list):
        raise ValueError("labels inválidos")
    if _FORA & set(rotulos):
        return None
    headers = (mensagem.get("payload") or {}).get("headers") or []
    if not isinstance(headers, list):
        raise ValueError("headers inválidos")
    valores = {}
    for h in headers:
        if isinstance(h, dict) and h.get("name") in HEADERS and h.get("name") not in valores:
            valores[h["name"]] = h.get("value")
    quando = _quando(valores.get("Date"))
    if quando is not None and quando.astimezone(fuso).date() < dia - timedelta(days=1):
        return None                                        # antiga demais para o briefing
    marcas = [m for rotulo, m in (("UNREAD", "não lida"), ("IMPORTANT", "importante"))
              if rotulo in rotulos]
    de = _remetente(valores.get("From"))
    detalhe = " · ".join(([("de " + de)] if de else []) + marcas) or None
    ref = "gmail:" + mensagem["id"]
    return BriefingItem(_texto(valores.get("Subject"), MAX_TITLE_CHARS) or SEM_ASSUNTO,
                        detail=detalhe[:MAX_DETAIL_CHARS] if detalhe else None, at=quando,
                        ref=ref if len(ref) <= MAX_REF_CHARS else None)


def _completa(mensagem) -> bool:
    nomes = {h.get("name") for h in ((mensagem.get("payload") or {}).get("headers") or [])
             if isinstance(h, dict) and h.get("value")}
    return set(HEADERS) <= nomes


class GmailMetadataSource:
    """Metadados das mensagens recentes da caixa de entrada, read-only."""

    def __init__(self, tokens: TokenProvider, *, http_get: Optional[Callable] = None,
                 limite: int = LIMITE, fuso=None, timeout_s: float = TIMEOUT_S,
                 cache_ttl_s: float = CACHE_TTL_S, relogio: Optional[Callable] = None) -> None:
        if not callable(getattr(tokens, "access_token", None)):
            raise BriefingContractError("gmail exige um provider de token")
        if isinstance(limite, bool) or not isinstance(limite, int) or not 1 <= limite <= LIMITE:
            raise BriefingContractError("limite do gmail deve ser de 1 a %d" % LIMITE)
        self.section = SECTION_EMAILS
        self.origin = ORIGIN_GMAIL
        self._tokens = tokens
        self._http_get = http_get or _google_get
        self._limite = limite
        self._fuso = fuso
        self._timeout_s = timeout_s
        self._cache_ttl_s = cache_ttl_s
        self._relogio = relogio or time.monotonic
        self._cache = None   # (expira_em, dia, dados) — só sucesso, só em memória

    def _get(self, url: str, token: str, ausente_ok: bool = False):
        try:
            status, corpo = self._http_get(url, token, self._timeout_s)
        except TimeoutError:
            raise BriefingSourceTimeout("gmail: timeout") from None
        except OSError:
            raise BriefingSourceUnavailable("gmail: rede indisponível") from None
        if status == 401 or (status == 403 and _motivo_403(corpo) == "permissao"):
            raise BriefingSourceAuthRequired("gmail: autorização necessária")
        if status in (403, 429) or status >= 500:
            raise BriefingSourceUnavailable("gmail: provider indisponível")
        if status == 404 and ausente_ok:
            return None
        if status != 200:
            raise _HTTPError("gmail: HTTP %d" % status)
        return _json(corpo)

    def fetch(self, query: BriefingQuery) -> BriefingSourceData:
        cache = self._cache
        if cache is not None and cache[1] == query.day and self._relogio() < cache[0]:
            return cache[2]
        fuso = self._fuso or datetime.now().astimezone().tzinfo
        limite = min(self._limite, query.max_items)
        try:
            token = self._tokens.access_token(self._timeout_s)
        except BriefingSourceUnavailable:
            raise
        except TimeoutError:
            raise BriefingSourceTimeout("gmail: timeout") from None
        except OSError:
            raise BriefingSourceUnavailable("gmail: rede indisponível") from None
        lista = self._get(API + "?" + urlencode((
            ("labelIds", "INBOX"), ("includeSpamTrash", "false"),
            ("maxResults", str(min(20, limite * 3))), ("fields", LIST_FIELDS))), token)
        mensagens = lista.get("messages", []) if isinstance(lista, dict) else None
        if not isinstance(mensagens, list):
            raise BriefingContractError("gmail: lista inválida")
        escolhidas, conversas = [], set()
        for m in mensagens:                                # mais recentes primeiro (ordem do Gmail)
            if not isinstance(m, dict) or not isinstance(m.get("id"), str):
                raise BriefingContractError("gmail: mensagem sem id na lista")
            conversa = m.get("threadId") or m["id"]
            if conversa in conversas:
                continue
            conversas.add(conversa)
            escolhidas.append(m["id"])
            if len(escolhidas) == limite:
                break
        itens, parcial = [], False
        for ident in escolhidas:
            mensagem = self._get(API + "/" + quote(ident, safe="") + "?" + urlencode((
                ("format", "metadata"), ("metadataHeaders", "From"),
                ("metadataHeaders", "Subject"), ("metadataHeaders", "Date"),
                ("fields", GET_FIELDS))), token, ausente_ok=True)
            if mensagem is None:                           # sumiu entre as chamadas
                parcial = True
                continue
            try:
                item = item_de(mensagem, query.day, fuso)
            except (ValueError, BriefingContractError):
                parcial = True
                continue
            parcial = parcial or (item is not None and not _completa(mensagem))
            if item is not None:
                itens.append(item)
        if parcial and not itens and escolhidas:
            raise BriefingContractError("gmail: nenhuma mensagem válida")
        dados = BriefingSourceData(items=tuple(itens), partial=parcial and bool(itens))
        self._cache = (self._relogio() + self._cache_ttl_s, query.day, dados)
        return dados
