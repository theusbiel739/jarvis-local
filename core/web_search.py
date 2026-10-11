"""Busca web mínima e direta (Sprint 4.3; parser corrigido na 9.3.1). Só stdlib.

Usa endpoints públicos e estáveis do DuckDuckGo, sem chave, sem login, sem
JavaScript:

  1) https://html.duckduckgo.com/html/   (POST — resultados em result__a/result__snippet)
  2) https://lite.duckduckgo.com/lite/    (POST — tabela: result-link/result-snippet)

O endpoint HTML passou a exigir POST + User-Agent de navegador (o GET antigo
voltava vazio); o `lite` é o fallback mais estável. O parser NÃO depende de uma
única classe CSS: reconhece as classes de ambos os endpoints e, se o layout mudar,
cai num fallback GENÉRICO que extrai qualquer link de resultado orgânico
(redirecionado via `/l/?uddg=<url>`). Bloqueio/desafio ou falha de rede viram
`WebSearchError` com diagnóstico — nunca uma lista vazia silenciosa.

O fetch (rede) é separado do parse (puro) para permitir testes sem internet.
Contrato preservado: `WebSearcher().buscar(consulta, max) -> [Fonte]`, `Fonte`,
`WebSearchError` (o `ResearchSpecialist`/`JobHunter` continuam iguais).
"""
from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import urllib.error
import urllib.parse
import urllib.request


class WebSearchError(Exception):
    """Falha ao pesquisar na web: rede, timeout, bloqueio ou resposta ilegível."""


@dataclass
class Fonte:
    titulo: str
    url: str
    dominio: str
    trecho: str

    def to_dict(self) -> dict:
        return {"titulo": self.titulo, "url": self.url, "dominio": self.dominio, "trecho": self.trecho}


# Endpoints tentados em ordem (o 1º que devolver resultados vence).
_ENDPOINTS = (
    "https://html.duckduckgo.com/html/",
    "https://lite.duckduckgo.com/lite/",
)
# User-Agent de navegador real: o DuckDuckGo bloqueia/retorna vazio para UAs não usuais.
_USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
               "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")
# Marcadores de página de bloqueio/desafio (para diagnóstico, não lista vazia silenciosa).
_MARCADORES_BLOQUEIO = ("unusual traffic", "anomaly", "challenge-platform",
                        "detected unusual", "if this error persists", "blocked",
                        "captcha", "rate limit")


def _dominio(url: str) -> str:
    net = urllib.parse.urlparse(url).netloc.lower()
    return net[4:] if net.startswith("www.") else net


def _url_real(href: str) -> str:
    """DuckDuckGo embrulha o link orgânico em /l/?uddg=<url real>. Desembrulha."""
    if not href:
        return ""
    if "uddg=" in href:
        qs = urllib.parse.urlparse(href).query
        params = urllib.parse.parse_qs(qs)
        if params.get("uddg"):
            return params["uddg"][0]
    if href.startswith("//"):
        return "https:" + href
    return href


def _classe(attrs) -> str:
    return (dict(attrs).get("class") or "")


def _href(attrs) -> str:
    return (dict(attrs).get("href") or "")


class _DDGParser(HTMLParser):
    """Extrai resultados de AMBOS os formatos do DuckDuckGo, com fallback genérico.

    Coleta, em ordem de documento:
      - resultados por classe: result__a (html) / result-link (lite);
      - trechos por classe: result__snippet (html) / result-snippet (lite);
      - links genéricos: qualquer <a> de resultado orgânico (href com uddg=) que
        NÃO seja um trecho — usado só se as classes conhecidas sumirem.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._res = []          # [(titulo, href)] por classe conhecida
        self._trechos = []      # [texto] por classe conhecida
        self._genericos = []    # [(titulo, href)] fallback (uddg=)
        self._modo = None       # "res" | "trecho" | "generico" | None
        self._href = ""
        self._buf = ""

    def handle_starttag(self, tag, attrs):
        if tag != "a" and tag not in ("td", "div", "span"):
            return
        classe = _classe(attrs)
        href = _href(attrs)
        if tag == "a" and ("result__a" in classe or "result-link" in classe):
            self._modo = "res"; self._href = href; self._buf = ""
        elif ("result__snippet" in classe or "result-snippet" in classe):
            self._modo = "trecho"; self._buf = ""
        elif tag == "a" and "uddg=" in href and "result__snippet" not in classe:
            # fallback genérico: link orgânico mesmo sem as classes conhecidas
            self._modo = "generico"; self._href = href; self._buf = ""

    def handle_data(self, data):
        if self._modo:
            self._buf += data

    def handle_endtag(self, tag):
        if not self._modo:
            return
        # fecha a captura no fim do elemento âncora/célula correspondente
        if tag in ("a", "td", "div", "span"):
            texto = " ".join(self._buf.split()).strip()
            if self._modo == "res":
                self._res.append((texto, self._href))
            elif self._modo == "trecho":
                self._trechos.append(texto)
            elif self._modo == "generico":
                self._genericos.append((texto, self._href))
            self._modo = None; self._href = ""; self._buf = ""

    def resultados(self) -> list:
        # Preferência: resultados por classe conhecida; senão, o fallback genérico.
        base = self._res if self._res else self._genericos
        fontes = []
        for i, (titulo, href) in enumerate(base):
            url = _url_real(href)
            if not url or not url.startswith(("http://", "https://")):
                continue
            dom = _dominio(url)
            if not dom or dom.endswith("duckduckgo.com"):
                continue                      # descarta links internos/anúncios do DDG
            trecho = self._trechos[i] if i < len(self._trechos) else ""
            titulo = titulo or dom
            fontes.append(Fonte(titulo, url, dom, trecho))
        return fontes


def _dedup(fontes: list) -> list:
    vistas = set()
    out = []
    for f in fontes:
        chave = f.url.rstrip("/")
        if chave in vistas:
            continue
        vistas.add(chave)
        out.append(f)
    return out


class WebBloqueada(WebSearchError):
    """A busca web está bloqueada neste turno (conversa protegida, DEC-078)."""


def busca_bloqueada(searcher) -> bool:
    """True se o buscador está bloqueado neste turno; conta a tentativa em `bloqueios` (o Core
    usa a contagem para dizer na resposta que a web não foi usada). Nunca abre conexão."""
    if getattr(searcher, "bloqueado", False) is not True:    # só o `True` que o Core liga
        return False
    try:
        searcher.bloqueios = getattr(searcher, "bloqueios", 0) + 1
    except Exception:   # noqa: BLE001 — buscador injetado sem atributos: bloqueado do mesmo jeito
        pass
    return True


class WebSearcher:
    # DEC-078 — o Core liga `bloqueado` durante o turno de uma conversa protegida (e o de um
    # pedido com anexos): nenhuma consulta sai da máquina, venha de qual especialista vier.
    bloqueado = False
    bloqueios = 0

    def __init__(self, host: str = None, timeout: float = 15.0, endpoints=None) -> None:
        # `host` mantém compatibilidade: se informado, vira o endpoint primário.
        if endpoints:
            self.endpoints = tuple(endpoints)
        elif host:
            self.endpoints = (host,) + tuple(e for e in _ENDPOINTS if e != host)
        else:
            self.endpoints = _ENDPOINTS
        self.host = self.endpoints[0]
        self.timeout = timeout

    def buscar(self, consulta: str, max_resultados: int = 5) -> list:
        if busca_bloqueada(self):
            raise WebBloqueada("busca web bloqueada nesta conversa")
        consulta = (consulta or "").strip()
        if not consulta:
            return []
        erros = []
        bloqueio = False
        for url in self.endpoints:
            try:
                html = self._fetch(url, consulta)
            except WebSearchError as e:
                erros.append(f"{_dominio(url)}: {e}")
                continue
            fontes = _dedup(self._parse(html))
            if fontes:
                return fontes[:max(1, int(max_resultados))]
            # respondeu sem resultados: é bloqueio/desafio ou realmente vazio?
            if _parece_bloqueio(html):
                bloqueio = True
                erros.append(f"{_dominio(url)}: possível bloqueio/desafio (sem resultados)")
        if erros:
            # Nunca uma lista vazia silenciosa quando houve falha/bloqueio: erro estruturado.
            raise WebSearchError("falha na busca web (" + "; ".join(erros) + ")")
        return []   # todos os endpoints responderam 200 e o parser não achou resultados

    def _fetch(self, url: str, consulta: str) -> str:
        dados = urllib.parse.urlencode({"q": consulta, "kl": "br-pt"}).encode("utf-8")
        req = urllib.request.Request(url, data=dados, headers={
            "User-Agent": _USER_AGENT,
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
            "Content-Type": "application/x-www-form-urlencoded",
        })
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                bruto = resp.read()
        except urllib.error.HTTPError as e:
            raise WebSearchError(f"HTTP {e.code} ao consultar o buscador") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise WebSearchError(f"rede/timeout ({e})") from e
        return bruto.decode("utf-8", errors="ignore")

    @staticmethod
    def _parse(html: str) -> list:
        p = _DDGParser()
        p.feed(html or "")
        return p.resultados()


def _parece_bloqueio(html: str) -> bool:
    baixo = (html or "").lower()
    if any(m in baixo for m in _MARCADORES_BLOQUEIO):
        return True
    # página curta demais e sem qualquer estrutura de resultado conhecida
    return len(baixo) < 800 and "result" not in baixo and "uddg=" not in baixo
