"""Busca web mínima e direta (Sprint 4.3). Apenas Python stdlib.

Usa o endpoint HTML do DuckDuckGo (sem chave, sem login, sem JavaScript).
Faz uma requisição e extrai título, URL, domínio e trecho de cada resultado.
Falha de rede ou resposta ilegível viram `WebSearchError`.

Fora de escopo: navegador visual, login, scraping com JS, downloads,
paywall bypass, automações, persistência. O fetch (rede) é separado do parse
(puro) para permitir testes sem acessar a internet.
"""
from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import urllib.error
import urllib.parse
import urllib.request


class WebSearchError(Exception):
    """Falha ao pesquisar na web: rede, timeout ou resposta ilegível."""


@dataclass
class Fonte:
    titulo: str
    url: str
    dominio: str
    trecho: str

    def to_dict(self) -> dict:
        return {"titulo": self.titulo, "url": self.url, "dominio": self.dominio, "trecho": self.trecho}


def _dominio(url: str) -> str:
    net = urllib.parse.urlparse(url).netloc.lower()
    return net[4:] if net.startswith("www.") else net


def _url_real(href: str) -> str:
    # DuckDuckGo embrulha o link em /l/?uddg=<url real>. Desembrulha quando presente.
    if "uddg=" in href:
        qs = urllib.parse.urlparse(href).query
        params = urllib.parse.parse_qs(qs)
        if params.get("uddg"):
            return params["uddg"][0]
    if href.startswith("//"):
        return "https:" + href
    return href


class _DDGParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._titulos = []      # (titulo, url)
        self._trechos = []
        self._cap_titulo = False
        self._cap_trecho = False
        self._href = ""
        self._buf = ""

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        classe = dict(attrs).get("class", "") or ""
        if "result__a" in classe:
            self._cap_titulo = True
            self._href = dict(attrs).get("href", "") or ""
            self._buf = ""
        elif "result__snippet" in classe:
            self._cap_trecho = True
            self._buf = ""

    def handle_data(self, data):
        if self._cap_titulo or self._cap_trecho:
            self._buf += data

    def handle_endtag(self, tag):
        if tag != "a":
            return
        if self._cap_titulo:
            url = _url_real(self._href)
            self._titulos.append((self._buf.strip(), url))
            self._cap_titulo = False
        elif self._cap_trecho:
            self._trechos.append(self._buf.strip())
            self._cap_trecho = False

    def resultados(self) -> list:
        fontes = []
        for i, (titulo, url) in enumerate(self._titulos):
            if not url:
                continue
            trecho = self._trechos[i] if i < len(self._trechos) else ""
            fontes.append(Fonte(titulo, url, _dominio(url), trecho))
        return fontes


class WebSearcher:
    def __init__(self, host: str = "https://html.duckduckgo.com/html/", timeout: float = 15.0) -> None:
        self.host = host
        self.timeout = timeout

    def buscar(self, consulta: str, max_resultados: int = 5) -> list:
        html = self._fetch(consulta)
        return self._parse(html)[:max_resultados]

    def _fetch(self, consulta: str) -> str:
        url = self.host + "?" + urllib.parse.urlencode({"q": consulta})
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; JarvisLocal/1.0)",
            "Accept-Language": "pt-BR,pt;q=0.9",
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read().decode("utf-8", errors="ignore")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise WebSearchError(f"falha na busca web ({e})") from e

    @staticmethod
    def _parse(html: str) -> list:
        p = _DDGParser()
        p.feed(html or "")
        return p.resultados()
