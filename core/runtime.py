"""Runtime local do Jarvis (Sprint 6.1).

Serviço HTTP mínimo, em biblioteca padrão, que expõe o `JarvisCore` para outros
sistemas locais (n8n, scripts, testes) SEM depender da CLI interativa.

Fluxo: cliente local → requisição JSON → runtime → `JarvisCore.processar` →
envelope JSON. Não executa ações externas; o Approval Gate e toda a validação
factual do Core permanecem intactos (o runtime é apenas transporte).

Segurança: bind apenas em 127.0.0.1, corpo limitado, JSON inválido rejeitado,
timeout de socket, nunca expõe traceback. Sem autenticação, sem HTTPS, sem rede
pública (fora do escopo desta sprint).

Uso:
    python3 -m core.runtime                    # 127.0.0.1:8765
    python3 -m core.runtime --port 9000
"""
from __future__ import annotations

import json
import sys
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from time import perf_counter

from .contract import novo_id
from .jarvis_core import JarvisCore

RUNTIME_VERSION = "6.1"
SERVICE_NAME = "jarvis-local"
HOST_PADRAO = "127.0.0.1"        # nunca 0.0.0.0 por padrão
PORT_PADRAO = 8765
MAX_BODY_BYTES = 256 * 1024      # limite do corpo da requisição
_SOCKET_TIMEOUT = 30             # timeout seguro por conexão
_ORIGEM_PADRAO = "api"


# ---------------------------------------------------------------------------
# Contrato de entrada / saída (puro, testável sem sockets)
# ---------------------------------------------------------------------------
def parse_body(body: bytes):
    """Decodifica o corpo JSON. Devolve o objeto ou None se inválido."""
    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


def _rid_de(dados) -> str:
    """request_id fornecido (se string não vazia) ou um novo gerado."""
    if isinstance(dados, dict):
        rid = dados.get("request_id")
        if isinstance(rid, str) and rid.strip():
            return rid.strip()
    return novo_id()


def validar_entrada(dados):
    """Valida o contrato de entrada. Devolve (ok, campos) ou (False, erro)."""
    if not isinstance(dados, dict):
        return False, {"erro": "contrato_invalido",
                       "mensagem": "O corpo deve ser um objeto JSON."}
    texto = dados.get("texto")
    if not isinstance(texto, str) or not texto.strip():
        return False, {"erro": "texto_ausente",
                       "mensagem": "O campo 'texto' é obrigatório e deve ser uma string não vazia."}
    rid = dados.get("request_id")
    if rid is not None and (not isinstance(rid, str) or not rid.strip()):
        return False, {"erro": "request_id_invalido",
                       "mensagem": "'request_id' deve ser uma string não vazia quando presente."}
    origem = dados.get("origem", _ORIGEM_PADRAO)
    if not isinstance(origem, str) or not origem.strip():
        return False, {"erro": "origem_invalida", "mensagem": "'origem' deve ser uma string."}
    metadados = dados.get("metadados", {})
    if not isinstance(metadados, dict):
        return False, {"erro": "metadados_invalido", "mensagem": "'metadados' deve ser um objeto."}
    return True, {"texto": texto, "request_id": _rid_de(dados),
                  "origem": origem.strip(), "metadados": metadados}


def _envelope(request_id, status, solicitacao, resposta, dur_ms, origem=None):
    runtime = {"versao": RUNTIME_VERSION, "duracao_ms": dur_ms}
    if origem is not None:
        runtime["origem"] = origem
    return {
        "request_id": request_id,
        "status": status,
        "solicitacao": solicitacao,
        "resposta": resposta,
        "runtime": runtime,
    }


def _envelope_erro(request_id, codigo, mensagem, dur_ms=0.0):
    """Erro estruturado (contrato/transporte) — nunca expõe traceback."""
    return _envelope(
        request_id, "erro", None,
        {"status": "erro", "erro": codigo, "mensagem": mensagem, "lacunas": [codigo]},
        dur_ms,
    )


def processar_requisicao(core: JarvisCore, body: bytes, lock=None):
    """Núcleo do runtime, independente de HTTP. Devolve (envelope, http_status).

    HTTP 200 para qualquer resposta de NEGÓCIO do Core (inclui status 'erro' e
    'pendente_aprovacao'); 400 para erro de contrato/JSON; 500 para falha interna
    inesperada (convertida em erro seguro)."""
    if body is not None and len(body) > MAX_BODY_BYTES:
        return _envelope_erro(novo_id(), "corpo_muito_grande",
                              f"Corpo acima do limite de {MAX_BODY_BYTES} bytes."), 413

    dados = parse_body(body)
    if dados is None:
        return _envelope_erro(novo_id(), "json_invalido",
                              "O corpo não é um JSON válido."), 400

    ok, campos = validar_entrada(dados)
    if not ok:
        return _envelope_erro(_rid_de(dados), campos["erro"], campos["mensagem"]), 400

    rid, origem = campos["request_id"], campos["origem"]
    t0 = perf_counter()
    try:
        with (lock or nullcontext()):
            inter = core.processar(campos["texto"])
    except Exception:   # noqa: BLE001 — jamais vaza traceback ao cliente
        dur = round((perf_counter() - t0) * 1000, 3)
        return _envelope_erro(rid, "erro_interno",
                              "Falha interna ao processar a solicitação.", dur), 500

    dur_ms = round((perf_counter() - t0) * 1000, 3)
    envelope = _envelope(rid, inter.resposta.status,
                         inter.solicitacao.to_dict(), inter.resposta.to_dict(),
                         dur_ms, origem)
    return envelope, 200


# ---------------------------------------------------------------------------
# Camada HTTP (stdlib)
# ---------------------------------------------------------------------------
class _Handler(BaseHTTPRequestHandler):
    server_version = f"{SERVICE_NAME}/{RUNTIME_VERSION}"
    protocol_version = "HTTP/1.1"
    timeout = _SOCKET_TIMEOUT

    def log_message(self, *args):   # silencia o log padrão (stderr)
        return

    def _responder(self, code: int, obj: dict) -> None:
        corpo = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):   # noqa: N802
        if self.path.split("?", 1)[0] == "/health":
            self._responder(200, {"status": "ok", "service": SERVICE_NAME})
        else:
            self._responder(404, {"status": "erro", "erro": "nao_encontrado"})

    def do_POST(self):  # noqa: N802
        try:
            if self.path.split("?", 1)[0] != "/process":
                self._responder(404, {"status": "erro", "erro": "nao_encontrado"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                length = 0
            if length > MAX_BODY_BYTES:
                # Não lê o corpo; recusa cedo.
                self._responder(413, _envelope_erro(
                    novo_id(), "corpo_muito_grande",
                    f"Corpo acima do limite de {MAX_BODY_BYTES} bytes."))
                return
            body = self.rfile.read(length) if length > 0 else b""
            envelope, status = processar_requisicao(
                self.server.jarvis_core, body, self.server.jarvis_lock)
            self._responder(status, envelope)
        except Exception:   # noqa: BLE001 — resposta segura, sem traceback
            self._responder(500, _envelope_erro(
                novo_id(), "erro_interno", "Falha interna no runtime."))


def criar_servidor(host: str = HOST_PADRAO, port: int = PORT_PADRAO,
                   core: JarvisCore = None) -> ThreadingHTTPServer:
    """Cria o servidor HTTP local (não inicia o loop). bind apenas local."""
    servidor = ThreadingHTTPServer((host, port), _Handler)
    servidor.jarvis_core = core or JarvisCore()
    servidor.jarvis_lock = Lock()   # serializa o Core (estado da working memory)
    servidor.timeout = _SOCKET_TIMEOUT
    return servidor


def servir(host: str = HOST_PADRAO, port: int = PORT_PADRAO) -> int:
    servidor = criar_servidor(host, port)
    real_host, real_port = servidor.server_address[0], servidor.server_address[1]
    print(f"[{SERVICE_NAME}] runtime {RUNTIME_VERSION} em http://{real_host}:{real_port} "
          f"(GET /health, POST /process). Ctrl-C para encerrar.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando runtime.")
    finally:
        servidor.server_close()
    return 0


def main(argv: list) -> int:
    host, port = HOST_PADRAO, PORT_PADRAO
    args = argv[1:]
    for i, a in enumerate(args):
        if a == "--port" and i + 1 < len(args):
            try:
                port = int(args[i + 1])
            except ValueError:
                print("porta inválida", file=sys.stderr)
                return 2
        elif a == "--host" and i + 1 < len(args):
            host = args[i + 1]   # permite override consciente (ex.: rede confiável)
    return servir(host, port)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
