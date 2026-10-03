"""OAuth Google do Morning Briefing, somente leitura (Sprint 2.3A — DEC-057; 2.3B — DEC-058).

Duas integrações COMPLETAMENTE separadas (`Integracao`): agenda (`CALENDAR`, scope
`calendar.events.owned.readonly`, `JARVIS_GOOGLE_OAUTH_CLIENT_FILE`, Keychain
`jarvis-local.google-calendar`) e Gmail (`GMAIL`, scope `gmail.metadata`,
`JARVIS_GOOGLE_GMAIL_OAUTH_CLIENT_FILE`, Keychain `jarvis-local.google-gmail`), cada uma com
projeto Google, cliente, JSON, refresh token e scope próprios. O scope sai do cliente carregado,
então um cliente de uma integração nunca pede nem aceita o scope da outra; o JSON do Gmail é
recusado se for o mesmo arquivo ou o mesmo `client_id` da agenda. Sem argumento, tudo vale para
a agenda, com o comportamento da Sprint 2.3A.

- Cliente: JSON de "Desktop app" indicado pela variável da integração, fora do repositório;
  só `client_id` e `client_secret` são lidos, e o conteúdo nunca é impresso, copiado,
  registrado ou versionado. Sem a variável, a seção fica `not_configured`. Nenhum arquivo é
  procurado automaticamente.
- Conexão (`conectar`, comando humano): navegador do sistema; retorno só em
  `http://127.0.0.1:<porta efêmera>`; `state` aleatório obrigatório e conferido (CSRF); PKCE
  `S256` obrigatório por política do Jarvis; só o scope da integração;
  `access_type=offline` e `prompt=consent` para receber o refresh token; prazo para o retorno;
  o servidor de retorno sempre fecha. O token só é aceito se o scope concedido for exatamente o
  aprovado.
- Armazenamento: refresh token só no Keychain (`KeychainSecret`, sem argv); access token só em
  memória (`GoogleTokenProvider`). Nunca em SQLite, env, logs ou diagnostics.
- Desconexão (`desconectar`): revoga no Google e apaga o item do Keychain.
Endpoints fixos no código (os do JSON são ignorados). Sem SDK; HTTP pela stdlib, carregada só
quando usada.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Tuple
from urllib.parse import parse_qs, urlencode, urlsplit

from .briefing_calendar import SCOPE as SCOPE_CALENDAR, GoogleCalendarSource
from .briefing_gmail import SCOPE as SCOPE_GMAIL, GmailMetadataSource
from .briefing_contract import BriefingSourceAuthRequired, BriefingSourceUnavailable
from .keychain_store import KeychainError, KeychainSecret

SCOPE = SCOPE_CALENDAR                       # nome mantido da Sprint 2.3A
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
ENV_CLIENT_FILE = "JARVIS_GOOGLE_OAUTH_CLIENT_FILE"
ENV_GMAIL_CLIENT_FILE = "JARVIS_GOOGLE_GMAIL_OAUTH_CLIENT_FILE"
KEYCHAIN_SERVICE = "jarvis-local.google-calendar"
KEYCHAIN_SERVICE_GMAIL = "jarvis-local.google-gmail"
KEYCHAIN_ACCOUNT = "refresh_token"
REASON_CLIENT_MISSING = "oauth_client_missing"
REASON_CLIENT_INVALID = "oauth_client_invalid"
REASON_CLIENT_SHARED = "oauth_client_shared"      # Gmail apontando para o cliente da agenda
CONNECT_TIMEOUT_S = 180.0
HTTP_TIMEOUT_S = 10.0
_MAX_CLIENT_BYTES = 64 * 1024
_REPO = Path(__file__).resolve().parents[1]
_CLIENT_ID = re.compile(r"^[A-Za-z0-9._-]{8,200}\.apps\.googleusercontent\.com$")
_SEGURO = re.compile(r"^[A-Za-z0-9._~+/=-]{8,4096}$")
_HTML_OK = ("<!doctype html><meta charset=utf-8><title>Jarvis</title><p>Jarvis conectado ao "
            "%s. Pode fechar esta aba.</p>")
_HTML_FALHA = ("<!doctype html><meta charset=utf-8><title>Jarvis</title><p>A conexão não foi "
               "concluída. Volte ao terminal do Jarvis.</p>")


class OAuthError(Exception):
    """Falha na conexão OAuth. A mensagem é um código seguro: nunca code, state ou token."""


@dataclass(frozen=True)
class Integracao:
    """Uma integração Google com credenciais próprias: scope, JSON do cliente e Keychain."""

    nome: str
    scope: str
    env_client_file: str
    keychain_service: str
    descricao: str                     # para a CLI e a página de retorno
    isolar_de: Tuple[str, ...] = ()    # integrações cujo cliente não pode ser reaproveitado


CALENDAR = Integracao("calendar", SCOPE_CALENDAR, ENV_CLIENT_FILE, KEYCHAIN_SERVICE,
                      "Google Calendar (somente leitura)")
GMAIL = Integracao("gmail", SCOPE_GMAIL, ENV_GMAIL_CLIENT_FILE, KEYCHAIN_SERVICE_GMAIL,
                   "Gmail (somente metadados: From, Subject, Date e labels)",
                   isolar_de=("calendar",))
INTEGRACOES = {i.nome: i for i in (CALENDAR, GMAIL)}


@dataclass(frozen=True)
class ClientConfig:
    client_id: str
    client_secret: str = field(repr=False)
    integracao: Integracao = CALENDAR


def _ler_cliente(caminho: str):
    """(client_id, client_secret, arquivo real) ou (None, motivo, None)."""
    try:
        arquivo = Path(caminho).expanduser()
        if not arquivo.is_absolute():
            return None, REASON_CLIENT_INVALID, None
        real = arquivo.resolve()
        if real == _REPO or _REPO in real.parents:
            return None, REASON_CLIENT_INVALID, None    # nunca dentro do repositório
        if not real.is_file() or real.stat().st_size > _MAX_CLIENT_BYTES:
            return None, REASON_CLIENT_INVALID, None
        dados = json.loads(real.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, REASON_CLIENT_INVALID, None
    instalado = dados.get("installed") if isinstance(dados, dict) else None   # Desktop app
    if not isinstance(instalado, dict):
        return None, REASON_CLIENT_INVALID, None
    cid, segredo = instalado.get("client_id"), instalado.get("client_secret")
    if not isinstance(cid, str) or not _CLIENT_ID.match(cid) or not isinstance(segredo, str) \
            or not _SEGURO.match(segredo):
        return None, REASON_CLIENT_INVALID, None
    return cid, segredo, real


def carregar_cliente(env=None, integracao: Integracao = CALENDAR
                     ) -> Tuple[Optional[ClientConfig], Optional[str]]:
    """(cliente, None) ou (None, motivo). Só a variável da integração; arquivo fora do
    repositório; nunca o mesmo arquivo ou `client_id` de uma integração isolada."""
    ambiente = os.environ if env is None else env
    caminho = ambiente.get(integracao.env_client_file, "").strip()
    if not caminho:
        return None, REASON_CLIENT_MISSING
    cid, segredo, real = _ler_cliente(caminho)
    if cid is None:
        return None, segredo
    for nome in integracao.isolar_de:
        outro = ambiente.get(INTEGRACOES[nome].env_client_file, "").strip()
        if not outro:
            continue
        outro_cid, _, outro_real = _ler_cliente(outro)
        if outro_real == real or outro_cid == cid:
            return None, REASON_CLIENT_SHARED           # mesmo projeto/cliente: não isola
    return ClientConfig(cid, segredo, integracao), None


def desafio_pkce(verificador: str) -> str:
    """`code_challenge` S256: base64url(sha256(verifier)) sem padding."""
    return base64.urlsafe_b64encode(hashlib.sha256(verificador.encode("ascii")).digest()) \
        .rstrip(b"=").decode("ascii")


def url_autorizacao(cliente: ClientConfig, redirect_uri: str, state: str, desafio: str) -> str:
    return AUTH_URL + "?" + urlencode((
        ("client_id", cliente.client_id), ("redirect_uri", redirect_uri),
        ("response_type", "code"), ("scope", cliente.integracao.scope), ("state", state),
        ("code_challenge", desafio), ("code_challenge_method", "S256"),
        ("access_type", "offline"), ("prompt", "consent")))


def _http_post(url: str, campos: dict, timeout: float) -> Tuple[int, bytes]:
    """POST de formulário (segredos só no corpo, nunca na URL). Timeout → `TimeoutError`;
    outra falha de rede → `OSError`."""
    import socket
    import urllib.error
    import urllib.request
    pedido = urllib.request.Request(url, data=urlencode(campos).encode("ascii"), method="POST",
                                    headers={"Content-Type": "application/x-www-form-urlencoded",
                                             "Accept": "application/json"})
    try:
        with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
            return resposta.status, resposta.read(64 * 1024)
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


def _json(corpo) -> dict:
    try:
        dados = json.loads(corpo.decode("utf-8"))
    except (AttributeError, UnicodeDecodeError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


def _scope_exato(dados: dict, scope: str) -> bool:
    return set(str(dados.get("scope", "")).split()) == {scope}


class GoogleTokenProvider:
    """Access token em memória, renovado pelo refresh token do Keychain. Só `access_token`."""

    def __init__(self, cliente: ClientConfig, keychain, *, http_post: Optional[Callable] = None,
                 relogio: Optional[Callable] = None) -> None:
        self._cliente = cliente
        self._keychain = keychain
        self._http_post = http_post or _http_post
        self._relogio = relogio or time.monotonic
        self._acesso = None                       # (token, expira_em): só em memória

    def access_token(self, timeout: float) -> str:
        if self._acesso is not None and self._relogio() < self._acesso[1]:
            return self._acesso[0]
        try:
            refresh = self._keychain.read()
        except KeychainError:
            raise BriefingSourceUnavailable("keychain indisponível") from None
        if not refresh:
            raise BriefingSourceAuthRequired("conta Google não conectada")
        status, corpo = self._http_post(TOKEN_URL, {
            "client_id": self._cliente.client_id, "client_secret": self._cliente.client_secret,
            "refresh_token": refresh, "grant_type": "refresh_token"}, timeout)
        if status in (400, 401):                  # invalid_grant (expirado/revogado) ou client
            raise BriefingSourceAuthRequired("autorização expirada ou revogada")
        if status == 429 or status >= 500:
            raise OSError("serviço de token indisponível")
        if status != 200:
            raise RuntimeError("serviço de token: HTTP %d" % status)
        dados = _json(corpo)
        token, validade = dados.get("access_token"), dados.get("expires_in")
        if not _scope_exato(dados, self._cliente.integracao.scope):
            raise BriefingSourceAuthRequired("scope concedido diferente do aprovado")
        if not isinstance(token, str) or not token or isinstance(validade, bool) \
                or not isinstance(validade, int) or validade <= 0:
            raise RuntimeError("resposta de token inválida")
        self._acesso = (token, self._relogio() + max(0, validade - 60))
        return token

    def __repr__(self) -> str:
        return "GoogleTokenProvider(%s, conectado=%s)" % (self._cliente.integracao.nome,
                                                          self._acesso is not None)


def _servidor_de_retorno(integracao: Integracao = CALENDAR):
    """HTTPServer em 127.0.0.1:<porta efêmera> que guarda só os parâmetros do retorno."""
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class _Retorno(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            partes = urlsplit(self.path)
            if partes.path != "/" or self.client_address[0] != "127.0.0.1":
                self.send_error(404)
                return
            q = parse_qs(partes.query)
            self.server.retorno = {k: v[0] for k, v in q.items() if v}
            ok = "code" in self.server.retorno and "error" not in self.server.retorno
            corpo = (_HTML_OK % integracao.descricao if ok else _HTML_FALHA).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def log_message(self, *args):          # a URL do retorno tem code e state: nunca logar
            return

    servidor = HTTPServer(("127.0.0.1", 0), _Retorno)
    servidor.retorno = None
    return servidor


def conectar(cliente: ClientConfig, keychain, *, abrir: Optional[Callable] = None,
             http_post: Optional[Callable] = None, timeout_s: float = CONNECT_TIMEOUT_S,
             relogio: Optional[Callable] = None, aleatorio: Optional[Callable] = None) -> dict:
    """Autorização humana no navegador → refresh token no Keychain. Sem segredo no retorno."""
    import secrets
    import webbrowser
    abrir = abrir or webbrowser.open
    http_post = http_post or _http_post
    relogio = relogio or time.monotonic
    aleatorio = aleatorio or secrets.token_urlsafe
    integracao = cliente.integracao
    state, verificador = aleatorio(32), aleatorio(64)
    servidor = _servidor_de_retorno(integracao)
    try:
        redirect_uri = "http://127.0.0.1:%d" % servidor.server_address[1]
        try:
            aberto = abrir(url_autorizacao(cliente, redirect_uri, state, desafio_pkce(verificador)))
        except Exception:  # noqa: BLE001 — falha do navegador não expõe a URL
            aberto = False
        if not aberto:
            raise OAuthError("navegador_nao_abriu")
        prazo = relogio() + timeout_s
        while servidor.retorno is None and relogio() < prazo:
            servidor.timeout = max(0.05, min(1.0, prazo - relogio()))
            servidor.handle_request()
        retorno = servidor.retorno
    finally:
        servidor.server_close()
    if retorno is None:
        raise OAuthError("tempo_esgotado")
    if retorno.get("error"):
        raise OAuthError("autorizacao_recusada")
    if not hmac.compare_digest(retorno.get("state", ""), state):
        raise OAuthError("state_invalido")
    code = retorno.get("code", "")
    if not _SEGURO.match(code):
        raise OAuthError("codigo_invalido")
    try:
        status, corpo = http_post(TOKEN_URL, {
            "code": code, "client_id": cliente.client_id, "client_secret": cliente.client_secret,
            "redirect_uri": redirect_uri, "grant_type": "authorization_code",
            "code_verifier": verificador}, HTTP_TIMEOUT_S)
    except OSError:
        raise OAuthError("rede_indisponivel") from None
    if status != 200:
        raise OAuthError("troca_recusada")
    dados = _json(corpo)
    if not _scope_exato(dados, integracao.scope):
        raise OAuthError("scope_diferente_do_aprovado")
    refresh = dados.get("refresh_token")
    if not isinstance(refresh, str) or not _SEGURO.match(refresh):
        raise OAuthError("sem_refresh_token")
    try:
        keychain.write(refresh)
    except (KeychainError, ValueError):
        raise OAuthError("keychain_falhou") from None
    return {"conectado": True, "scope": integracao.scope}


def desconectar(keychain, *, http_post: Optional[Callable] = None) -> dict:
    """Revoga no Google (se houver token) e apaga o item do Keychain."""
    http_post = http_post or _http_post
    try:
        refresh = keychain.read()
    except KeychainError:
        raise OAuthError("keychain_falhou") from None
    revogado = None
    if refresh:
        try:
            status, _ = http_post(REVOKE_URL, {"token": refresh}, HTTP_TIMEOUT_S)
            revogado = status == 200
        except OSError:
            revogado = False
    try:
        apagado = keychain.delete()
    except KeychainError:
        raise OAuthError("keychain_falhou") from None
    return {"revogado_no_google": revogado, "removido_do_keychain": apagado}


def keychain_de(integracao: Integracao) -> KeychainSecret:
    """Item do Keychain exclusivo da integração (serviço próprio, conta `refresh_token`)."""
    return KeychainSecret(integracao.keychain_service, KEYCHAIN_ACCOUNT)


def keychain_padrao() -> KeychainSecret:
    return keychain_de(CALENDAR)


def fonte_agenda(env=None):
    """(GoogleCalendarSource, None) com o cliente configurado, ou (None, motivo)."""
    cliente, motivo = carregar_cliente(env)
    if cliente is None:
        return None, motivo
    return GoogleCalendarSource(GoogleTokenProvider(cliente, keychain_padrao())), None


def fonte_emails(env=None):
    """(GmailMetadataSource, None) com o cliente do Gmail configurado, ou (None, motivo)."""
    cliente, motivo = carregar_cliente(env, GMAIL)
    if cliente is None:
        return None, motivo
    return GmailMetadataSource(GoogleTokenProvider(cliente, keychain_de(GMAIL))), None


_PEDIDO = {"calendar": "SOMENTE LEITURA da agenda principal",
           "gmail": "SOMENTE METADADOS do Gmail (From, Subject, Date e labels; sem corpo)"}


def main(argv) -> int:
    """`python3 -m core.google_oauth [--gmail] status|conectar|desconectar` — nunca imprime
    segredo. Sem `--gmail`, a integração é a agenda (comportamento da Sprint 2.3A)."""
    args = [a for a in argv[1:] if a not in ("--gmail", "--calendar")]
    integracao = GMAIL if "--gmail" in argv[1:] else CALENDAR
    if "--gmail" in argv[1:] and "--calendar" in argv[1:]:
        print("escolha uma integração: --gmail ou --calendar")
        return 2
    comando = args[0] if args else "status"
    from .config_local import ambiente_efetivo       # G0.1A: ambiente + config.json não secreto
    cliente, motivo = carregar_cliente(ambiente_efetivo(), integracao)
    keychain = keychain_de(integracao)
    if comando == "status":
        print("cliente OAuth:", "configurado" if cliente else "não configurado (%s)" % motivo)
        try:
            print("conexão:", "conectado (refresh token no Keychain)" if keychain.read()
                  else "não conectado")
        except KeychainError:
            print("conexão: Keychain indisponível")
        return 0
    if comando == "conectar":
        if cliente is None:
            print("cliente OAuth não configurado (%s): defina %s no ambiente ou com "
                  "`python3 -m core.config_local set %s <caminho>`"
                  % (motivo, integracao.env_client_file, integracao.env_client_file))
            return 2
        print("Abrindo o navegador para autorizar %s" % _PEDIDO[integracao.nome])
        print("scope: %s · retorno em 127.0.0.1 · prazo %d s"
              % (integracao.scope, CONNECT_TIMEOUT_S))
        try:
            conectar(cliente, keychain)
        except OAuthError as exc:
            print("conexão não concluída: %s" % exc)
            return 1
        print("conectado: refresh token guardado no Keychain (%s)" % integracao.keychain_service)
        return 0
    if comando == "desconectar":
        try:
            r = desconectar(keychain)
        except OAuthError as exc:
            print("desconexão não concluída: %s" % exc)
            return 1
        print("revogado no Google: %s · removido do Keychain: %s"
              % (r["revogado_no_google"], r["removido_do_keychain"]))
        return 0
    print("uso: python3 -m core.google_oauth [--gmail] status|conectar|desconectar")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
