"""Local Web Boundary — políticas PURAS de Host, Origin, método e Content-Type (M1A.1, DEC-068).

Funções determinísticas e FAIL-CLOSED, ainda SEM ligação aos servidores (o Runtime aplica
na M1A.2 e o Dashboard na M1A.3). Substituem, quando aplicadas, as checagens por substring
da Sprint 11 (`http://localhost.evil.example` passava) e a aceitação de `Content-Type`
ausente.

  - Host: hostname exato `127.0.0.1` ou `localhost` (sem curinga, subdomínio, ponto final,
    `[::1]` ou IP alternativo); porta, quando presente, igual à porta REAL do socket;
    ausente, vazio ou repetido → recusado.
  - Origin no Dashboard (navegador): ausente → permitido; igual a `http://127.0.0.1:<porta>`
    ou `http://localhost:<porta>` → permitido; `null`, vazio, externo ou outra porta → 403.
  - Runtime (não navegador): qualquer `Origin`, ou `Sec-Fetch-Site` diferente de `none`,
    é evidência de navegador → 403. `Referer` nunca é usado como autoridade.
  - Métodos: allowlist explícita por rota, com casamento EXATO do caminho (nunca prefixo).
  - Content-Type: POST/PATCH JSON exigem `application/json` (só o parâmetro `charset=utf-8`);
    ausente, `text/plain`, formulário e multipart → 415. Upload de anexo (M1C.2, DEC-076):
    exatamente `application/octet-stream`, `X-Filename` e `Content-Length` (até 15 MiB),
    sem `Transfer-Encoding`.
  - Nenhum CORS: nada aqui produz `Access-Control-*` nem aceita `OPTIONS`.

Somente biblioteca padrão; compatível com Python 3.9 (bundle py2app).
"""
from __future__ import annotations

import re
from collections.abc import Mapping as _Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping, Optional, Tuple
from urllib.parse import unquote

from .file_boundary import MAX_UPLOAD_BYTES_LEGADO

HOSTS_PERMITIDOS = ("127.0.0.1", "localhost")
SUPERFICIE_DASHBOARD = "dashboard"
SUPERFICIE_RUNTIME = "runtime"

_OWS = " \t"
_HOST = re.compile(r"(?P<host>[^:]+)(?::(?P<porta>[0-9]+))?")
_CHARSETS_JSON = frozenset({"utf-8", "utf8"})


@dataclass(frozen=True)
class DecisaoWeb:
    """Resultado de uma política web. `status` é o código HTTP da recusa (200 quando ok) e
    `motivo` um código estável. Verdadeiro só quando `ok` — `if decisao:` nunca aprova uma
    recusa por engano."""

    ok: bool
    status: int = 200
    motivo: str = ""

    def __bool__(self) -> bool:
        return self.ok


PERMITIDO = DecisaoWeb(True)


def _recusa(status: int, motivo: str) -> DecisaoWeb:
    return DecisaoWeb(False, status, motivo)


def _porta_valida(porta_real) -> int:
    """Porta REAL do socket (ex.: `server.server_address[1]`). Inválida = erro de
    programação, nunca uma porta "padrão" de configuração."""
    if not isinstance(porta_real, int) or isinstance(porta_real, bool) \
            or not 1 <= porta_real <= 65535:
        raise ValueError(f"porta_real inválida: {porta_real!r}")
    return porta_real


# ---------------------------------------------------------------------------
# Leitura de cabeçalho: repetição é recusa, nunca "o primeiro vence".
# ---------------------------------------------------------------------------
def cabecalho_unico(headers, nome: str) -> Tuple[bool, Optional[str]]:
    """(True, valor) com 0 ou 1 ocorrência (valor None se ausente); (False, "") se o
    cabeçalho vier repetido. Repetido vira valor PRESENTE e inválido, nunca ausente: mesmo
    quem ignorar a flag não transforma um `Origin` duplicado em "sem Origin" (permitido).
    Aceita `http.client.HTTPMessage` (o `self.headers` do BaseHTTPRequestHandler) ou um
    Mapping simples (casamento sem distinção de caixa)."""
    if hasattr(headers, "get_all"):
        valores = headers.get_all(nome) or []
    elif isinstance(headers, _Mapping):
        alvo = nome.lower()
        valores = [v for k, v in headers.items() if str(k).lower() == alvo]
    else:
        raise TypeError("headers precisa ser HTTPMessage ou Mapping")
    if len(valores) > 1:
        return False, ""
    return True, (valores[0] if valores else None)


# ---------------------------------------------------------------------------
# Host (anti DNS rebinding) — todas as rotas e métodos dos dois servidores.
# ---------------------------------------------------------------------------
def validar_host(host: Optional[str], porta_real: int) -> DecisaoWeb:
    """`Host` exato: `127.0.0.1` ou `localhost` (comparação em minúsculas, só ASCII), com
    porta opcional que precisa ser a porta REAL em forma decimal canônica."""
    porta = _porta_valida(porta_real)
    if host is None:
        return _recusa(403, "host_ausente")
    valor = host.strip(_OWS)
    if not valor:
        return _recusa(403, "host_ausente")
    if not valor.isascii():                  # `.lower()` de não-ASCII pode virar ASCII (K→k)
        return _recusa(403, "host_invalido")
    m = _HOST.fullmatch(valor)
    if not m or m.group("host").lower() not in HOSTS_PERMITIDOS:
        return _recusa(403, "host_invalido")
    if m.group("porta") is not None and m.group("porta") != str(porta):
        return _recusa(403, "host_porta_invalida")
    return PERMITIDO


# ---------------------------------------------------------------------------
# Origin.
# ---------------------------------------------------------------------------
def origens_proprias(porta_real: int) -> frozenset:
    """Serializações exatas da origem própria (como o navegador as envia)."""
    porta = _porta_valida(porta_real)
    origens = {f"http://{h}:{porta}" for h in HOSTS_PERMITIDOS}
    if porta == 80:                          # porta padrão é omitida na serialização
        origens |= {f"http://{h}" for h in HOSTS_PERMITIDOS}
    return frozenset(origens)


def validar_origin_dashboard(origin: Optional[str], porta_real: int) -> DecisaoWeb:
    """Superfície de navegador. Ausente → permitido (cliente não navegador ou GET
    same-origin; rebinding é coberto pelo Host). Própria exata → permitido. `null`, vazio,
    externo ou outra porta local → 403, em qualquer método."""
    proprias = origens_proprias(porta_real)
    if origin is None:
        return PERMITIDO
    valor = origin.strip(_OWS)
    if valor in proprias:
        return PERMITIDO
    if valor == "null":
        return _recusa(403, "origin_nulo")
    if not valor:
        return _recusa(403, "origin_invalido")
    return _recusa(403, "origin_externo")


def validar_origem_runtime(origin: Optional[str],
                           sec_fetch_site: Optional[str]) -> DecisaoWeb:
    """Superfície NÃO navegador (proxy do Dashboard, RuntimeManager/menu bar, n8n, CLI,
    testes). Esses clientes não mandam `Origin` nem `Sec-Fetch-*`: qualquer `Origin`
    (inclusive `null` ou vazio) ou `Sec-Fetch-Site` diferente de `none` → 403."""
    if origin is not None:
        return _recusa(403, "origem_navegador")
    if sec_fetch_site is not None and sec_fetch_site.strip(_OWS).lower() != "none":
        return _recusa(403, "origem_navegador")
    return PERMITIDO


# ---------------------------------------------------------------------------
# Content-Type e corpo.
# ---------------------------------------------------------------------------
def _tipo_e_parametros(valor: str):
    """('tipo/subtipo' em minúsculas, [(nome, valor)]) ou None se mal formado."""
    partes = valor.split(";")
    tipo = partes[0].strip(_OWS).lower()
    if not re.fullmatch(r"[a-z0-9!#$&^_.+-]+/[a-z0-9!#$&^_.+-]+", tipo):
        return None
    params = []
    for bruto in partes[1:]:
        p = bruto.strip(_OWS)
        if "=" not in p:
            return None                      # parâmetro vazio ou sem valor
        k, v = p.split("=", 1)
        k, v = k.strip(_OWS).lower(), v.strip(_OWS)
        if len(v) >= 2 and v[0] == v[-1] == '"':
            v = v[1:-1]
        if not k or not v:
            return None
        params.append((k, v))
    return tipo, params


def validar_content_type_json(content_type: Optional[str]) -> DecisaoWeb:
    """POST/PATCH JSON: exatamente `application/json`, com no máximo o parâmetro
    `charset=utf-8`. Ausente, vazio, `text/plain`, formulário, multipart, `+json` ou
    outro parâmetro → 415."""
    if content_type is None or not content_type.strip(_OWS):
        return _recusa(415, "content_type_ausente")
    analisado = _tipo_e_parametros(content_type)
    if analisado is None:
        return _recusa(415, "content_type_invalido")
    tipo, params = analisado
    if tipo != "application/json":
        return _recusa(415, "content_type_invalido")
    if len(params) > 1 or any(k != "charset" or v.lower() not in _CHARSETS_JSON
                              for k, v in params):
        return _recusa(415, "content_type_invalido")
    return PERMITIDO


def content_type_e_multipart(content_type: Optional[str]) -> bool:
    """`multipart/*` nunca é aceito (DEC-068: nunca multipart)."""
    if not content_type:
        return False
    return content_type.split(";", 1)[0].strip(_OWS).lower().startswith("multipart/")


def validar_content_length(content_length: Optional[str], maximo: int) -> DecisaoWeb:
    """`Content-Length` obrigatório, decimal (só dígitos) e no máximo `maximo` bytes.
    Ausente → 411; mal formado → 400; acima do teto → 413. Zero é permitido aqui (corpo
    vazio é decisão da rota)."""
    if not isinstance(maximo, int) or isinstance(maximo, bool) or maximo < 0:
        raise ValueError("maximo inválido")
    if content_length is None or not content_length.strip(_OWS):
        return _recusa(411, "content_length_ausente")
    valor = content_length.strip(_OWS)
    if not valor.isascii() or not valor.isdigit() or len(valor) > 20:
        return _recusa(400, "content_length_invalido")
    if int(valor) > maximo:
        return _recusa(413, "corpo_muito_grande")
    return PERMITIDO


def validar_transfer_encoding(transfer_encoding: Optional[str]) -> DecisaoWeb:
    """O servidor stdlib só entende corpo por `Content-Length`: qualquer
    `Transfer-Encoding` (ex.: `chunked`) → 400."""
    if transfer_encoding is None:
        return PERMITIDO
    return _recusa(400, "transfer_encoding_recusado")


# ---------------------------------------------------------------------------
# Contrato de rotas: allowlist EXATA de método por rota (nunca prefixo).
# ---------------------------------------------------------------------------
CORPO_NENHUM = "nenhum"                 # GET/DELETE: sem exigência de Content-Type
CORPO_JSON = "json"                     # POST/PATCH: `application/json` estrito
CORPO_UPLOAD_LEGADO = "upload_legado"   # `/upload`: X-Filename + Content-Length, sem chunked
CORPO_ANEXO = "anexo"                   # anexo da Conversa (DEC-076): octet-stream estrito

_SEGMENTO = r"[^/]+"                    # um único segmento (IDs atuais e legados)


@dataclass(frozen=True)
class Rota:
    """Uma rota do contrato: caminho casado por inteiro (`fullmatch`) e, por método, o tipo
    de corpo exigido. Método fora de `metodos` → recusado."""

    padrao: str
    metodos: Mapping[str, str]

    def __post_init__(self) -> None:
        object.__setattr__(self, "metodos", MappingProxyType(dict(self.metodos)))
        object.__setattr__(self, "_re", re.compile(self.padrao))

    def casa(self, caminho: str) -> bool:
        return self._re.fullmatch(caminho) is not None


def _r(padrao: str, **metodos: str) -> Rota:
    return Rota(padrao, metodos)


_GET = {"GET": CORPO_NENHUM}
_POST = {"POST": CORPO_JSON}
_ID = _SEGMENTO

# Runtime (:8765) — exatamente as rotas existentes em core/runtime.py (GET, POST, PATCH,
# DELETE), com os `startswith` convertidos em padrões de um segmento.
ROTAS_RUNTIME: Tuple[Rota, ...] = (
    _r(r"/health", **_GET),
    _r(r"/executions", **_GET),
    _r(rf"/executions/{_ID}", **_GET),
    _r(r"/history", **_GET),
    _r(r"/conversations", GET=CORPO_NENHUM, POST=CORPO_JSON),
    _r(rf"/conversations/{_ID}", GET=CORPO_NENHUM, PATCH=CORPO_JSON, DELETE=CORPO_NENHUM),
    _r(rf"/conversations/{_ID}/attachments", GET=CORPO_NENHUM, POST=CORPO_ANEXO),
    _r(rf"/conversations/{_ID}/attachments/{_ID}", DELETE=CORPO_NENHUM),
    _r(r"/study/plans", **_GET),
    _r(rf"/study/plans/{_ID}", **_GET),
    _r(r"/memory", **_GET),
    _r(r"/memory/proposals", GET=CORPO_NENHUM, POST=CORPO_JSON),
    _r(rf"/memory/proposals/{_ID}", **_GET),
    _r(rf"/memory/proposals/{_ID}/(?:accept|reject|forget|correct)", **_POST),
    _r(r"/ingest/sources", GET=CORPO_NENHUM, POST=CORPO_JSON),
    _r(r"/ingest/search", **_GET),
    _r(rf"/ingest/sources/{_ID}", **_GET),
    _r(rf"/ingest/sources/{_ID}/(?:cancel|delete)", **_POST),
    _r(r"/graph/neighbors", **_GET),
    _r(r"/graph/path", **_GET),
    _r(rf"/graph/entities/{_ID}", **_GET),
    _r(rf"/graph/relations/{_ID}", **_GET),
    _r(r"/status", **_GET),
    _r(r"/tasks", **_GET),
    _r(rf"/tasks/{_ID}/(?:pause|resume|cancel|takeover)", **_POST),
    _r(r"/approvals", **_GET),
    _r(rf"/approvals/{_ID}/decision", **_POST),
    _r(r"/agents", **_GET),
    _r(r"/skills", **_GET),
    _r(r"/diagnostics", **_GET),
    _r(r"/privacy", **_GET),
    _r(r"/process", **_POST),
    _r(r"/developer/workspaces", **_POST),
    _r(r"/briefing/run", **_POST),
    _r(r"/capturas/run", **_POST),                # Product Slice 01 — captura iPhone → rotina
    _r(r"/capturas/confirmar", **_POST),
)

# Dashboard (:3000) — página, `/health` e `/uploads` locais, `/upload` legado e os proxies
# atuais, com `/graph/*`, `/ingest/*`, `/approvals/*` e `/tasks/*` restritos às rotas que
# existem no Runtime (o que não existe lá já responde 404 hoje).
ROTAS_DASHBOARD: Tuple[Rota, ...] = (
    _r(r"/", **_GET),
    _r(r"/index\.html", **_GET),
    # M2.2 (DEC-083) — a página atual também em `/legacy`; o Dashboard v2 em `/v2` e cada
    # asset dele por nome exato (sem `index.html`), espelhando `ASSETS_V2` de core/dashboard.py.
    _r(r"/legacy", **_GET),
    _r(r"/v2", **_GET),
    _r(r"/v2/", **_GET),
    _r(r"/v2/tokens\.css", **_GET),
    _r(r"/v2/app\.css", **_GET),
    _r(r"/v2/app\.js", **_GET),
    _r(r"/v2/api\.js", **_GET),
    _r(r"/v2/orb\.js", **_GET),
    _r(r"/v2/view_hoje\.js", **_GET),
    _r(r"/v2/view_conversas\.js", **_GET),
    _r(r"/v2/view_sistema\.js", **_GET),
    _r(r"/health", **_GET),
    _r(r"/uploads", **_GET),
    _r(r"/upload", POST=CORPO_UPLOAD_LEGADO),
    _r(r"/executions", **_GET),
    _r(rf"/executions/{_ID}", **_GET),
    _r(r"/conversations", GET=CORPO_NENHUM, POST=CORPO_JSON),
    _r(rf"/conversations/{_ID}", GET=CORPO_NENHUM, PATCH=CORPO_JSON, DELETE=CORPO_NENHUM),
    _r(rf"/conversations/{_ID}/attachments", GET=CORPO_NENHUM, POST=CORPO_ANEXO),
    _r(rf"/conversations/{_ID}/attachments/{_ID}", DELETE=CORPO_NENHUM),
    _r(r"/study/plans", **_GET),
    _r(rf"/study/plans/{_ID}", **_GET),
    _r(r"/memory", **_GET),
    _r(r"/graph/neighbors", **_GET),
    _r(r"/graph/path", **_GET),
    _r(rf"/graph/entities/{_ID}", **_GET),
    _r(rf"/graph/relations/{_ID}", **_GET),
    _r(r"/status", **_GET),
    _r(r"/tasks", **_GET),
    _r(rf"/tasks/{_ID}/(?:pause|resume|cancel|takeover)", **_POST),
    _r(r"/approvals", **_GET),
    _r(rf"/approvals/{_ID}/decision", **_POST),
    _r(r"/skills", **_GET),
    _r(r"/agents", **_GET),
    _r(r"/diagnostics", **_GET),
    _r(r"/privacy", **_GET),
    _r(r"/history", **_GET),
    _r(r"/ingest/sources", GET=CORPO_NENHUM, POST=CORPO_JSON),
    _r(r"/ingest/search", **_GET),
    _r(rf"/ingest/sources/{_ID}", **_GET),
    _r(rf"/ingest/sources/{_ID}/(?:cancel|delete)", **_POST),
    _r(r"/process", **_POST),
    _r(r"/briefing/run", **_POST),
    _r(r"/capturas/run", **_POST),                # Product Slice 01 — proxies para o Runtime
    _r(r"/capturas/confirmar", **_POST),
)

_TABELAS = {SUPERFICIE_RUNTIME: ROTAS_RUNTIME, SUPERFICIE_DASHBOARD: ROTAS_DASHBOARD}

# M2.2 (DEC-083): a entrada do Dashboard v2 aceita a barra final. É a ÚNICA exceção à regra de
# segmento vazio — comparação exata, nada de prefixo; `/v2//x`, `/v2/x/` e afins seguem recusados.
CAMINHOS_COM_BARRA_FINAL = frozenset({"/v2/"})


def caminho_sano(caminho: str) -> bool:
    """Caminho de rota canônico: começa com `/`, só ASCII imprimível, sem `\\`, sem segmento
    vazio, `.` ou `..` — também quando codificado (`%2e%2e`, `%252e`) — e sem `/`, `\\` ou
    NUL escondidos em `%`. O roteamento não decodifica; isto só fecha confusão de rota. Única
    exceção: os caminhos exatos de `CAMINHOS_COM_BARRA_FINAL`."""
    if not isinstance(caminho, str) or not caminho.startswith("/"):
        return False
    if not caminho.isascii() or re.search(r"[\x00-\x20\x7f\\]", caminho):
        return False
    if caminho == "/" or caminho in CAMINHOS_COM_BARRA_FINAL:
        return True
    for seg in caminho[1:].split("/"):
        for variante in (seg, unquote(seg), unquote(unquote(seg))):
            if variante in ("", ".", "..") or re.search(r"[/\\\x00]", variante):
                return False
    return True


def localizar_rota(superficie: str, caminho: str) -> Optional[Rota]:
    """Rota do contrato que casa EXATAMENTE com `caminho` (sem query), ou None."""
    tabela = _TABELAS.get(superficie)
    if tabela is None:
        raise ValueError(f"superfície desconhecida: {superficie!r}")
    if not caminho_sano(caminho):
        return None
    for rota in tabela:
        if rota.casa(caminho):
            return rota
    return None


def validar_rota_metodo(superficie: str, metodo: str, alvo: str) -> Tuple[DecisaoWeb, str]:
    """(decisão, tipo de corpo). `alvo` é o request-target cru (`self.path`); a query é
    descartada aqui. Rota inexistente OU método fora da allowlist → 404 `nao_encontrado`
    (mesmo código de hoje; a DEC-068 não pede 405 e um teste atual fixa o 404)."""
    if not isinstance(alvo, str) or not isinstance(metodo, str):
        return _recusa(404, "nao_encontrado"), ""
    rota = localizar_rota(superficie, alvo.split("?", 1)[0])
    if rota is None or metodo not in rota.metodos:
        return _recusa(404, "nao_encontrado"), ""
    return PERMITIDO, rota.metodos[metodo]


def _validar_upload_legado(headers) -> DecisaoWeb:
    unico, nome = cabecalho_unico(headers, "X-Filename")
    if not unico or nome is None or not nome.strip(_OWS):
        return _recusa(400, "x_filename_ausente")
    unico, te = cabecalho_unico(headers, "Transfer-Encoding")
    if not unico:
        return _recusa(400, "transfer_encoding_recusado")
    decisao = validar_transfer_encoding(te)
    if not decisao:
        return decisao
    unico, cl = cabecalho_unico(headers, "Content-Length")
    if not unico:
        return _recusa(400, "content_length_invalido")
    decisao = validar_content_length(cl, MAX_UPLOAD_BYTES_LEGADO)
    if not decisao:
        return decisao
    unico, ct = cabecalho_unico(headers, "Content-Type")
    if not unico:
        return _recusa(415, "content_type_invalido")
    # O navegador manda o `File.type` (text/plain, application/pdf, DOCX, vazio…): só os
    # tipos de formulário são recusados — nunca multipart.
    if content_type_e_multipart(ct) or (
            ct and ct.split(";", 1)[0].strip(_OWS).lower()
            == "application/x-www-form-urlencoded"):
        return _recusa(415, "content_type_invalido")
    return PERMITIDO


def _validar_upload_anexo(headers) -> DecisaoWeb:
    """Upload de anexo da Conversa (DEC-076), mais estrito que o `/upload` legado: o tipo vem
    primeiro e é exatamente `application/octet-stream`, sem parâmetros (ausente → 415
    `content_type_ausente`; qualquer outro, multipart e formulário inclusive → 415
    `content_type_invalido`); sem `Transfer-Encoding`; `Content-Length` obrigatório e até
    15 MiB (o limite físico da M1A); `X-Filename` presente, único e não vazio."""
    unico, ct = cabecalho_unico(headers, "Content-Type")
    if not unico:
        return _recusa(415, "content_type_invalido")
    if ct is None or not ct.strip(_OWS):
        return _recusa(415, "content_type_ausente")
    if ct.strip(_OWS).lower() != "application/octet-stream":
        return _recusa(415, "content_type_invalido")
    unico, te = cabecalho_unico(headers, "Transfer-Encoding")
    if not unico:
        return _recusa(400, "transfer_encoding_recusado")
    decisao = validar_transfer_encoding(te)
    if not decisao:
        return decisao
    unico, cl = cabecalho_unico(headers, "Content-Length")
    if not unico:
        return _recusa(400, "content_length_invalido")
    decisao = validar_content_length(cl, MAX_UPLOAD_BYTES_LEGADO)
    if not decisao:
        return decisao
    unico, nome = cabecalho_unico(headers, "X-Filename")
    if not unico or nome is None or not nome.strip(_OWS):
        return _recusa(400, "x_filename_ausente")
    return PERMITIDO


def avaliar_requisicao(superficie: str, metodo: str, alvo: str, headers,
                       porta_real: int) -> DecisaoWeb:
    """Avaliação completa da borda, na ordem: Host (403) → Origin/sinais de navegador
    (403) → rota e método (404) → contrato de corpo (415/411/413/400). Pura: não lê corpo,
    não responde e não toca em socket; `porta_real` vem do socket do servidor."""
    if superficie not in _TABELAS:
        raise ValueError(f"superfície desconhecida: {superficie!r}")
    unico, host = cabecalho_unico(headers, "Host")
    if not unico:
        return _recusa(403, "host_invalido")
    decisao = validar_host(host, porta_real)
    if not decisao:
        return decisao
    unico, origin = cabecalho_unico(headers, "Origin")
    if superficie == SUPERFICIE_DASHBOARD:
        decisao = (validar_origin_dashboard(origin, porta_real) if unico
                   else _recusa(403, "origin_invalido"))
    else:
        unico_sfs, sfs = cabecalho_unico(headers, "Sec-Fetch-Site")
        decisao = (validar_origem_runtime(origin, sfs) if unico and unico_sfs
                   else _recusa(403, "origem_navegador"))
    if not decisao:
        return decisao
    decisao, corpo = validar_rota_metodo(superficie, metodo, alvo)
    if not decisao:
        return decisao
    if corpo == CORPO_JSON:
        unico, ct = cabecalho_unico(headers, "Content-Type")
        return validar_content_type_json(ct) if unico else _recusa(415, "content_type_invalido")
    if corpo == CORPO_UPLOAD_LEGADO:
        return _validar_upload_legado(headers)
    if corpo == CORPO_ANEXO:
        return _validar_upload_anexo(headers)
    return PERMITIDO
