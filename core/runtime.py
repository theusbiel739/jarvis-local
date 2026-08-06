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
import os
import sys
import urllib.parse
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from time import perf_counter

from .contract import novo_id, Solicitacao
from .conversation_memory import ConversationMemory, ConversationInterpreter, eh_continuacao
from .study_memory import (
    StudyMemory, detectar_acao_estudo, enriquecer_consulta, _render_progresso,
)
from .candidate_facts import _sem_acento
from .jarvis_core import JarvisCore
from .persistence import PersistenceStore, PersistenceError

# Sprint 9.3 — gatilhos de PESQUISA (substring, texto normalizado): quando há um
# plano de estudo ativo, a consulta é enriquecida com o tema para combinar o
# contexto da conversa com a pesquisa web. Conservador: só afeta turnos de pesquisa.
_GATILHOS_PESQUISA = ("pesquis", "novidade", "o que ha de novo", "estado da arte",
                      "fontes sobre", "referencias sobre")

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
    # Sprint 9.1 — campo ADITIVO opcional: vincula a mensagem a uma conversa.
    conversation_id = dados.get("conversation_id")
    if conversation_id is not None and (not isinstance(conversation_id, str) or not conversation_id.strip()):
        return False, {"erro": "conversation_id_invalido",
                       "mensagem": "'conversation_id' deve ser uma string não vazia quando presente."}
    return True, {"texto": texto, "request_id": _rid_de(dados),
                  "origem": origem.strip(), "metadados": metadados,
                  "conversation_id": conversation_id.strip() if conversation_id else None}


# ---------------------------------------------------------------------------
# Sprint 9.1.1 — memória conversacional curta (Bloqueador 3). Sem RAG, sem
# embeddings, sem banco vetorial: apenas as últimas N mensagens da conversa,
# em ordem cronológica, alternando usuário/assistente.
# ---------------------------------------------------------------------------
def _limite_contexto() -> int:
    """Nº máximo de mensagens de contexto (env JARVIS_CONTEXT_MESSAGES, padrão 10)."""
    try:
        n = int(os.environ.get("JARVIS_CONTEXT_MESSAGES", "10"))
        return n if n > 0 else 10
    except (TypeError, ValueError):
        return 10


def _contexto_conversa(mensagens, limite: int = None) -> str:
    """Monta o contexto textual das últimas mensagens (cronológico)."""
    if not mensagens:
        return ""
    limite = limite or _limite_contexto()
    recentes = mensagens[-limite:]
    linhas = []
    for m in recentes:
        texto = (m.get("texto") or "").strip()
        if not texto:
            continue
        quem = "Usuário" if m.get("role") == "user" else "Jarvis"
        linhas.append(f"{quem}: {texto}")
    return "\n".join(linhas)


def _com_contexto(contexto: str, mensagem_atual: str) -> str:
    """Antepõe o contexto à mensagem atual (o Core interpreta o conjunto)."""
    return ("Histórico recente da conversa (use-o para entender continuações como "
            "'agora adapte', 'continue', 'explique melhor', 'faça menor'):\n"
            + contexto + "\n\nMensagem atual: " + (mensagem_atual or "").strip())


def _resumo_resposta(status, resposta: dict) -> str:
    """Texto EXIBIDO da resposta do Jarvis (curto), para o histórico da conversa —
    espelha o `textoDaResposta` do Dashboard. Nunca guarda o pacote completo."""
    resp = resposta or {}
    res = resp.get("resultado") or {}
    prox = resp.get("proxima_acao_sugerida") or {}
    lacunas = resp.get("lacunas") or []
    if status == "pendente_aprovacao":
        return prox.get("pergunta") or "Esta ação é sensível. Você aprova? (sim/não)"
    if "aprovacao_recusada" in lacunas:
        return "Recusado. Fluxo encerrado com segurança; nenhuma ação foi executada."
    if res.get("aprovacao") == "aprovada":
        return res.get("observacao") or "Aprovação registrada."
    if res.get("tipo") == "candidatura_assistida" and status == "sucesso":
        return ("Rascunho de candidatura gerado (revisão humana). Aderência: "
                + str(res.get("compatibilidade") or "?") + ".")
    if resp.get("erro") and not res.get("mensagem"):
        return resp.get("mensagem") or ("Erro: " + str(resp.get("erro")))
    return (res.get("conteudo") or res.get("mensagem") or prox.get("sugestao")
            or ("[" + str(status) + "]"))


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


def _query_param(path: str, nome: str):
    """Extrai um parâmetro da query string de um caminho HTTP (ou None)."""
    qs = urllib.parse.urlparse(path).query
    valores = urllib.parse.parse_qs(qs).get(nome)
    v = valores[0].strip() if valores else ""
    return v or None


def _tipo_resultado(execucao: dict):
    """Tipo do resultado persistido (ex.: 'candidatura_assistida'), para a
    Biblioteca do dashboard (Sprint 8). Campo aditivo; None quando ausente.
    `listar_execucoes` já devolve `resposta` como dict (resposta_json parseado)."""
    resp = execucao.get("resposta")
    if isinstance(resp, dict):
        resultado = resp.get("resultado")
        if isinstance(resultado, dict):
            return resultado.get("tipo")
    return None


def _evento_dict(ev) -> dict:
    """Converte um Evento do Operational History num dict para persistência."""
    return {"solicitacao_id": getattr(ev, "solicitacao_id", None),
            "modulo": getattr(ev, "modulo", None),
            "evento": getattr(ev, "tipo", None),
            "detalhe": getattr(ev, "descricao", "")}


def _bookkeeping_aprovacao(core, inter, request_id, pend_antes_id):
    """Descreve o efeito do request sobre aprovações (para persistir atomicamente)."""
    aprov = getattr(core, "aprovacao", None)
    if inter.resposta.status == "pendente_aprovacao":
        reg = aprov.registro(inter.solicitacao.id) if aprov else None
        return {"acao": "pendente", "solicitacao_id": inter.solicitacao.id,
                "solicitacao": inter.solicitacao.to_dict(),
                "motivos": list(reg.motivos) if reg else []}
    if pend_antes_id and aprov is not None:
        st = aprov.status(pend_antes_id)          # aprovada | recusada | pendente | None
        if st in ("aprovada", "recusada"):
            return {"acao": "resolver", "solicitacao_id": pend_antes_id,
                    "decisao": "sim" if st == "aprovada" else "nao"}
    return None


def _anexar_plano_estudo(study_mem, inter, origem) -> None:
    """Sprint 9.3 — quando o Core gera um `plano_estudos`, persiste-o (novo) ou
    reusa o ativo de mesmo tema, e ANEXA (aditivo) o estado durável à resposta:
    plan_id, etapas com a flag `concluida` e o progresso. Não remove nada."""
    res = inter.resposta.resultado or {}
    if res.get("tipo") != "plano_estudos" or inter.resposta.status not in ("sucesso", "parcial"):
        return
    plano = study_mem.registrar_plano(res, origem)
    if not plano:
        return
    res["plan_id"] = plano.get("plan_id")
    res["plano_status"] = plano.get("status")
    res["etapas"] = plano.get("etapas", res.get("plano"))
    res["total_etapas"] = plano.get("total_etapas")
    res["etapas_concluidas"] = plano.get("etapas_concluidas")
    res["progresso"] = _render_progresso(plano)


def processar_requisicao(core: JarvisCore, body: bytes, lock=None, store=None):
    """Núcleo do runtime, independente de HTTP. Devolve (envelope, http_status).

    Persiste automaticamente (quando `store` é fornecido) a execução, os eventos
    do histórico gerados por este request e o estado da aprovação — tudo em uma
    única transação (all-or-nothing). Falha de banco → erro estruturado, sem
    gravação parcial e sem traceback.

    HTTP 200 para qualquer resposta de NEGÓCIO do Core (inclui status 'erro' e
    'pendente_aprovacao'); 400 para erro de contrato/JSON; 413 tamanho; 500 para
    falha interna ou de persistência (convertida em erro seguro)."""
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
            wm = getattr(core, "working", None)
            tem_pendencia = bool(wm and wm.tem_pendencia())
            pend_antes = wm.solicitacao_pendente.id if tem_pendencia else None
            hist = getattr(core, "history", None)
            ev_antes = len(hist) if hist is not None else 0
            conv_id = campos.get("conversation_id")

            # Sprint 9.2 — MEMÓRIA CONVERSACIONAL INTELIGENTE: histórico persistido →
            # ConversationMemory → ConversationInterpreter → JarvisCore. Quando a
            # mensagem pertence a uma conversa e NÃO há aprovação pendente (aí o texto
            # é sim/não), o interpreter reconstrói referências implícitas ("continue",
            # "explique melhor", "quais assuntos...?") numa solicitação EXPLÍCITA,
            # determinística, usando o foco da conversa. Pedido novo passa inalterado.
            # A mensagem ORIGINAL é a persistida; só o Core recebe o texto reconstruído.
            texto_para_core = campos["texto"]
            if conv_id and store is not None and not tem_pendencia:
                try:
                    conv = store.buscar_conversa(conv_id)
                    if conv and conv.get("mensagens"):
                        memoria = ConversationMemory(conv["mensagens"], limite=_limite_contexto())
                        explicito, _recon = ConversationInterpreter().interpretar(
                            campos["texto"], memoria)
                        texto_para_core = explicito
                except PersistenceError:
                    pass

            # Sprint 9.3 — MEMÓRIA DE ESTUDO. Turnos de ACOMPANHAMENTO de um plano
            # ativo ("concluí a etapa 2", "meu progresso", "arquivar o plano") são
            # resolvidos de forma determinística SEM passar pelo Core. Os demais
            # turnos seguem para o Core; se ele gerar um plano de estudos, ele é
            # persistido (novo) ou reusado (mesmo tema), com o progresso anexado.
            inter = None
            study_mem = None
            if conv_id and store is not None and not tem_pendencia:
                try:
                    study_mem = StudyMemory(store, conv_id)
                    plano_ativo = study_mem.plano_ativo()
                except PersistenceError:
                    study_mem, plano_ativo = None, None
                if plano_ativo:
                    acao = detectar_acao_estudo(campos["texto"])
                    norm = _sem_acento(campos["texto"])
                    if acao.get("acao"):
                        try:
                            inter = study_mem.responder(acao, campos["texto"])
                        except PersistenceError:
                            inter = None
                    elif any(g in norm for g in _GATILHOS_PESQUISA):
                        # PESQUISA num contexto de estudo: combina a consulta com o
                        # tema do plano (a partir do texto original, para não herdar
                        # a reconstrução poluída por turnos de acompanhamento).
                        texto_para_core = enriquecer_consulta(campos["texto"], plano_ativo)
                    elif eh_continuacao(campos["texto"]):
                        # Continuação de estudo: ancora no tema do plano ativo (foco
                        # estável). Mantém o roteamento; só melhora o foco.
                        texto_para_core = study_mem.texto_continuacao(campos["texto"])

            if inter is None:
                inter = core.processar(texto_para_core)
                if study_mem is not None:
                    try:
                        _anexar_plano_estudo(study_mem, inter, origem)
                    except PersistenceError:
                        pass
            if store is not None:
                novos = hist.eventos[ev_antes:] if hist is not None else []
                aprovacao = _bookkeeping_aprovacao(core, inter, rid, pend_antes)
                store.registrar_processamento(
                    rid, inter.solicitacao.to_dict(), inter.resposta.to_dict(),
                    origem, campos["texto"], campos["metadados"],
                    [_evento_dict(e) for e in novos], aprovacao)
                # Sprint 9.1 — chat contínuo: persiste o turno (usuário + Jarvis).
                # Bloqueador 2 (9.1.1): a mensagem do Jarvis guarda só o TEXTO exibido
                # (resumo curto), nunca o pacote completo — os detalhes vêm da
                # execution (request_id → GET /executions/{request_id}). Best-effort.
                if conv_id:
                    try:
                        store.criar_conversa(conv_id, origem=origem)   # idempotente
                        store.adicionar_mensagem(conv_id, "user", campos["texto"], rid)
                        store.adicionar_mensagem(
                            conv_id, "jarvis",
                            _resumo_resposta(inter.resposta.status, inter.resposta.to_dict()),
                            rid, inter.resposta.status)
                    except PersistenceError:
                        pass
    except PersistenceError:
        dur = round((perf_counter() - t0) * 1000, 3)
        return _envelope_erro(rid, "persistencia_falhou",
                              "Falha ao persistir a solicitação; nada foi gravado.", dur), 500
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
# Restauração do estado operacional após reinício (apenas o necessário/seguro)
# ---------------------------------------------------------------------------
def _solicitacao_de_dict(d: dict):
    try:
        return Solicitacao(
            intencao=d["intencao"], contexto_autorizado=d.get("contexto_autorizado", {}),
            modulo=d["modulo"], restricoes=d.get("restricoes", []),
            nivel_risco=d["nivel_risco"], necessidade_aprovacao=d["necessidade_aprovacao"],
            id=d["id"])
    except (KeyError, TypeError, ValueError):
        return None


def restaurar_aprovacao_pendente(core, store) -> bool:
    """Restaura no Core a aprovação pendente MAIS RECENTE persistida (regra
    determinística). Usa apenas APIs públicas do Approval Gate / Working Memory —
    NÃO restaura a conversa inteira. Devolve True se restaurou algo."""
    try:
        pend = store.buscar_aprovacao_pendente()
    except PersistenceError:
        return False
    if not pend or not pend.get("solicitacao_json"):
        return False
    try:
        sol_dict = json.loads(pend["solicitacao_json"])
        motivos = json.loads(pend.get("motivos_json") or "[]")
    except (ValueError, TypeError):
        return False
    sol = _solicitacao_de_dict(sol_dict)
    if sol is None:
        return False
    try:
        if core.aprovacao.registro(sol.id) is None:
            core.aprovacao.criar_pendencia(sol, motivos)
        core.working.definir_pendente(sol)
    except Exception:   # noqa: BLE001 — restauração best-effort não derruba o start
        return False
    return True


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
        try:
            caminho = self.path.split("?", 1)[0]
            store = getattr(self.server, "jarvis_store", None)
            if caminho == "/health":
                saude = {"status": "ok", "service": SERVICE_NAME}
                if store is not None:
                    try:
                        saude["persistencia"] = store.health().get("ok", False)
                    except PersistenceError:
                        saude["persistencia"] = False
                self._responder(200, saude)
            elif caminho == "/executions" and store is not None:
                # estado ATUAL da aprovação por solicitação (tabela approvals), sem
                # reescrever o status histórico da execução (hotfix 7.2).
                aprovs = {a["solicitacao_id"]: a["status"]
                          for a in store.listar_aprovacoes(1000)}
                resumos = [{"request_id": e["request_id"], "solicitacao_id": e.get("solicitacao_id"),
                            "origem": e.get("origem"), "status": e.get("status"),
                            "texto": (e.get("texto") or "")[:120],   # p/ a sidebar do dashboard
                            "tipo": _tipo_resultado(e),   # p/ a Biblioteca (Sprint 8) — aditivo
                            "approval_status": aprovs.get(e.get("solicitacao_id")),  # null se não houver
                            "criado_em": e.get("criado_em")} for e in store.listar_execucoes()]
                self._responder(200, {"executions": resumos})
            elif caminho.startswith("/executions/") and store is not None:
                rec = store.buscar_execucao(caminho[len("/executions/"):])
                if rec:
                    self._responder(200, rec)
                else:
                    self._responder(404, {"status": "erro", "erro": "execucao_nao_encontrada"})
            elif caminho == "/history" and store is not None:
                self._responder(200, {"events": store.listar_eventos()})
            elif caminho == "/conversations" and store is not None:
                self._responder(200, {"conversations": store.listar_conversas()})
            elif caminho.startswith("/conversations/") and store is not None:
                conv = store.buscar_conversa(caminho[len("/conversations/"):])
                if conv:
                    self._responder(200, conv)
                else:
                    self._responder(404, {"status": "erro", "erro": "conversa_nao_encontrada"})
            # Sprint 9.3 — planos de estudo (SÓ LEITURA). Aditivo; o acompanhamento
            # (marcar etapa) continua sendo por mensagem no /process.
            elif caminho == "/study/plans" and store is not None:
                cid = _query_param(self.path, "conversation_id")
                planos = store.listar_planos(cid) if cid else store.listar_planos()
                self._responder(200, {"plans": planos})
            elif caminho.startswith("/study/plans/") and store is not None:
                plano = store.buscar_plano(caminho[len("/study/plans/"):])
                if plano:
                    self._responder(200, plano)
                else:
                    self._responder(404, {"status": "erro", "erro": "plano_nao_encontrado"})
            else:
                self._responder(404, {"status": "erro", "erro": "nao_encontrado"})
        except PersistenceError:
            self._responder(500, {"status": "erro", "erro": "persistencia_falhou"})
        except Exception:   # noqa: BLE001
            self._responder(500, {"status": "erro", "erro": "erro_interno"})

    def do_POST(self):  # noqa: N802
        try:
            caminho = self.path.split("?", 1)[0]
            if caminho == "/conversations":
                self._criar_conversa()
                return
            if caminho != "/process":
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
                self.server.jarvis_core, body, self.server.jarvis_lock,
                getattr(self.server, "jarvis_store", None))
            self._responder(status, envelope)
        except Exception:   # noqa: BLE001 — resposta segura, sem traceback
            self._responder(500, _envelope_erro(
                novo_id(), "erro_interno", "Falha interna no runtime."))

    def _criar_conversa(self):
        """POST /conversations (Sprint 9.1) — cria uma conversa vazia e a devolve."""
        store = getattr(self.server, "jarvis_store", None)
        if store is None:
            self._responder(404, {"status": "erro", "erro": "nao_encontrado"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        dados = parse_body(self.rfile.read(length)) if 0 < length <= MAX_BODY_BYTES else {}
        if not isinstance(dados, dict):
            dados = {}
        origem = dados.get("origem") if isinstance(dados.get("origem"), str) else "dashboard"
        titulo = dados.get("titulo") if isinstance(dados.get("titulo"), str) else ""
        try:
            conv = store.criar_conversa("conv-" + novo_id().split("-", 1)[-1],
                                        titulo=titulo, origem=origem or "dashboard")
            self._responder(201, conv)
        except PersistenceError:
            self._responder(500, {"status": "erro", "erro": "persistencia_falhou"})


def criar_servidor(host: str = HOST_PADRAO, port: int = PORT_PADRAO,
                   core: JarvisCore = None, store: PersistenceStore = None,
                   db_path: str = None) -> ThreadingHTTPServer:
    """Cria o servidor HTTP local (não inicia o loop). bind apenas local.

    Inicializa a persistência (cria arquivo/tabelas) e restaura a aprovação
    pendente mais recente, se houver, para o Approval Gate do Core."""
    servidor = ThreadingHTTPServer((host, port), _Handler)
    servidor.jarvis_core = core or JarvisCore()
    servidor.jarvis_store = (store or PersistenceStore(db_path)).inicializar()
    servidor.jarvis_lock = Lock()   # serializa o Core + persistência (writer único)
    servidor.timeout = _SOCKET_TIMEOUT
    restaurar_aprovacao_pendente(servidor.jarvis_core, servidor.jarvis_store)
    return servidor


def servir(host: str = HOST_PADRAO, port: int = PORT_PADRAO, db_path: str = None) -> int:
    servidor = criar_servidor(host, port, db_path=db_path)
    real_host, real_port = servidor.server_address[0], servidor.server_address[1]
    print(f"[{SERVICE_NAME}] runtime {RUNTIME_VERSION} em http://{real_host}:{real_port} "
          f"(GET /health, /executions, /history; POST /process). "
          f"Banco: {servidor.jarvis_store.caminho}. Ctrl-C para encerrar.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando runtime.")
    finally:
        servidor.server_close()
        servidor.jarvis_store.fechar()
    return 0


def main(argv: list) -> int:
    host, port, db_path = HOST_PADRAO, PORT_PADRAO, None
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
        elif a == "--db" and i + 1 < len(args):
            db_path = args[i + 1]   # sobrescreve JARVIS_DB_PATH / caminho padrão
    return servir(host, port, db_path)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
