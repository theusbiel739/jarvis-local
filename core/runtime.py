"""Runtime local do Jarvis (Sprint 6.1).

Serviço HTTP mínimo, em biblioteca padrão, que expõe o `JarvisCore` para outros
sistemas locais (n8n, scripts, testes) SEM depender da CLI interativa.

Fluxo: cliente local → requisição JSON → runtime → `JarvisCore.processar` →
envelope JSON. Não executa ações externas; o Approval Gate e toda a validação
factual do Core permanecem intactos (o runtime é apenas transporte).

Segurança: bind apenas em 127.0.0.1, corpo limitado, JSON inválido rejeitado,
timeout de socket, nunca expõe traceback. Sem autenticação, sem HTTPS, sem rede
pública (fora do escopo desta sprint). M1A.2 (DEC-068/DEC-074): a borda local de
`core/web_boundary.py` roda antes de TODAS as rotas, leituras inclusive — Host exato
com a porta real, nenhum sinal de navegador, método por rota e JSON estrito.

Uso:
    python3 -m core.runtime                    # 127.0.0.1:8765
    python3 -m core.runtime --port 9000
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.parse
import webbrowser
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Condition, Lock
from time import perf_counter

from .attachment_contract import (ERRO_ANEXO_INVALIDO, ERRO_ANEXOS_INDISPONIVEIS,
                                  ERRO_MODO_SEM_ANEXOS, LACUNA_ANEXOS_NAO_USADOS,
                                  MODOS_COM_ANEXOS, TEXTO_ANEXOS_NAO_USADOS, nome_do_cabecalho,
                                  objeto_publico, validar_attachment_ids)
from .attachment_extractor import extrair_em_ordem
from .runtime_lock import TravaDoBancoErro, adquirir as adquirir_trava_do_banco
from .contract import novo_id, Solicitacao
# Sprint 9.4 — o Runtime fala SÓ com o MemoryEngine (única interface de memória).
# ConversationMemory e StudyMemory continuam existindo, mas agora são coordenadas
# internamente pelo MemoryEngine — o Runtime não as conhece diretamente.
from .memory_engine import MemoryEngine
from .jarvis_core import JarvisCore
from .proveniencia import FONTE_ANEXO, FONTE_MEMORY_ENGINE, decidir_seguro
from .openai_general import (MODOS_OPENAI, anotar_nao_usado as anotar_openai_nao_usado,
                             escolha_efetiva as escolha_openai_efetiva, extrair_opt_in_openai,
                             responder as responder_openai, validar_escolha as validar_escolha_openai)
from .roteamento_conversa import exige_web
from .persistence import PersistenceStore, PersistenceError
from .raizes_locais import (banco_customizado, raiz_anexos, raiz_anexos_do_banco, raiz_uploads,
                            raizes_documentos)
from .web_boundary import HOSTS_PERMITIDOS, SUPERFICIE_RUNTIME, avaliar_requisicao

RUNTIME_VERSION = "6.1"
SERVICE_NAME = "jarvis-local"
HOST_PADRAO = "127.0.0.1"        # nunca 0.0.0.0 por padrão
PORT_PADRAO = 8765
MAX_BODY_BYTES = 256 * 1024      # limite do corpo da requisição
_SOCKET_TIMEOUT = 30             # timeout seguro por conexão
_ORIGEM_PADRAO = "api"
# DEC-075 — marcador FECHADO da aba Candidatura em `metadados` (opcional e aditivo).
CHAVE_FLUXO = "fluxo"
FLUXO_CANDIDATURA = "assisted_application"
# M1C.3 (DEC-077) — mensagens fixas dos erros HTTP de um `/process` com anexos. Uma só para
# todo anexo inválido: a resposta não diz qual id falhou nem por quê.
ERRO_OPENAI_SEM_OPT_IN = "openai_sem_opt_in"
ERRO_OPENAI_COM_FLUXO = "openai_com_fluxo"
_MSG_OPENAI = {                    # M1D.5 — textos fixos: nunca ecoam o valor recebido
    "openai_opcoes_invalidas": "'openai' deve ser um objeto com 'model' e/ou 'reasoning_effort'.",
    "openai_modelo_invalido": "'openai.model' não é um modelo OpenAI aceito por este Jarvis.",
    "openai_esforco_invalido": "'openai.reasoning_effort' só aceita low, medium ou high.",
    ERRO_OPENAI_SEM_OPT_IN: "'openai' só vale numa mensagem que começa com @openai.",
    ERRO_OPENAI_COM_FLUXO: "O fluxo de candidatura não aceita 'openai'.",
}
_MSG_ANEXOS = {
    ERRO_ANEXO_INVALIDO: "Um ou mais anexos desta mensagem são inválidos ou não estão disponíveis.",
    ERRO_MODO_SEM_ANEXOS: "Anexos não são suportados neste modo nesta versão.",
    ERRO_ANEXOS_INDISPONIVEIS: "Os anexos estão indisponíveis no momento.",
}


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
    # M1C.3 (DEC-077) — campo ADITIVO opcional `attachment_ids`: de 1 a 10 ids `att-…`, únicos,
    # na ordem do cliente, e sempre com `conversation_id`. Estrutura inválida → `anexo_invalido`.
    # Só o campo AUSENTE é o fluxo normal: presente com `null` não é uma lista de 1 a 10.
    attachment_ids = None
    if "attachment_ids" in dados:
        attachment_ids = validar_attachment_ids(dados["attachment_ids"])
        if attachment_ids is None or conversation_id is None:
            return False, {"erro": ERRO_ANEXO_INVALIDO, "mensagem": _MSG_ANEXOS[ERRO_ANEXO_INVALIDO]}
    # DEC-075 — `metadados.fluxo` só aceita a Candidatura, e nunca junto de uma conversa: o
    # contrato isolado e o da conversa não se misturam (falha fechado, sem escolher um).
    fluxo = metadados.get(CHAVE_FLUXO)
    if fluxo is not None and fluxo != FLUXO_CANDIDATURA:
        return False, {"erro": "fluxo_invalido",
                       "mensagem": f"'metadados.{CHAVE_FLUXO}' só aceita '{FLUXO_CANDIDATURA}'."}
    if fluxo is not None and attachment_ids is not None:      # Candidatura não recebe anexos
        return False, {"erro": ERRO_MODO_SEM_ANEXOS, "mensagem": _MSG_ANEXOS[ERRO_MODO_SEM_ANEXOS]}
    if fluxo is not None and conversation_id is not None:
        return False, {"erro": "fluxo_com_conversa",
                       "mensagem": f"O fluxo '{FLUXO_CANDIDATURA}' não aceita 'conversation_id'."}
    # M1D.5 — campo ADITIVO opcional `openai` ({model, reasoning_effort}): modelo e esforço SÓ
    # desta mensagem e SÓ junto do opt-in `@openai` no começo do texto. Vocabulário fechado, nada
    # corrigido; erro → 400 antes de qualquer turno (nada é gravado). A mensagem de erro nunca
    # repete o valor recebido. Gateway e provider conferem de novo.
    escolha_openai = None
    if "openai" in dados:
        escolha_openai, erro = validar_escolha_openai(dados["openai"])
        if erro is None and fluxo is not None:
            erro = ERRO_OPENAI_COM_FLUXO
        if erro is None and not extrair_opt_in_openai(texto)[0]:
            erro = ERRO_OPENAI_SEM_OPT_IN
        if erro is not None:
            return False, {"erro": erro, "mensagem": _MSG_OPENAI[erro]}
    return True, {"texto": texto, "request_id": _rid_de(dados),
                  "origem": origem.strip(), "metadados": metadados,
                  "conversation_id": conversation_id.strip() if conversation_id else None,
                  "fluxo": fluxo, "attachment_ids": attachment_ids, "openai": escolha_openai}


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


# M1B.4 (DEC-069) — as MESMAS linhas da bolha de erro da página (`ERRO_EXIBIDO`). A causa vem
# das lacunas gravadas onde a exceção foi pega (WebSearchError → pesquisa_web_falhou;
# OllamaError → ia_local_indisponivel), nunca de uma substring do texto técnico.
_ERRO_EXIBIDO = {
    "pesquisa": ("Não foi possível concluir a pesquisa agora porque a fonte externa não respondeu.",
                 "O que fazer: tente novamente mais tarde."),
    "ia_local": ("Não consegui gerar a resposta agora: a IA local (Ollama) parece indisponível. "
                 "Se a busca encontrou fontes, elas continuam válidas.",
                 "O que fazer: verifique se o serviço (ex.: Ollama) está ativo e tente novamente."),
    "desconhecida": ("Não foi possível concluir esta ação.", "O que fazer: tente novamente."),
}
# Texto técnico cru (`ehErroTecnico` da página): só decide se o texto sai da mensagem principal.
_ERRO_TECNICO = re.compile(r"urlopen|errno|connection refused|traceback|<[^>]*error", re.IGNORECASE)


def _causa_do_erro(status, resposta: dict, texto: str):
    """Espelha `causaDoErro` da página: resposta concluída e conteúdo nunca são erro."""
    lacunas = resposta.get("lacunas") or []
    if status == "sucesso" or (resposta.get("resultado") or {}).get("conteudo"):
        return None
    if "pesquisa_web_falhou" in lacunas:
        return "pesquisa"
    if not _ERRO_TECNICO.search(texto or ""):
        return None
    return "ia_local" if "ia_local_indisponivel" in lacunas else "desconhecida"


def proveniencia_do_turno(inter, *, protegida: bool = False, anexos: bool = False,
                          memoria: bool = False):
    """DEC-081 — proveniência da mensagem do assistant deste turno, decidida ANTES do INSERT: a
    linhagem que o caminho de código declarou na resposta mais as fontes que o próprio fluxo do
    Runtime conhece (turno com anexos, conversa protegida, MemoryEngine). Nunca olha o texto da
    resposta nem o `request_id`. Sem linhagem demonstrável → `None` (gravado como NULL)."""
    fontes = set()
    if anexos or protegida:            # conversa protegida = histórico derivado de anexos
        fontes.add(FONTE_ANEXO)
    if memoria:
        fontes.add(FONTE_MEMORY_ENGINE)
    resposta = getattr(inter, "resposta", None)
    return decidir_seguro(getattr(resposta, "linhagem", None), fontes)


def _resumo_resposta(status, resposta: dict) -> str:
    """Texto EXIBIDO da resposta do Jarvis (curto), para o histórico da conversa —
    espelha o `textoDaResposta` do Dashboard. Nunca guarda o pacote completo. DEC-077: o aviso
    de anexos não usados (`proxima_acao_sugerida.aviso_anexos`) faz parte do texto gravado."""
    texto = _texto_exibido(status, resposta)
    aviso = ((resposta or {}).get("proxima_acao_sugerida") or {}).get("aviso_anexos")
    return f"{texto}\n\n{aviso}" if aviso else texto


def _apresentacao_do_turno(status, solicitacao: dict, resposta: dict) -> dict:
    """M1D.5 (schema v14) — como a página mostra esta resposta: formato, cérebro de exibição e
    modelo/esforço SOLICITADOS. Decidido aqui, pelo servidor, do que o turno devolveu; nunca do
    cliente. Não autoriza cloud nem entra no histórico da cloud (`core/apresentacao.py`)."""
    from . import apresentacao
    return apresentacao.do_turno(status, solicitacao, resposta, _texto_exibido(status, resposta))


def _completar_escolha_openai(inter, core, escolha) -> None:
    """M1D.5 — turno com anexos e `@openai`: o Study já anotou que o OpenAI não foi usado;
    aqui entram o modelo e o esforço SOLICITADOS, como no caminho sem anexos."""
    res = getattr(getattr(inter, "resposta", None), "resultado", None)
    cerebro = res.get("cerebro") if isinstance(res, dict) else None
    if isinstance(cerebro, dict) and cerebro.get("solicitado") == "openai":
        modelo, esforco = escolha_openai_efetiva(getattr(core, "brain", None), escolha)
        cerebro.setdefault("modelo", modelo)
        cerebro.setdefault("reasoning_effort", esforco)


def _texto_exibido(status, resposta: dict) -> str:
    resp = resposta or {}
    res = resp.get("resultado") or {}
    prox = resp.get("proxima_acao_sugerida") or {}
    lacunas = resp.get("lacunas") or []
    if status == "pendente_aprovacao":
        return prox.get("pergunta") or "Esta ação é sensível. Você aprova? (sim/não)"
    if "aprovacao_recusada" in lacunas:
        return "⛔ Recusa registrada.\nNada foi executado."      # canônico (DEC-069)
    if res.get("aprovacao") == "aprovada":
        return res.get("observacao") or "Aprovação registrada."
    if res.get("tipo") == "candidatura_assistida" and status == "sucesso":
        return ("Rascunho de candidatura gerado (revisão humana). Aderência: "
                + str(res.get("compatibilidade") or "?") + ".")
    if any(str(l).startswith("especialista_indisponivel") for l in lacunas):
        # módulo não conectado ≠ falha temporária: sem "tente novamente" (DEC-069)
        return "Ainda não sei fazer isso: este módulo não está disponível nesta versão."
    if resp.get("erro") and not res.get("mensagem"):
        texto = resp.get("mensagem") or ("Erro: " + str(resp.get("erro")))
    else:
        # sucesso sem texto não vira conclusão genérica (DEC-069); erro sem texto não tem
        # causa conhecida, então não culpa ninguém (a mesma mensagem da tela)
        texto = (res.get("conteudo") or res.get("mensagem") or prox.get("sugestao")
                 or ("O Jarvis não retornou texto nesta resposta." if status == "sucesso"
                     else "\n".join(_ERRO_EXIBIDO["desconhecida"])))
    causa = _causa_do_erro(status, resp, texto)
    return "\n".join(_ERRO_EXIBIDO[causa]) if causa else texto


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


# DEC-078 — eventos que uma conversa protegida pode persistir: só os estritamente operacionais,
# sempre com este detalhe FIXO. Qualquer outro evento, e qualquer detalhe variável (nome de
# arquivo, texto de exceção, tipo de ação), não é gravado.
_EVENTOS_PROTEGIDOS = {
    "ollama_chamada": "chamada ao modelo local",
    "ollama_erro": "erro do ollama",
    "core_erro": "erro interno",
    "aprovacao_concedida": "aprovacao concedida",
    "aprovacao_recusada": "aprovacao recusada",
}


def _registro_protegido(inter, eventos, attachment_count: int, truncated_any: bool,
                        dur_ms: float) -> dict:
    """O que uma conversa protegida deixa em `executions` e `operational_events` (DEC-077 e
    DEC-078): só metadata operacional mínima. Nunca texto do usuário, resposta, histórico,
    prompt, nome de arquivo, origem ou `metadados` do cliente."""
    return {
        "solicitacao": {"id": inter.solicitacao.id, "modulo": inter.solicitacao.modulo},
        "resposta": {"id": inter.resposta.id, "status": inter.resposta.status,
                     "attachment_context": True},
        "metadados": {"attachment_context": True, "attachment_count": attachment_count,
                      "truncated_any": truncated_any, "cloud_used": False,
                      "duracao_ms": dur_ms},
        "eventos": [dict(e, detalhe=_EVENTOS_PROTEGIDOS[e.get("evento")])
                    for e in eventos if e.get("evento") in _EVENTOS_PROTEGIDOS],
    }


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


def _contexto_passivo(core, request_id: str, conversation_id, current_input: str, store):
    """Constrói/observa o snapshot em shadow mode. Falha SEMPRE aberta para o request.

    Não devolve contexto ao fluxo vivo, não persiste snapshot e não toca no roteamento.
    """
    builder = getattr(core, "context_builder", None)
    observer = getattr(core, "context_observer", None)
    if builder is None:
        return
    started = perf_counter()
    try:
        developer = getattr(core, "developer", None)
        catalog = getattr(developer, "catalog", None) if developer is not None else None
        snapshot = builder.build(
            request_id=request_id, conversation_id=conversation_id,
            current_input=current_input, working=getattr(core, "working", None),
            store=store, project_catalog=catalog)
        if observer is not None:
            try:
                observer.record_success(snapshot, (perf_counter() - started) * 1000)
            except Exception:  # noqa: BLE001 — observabilidade nunca afeta o fluxo
                pass
        return snapshot
    except Exception as exc:  # noqa: BLE001 — requisito fail-open da fundação
        if observer is not None:
            try:
                observer.record_failure(request_id, conversation_id,
                                        (perf_counter() - started) * 1000, exc)
            except Exception:  # noqa: BLE001
                pass
        return None


def _semantic_shadow_passivo(core, snapshot, inter) -> None:
    """Enfileira a interpretação semântica DEPOIS da decisão legada, sem bloquear.

    O runner recebe somente o snapshot imutável e metadados da rota já decidida. Seu
    resultado não retorna ao request, ao Core, a especialistas ou ao Approval Gate.
    """
    runner = getattr(core, "semantic_shadow", None)
    if runner is None or snapshot is None:
        return
    try:
        module = getattr(getattr(inter, "solicitacao", None), "modulo", None)
        # Neste runtime, especialista efetivo e módulo da Solicitação são equivalentes;
        # mantemos os dois campos na observabilidade para evolução da taxonomia.
        runner.submit(snapshot, legacy_module=module, legacy_specialist=module)
    except Exception:  # noqa: BLE001 — shadow jamais interfere no fluxo real
        pass


def _hybrid_shadow_passivo(core, snapshot, inter) -> None:
    """Fase D.3 — observa Legacy × Fast (× Semantic, se JÁ existir) no tráfego real.

    Roda depois da decisão legada, com o snapshot imutável. O Fast é determinístico e
    leva microssegundos; o Semantic NUNCA é chamado aqui: só se reusa um ShadowDecision
    já registrado para este request (hoje, em geral, ainda na fila → `unavailable`). A
    observação fica só em RAM bounded e não volta ao request, à rota ou aos especialistas.
    """
    resolver = getattr(core, "fast_resolver", None)
    observer = getattr(core, "hybrid_observer", None)
    if resolver is None or observer is None or snapshot is None:
        return
    try:
        from .hybrid_shadow import observe_hybrid
        route = getattr(getattr(inter, "solicitacao", None), "modulo", None)
        semantic_observer = getattr(core, "semantic_observer", None)
        semantic = None
        if semantic_observer is not None:
            semantic = next((r for r in reversed(semantic_observer.records)
                             if r.request_id == snapshot.request_id), None)
        observer.record(observe_hybrid(snapshot, route, fast_resolver=resolver,
                                       semantic=semantic))
    except Exception:  # noqa: BLE001 — shadow jamais interfere no fluxo real
        pass


# Sprint 9 — capabilities de FERRAMENTA (read-only) cuja execução viva passa pelo Orchestrator.
# Minimal por design: o caso homologado é o Job Hunter (busca read-only na web).
_CAPS_ORQUESTRADAS = {"job_hunter"}


def _executar_turno(core: JarvisCore, texto: str, store=None, mode: str = "automatic",
                    protegida: bool = False):
    """Fiação viva da Sprint 9 (menor possível): quando o turno é uma EXECUÇÃO de ferramenta
    read-only (EXECUTE_TOOL → capability orquestrada), roteia-o por um `Supervisor` como
    Task/DAG cujo EXECUTOR é o próprio `core.processar` — reusando o MESMO router, o MESMO
    especialista, o MESMO Approval Gate e as MESMAS `executions`. Nenhum segundo router/
    executor/persistência/memória. Demais turnos (conversa, aprovação sim/não) seguem diretos.
    Fail-safe: qualquer falha de orquestração cai no caminho direto sem derrubar o turno.

    DEC-078 — conversa protegida: o turno vai direto ao Core, que o trata como somente local.
    Nada de Supervisor: nenhuma `orchestration_task` é criada."""
    if protegida:
        return core.processar(texto, mode, protegida=True)
    if store is None:
        return core.processar(texto, mode)
    try:
        intent = core.classificador.classificar(texto)
    except Exception:   # noqa: BLE001 — classificação nunca derruba o turno
        return core.processar(texto, mode)
    if not (getattr(intent, "categoria", None) == "especialista"
            and getattr(intent, "modulo", None) in _CAPS_ORQUESTRADAS):
        return core.processar(texto, mode)                # conversa/aprovação/outros → direto
    from .orchestrator import Supervisor, Agent, AgentResult, nova_task
    holder = {}

    def _exec(task, ctx):
        it = core.processar(task["input"]["texto"], mode) # o Core homologado É o executor
        holder["inter"] = it
        ok = it.resposta.status in ("sucesso", "parcial")
        return AgentResult(ok=ok, error=None if ok else it.resposta.status,
                           output={"status": it.resposta.status,
                                   "tipo": (it.resposta.resultado or {}).get("tipo")})
    try:
        sup = Supervisor(store, {intent.modulo: Agent(intent.modulo, _exec,
                                                      resource_id="web_search")})
        sup.rodar_dag(sup.submeter_dag([nova_task(intent.modulo, input={"texto": texto})]))
    except Exception:   # noqa: BLE001 — orquestração indisponível não pode derrubar o turno
        pass
    return holder.get("inter") or core.processar(texto, mode)


def _processar_candidatura(core: JarvisCore, campos: dict, store, lock, t0: float):
    """DEC-075 — a aba Candidatura chega SEM conversation_id e com `metadados.fluxo` =
    'assisted_application'. Nada do caminho conversacional roda aqui: nem `ativar_conversa`
    (logo, nunca a `__sem_conversa__`), nem memory engine, precedência Developer, modo de
    conversa, orquestração por classificador ou shadows de interpretação. O Core usa um
    contexto descartável (`processar_candidatura`). Persiste só a execução (histórico de
    execuções), sem aprovação e sem mensagem de conversa."""
    rid, origem, texto = campos["request_id"], campos["origem"], campos["texto"]
    try:
        with (lock or nullcontext()):
            hist = getattr(core, "history", None)
            ev_antes = len(hist) if hist is not None else 0
            inter = core.processar_candidatura(texto)
            if store is not None:
                novos = hist.eventos[ev_antes:] if hist is not None else []
                store.registrar_processamento(
                    rid, inter.solicitacao.to_dict(), inter.resposta.to_dict(), origem, texto,
                    campos["metadados"], [_evento_dict(e) for e in novos])
    except PersistenceError:
        dur = round((perf_counter() - t0) * 1000, 3)
        return _envelope_erro(rid, "persistencia_falhou",
                              "Falha ao persistir a solicitação; nada foi gravado.", dur), 500
    except Exception:   # noqa: BLE001 — jamais vaza traceback ao cliente
        dur = round((perf_counter() - t0) * 1000, 3)
        return _envelope_erro(rid, "erro_interno",
                              "Falha interna ao processar a solicitação.", dur), 500
    dur_ms = round((perf_counter() - t0) * 1000, 3)
    return _envelope(rid, inter.resposta.status, inter.solicitacao.to_dict(),
                     inter.resposta.to_dict(), dur_ms, origem), 200


def _estado_pendente(wm) -> bool:
    """A conversa tem um estado que CONSOME a próxima mensagem antes do roteamento normal:
    aprovação, clarificação de pesquisa ou autorização Developer aguardando o caminho."""
    return bool(wm) and any(getattr(wm, nome, lambda: False)() for nome in (
        "tem_pendencia", "tem_clarificacao", "tem_autorizacao_pendente"))


def _turno_com_anexos(core: JarvisCore, campos: dict, store, anexos, t0: float):
    """M1C.3 (DEC-077/DEC-078) — pedido com `attachment_ids`, DEPOIS da estrutura do request e do
    estado pendente (passos 1 e 2 da ordem canônica) e sob o lock do Core. Aqui, na ordem:
    3. modo → 4. subsistema → 5. validação tudo ou nada e leitura → 6. MARCA da conversa →
    7. extração → 8. fluxo local.

    Só `AttachmentStore.obter`/`ler` (dono, estado, tamanho, sha256 e arquivo conferidos) dão
    acesso a um anexo. Nada do MemoryEngine, dos observadores em shadow ou do classificador
    roda neste turno. A execução já NASCE reduzida à metadata operacional mínima: sem texto do
    usuário, nome de arquivo, conteúdo, prompt ou resposta — por isso excluir a conversa não
    precisa localizar execuções. Mensagem do usuário e resposta final ficam só na conversa."""
    rid, conv_id, ids = campos["request_id"], campos["conversation_id"], campos["attachment_ids"]

    def _recusa(codigo: str, http: int):
        dur = round((perf_counter() - t0) * 1000, 3)
        return _envelope_erro(rid, codigo, _MSG_ANEXOS[codigo], dur), http

    modo = store.conversa_modo(conv_id) if store is not None else "automatic"
    if modo not in MODOS_COM_ANEXOS:
        return _recusa(ERRO_MODO_SEM_ANEXOS, 400)
    if anexos is None:
        return _recusa(ERRO_ANEXOS_INDISPONIVEIS, 503)
    # Validação TUDO OU NADA de TODOS os ids, antes de qualquer extração e sem olhar o orçamento
    # de contexto: cada um passa pelo AttachmentStore (dono, `ready`, arquivo presente, tamanho
    # e sha256). O orçamento só limita o texto extraído depois; nunca dispensa esta conferência.
    lidos = []
    for aid in ids:
        registro = anexos.obter(conv_id, aid)
        lido = anexos.ler(conv_id, aid) if registro is not None else None
        if not lido:                       # um inválido: nenhum anexo do pedido é processado
            return _recusa(ERRO_ANEXO_INVALIDO, 400)
        lidos.append((registro["filename"], registro["media_type"], lido.valor))
    # DEC-078 — todos os anexos são válidos: a conversa passa a ser PROTEGIDA agora, antes de
    # qualquer extração, modelo, evento ou resposta derivada. Se a marca não for gravada, o
    # pedido para aqui (fail-closed): `500 persistencia_falhou`, nada extraído nem persistido.
    if store is None or not store.conversa_marcar_derivada(conv_id):
        raise PersistenceError("a conversa não pôde ser marcada como protegida")
    extraidos = extrair_em_ordem(lidos)
    del lidos
    hist = getattr(core, "history", None)
    ev_antes = len(hist) if hist is not None else 0
    inter = core.processar_com_anexos(campos["texto"], extraidos)
    _completar_escolha_openai(inter, core, campos["openai"])
    status, resposta = inter.resposta.status, inter.resposta.to_dict()
    dur_ms = round((perf_counter() - t0) * 1000, 3)
    if store is not None:
        novos = hist.eventos[ev_antes:] if hist is not None else []
        reduzido = _registro_protegido(inter, [_evento_dict(e) for e in novos], len(ids),
                                       any(a.truncado for a in extraidos), dur_ms)
        store.registrar_processamento(
            rid, reduzido["solicitacao"], reduzido["resposta"], None, None,
            reduzido["metadados"], reduzido["eventos"], conversation_id=conv_id,
            protegido=reduzido)
        # DEC-081 — o par usuário + assistant numa transação só; o conteúdo vem de anexos.
        inter.proveniencia = proveniencia_do_turno(inter, anexos=True)
        try:
            store.registrar_turno_conversa(conv_id, campos["texto"],
                                           _resumo_resposta(status, resposta), inter.proveniencia,
                                           request_id=rid, status=status,
                                           origem=campos["origem"],
                                           apresentacao=_apresentacao_do_turno(
                                               status, inter.solicitacao.to_dict(), resposta))
        except PersistenceError:
            pass
    return _envelope(rid, status, inter.solicitacao.to_dict(), resposta, dur_ms,
                     campos["origem"]), 200


def processar_requisicao(core: JarvisCore, body: bytes, lock=None, store=None, anexos=None):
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
    if campos["fluxo"] == FLUXO_CANDIDATURA:          # DEC-075: Candidatura em contexto próprio
        return _processar_candidatura(core, campos, store, lock, t0)
    try:
        with (lock or nullcontext()):
            conv_id = campos.get("conversation_id")
            # ISOLAMENTO POR CONVERSA: ativa a WorkingMemory DESTA conversa ANTES de ler
            # qualquer estado transitório (pendência/clarificação/anáfora). Assim uma
            # pendência da conversa A nunca é vista/executada num turno da conversa B.
            if hasattr(core, "ativar_conversa"):
                core.ativar_conversa(conv_id)
            wm = getattr(core, "working", None)
            tem_pendencia = bool(wm and wm.tem_pendencia())
            pend_antes = wm.solicitacao_pendente.id if tem_pendencia else None
            hist = getattr(core, "history", None)
            ev_antes = len(hist) if hist is not None else 0

            # M1C.3 (DEC-077) — pedido com anexos. Estado pendente tem PRECEDÊNCIA: a mensagem
            # segue o fluxo de sempre e os anexos não são tocados (nem o AttachmentStore é
            # chamado, mesmo indisponível). Sem pendência, o turno é o dos anexos.
            anexos_nao_usados = False
            if campos["attachment_ids"]:
                if not _estado_pendente(wm):
                    return _turno_com_anexos(core, campos, store, anexos, t0)
                anexos_nao_usados = True

            # DEC-078 — conversa PROTEGIDA (já teve um pedido com anexos validado): este turno
            # é somente local. Sem observadores em shadow, sem Developer, sem orquestração, sem
            # escrita de memória; a execução sai reduzida (decidido de novo na gravação).
            protegida = bool(store is not None and conv_id and store.conversa_derivada(conv_id))

            # M1D.4 (DEC-080, seção 7) — `@openai` no início = opt-in só NESTA mensagem. Recusas
            # sem nenhuma chamada: confirmação pendente, conversa protegida (🔒 Local), modo fora
            # de Automático/Estudos, mensagem vazia. O resto do turno usa o texto SEM o marcador;
            # a mensagem gravada é a que o usuário digitou.
            pediu_openai, texto_turno = extrair_opt_in_openai(campos["texto"])
            causa_openai, inter_openai, modo_forcado = None, None, None
            if pediu_openai:
                modo_pedido = (store.conversa_modo(conv_id)
                               if (store is not None and conv_id) else "automatic")
                if _estado_pendente(wm):
                    causa_openai = "confirmacao_pendente"
                elif protegida:
                    causa_openai = "conversa_protegida"
                elif modo_pedido not in MODOS_OPENAI:
                    causa_openai = "modo_nao_suportado"
                elif not texto_turno.strip():
                    causa_openai = "mensagem_vazia"
                elif exige_web(texto_turno):
                    # Truthfulness: o OpenAI General não tem web. Pesquisa explícita ou pedido
                    # de informação atual NÃO vai ao modelo — em Automático E em Estudos: segue
                    # para Pesquisa (vagas seguem para Vagas), sem chamada, com aviso. Só o modo
                    # DESTE turno muda; o da conversa fica como está. Vagas vão pelo Automático:
                    # o classificador que as reconheceu aqui as leva ao Job Hunter (em Estudos, o
                    # modo da conversa travaria o domínio no Study).
                    vagas = getattr(core.classificador.classificar(texto_turno), "modulo",
                                    None) == "job_hunter"
                    causa_openai = "pedido_de_vagas" if vagas else "pedido_de_pesquisa"
                    modo_forcado = "automatic" if vagas else "research"
                else:
                    inter_openai, causa_openai = responder_openai(
                        core, store, conv_id, texto_turno, modo_pedido, rid,
                        escolha=campos["openai"])
            else:
                texto_turno = campos["texto"]

            # Contextual Intelligence v1 / Fase A: observador PASSIVO. O resultado não é
            # fornecido ao MemoryEngine, Core, roteador ou especialistas.
            context_snapshot = (None if (protegida or inter_openai is not None) else
                                _contexto_passivo(core, rid, conv_id, texto_turno, store))

            # Sprint 9.4 — MEMORY ENGINE: o Runtime coordena a memória por uma ÚNICA
            # interface. O engine encapsula, sem mudar o comportamento, a memória
            # conversacional inteligente (9.2) e a memória de estudo (9.3): reconstrói
            # referências implícitas, resolve turnos de acompanhamento de plano SEM
            # passar pelo Core, enriquece a pesquisa com o tema e ancora continuações.
            # Quando há aprovação pendente, o texto é sim/não → memória não interfere.
            engine = MemoryEngine(store) if store is not None else None
            # PRECEDÊNCIA DEVELOPER (Fase 5.2): um pedido explicitamente ancorado num projeto
            # Developer autorizado (ou uma autorização) NÃO pode ser sequestrado pelo memory/
            # follow-up (ex.: anáfora "dessa página" → contexto de vagas). Nesses casos, pula o
            # engine e vai direto ao Core, que roteia o Developer read-only.
            # GATE PRECISO: só há precedência sob EVIDÊNCIA FORTE — autorização explícita,
            # nome/caminho de projeto JÁ AUTORIZADO, ou continuação Developer pendente
            # (aguardando caminho) nesta MESMA conversa. Nunca por cue+verbo genérico: um
            # "analise o projeto X" sem workspace autorizado NÃO sequestra vaga/carreira/estudo.
            dev = getattr(core, "developer", None)
            dev_pendente = bool(wm and wm.tem_autorizacao_pendente())
            # Developer 9: comando explícito de depuração ("prepare a próxima tentativa" / "pare a
            # depuração") também é Developer — o memory engine não pode reinterpretá-lo.
            from .debug_loop import detectar_comando_debug
            eh_debug = (detectar_comando_debug(texto_turno) is not None
                        and (bool(wm and wm.debug_sessao is not None)
                             or (store.conversa_modo(conv_id) if (store is not None and conv_id)
                                 else "automatic") == "automatic"))
            if protegida:        # só pelo texto: o catálogo de projetos não é consultado
                parece = getattr(dev, "parece_pedido_developer", None)
                eh_dev = bool(dev_pendente or eh_debug
                              or (parece is not None and parece(texto_turno)))
            else:
                eh_dev = bool(dev and (dev.eh_pedido_developer(texto_turno) or dev_pendente
                                       or eh_debug))
            usou_engine = (engine is not None and bool(conv_id) and not tem_pendencia
                           and not eh_dev and inter_openai is None)
            texto_para_core = texto_turno
            inter = inter_openai
            if inter is not None:              # M1D.4: a resposta do OpenAI É o turno
                core.working.registrar_turno(inter)
            elif usou_engine and protegida:    # só leitura: nenhum plano ou perfil é gravado
                inter, texto_para_core = engine.preparar(conv_id, texto_turno,
                                                         somente_leitura=True)
            elif usou_engine:
                inter, texto_para_core = engine.preparar(conv_id, texto_turno)
            # DEC-081 — o MemoryEngine respondeu o turno (plano, reuso de resultado) ou reescreveu o
            # pedido com a memória da conversa: o conteúdo depende dele. Fato do fluxo, não do texto.
            memoria_no_turno = inter_openai is None and (
                inter is not None or texto_para_core != texto_turno)

            if inter is None:
                # CONVERSATION MODE: lê o domínio persistido da conversa e o passa ao Core,
                # que trava o roteamento (precedência sobre palavras ambíguas da mensagem).
                modo_conv = modo_forcado or (store.conversa_modo(conv_id)
                                             if (store is not None and conv_id) else "automatic")
                inter = _executar_turno(core, texto_para_core, store, modo_conv, protegida)
                if usou_engine and not protegida:
                    engine.registrar_apos_core(conv_id, inter, origem)
            if pediu_openai and inter_openai is None:   # OpenAI pedido e não usado: às claras
                # M1D.5: modelo e esforço SOLICITADOS nesta mensagem (escolha ou padrão).
                anotar_openai_nao_usado(inter, causa_openai, *escolha_openai_efetiva(
                    getattr(core, "brain", None), campos["openai"]))

            if anexos_nao_usados:           # dito às claras, na resposta e na conversa
                inter.resposta.lacunas.append(LACUNA_ANEXOS_NAO_USADOS)
                prox = inter.resposta.proxima_acao_sugerida
                prox["aviso_anexos"] = "\n\n".join(
                    t for t in (prox.get("aviso_anexos"), TEXTO_ANEXOS_NAO_USADOS) if t)

            # Fase B — SEMANTIC INTERPRETER EM SHADOW MODE. Só agora, com a decisão
            # legada já concluída, enfileiramos a comparação observacional assíncrona.
            if not protegida and inter_openai is None:   # DEC-078 / M1D.4: não observado
                _semantic_shadow_passivo(core, context_snapshot, inter)
                # Fase D.3 — HYBRID SHADOW ao vivo: mesmo ponto, mesma garantia (só observa).
                _hybrid_shadow_passivo(core, context_snapshot, inter)
            if store is not None:
                novos = hist.eventos[ev_antes:] if hist is not None else []
                aprovacao = _bookkeeping_aprovacao(core, inter, rid, pend_antes)
                eventos = [_evento_dict(e) for e in novos]
                # DEC-078 — a escolha entre o registro completo e o reduzido NÃO usa
                # `protegida` (lida no começo do turno): com `conversation_id`, a marca é
                # relida dentro da própria transação de escrita da execução.
                store.registrar_processamento(
                    rid, inter.solicitacao.to_dict(), inter.resposta.to_dict(),
                    origem, campos["texto"], campos["metadados"], eventos, aprovacao,
                    conversation_id=conv_id,
                    protegido=_registro_protegido(
                        inter, eventos, 0, False,
                        round((perf_counter() - t0) * 1000, 3)) if conv_id else None)
                # Sprint 9.1 — chat contínuo: persiste o turno (usuário + Jarvis).
                # Bloqueador 2 (9.1.1): a mensagem do Jarvis guarda só o TEXTO exibido
                # (resumo curto), nunca o pacote completo — os detalhes vêm da
                # execution (request_id → GET /executions/{request_id}). Best-effort.
                # DEC-081: o par vai numa transação só, com a proveniência decidida ANTES do
                # INSERT a partir da linhagem declarada e dos fatos do fluxo; falha desfaz as duas
                # mensagens. `request_id` segue gravado só para observabilidade.
                inter.proveniencia = proveniencia_do_turno(
                    inter, protegida=protegida, memoria=memoria_no_turno)
                if conv_id:
                    try:
                        resposta_dict = inter.resposta.to_dict()
                        store.registrar_turno_conversa(
                            conv_id, campos["texto"],
                            _resumo_resposta(inter.resposta.status, resposta_dict),
                            inter.proveniencia, request_id=rid, status=inter.resposta.status,
                            origem=origem, apresentacao=_apresentacao_do_turno(
                                inter.resposta.status, inter.solicitacao.to_dict(),
                                resposta_dict))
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
# M1C.2 (DEC-076) — anexos da Conversa por HTTP: upload, listagem e remoção.
# ---------------------------------------------------------------------------
_ROTA_ANEXOS = re.compile(r"/conversations/([^/]+)/attachments")
_ROTA_ANEXO = re.compile(r"/conversations/([^/]+)/attachments/([^/]+)")
_BLOCO_CORPO = 64 * 1024
# Motivo do AttachmentStore → (HTTP, `erro` público da requisição). O erro da requisição não é
# o `attachment.error_code`: o registro só guarda o conjunto fechado da M1C.1.
_ERRO_ANEXO = {
    "conversa_nao_encontrada": (404, "conversa_nao_encontrada"),
    "arquivo_inexistente": (404, "anexo_nao_encontrado"),     # removido durante a gravação
    "nome_invalido": (400, "nome_invalido"),
    "nome_vazio": (400, "nome_invalido"),
    "nome_com_separador": (400, "nome_invalido"),
    "extensao_nao_permitida": (415, "tipo_nao_suportado"),
    "arquivo_vazio": (400, "arquivo_vazio"),
    "arquivo_muito_grande": (413, "corpo_muito_grande"),     # a borda recusa antes
    "tamanho_invalido": (400, "content_length_invalido"),    # idem
    "arquivo_incompleto": (400, "arquivo_incompleto"),
    "limite_quantidade": (409, "limite_quantidade"),
    "limite_total": (413, "limite_total"),
    "conteudo_invalido": (422, "conteudo_invalido"),
    "falha_ao_salvar": (500, "falha_ao_salvar"),
}


class CorpoLimitado:
    """Corpo da requisição lido em blocos de até 64 KiB e nunca além do `Content-Length`: é o
    leitor que o `AttachmentStore` recebe, então nada acumula o arquivo em memória. Também serve
    ao proxy do Dashboard. `descartar()` consome o que sobrou depois da resposta (recusa antes
    de ler, gravação interrompida): fechar a conexão com bytes não lidos viraria RST, e quem
    ainda estivesse enviando perderia a resposta."""

    def __init__(self, rfile, tamanho: int) -> None:
        self._rfile = rfile
        self.restante = tamanho

    def read(self, n: int = -1) -> bytes:
        if self.restante <= 0 or n == 0:
            return b""
        teto = _BLOCO_CORPO if n is None or n < 0 else min(n, _BLOCO_CORPO)
        bloco = self._rfile.read(min(teto, self.restante))
        self.restante = self.restante - len(bloco) if bloco else 0   # vazio: o cliente parou
        return bloco

    def descartar(self) -> None:
        try:
            while self.read(_BLOCO_CORPO):
                pass
        except OSError:
            self.restante = 0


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


def _eh_aprovacao_developer_vinculada(row) -> bool:
    """Aprovação emitida pelo `DeveloperApprovalGate` (operação mutável vinculada)."""
    try:
        sol = json.loads(row.get("solicitacao_json") or "{}")
    except (ValueError, TypeError):
        return False
    return (sol.get("modulo") == "developer"
            and sol.get("intencao") == "autorizar operação Developer vinculada")


def expirar_aprovacoes_developer_pendentes(store) -> list:
    """DEC-029 — FAIL-CLOSED no reinício: uma aprovação Developer pendente depende de estado que
    só existe em RAM (vínculo da `ApprovalProof`, operação, `source_sha256`, sessão de depuração).
    Restaurá-la como pendência genérica produziria um "sim" sem efeito (ou, pior, confundiria o
    humano). Ela é ENCERRADA como não executada; a próxima ação volta a ser humana."""
    expiradas = []
    try:
        for row in store.listar_aprovacoes_pendentes():
            if _eh_aprovacao_developer_vinculada(row):
                if store.expirar_aprovacao(row["solicitacao_id"], "expirada_reinicio"):
                    expiradas.append(row["solicitacao_id"])
    except PersistenceError:
        pass
    return expiradas


def restaurar_aprovacao_pendente(core, store) -> bool:
    """Restaura no Core a aprovação pendente MAIS RECENTE persistida (regra
    determinística). Usa apenas APIs públicas do Approval Gate / Working Memory —
    NÃO restaura a conversa inteira. Devolve True se restaurou algo.

    Aprovações Developer vinculadas NUNCA são restauradas: são expiradas antes (DEC-029)."""
    expirar_aprovacoes_developer_pendentes(store)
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

    # M1A.2 (DEC-068, Cabeçalhos): toda resposta final (≥ 200), inclusive as do `send_error` da
    # stdlib (501, 400, 414, 431), sai com nosniff e no-store. Nenhum `Access-Control-*` (sem
    # CORS). CSP e X-Frame-Options são das páginas HTML do Dashboard (M1A.3).
    _CABECALHOS_SEGURANCA = (("X-Content-Type-Options", "nosniff"),
                             ("Cache-Control", "no-store"))

    # DEC-078 — toda requisição passa pelo portão do Runtime antes de ser despachada e sai dele
    # quando termina. Com o Runtime fechando, nada novo começa: a conexão só é encerrada.
    _jarvis_em_curso = False

    def parse_request(self):
        if not super().parse_request():
            return False
        portao = getattr(self.server, "jarvis_requisicoes", None)
        if portao is not None:
            if not portao.entrar():
                self.close_connection = True
                return False
            self._jarvis_em_curso = True
        return True

    def handle_one_request(self):
        try:
            super().handle_one_request()
        finally:
            if self._jarvis_em_curso:
                self._jarvis_em_curso = False
                self.server.jarvis_requisicoes.sair()

    def log_message(self, *args):   # silencia o log padrão (stderr)
        return

    def send_response_only(self, code, message=None):
        self._codigo_resposta = code
        super().send_response_only(code, message)

    def end_headers(self):
        if getattr(self, "_codigo_resposta", 0) >= 200:     # nunca no `100 Continue`
            for nome, valor in self._CABECALHOS_SEGURANCA:
                self.send_header(nome, valor)
        super().end_headers()

    def _corpo_declarado(self) -> bool:
        """A requisição anunciou corpo: Content-Length diferente de 0, repetido, ou
        Transfer-Encoding (que este servidor não decodifica). Sem cabeçalhos parseados, não
        há corpo anunciado — `_responder` nunca pode levantar."""
        headers = getattr(self, "headers", None)
        if headers is None:
            return False
        tamanhos = headers.get_all("Content-Length") or []
        if headers.get("Transfer-Encoding") is not None or len(tamanhos) > 1:
            return True
        return bool(tamanhos) and tamanhos[0].strip() not in ("", "0")

    def _borda_ok(self, metodo: str) -> bool:
        """M1A.2 (DEC-068/DEC-074): a borda local roda ANTES de qualquer rota, leituras
        inclusive — Host exato com a porta real do socket, nenhum sinal de navegador (`Origin`
        ou `Sec-Fetch-Site` ≠ `none`), método na allowlist exata da rota (fora dela: 404, como
        antes) e `application/json` estrito em POST/PATCH. A recusa não lê o corpo."""
        decisao = avaliar_requisicao(SUPERFICIE_RUNTIME, metodo, self.path, self.headers,
                                     self.server.server_address[1])
        if decisao:
            return True
        self._responder(decisao.status, {"status": "erro", "erro": decisao.motivo})
        return False

    def _responder(self, code: int, obj: dict) -> None:
        corpo = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            if self._corpo_declarado():
                # M1A.2: requisição com corpo nunca reaproveita a conexão — bytes que a rota
                # não leu (recusa da borda, 413, GET/DELETE com corpo, chunked) não podem virar
                # a próxima requisição do keep-alive.
                self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(corpo)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Cliente desconectou ANTES da resposta (ex.: proxy/navegador desistiu de uma
            # requisição longa). O processamento já concluiu e FOI PERSISTIDO — a resposta
            # é recuperável via histórico. Não há a quem escrever; encerra em silêncio
            # (sem traceback, sem 2ª tentativa de write). NÃO mascara erros de lógica.
            self.close_connection = True

    def do_GET(self):   # noqa: N802
        try:
            if not self._borda_ok("GET"):
                return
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
            elif _ROTA_ANEXOS.fullmatch(caminho) and store is not None:
                self._anexos_get(_ROTA_ANEXOS.fullmatch(caminho).group(1), store)
            elif caminho.startswith("/conversations/") and store is not None:
                # M1D.5: só aqui, para a página, as mensagens trazem `apresentacao`.
                conv = store.buscar_conversa(caminho[len("/conversations/"):], apresentacao=True)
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
            # Sprint 9.4 — visão AGREGADA das memórias (SÓ LEITURA). Preparação para
            # futuras Sprints; os endpoints antigos continuam funcionando iguais.
            elif caminho == "/memory" and store is not None:
                cid = _query_param(self.path, "conversation_id")
                self._responder(200, MemoryEngine(store).snapshot(cid))
            # Sprint 4 — Memory API: propostas (origem/confiança/conflito/expiração visíveis).
            elif caminho == "/memory/proposals" and store is not None:
                fila = getattr(self.server, "jarvis_memory", None)
                filtros = {k: _query_param(self.path, k)
                           for k in ("status", "source", "texto", "min_confianca")
                           if _query_param(self.path, k) is not None}
                min_conf = filtros.pop("min_confianca", None)
                props = fila.buscar(min_confianca=min_conf, **filtros) if fila else []
                self._responder(200, {"proposals": props})
            elif caminho.startswith("/memory/proposals/") and store is not None:
                fila = getattr(self.server, "jarvis_memory", None)
                pid = caminho[len("/memory/proposals/"):]
                achado = fila.obter(pid) if fila else None
                if achado is not None:
                    self._responder(200, achado)
                else:
                    self._responder(404, {"status": "erro", "erro": "proposta_nao_encontrada"})
            # Sprint 5 — Ingestão: catálogo, fonte, busca com citação.
            elif caminho == "/ingest/sources" and store is not None:
                eng = getattr(self.server, "jarvis_ingestion", None)
                st = _query_param(self.path, "status")
                mt = _query_param(self.path, "media_type")
                self._responder(200, {"sources": eng.catalogo(status=st, media_type=mt)
                                      if eng else []})
            elif caminho == "/ingest/search" and store is not None:
                eng = getattr(self.server, "jarvis_ingestion", None)
                q = _query_param(self.path, "q")
                mt = _query_param(self.path, "media_type")
                src = _query_param(self.path, "source")
                self._responder(200, {"results": eng.buscar(q, media_type=mt, source_id=src)
                                      if (eng and q) else []})
            elif caminho.startswith("/ingest/sources/") and store is not None:
                eng = getattr(self.server, "jarvis_ingestion", None)
                sid = caminho[len("/ingest/sources/"):]
                fonte = eng.fonte(sid) if eng else None
                if fonte is not None:
                    self._responder(200, fonte)
                else:
                    self._responder(404, {"status": "erro", "erro": "fonte_nao_encontrada"})
            # Sprint 6.3 — Knowledge Graph: navegação READ-ONLY + explicação de caminho.
            elif caminho == "/graph/neighbors" and store is not None:
                self._graph_neighbors()
            elif caminho == "/graph/path" and store is not None:
                self._graph_path()
            elif caminho.startswith("/graph/entities/") and store is not None:
                gs = getattr(self.server, "jarvis_graph", None)
                ent = gs.get_entity(caminho[len("/graph/entities/"):]) if gs else None
                if ent is not None:
                    self._responder(200, ent.to_dict())
                else:
                    self._responder(404, {"status": "erro", "erro": "entidade_nao_encontrada"})
            elif caminho.startswith("/graph/relations/") and store is not None:
                gs = getattr(self.server, "jarvis_graph", None)
                rid = caminho[len("/graph/relations/"):]
                rel = gs.get_relation(rid) if gs else None
                if rel is not None:
                    d = rel.to_dict()
                    d["status_efetivo"] = rel.status_efetivo()   # proveniência: distingue as 4 origens
                    self._responder(200, d)
                else:
                    self._responder(404, {"status": "erro", "erro": "relacao_nao_encontrada"})
            elif self._sprint11_get(caminho, store):    # Sprint 11 — projeções read-only
                pass
            else:
                self._responder(404, {"status": "erro", "erro": "nao_encontrado"})
        except PersistenceError:
            self._responder(500, {"status": "erro", "erro": "persistencia_falhou"})
        except Exception:   # noqa: BLE001
            self._responder(500, {"status": "erro", "erro": "erro_interno"})

    def do_POST(self):  # noqa: N802
        try:
            if not self._borda_ok("POST"):
                return
            caminho = self.path.split("?", 1)[0]
            if caminho == "/conversations":
                self._criar_conversa()
                return
            if _ROTA_ANEXOS.fullmatch(caminho):
                self._anexos_post(_ROTA_ANEXOS.fullmatch(caminho).group(1))
                return
            if caminho == "/memory/proposals" or caminho.startswith("/memory/proposals/"):
                self._memoria_post(caminho)
                return
            if caminho == "/ingest/sources" or caminho.startswith("/ingest/sources/"):
                self._ingest_post(caminho)
                return
            if caminho.startswith("/approvals/") or caminho.startswith("/tasks/"):
                self._sprint11_post(caminho)                # Sprint 11 — mutações via gate/Supervisor
                return
            if caminho == "/developer/workspaces":
                self._developer_autorizar()                 # Fase 5.1 — autorização read-only in-memory
                return
            if caminho == "/briefing/run":
                self._briefing_run()                        # Sprint 2.1 — briefing manual read-only
                return
            if caminho == "/capturas/run":
                self._capturas_run()                        # Product Slice 01 — Lembretes → proposta
                return
            if caminho == "/capturas/confirmar":
                self._capturas_confirmar()                  # Product Slice 01 — confirmação humana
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
                getattr(self.server, "jarvis_store", None),
                getattr(self.server, "jarvis_anexos", None))
            self._responder(status, envelope)
        except Exception:   # noqa: BLE001 — resposta segura, sem traceback
            self._responder(500, _envelope_erro(
                novo_id(), "erro_interno", "Falha interna no runtime."))

    def do_PATCH(self):  # noqa: N802
        """Atualização de conversa: define o CONVERSATION MODE. Só `/conversations/{id}`.
        Valida o modo (400 se inválido) e a existência (404). Sem alteração silenciosa."""
        try:
            if not self._borda_ok("PATCH"):
                return
            caminho = self.path.split("?", 1)[0]
            store = getattr(self.server, "jarvis_store", None)
            if caminho.startswith("/conversations/") and store is not None:
                cid = caminho[len("/conversations/"):].strip("/")
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except (TypeError, ValueError):
                    length = 0
                body = self.rfile.read(length) if 0 < length <= MAX_BODY_BYTES else b"{}"
                dados = parse_body(body) or {}
                from .conversation_mode import valido, normalizar
                mode = dados.get("mode")
                if not valido(mode):
                    self._responder(400, {"status": "erro", "erro": "modo_invalido"})
                    return
                mode = normalizar(mode)
                ok = store.conversa_definir_modo(cid, mode)
                self._responder(200 if ok else 404,
                                {"ok": bool(ok), "conversation_id": cid,
                                 "mode": mode if ok else None,
                                 "erro": None if ok else "conversa_nao_encontrada"})
                return
            self._responder(404, {"status": "erro", "erro": "nao_encontrado"})
        except Exception:   # noqa: BLE001
            self._responder(500, {"status": "erro", "erro": "erro_interno"})

    def do_DELETE(self):  # noqa: N802
        """Exclusão de conversa (gestão do histórico de chat). Só `/conversations/{id}`."""
        try:
            if not self._borda_ok("DELETE"):
                return
            caminho = self.path.split("?", 1)[0]
            store = getattr(self.server, "jarvis_store", None)
            if _ROTA_ANEXO.fullmatch(caminho) and store is not None:
                self._anexo_delete(*_ROTA_ANEXO.fullmatch(caminho).groups(), store)
                return
            if caminho.startswith("/conversations/") and store is not None:
                cid = caminho[len("/conversations/"):].strip("/")
                if not cid:
                    self._responder(400, {"status": "erro", "erro": "conversation_id_ausente"})
                    return
                # M1C.1: com attachments, registros + mensagens + conversa numa transação e,
                # depois, os arquivos (DEC-067). Sem o AttachmentStore, a FK falha fechado.
                anexos = getattr(self.server, "jarvis_anexos", None)
                removida = (anexos.excluir_conversa(cid) if anexos is not None
                            else store.excluir_conversa(cid))
                core = getattr(self.server, "jarvis_core", None)
                if removida and core is not None and hasattr(core, "esquecer_conversa"):
                    core.esquecer_conversa(cid)     # descarta estado transitório órfão
                self._responder(200 if removida else 404,
                                {"ok": bool(removida), "conversation_id": cid,
                                 "erro": None if removida else "conversa_nao_encontrada"})
                return
            self._responder(404, {"status": "erro", "erro": "nao_encontrado"})
        except Exception:   # noqa: BLE001
            self._responder(500, {"status": "erro", "erro": "erro_interno"})

    # -- Sprint 11 (UX/Dashboard): projeções READ-ONLY e mutações via gate/Supervisor -----
    # A UI é PROJEÇÃO de contratos existentes; toda escrita passa por Approval Gate/Supervisor.
    # Host/Origin/Content-Type são da borda (`_borda_ok`, M1A.2): as antigas checagens por
    # substring (`_host_local`/`_origem_local`) saíram, como manda a DEC-068.
    def _redigir(self, obj):
        """Redação recursiva de PII/segredos (reusa audit.redigir) nas respostas de UI."""
        from .audit import redigir
        if isinstance(obj, dict):
            return {k: self._redigir(v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [self._redigir(v) for v in obj]
        if isinstance(obj, str):
            return redigir(obj)
        return obj

    def _task_view(self, t: dict) -> dict:
        if not t:
            return {}
        import json as _j
        deps = _j.loads(t.get("deps_json") or "[]") if isinstance(t.get("deps_json"), str) else t.get("deps", [])
        return {"task_id": t.get("task_id"), "dag_id": t.get("dag_id"),
                "capability": t.get("capability"), "state": t.get("state"),
                "deps": deps, "attempts": t.get("attempts"), "max_attempts": t.get("max_attempts"),
                "effect_class": t.get("effect_class"), "correlation_id": t.get("correlation_id"),
                "erro": t.get("erro"), "atualizado_em": t.get("atualizado_em")}

    def _approval_view(self, a: dict) -> dict:
        import json as _j
        sol = {}
        try:
            sol = _j.loads(a.get("solicitacao_json") or "{}")
        except (ValueError, TypeError):
            sol = {}
        motivos = []
        try:
            motivos = _j.loads(a.get("motivos_json") or "[]")
        except (ValueError, TypeError):
            motivos = []
        return {"solicitacao_id": a.get("solicitacao_id"), "request_id": a.get("request_id"),
                "status": a.get("status"), "motivos": motivos,
                "capability": sol.get("modulo") or sol.get("capability"),
                "intencao": sol.get("intencao"), "risco": sol.get("nivel_risco"),
                "criado_em": a.get("criado_em"), "atualizado_em": a.get("atualizado_em")}

    def _skills_view(self) -> list:
        try:
            from .skills.registry import SkillRegistry
            reg = SkillRegistry()
            saida = []
            for nome in reg.listar():
                try:
                    saida.append(reg.permissoes(nome))
                except Exception:   # noqa: BLE001
                    saida.append({"name": nome})
            return saida
        except Exception:   # noqa: BLE001 — sem registry → vazio (projeção best-effort)
            return []

    def _status_payload(self, store) -> dict:
        ativos = {"PENDING", "READY", "RUNNING"}
        tasks_ativas, aprov_pend, falhas = 0, 0, []
        persist_ok, schema = False, None
        if store is not None:
            try:
                h = store.health(); persist_ok = h.get("ok", False); schema = h.get("schema_versao")
            except PersistenceError:
                persist_ok = False
            try:
                tasks_ativas = sum(1 for t in store.tasks_list() if t.get("state") in ativos)
            except PersistenceError:
                pass
            try:
                aprov_pend = sum(1 for a in store.listar_aprovacoes(500) if a.get("status") == "pendente")
            except PersistenceError:
                pass
            try:
                falhas = [self._redigir({"evento": e.get("evento"), "detalhe": (e.get("detalhe") or "")[:200],
                                         "criado_em": e.get("criado_em")})
                          for e in store.listar_eventos(limite=200)
                          if "erro" in (e.get("evento") or "") or "fail" in (e.get("evento") or "").lower()][:5]
            except PersistenceError:
                pass
        from .specialist_catalog import catalogo
        online = "ok" if persist_ok else "degradado"
        return {"online": online, "persistencia": persist_ok, "schema_versao": schema,
                "tarefas_ativas": tasks_ativas, "aprovacoes_pendentes": aprov_pend,
                "falhas_recentes": falhas, "especialistas": len(catalogo()),
                "acao_necessaria": aprov_pend > 0 or bool(falhas)}

    def _diagnostics_payload(self, store) -> dict:
        d = {"runtime": "ok", "persistencia": {"ok": False}, "tarefas_por_estado": {},
             "eventos_recentes": 0, "ollama": {"verificado_pelo_runtime": False,
             "nota": "status do Ollama é verificado pelo RuntimeManager (processo separado)"}}
        if store is not None:
            try:
                d["persistencia"] = store.health()
            except PersistenceError:
                d["persistencia"] = {"ok": False}
            try:
                por_estado = {}
                for t in store.tasks_list():
                    por_estado[t.get("state")] = por_estado.get(t.get("state"), 0) + 1
                d["tarefas_por_estado"] = por_estado
            except PersistenceError:
                pass
            try:
                d["eventos_recentes"] = len(store.listar_eventos(limite=200))
            except PersistenceError:
                pass
        # Fase D.3 — QA manual: últimas observações híbridas (só IDs/enums/tempos, RAM).
        hybrid = getattr(getattr(self.server, "jarvis_core", None), "hybrid_observer", None)
        if hybrid is not None:
            from dataclasses import asdict
            d["hybrid_shadow"] = [asdict(o) for o in hybrid.records[-20:]]
        # Sprint 1.1 — Brain Gateway: provider/motivo/status/latência/custo (sem prompt/resposta).
        brain = getattr(getattr(self.server, "jarvis_core", None), "brain", None)
        if brain is not None:
            from dataclasses import asdict
            d["brain"] = [asdict(o) for o in brain.observations[-20:]]
            # Sprint 1.3 — orçamento cloud: só números, estados e motivos (sem conteúdo).
            budget = getattr(brain, "budget", None)
            if budget is not None:
                d["brain_budget"] = budget.summary()
            # Sprint 1.4 — provider cloud: em produção nenhum é injetado (configured=False).
            prov = getattr(brain, "cloud_provider", None)
            d["brain_cloud"] = {"configured": False} if prov is None else {
                "configured": True, "provider": getattr(prov, "name", None),
                "model": getattr(prov, "model", None),
                "simulated": getattr(prov, "simulated", False) is True,
                "billing_mode": getattr(prov, "billing_mode", None),
                "circuit": brain.circuit.snapshot()}
            # Sprint 1.5.3 — Claude pela assinatura: estado e cota (sem prompt, login ou e-mail).
            cfg = getattr(brain, "subscription_settings", None)
            quota = getattr(brain, "subscription_quota", None)
            if cfg is not None and quota is not None:
                ativo = (cfg.blocked_reason is None
                         and getattr(prov, "billing_mode", None) == "subscription")
                d["brain_claude"] = dict(quota.snapshot(), enabled=ativo,
                                         config_blocked_reason=cfg.blocked_reason,
                                         model=cfg.model)
            # M1D.4 — OpenAI pela assinatura: estado, cota e última causa (sem prompt, login,
            # caminho de perfil ou credencial). `estado` segue a DEC-080, seção 10.
            ocfg = getattr(brain, "openai_settings", None)
            oquota = getattr(brain, "openai_quota", None)
            if ocfg is not None and oquota is not None:
                from .brain_provider_openai import estado_operacional
                snap = oquota.snapshot()
                habilitado = "openai_subscription" in brain.providers()
                # M1D.5: a allowlist CONFIGURADA, os esforços aceitos e os padrões canônicos —
                # a página oferece só isso e nunca fixa padrão; o catálogo do CLI decide na geração.
                from .brain_provider_openai import ESFORCOS_V1
                d["brain_openai"] = dict(
                    snap, enabled=habilitado,
                    config_blocked_reason=ocfg.blocked_reason, provider="openai_subscription",
                    transport="codex_cli", profile="openai_general", model=ocfg.model,
                    reasoning_effort=ocfg.reasoning_effort, models=list(ocfg.models),
                    reasoning_efforts=list(ESFORCOS_V1), default_model=ocfg.model,
                    default_reasoning_effort=ocfg.reasoning_effort,
                    estado=(estado_operacional(snap.get("last_block_reason")) if habilitado
                            else None))
                # DEC-082 — de onde veio a configuração: só códigos fechados, nunca caminho,
                # `cli_path`, perfil ou valor recebido. A página normal não lê estes campos.
                from .config_openai import resolver_openai
                resolucao = (getattr(brain, "openai_resolucao", None)
                             or resolver_openai(ler_arquivo=False))
                d["brain_openai"].update(resolucao.diagnostico(ocfg.blocked_reason))
        # Sprint 2.1 — Morning Briefing: estado da última execução manual (sem conteúdo).
        brief = getattr(self.server, "jarvis_briefing", None)
        d["briefing"] = brief.diagnostics() if brief is not None else {"enabled": False,
                                                                       "cloud_used": False}
        # G0.1A (DEC-060) — configuração local: só estado e nomes de chaves, nunca valores.
        d["config_local"] = (getattr(self.server, "jarvis_config_local", None)
                             or {"file": "not_loaded"})
        return self._redigir(d)

    def _privacy_payload(self, store) -> dict:
        from .secrets import SecretProvider
        import os as _os
        pay = {"secrets_nomes": [], "skills": self._skills_view(),
               "armazenamento_local": None, "nota": "somente NOMES de segredos; valores nunca expostos"}
        try:
            pay["secrets_nomes"] = SecretProvider().nomes()   # NOMES apenas
        except Exception:   # noqa: BLE001
            pay["secrets_nomes"] = []
        if store is not None:
            try:
                pay["armazenamento_local"] = _os.path.basename(store.health().get("caminho") or "")
            except PersistenceError:
                pass
        return self._redigir(pay)

    def _sprint11_get(self, caminho: str, store) -> bool:
        if caminho not in ("/status", "/tasks", "/approvals", "/agents", "/skills",
                           "/diagnostics", "/privacy"):
            return False
        if caminho == "/status":
            self._responder(200, self._status_payload(store))
        elif caminho == "/tasks":
            if store is None:
                self._responder(200, {"tasks": []})
            else:
                rows = store.tasks_list(dag_id=_query_param(self.path, "dag_id"),
                                        state=_query_param(self.path, "state"))
                self._responder(200, {"tasks": [self._redigir(self._task_view(t)) for t in rows]})
        elif caminho == "/approvals":
            aps = store.listar_aprovacoes(200) if store is not None else []
            self._responder(200, {"approvals": [self._redigir(self._approval_view(a)) for a in aps]})
        elif caminho == "/agents":
            from .specialist_catalog import catalogo
            # DEC-069 (exceção B): `conectado` é aditivo e read-only, derivado só do Core real
            # (especialista registrado). Não habilita módulo nem cria capability.
            core = getattr(self.server, "jarvis_core", None)
            conectados = set(getattr(core, "especialistas", None) or ())
            self._responder(200, {"agents": [dict(c.to_dict(), conectado=c.modulo in conectados)
                                             for c in catalogo()],
                                  "dev_only": ["code_agent"]})
        elif caminho == "/skills":
            self._responder(200, {"skills": self._skills_view()})
        elif caminho == "/diagnostics":
            self._responder(200, self._diagnostics_payload(store))
        elif caminho == "/privacy":
            self._responder(200, self._privacy_payload(store))
        return True

    def _sprint11_post(self, caminho: str) -> None:
        import re as _re
        store = getattr(self.server, "jarvis_store", None)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        if length > MAX_BODY_BYTES:
            self._responder(413, {"status": "erro", "erro": "corpo_muito_grande"})
            return
        dados = parse_body(self.rfile.read(length)) if 0 < length <= MAX_BODY_BYTES else {}
        if not isinstance(dados, dict):
            dados = {}
        lock = getattr(self.server, "jarvis_lock", None)
        with (lock or nullcontext()):                     # single-writer
            m = _re.match(r"^/approvals/([^/]+)/decision$", caminho)
            if m and store is not None:
                aid = m.group(1)
                acao = (dados.get("action") or "").lower()
                if acao not in ("approve", "reject"):
                    self._responder(400, {"status": "erro", "erro": "acao_invalida"})
                    return
                decisao = "sim" if acao == "approve" else "nao"
                try:
                    ok = store.resolver_aprovacao(aid, decisao)   # AUTORIDADE: single-use, fail-closed
                except PersistenceError:
                    self._responder(500, {"status": "erro", "erro": "persistencia_falhou"})
                    return
                self._responder(200 if ok else 409, {
                    "status": "ok" if ok else "erro", "resolvido": bool(ok), "approval_id": aid,
                    "erro": None if ok else "aprovacao_nao_pendente_ou_inexistente"})
                return
            m = _re.match(r"^/tasks/([^/]+)/(pause|resume|cancel|takeover)$", caminho)
            if m and store is not None:
                tid, acao = m.group(1), m.group(2)
                from .orchestrator import Supervisor
                sup = Supervisor(store, {})               # reusa a AUTORIDADE do Supervisor (Sprint 9)
                try:
                    if acao == "pause":
                        sup.pausar(tid)
                    elif acao == "resume":
                        sup.retomar(tid)
                    elif acao == "cancel":
                        sup.cancelar(tid)
                    else:
                        sup.takeover(tid, actor="ui")
                except Exception as exc:   # noqa: BLE001 — transição inválida/inexistente
                    self._responder(409, {"status": "erro", "erro": "transicao_invalida",
                                          "detalhe": type(exc).__name__})
                    return
                self._responder(200, {"status": "ok",
                                      "task": self._task_view(store.task_get(tid))})
                return
            self._responder(404, {"status": "erro", "erro": "nao_encontrado"})

    def _memoria_post(self, caminho: str):
        """POST da Memory API (Sprint 4): criar/aceitar/rejeitar/corrigir/esquecer proposta.
        Mutações são risco MÉDIO → exigem `aprovado: true`; sem aprovação a fila levanta
        MemoriaBloqueada e NADA muda no SQLite (respondemos 403, fail-closed). A MKB é
        sempre read-only."""
        from .memory_proposals import MemoriaBloqueada
        fila = getattr(self.server, "jarvis_memory", None)
        if fila is None:
            self._responder(404, {"status": "erro", "erro": "nao_encontrado"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        if length > MAX_BODY_BYTES:
            self._responder(413, {"status": "erro", "erro": "corpo_muito_grande"})
            return
        dados = parse_body(self.rfile.read(length)) if 0 < length <= MAX_BODY_BYTES else {}
        if not isinstance(dados, dict):
            dados = {}
        try:
            if caminho == "/memory/proposals":     # criar/propor (risco baixo)
                content = dados.get("content")
                if not content:
                    self._responder(400, {"status": "erro", "erro": "content_obrigatorio"})
                    return
                prop = fila.criar(content, source=dados.get("source") or "api",
                                  kind=dados.get("kind") or "fato_proposto",
                                  confidence=dados.get("confidence") or "media",
                                  expires_at=dados.get("expires_at"),
                                  correlation_id=dados.get("correlation_id"))
                self._responder(201, prop)
                return
            # /memory/proposals/{id}/{acao}
            resto = caminho[len("/memory/proposals/"):]
            pid, _, acao = resto.partition("/")
            aprovado = bool(dados.get("aprovado"))
            cid = dados.get("correlation_id")
            if acao == "accept":
                r = fila.aceitar(pid, aprovado=aprovado, correlation_id=cid)
            elif acao == "reject":
                r = fila.rejeitar(pid, aprovado=aprovado, correlation_id=cid)
            elif acao == "forget":
                r = fila.esquecer(pid, aprovado=aprovado, correlation_id=cid)
            elif acao == "correct":
                r = fila.corrigir(pid, dados.get("content") or "", aprovado=aprovado,
                                  correlation_id=cid)
            else:
                self._responder(404, {"status": "erro", "erro": "acao_desconhecida"})
                return
            self._responder(200, r)
        except MemoriaBloqueada as e:
            # fail-closed (sem aprovação/auditoria ou estado inválido): NADA foi alterado.
            self._responder(403, {"status": "erro", "erro": "memoria_bloqueada",
                                  "detalhe": str(e)})
        except PersistenceError:
            self._responder(500, {"status": "erro", "erro": "persistencia_falhou"})

    def _ingest_post(self, caminho: str):
        """POST da Ingestão (Sprint 5): adicionar fonte / cancelar / excluir. Excluir é risco
        MÉDIO → exige `aprovado: true` (fail-closed). Erros de parser são isolados na fonte
        (nunca derrubam o runtime)."""
        from .ingestion import IngestaoErro
        eng = getattr(self.server, "jarvis_ingestion", None)
        if eng is None:
            self._responder(404, {"status": "erro", "erro": "nao_encontrado"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        if length > MAX_BODY_BYTES:
            self._responder(413, {"status": "erro", "erro": "corpo_muito_grande"})
            return
        dados = parse_body(self.rfile.read(length)) if 0 < length <= MAX_BODY_BYTES else {}
        if not isinstance(dados, dict):
            dados = {}
        try:
            if caminho == "/ingest/sources":            # adicionar/ingerir (risco baixo)
                path = dados.get("path")
                if not path:
                    self._responder(400, {"status": "erro", "erro": "path_obrigatorio"})
                    return
                fonte = eng.ingerir(path, correlation_id=dados.get("correlation_id"))
                self._responder(201, fonte)
                return
            resto = caminho[len("/ingest/sources/"):]
            sid, _, acao = resto.partition("/")
            if acao == "cancel":
                self._responder(200, eng.cancelar(sid))
            elif acao == "delete":
                self._responder(200, eng.excluir(sid, aprovado=bool(dados.get("aprovado")),
                                                 correlation_id=dados.get("correlation_id")))
            else:
                self._responder(404, {"status": "erro", "erro": "acao_desconhecida"})
        except IngestaoErro as e:
            self._responder(403, {"status": "erro", "erro": "ingestao_bloqueada",
                                  "detalhe": str(e)})
        except PersistenceError:
            self._responder(500, {"status": "erro", "erro": "persistencia_falhou"})

    # -- Sprint 6.3: Knowledge Graph (GET/read-only) ---------------------
    @staticmethod
    def _rel_dict(rel) -> dict:
        d = rel.to_dict()
        d["status_efetivo"] = rel.status_efetivo()   # distingue observed/inferred/approved/official
        return d

    @staticmethod
    def _resolver_entidade_por_nome(gs, nome: str):
        """Resolve um NOME amigável ao id de entidade existente (id determinístico por tipo).
        'conceito' primeiro (consulta típica da UI). Devolve o id ou None."""
        from .graph_contract import ENTITY_TYPES, novo_entity_id
        ordem = ("conceito",) + tuple(t for t in ENTITY_TYPES if t != "conceito")
        for tipo in ordem:
            eid = novo_entity_id(tipo, nome)
            if gs.get_entity(eid) is not None:
                return eid
        return None

    def _graph_neighbors(self):
        """GET /graph/neighbors?entity=&relation_type=&direction=out|in|both (read-only)."""
        gs = getattr(self.server, "jarvis_graph", None)
        entity = _query_param(self.path, "entity")
        rtype = _query_param(self.path, "relation_type")
        direcao = _query_param(self.path, "direction") or "both"
        if gs is None:
            self._responder(404, {"status": "erro", "erro": "nao_encontrado"})
            return
        if not entity:
            self._responder(400, {"status": "erro", "erro": "entity_obrigatorio"})
            return
        if direcao not in ("out", "in", "both"):
            self._responder(400, {"status": "erro", "erro": "direction_invalida"})
            return
        # Sprint 11: aceita NOME amigável ("Andragogia") resolvendo ao id determinístico por
        # tipo (novo_entity_id(tipo, nome)). Se já for um id existente, usa direto.
        if gs.get_entity(entity) is None:
            resolvido = self._resolver_entidade_por_nome(gs, entity)
            if resolvido is None:
                self._responder(404, {"status": "erro", "erro": "entidade_nao_encontrada"})
                return
            entity = resolvido
        rels, vizinhos, vistos = [], [], set()
        if direcao in ("out", "both"):
            for r in gs.outgoing(entity, relation_type=rtype):
                rels.append(self._rel_dict(r))
                if r.dst not in vistos:
                    vistos.add(r.dst)
        if direcao in ("in", "both"):
            for r in gs.incoming(entity, relation_type=rtype):
                rels.append(self._rel_dict(r))
                if r.src not in vistos:
                    vistos.add(r.src)
        for vid in vistos:
            e = gs.get_entity(vid)
            if e is not None:
                vizinhos.append(e.to_dict())
        self._responder(200, {"entity": entity, "direction": direcao,
                              "relations": rels, "neighbors": vizinhos})

    def _graph_path(self):
        """GET /graph/path?from=&to=&max_hops= — explicação de caminho ATIVO (read-only)."""
        from .graph_query import GraphNavigator, GraphQueryError
        gs = getattr(self.server, "jarvis_graph", None)
        origem = _query_param(self.path, "from")
        destino = _query_param(self.path, "to")
        max_hops = _query_param(self.path, "max_hops")
        if gs is None:
            self._responder(404, {"status": "erro", "erro": "nao_encontrado"})
            return
        if not origem or not destino:
            self._responder(400, {"status": "erro", "erro": "from_e_to_obrigatorios"})
            return
        try:
            resultado = GraphNavigator(gs).path(origem, destino, max_hops=max_hops)
        except GraphQueryError as e:
            self._responder(400, {"status": "erro", "erro": "parametro_invalido",
                                  "detalhe": str(e)})
            return
        self._responder(200, resultado)

    def _developer_autorizar(self):
        """POST /developer/workspaces (Fase 5.1) — autoriza EXPLICITAMENTE um workspace Developer
        (read-only) na MESMA instância `server.jarvis_core` que atende o chat. Somente em
        memória: nada é gravado em DB/config/arquivo; reinício apaga a autorização. Reusa
        `JarvisCore.autorizar_projeto_developer` → `WorkspaceRegistry.registrar` (realpath +
        validação de diretório = fail-closed). Nenhuma capability WRITE, nenhuma execução."""
        from .workspace import WorkspaceError
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        if length > MAX_BODY_BYTES:
            self._responder(413, {"status": "erro", "erro": "corpo_muito_grande"})
            return
        dados = parse_body(self.rfile.read(length)) if length > 0 else None
        if not isinstance(dados, dict):
            self._responder(400, {"status": "erro", "erro": "json_invalido"})
            return
        nome = dados.get("nome")
        caminho = dados.get("caminho")
        if not isinstance(nome, str) or not nome.strip():
            self._responder(400, {"status": "erro", "erro": "nome_obrigatorio"})
            return
        if not isinstance(caminho, str) or not caminho.strip():
            self._responder(400, {"status": "erro", "erro": "caminho_obrigatorio"})
            return
        core = getattr(self.server, "jarvis_core", None)
        if core is None:
            self._responder(500, {"status": "erro", "erro": "erro_interno"})
            return
        lock = getattr(self.server, "jarvis_lock", None)
        try:
            # Mesmo lock que serializa o Core (writer único) — sem locking paralelo novo.
            if lock is not None:
                with lock:
                    ident = core.autorizar_projeto_developer(nome.strip(), caminho)
            else:
                ident = core.autorizar_projeto_developer(nome.strip(), caminho)
        except WorkspaceError as exc:
            # caminho inexistente/inválido/fora do boundary → fail-closed (sem invenção).
            self._responder(400, {"status": "erro", "erro": "workspace_invalido",
                                  "detalhe": self._redigir(str(exc))})
            return
        except Exception:   # noqa: BLE001 — resposta controlada, sem traceback ao cliente
            self._responder(500, {"status": "erro", "erro": "erro_interno"})
            return
        self._responder(200, {"status": "ok", "project_id": ident.project_id,
                              "nome": ident.nome, "caminho_canonico": ident.caminho,
                              "persistente": False})

    def _briefing_run(self):
        """POST /briefing/run (Sprint 2.1, DEC-053) — Morning Briefing manual, read-only e sem
        parâmetros. Borda local da M1A.2 antes da rota, como as ações da UI. Não passa pelo Core,
        router, Approval Gate, Developer ou Brain e não usa o `jarvis_lock` (não toca o Core): o
        próprio briefing permite uma execução por vez e recusa a segunda com 409
        `already_running`."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        if length > MAX_BODY_BYTES:
            self._responder(413, {"status": "erro", "erro": "corpo_muito_grande"})
            return
        if length > 0:
            self.rfile.read(length)                       # sem parâmetros: o corpo é ignorado
        brief = getattr(self.server, "jarvis_briefing", None)
        if brief is None:
            self._responder(503, {"status": "erro", "erro": "briefing_indisponivel"})
            return
        estado, briefing = brief.run()
        if briefing is None:
            self._responder(409, {"status": estado, "erro": estado,
                                  "mensagem": "Já existe um briefing em execução."})
            return
        self._responder(200, {"status": estado, "briefing": briefing})

    def _ler_corpo_limitado(self):
        """Corpo de até MAX_BODY_BYTES (None se maior: a rota responde 413 sem ler)."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        if length > MAX_BODY_BYTES:
            return None
        return self.rfile.read(length) if length > 0 else b""

    def _capturas_run(self):
        """POST /capturas/run (Product Slice 01) — lê a lista "Jarvis" do Lembretes (só leitura),
        interpreta com o Qwen local só as anotações novas e devolve as propostas pendentes e o
        Próximos. Sem parâmetros e sem gravar nada; uma execução por vez (409 na segunda)."""
        if self._ler_corpo_limitado() is None:
            self._responder(413, {"status": "erro", "erro": "corpo_muito_grande"})
            return
        capturas = getattr(self.server, "jarvis_capturas", None)
        if capturas is None:
            self._responder(503, {"status": "erro", "erro": "capturas_indisponivel"})
            return
        try:
            estado, dados = capturas.run()
        except PersistenceError:
            self._responder(500, {"status": "erro", "erro": "persistencia_falhou"})
            return
        if dados is None:
            self._responder(409, {"status": estado, "erro": estado})
            return
        self._responder(200, dict(dados, status=estado))

    def _capturas_confirmar(self):
        """POST /capturas/confirmar {proposta, horas?, datas?, datas_tarefas?} (Product Slice 01)
        — confirma uma proposta CRIADA PELO SERVIDOR; o cliente só preenche o que ela pede (hora
        ambígua ou não suportada, data não determinada de compromisso ou de tarefa solta).
        Confirmar de novo não duplica."""
        from .capturas import CapturaError
        corpo = self._ler_corpo_limitado()
        if corpo is None:
            self._responder(413, {"status": "erro", "erro": "corpo_muito_grande"})
            return
        capturas = getattr(self.server, "jarvis_capturas", None)
        if capturas is None:
            self._responder(503, {"status": "erro", "erro": "capturas_indisponivel"})
            return
        dados = parse_body(corpo)
        if not isinstance(dados, dict):
            self._responder(400, {"status": "erro", "erro": "pedido_invalido"})
            return
        codigos = {"pedido_invalido": 400, "escolha_invalida": 400,
                   "proposta_desconhecida": 404, "nada_para_confirmar": 409}
        try:
            resultado = capturas.confirmar(dados.get("proposta"), dados.get("horas"),
                                           dados.get("datas"), dados.get("datas_tarefas"))
        except CapturaError as exc:
            self._responder(codigos.get(exc.codigo, 400), {"status": "erro", "erro": exc.codigo})
            return
        except PersistenceError:
            self._responder(500, {"status": "erro", "erro": "persistencia_falhou"})
            return
        self._responder(200, dict(resultado, status="ok"))

    # -- M1C.2 (DEC-076): anexos da Conversa --------------------------------------------
    # Toda rota é da conversa da rota: o anexo de outra conversa responde como inexistente.
    # Só o objeto público sai (nunca `storage_ref`, `sha256`, caminho ou conteúdo).
    def _anexos_indisponiveis(self) -> bool:
        if getattr(self.server, "jarvis_anexos", None) is not None:
            return False
        self._responder(503, {"status": "erro", "erro": "anexos_indisponiveis"})
        return True

    def _anexos_get(self, cid: str, store) -> None:
        """GET /conversations/{id}/attachments: só os da conversa, `created_at` ASC, sem
        `deleted`; `uploading` e `error` aparecem."""
        if self._anexos_indisponiveis():
            return
        if store.buscar_conversa(cid, com_mensagens=False) is None:
            self._responder(404, {"status": "erro", "erro": "conversa_nao_encontrada"})
            return
        self._responder(200, {"attachments": [objeto_publico(r) for r in
                                              self.server.jarvis_anexos.listar(cid)]})

    def _anexos_post(self, cid: str) -> None:
        """POST /conversations/{id}/attachments. A borda já exigiu octet-stream,
        `Content-Length` até 15 MiB e `X-Filename`; o resto, na ordem da DEC-076, é do
        `AttachmentStore`, que recebe o corpo em blocos. Recusa ou falha → resposta e, depois,
        o descarte do corpo que sobrou."""
        corpo = CorpoLimitado(self.rfile, int(self.headers.get("Content-Length")))
        try:
            if self._anexos_indisponiveis():
                return
            nome = nome_do_cabecalho(self.headers.get("X-Filename"))   # None → nome_invalido
            decisao = self.server.jarvis_anexos.criar(cid, nome, corpo, corpo.restante)
            if decisao and decisao.valor is not None:
                self._responder(201, objeto_publico(decisao.valor))
                return
            status, erro = (_ERRO_ANEXO.get(decisao.motivo, (500, "erro_interno"))
                            if not decisao else (404, "anexo_nao_encontrado"))
            resposta = {"status": "erro", "erro": erro}
            if not decisao and decisao.valor is not None:          # o registro ficou em `error`
                resposta["attachment"] = objeto_publico(decisao.valor)
            self._responder(status, resposta)
        except PersistenceError:
            self._responder(500, {"status": "erro", "erro": "persistencia_falhou"})
        except Exception:   # noqa: BLE001 — sem traceback nem caminho
            self._responder(500, {"status": "erro", "erro": "erro_interno"})
        finally:
            corpo.descartar()

    def _anexo_delete(self, cid: str, aid: str, store) -> None:
        """DELETE /conversations/{id}/attachments/{attachment_id}: o envelope do DELETE de
        conversa. Inexistente, já removido ou de outra conversa → o mesmo 404."""
        if self._anexos_indisponiveis():
            return
        try:
            if store.buscar_conversa(cid, com_mensagens=False) is None:
                removido, erro = False, "conversa_nao_encontrada"
            else:
                removido = self.server.jarvis_anexos.remover(cid, aid)
                erro = None if removido else "anexo_nao_encontrado"
        except PersistenceError:
            self._responder(500, {"status": "erro", "erro": "persistencia_falhou"})
            return
        self._responder(200 if removido else 404, {"ok": removido, "conversation_id": cid,
                                                   "attachment_id": aid, "erro": erro})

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


def validar_bind(host) -> str:
    """M1A.2 (DEC-068, Bind): o Runtime só escuta em `127.0.0.1` ou `localhost`, comparados
    exatamente — nada de `0.0.0.0`, `""` (todas as interfaces), IPv6, ponto final, outro IP de
    loopback ou nome/IP externo. Qualquer outro valor é recusado ANTES de abrir o socket, com
    erro explícito; nunca há fallback silencioso para o padrão."""
    if not isinstance(host, str) or host not in HOSTS_PERMITIDOS:
        raise ValueError(f"bind recusado: {host!r} — o Runtime só escuta em 127.0.0.1 ou "
                         f"localhost (DEC-068)")
    return host


def criar_servidor(host: str = HOST_PADRAO, port: int = PORT_PADRAO,
                   core: JarvisCore = None, store: PersistenceStore = None,
                   db_path: str = None, memory=None, ingestion=None,
                   graph=None, briefing_env=None,
                   config_local: dict = None, openai_resolucao=None,
                   capturas=None, abrir_hoje=None) -> ThreadingHTTPServer:
    """Cria o servidor HTTP local (não inicia o loop). bind apenas local: `validar_bind`
    recusa qualquer host fora de 127.0.0.1/localhost antes do socket (M1A.2, DEC-068).

    Inicializa a persistência (cria arquivo/tabelas) e restaura a aprovação
    pendente mais recente, se houver, para o Approval Gate do Core.

    G0.1A (DEC-060): `briefing_env` é o ambiente efetivo das fontes do briefing (ambiente +
    `config.json`), montado só por `servir`; sem ele, as fontes leem `os.environ` como antes.
    `config_local` é o diagnóstico da configuração local (só estado e nomes).

    DEC-082 (082.2): `openai_resolucao` é a fonte da configuração OpenAI (ambiente OU
    `brain_openai.json`, em bloco), montada só por `servir`; sem ela, só o ambiente — o arquivo
    dedicado nunca é aberto aqui.

    Product Slice 01: `capturas` é a fábrica `(store) -> CapturasLembretes`; só `servir` passa a de
    produção (Lembretes real + Qwen local). Sem ela, `/capturas/*` responde 503 — nenhum teste
    alcança o Lembretes real."""
    validar_bind(host)
    raizes_documentos()          # M1A.4: raiz de uploads inválida (`/`…) → erro antes do socket
    # M1C.1: raiz de anexos inválida, ou banco customizado sem raiz explícita → erro antes do
    # socket, do banco e de qualquer reconciliação (vínculo banco × raiz, sem fallback).
    raiz_de_anexos = raiz_anexos_do_banco(store is not None or banco_customizado(db_path))
    # DEC-078 — UM RUNTIME POR BANCO. A trava de processo é tomada aqui: antes da migração do
    # schema, da reconciliação de anexos, do socket e de qualquer processamento. Com o
    # `jarvis_lock` (um turno por vez dentro do Runtime), garante que a marca de conversa
    # protegida nunca muda no meio de um turno. Se outro processo já a segura, nada acontece.
    store = store or PersistenceStore(db_path)        # só o caminho: nenhum I/O ainda
    caminho_do_banco = getattr(store, "caminho", None)
    trava = adquirir_trava_do_banco(caminho_do_banco) if isinstance(caminho_do_banco, str) else None
    servidor = None
    try:
        servidor = _ServidorRuntime((host, port), _Handler)
        servidor.jarvis_trava_banco = trava
        _configurar_servidor(servidor, host, core, store, memory, ingestion, graph,
                             briefing_env, config_local, raiz_de_anexos, openai_resolucao,
                             capturas, abrir_hoje)
    except BaseException:                  # falha parcial de startup: solta socket e trava
        try:
            if servidor is not None:
                servidor.server_close()
        finally:
            if trava is not None:
                trava.liberar()            # idempotente: `server_close` já a solta
        raise
    return servidor


class _RequisicoesEmCurso:
    """Portão das requisições de UM Runtime (DEC-078). Conta as que estão em execução e, depois
    de fechado, não deixa nenhuma outra começar. `aguardar` bloqueia até a última terminar —
    numa `Condition`, sem timeout e sem busy-wait."""

    def __init__(self) -> None:
        self._cond = Condition()
        self._em_curso = 0
        self._fechado = False

    @property
    def em_curso(self) -> int:
        return self._em_curso

    @property
    def fechado(self) -> bool:
        return self._fechado

    def entrar(self) -> bool:
        with self._cond:
            if self._fechado:
                return False
            self._em_curso += 1
            return True

    def sair(self) -> None:
        with self._cond:
            self._em_curso -= 1
            if self._em_curso <= 0:
                self._cond.notify_all()

    def fechar(self) -> None:
        with self._cond:
            self._fechado = True

    def aguardar(self) -> None:
        with self._cond:
            while self._em_curso > 0:
                self._cond.wait()


class _ServidorRuntime(ThreadingHTTPServer):
    """O servidor HTTP do Runtime. Segura a trava do banco enquanto vive.

    Os handlers do `ThreadingHTTPServer` são threads daemon (`daemon_threads = True`): o
    `server_close()` da biblioteca fecha o socket e NÃO espera por eles. Por isso o fechamento
    aqui é: (1) nenhuma requisição nova começa, nem em conexão já aberta; (2) o socket para de
    escutar; (3) espera as requisições que já estavam em execução terminarem; (4) só então
    solta a trava do banco. Enquanto um turno antigo ainda pode executar ou persistir, outro
    Runtime não sobe sobre o mesmo banco. Se a espera for interrompida, a trava NÃO é solta:
    fica com o processo até ele sair."""

    jarvis_trava_banco = None

    def __init__(self, *args, **kwargs):
        self.jarvis_requisicoes = _RequisicoesEmCurso()    # antes do bind: a base pode fechar
        super().__init__(*args, **kwargs)

    def server_close(self):
        self.jarvis_requisicoes.fechar()
        try:
            super().server_close()
        finally:
            self.jarvis_requisicoes.aguardar()
            trava, self.jarvis_trava_banco = self.jarvis_trava_banco, None
            if trava is not None:
                trava.liberar()


def _configurar_servidor(servidor, host, core, store, memory, ingestion, graph, briefing_env,
                         config_local, raiz_de_anexos, openai_resolucao=None,
                         capturas=None, abrir_hoje=None) -> None:
    """O resto do startup, já com a trava do banco tomada e o socket aberto."""
    if servidor.server_address[0] != "127.0.0.1":     # `localhost` tem de cair no loopback
        endereco = servidor.server_address[0]
        raise ValueError(f"bind recusado: {host!r} resolveu para {endereco!r}, fora do "
                         f"loopback 127.0.0.1 (DEC-068)")
    servidor.jarvis_core = core or JarvisCore()
    # Contextual Intelligence v1 / Fase B: Ollama LOCAL, fila bounded e worker daemon.
    # Nenhuma chamada ocorre na construção; cada resultado permanece apenas em RAM.
    if getattr(servidor.jarvis_core, "semantic_shadow", None) is None:
        from .context_shadow import SemanticShadowRunner, ShadowObserver
        from .semantic_interpreter import SemanticInterpreter
        observer = ShadowObserver()
        servidor.jarvis_core.semantic_shadow = SemanticShadowRunner(
            SemanticInterpreter(), observer=observer)
        servidor.jarvis_core.semantic_observer = observer
    # Fase D.3: Fast Context Resolver em shadow (sem LLM) + observer bounded em RAM.
    if getattr(servidor.jarvis_core, "hybrid_observer", None) is None:
        from .context_shadow import ShadowObserver
        from .fast_context_resolver import FastContextResolver
        servidor.jarvis_core.fast_resolver = FastContextResolver()
        servidor.jarvis_core.hybrid_observer = ShadowObserver()
    # Fase 5.3 — PROJECT CATALOG persistido (nome/alias → caminho conhecido). Só quando NÓS
    # criamos o Core (core injetado mantém o próprio catálogo, p.ex. testes herméticos). O
    # catálogo é config local (JSON); catalogado ≠ autorizado para mutação (só workspace.read).
    if core is None and getattr(servidor.jarvis_core, "developer", None) is not None:
        from .project_catalog import ProjectCatalog, caminho_catalogo_padrao
        servidor.jarvis_core.developer.catalog = ProjectCatalog(caminho_catalogo_padrao())
    servidor.jarvis_store = store.inicializar()
    # Sprint 1.3 — Budget Gate do Brain Gateway sobre o ledger persistente. Limites padrão 0
    # e catálogo de preços vazio: cloud continua impossível; o local nunca passa por aqui.
    brain = getattr(servidor.jarvis_core, "brain", None)
    if brain is not None and getattr(brain, "budget", None) is None:
        from .brain_budget import CostBudget
        brain.budget = CostBudget(servidor.jarvis_store,
                                  audit=getattr(servidor.jarvis_core, "auditoria", None))
    # Sprint 1.5.3 (DEC-050) — Claude pela assinatura SÓ com flag master ligada, modelo explícito
    # e limite diário válido. Desligado por padrão: produção segue 100% local. Mesmo ligado, só
    # pedidos com allow_cloud=True e Privacy elegível chegam a ele (nenhum caller produtivo hoje).
    if brain is not None and getattr(brain, "subscription_quota", None) is None:
        from .brain_provider_claude import (ClaudeDailyQuota, ClaudeSubscriptionProvider,
                                            SubscriptionSettings)
        cfg = SubscriptionSettings.from_env()
        brain.subscription_settings = cfg
        brain.subscription_quota = ClaudeDailyQuota(servidor.jarvis_store, cfg.daily_limit)
        if cfg.blocked_reason is None and getattr(brain, "cloud_provider", None) is None:
            brain.cloud_provider = ClaudeSubscriptionProvider(executable=cfg.executable,
                                                              model=cfg.model)
    # M1D.4 (DEC-080) — OpenAI pelo Codex CLI SÓ com a flag master ligada e configuração válida:
    # registrado por nome no Gateway, com cota diária PRÓPRIA (`brain_openai_generation`) e
    # circuito próprio. Desligado por padrão. Mesmo ligado, só o `@openai` explícito o usa.
    if brain is not None and getattr(brain, "openai_settings", None) is None:
        from .brain_contract import PROVIDER_OPENAI_SUBSCRIPTION
        from .brain_provider_openai import OpenAIDailyQuota, OpenAISubscriptionSettings
        from .config_openai import resolver_openai
        # DEC-082 (082.2): a configuração efetiva vem da resolução em bloco de `servir`; sem ela,
        # só do ambiente (`not_loaded`). Configuração inválida só deixa o OpenAI desligado.
        resolucao = openai_resolucao or resolver_openai(ler_arquivo=False)
        ocfg = OpenAISubscriptionSettings.from_env(resolucao.ambiente)
        brain.openai_settings = ocfg
        brain.openai_resolucao = resolucao.sem_ambiente()     # a cópia do ambiente não fica
        brain.openai_quota = OpenAIDailyQuota(servidor.jarvis_store, ocfg.daily_limit)
        if ocfg.blocked_reason is None and PROVIDER_OPENAI_SUBSCRIPTION not in brain.providers():
            prov_openai = ocfg.provider()
            brain.registrar_provider(prov_openai, quota=brain.openai_quota,
                                     **prov_openai.registro())
    servidor.jarvis_lock = Lock()   # serializa o Core + persistência (writer único)
    servidor.timeout = _SOCKET_TIMEOUT
    # Sprint 4 — fila de PROPOSTAS de memória exposta pelo MemoryEngine (ponto único). A MKB
    # é read-only (MKBAccess) só para DETECTAR conflito; nunca é escrita. `memory` injetável
    # nos testes. Uma AuditTrail no servidor acumula a auditoria das operações de memória.
    if memory is not None:
        servidor.jarvis_memory = memory
    else:
        from .audit import AuditTrail
        from .mkb_access import MKBAccess
        servidor.jarvis_memory = MemoryEngine(servidor.jarvis_store).proposals(
            mkb=MKBAccess(), auditoria=AuditTrail())
    # Sprint 5 — motor de ingestão (evidência, nunca fato). Bytes no uploads_dir; catálogo no
    # SQLite. `ingestion` injetável nos testes. Sem OCR/transcrição por padrão (unavailable).
    if ingestion is not None:
        servidor.jarvis_ingestion = ingestion
    else:
        from .audit import AuditTrail as _AT
        from .ingestion import IngestionEngine
        # M1A.4: ingestão confinada à MESMA raiz de uploads do Dashboard (o RuntimeManager
        # passa o caminho absoluto em JARVIS_UPLOADS_DIR); nunca mais sem allowlist.
        servidor.jarvis_ingestion = IngestionEngine(
            servidor.jarvis_store, uploads_dir=raiz_uploads(), auditoria=_AT())
    # Sprint 6.3 — Knowledge Graph READ-ONLY: consulta/vizinhança/explicação de caminho.
    # `graph` injetável nos testes. Nenhuma mutação exposta (sem upsert/approve/supersede) →
    # não há Approval Gate/Audit aqui. GraphStore reusa a mesma persistência (schema v7).
    if graph is not None:
        servidor.jarvis_graph = graph
    else:
        from .graph_store import GraphStore
        servidor.jarvis_graph = GraphStore(servidor.jarvis_store)
    # Sprint 2.1/2.2 (DEC-053/054) — Morning Briefing manual e read-only: uma instância por
    # servidor, só com fontes reais locais e disponíveis (pendências: leituras do store e da
    # fila de propostas); fonte falsa é recusada. Configuração inválida desliga só o briefing.
    from .briefing_contract import BriefingContractError
    from .briefing_runtime import criar_briefing_producao
    try:
        servidor.jarvis_briefing = criar_briefing_producao(servidor.jarvis_store,
                                                           servidor.jarvis_memory,
                                                           env=briefing_env)
    except BriefingContractError:
        servidor.jarvis_briefing = None
    # Product Slice 01 — captura iPhone → rotina: só com a fábrica explícita (`servir`).
    servidor.jarvis_capturas = (capturas(servidor.jarvis_store) if capturas is not None
                                and servidor.jarvis_store is not None else None)
    if servidor.jarvis_capturas is not None and hasattr(servidor.jarvis_core,
                                                        "configurar_sessao_estudo"):
        from .runtime_manager import url_dashboard
        abrir = abrir_hoje or (lambda: webbrowser.open(
            url_dashboard().rstrip("/") + "/#/hoje"))
        cap = servidor.jarvis_capturas
        servidor.jarvis_core.configurar_sessao_estudo(
            candidatos=cap.prioridades_estudo, atual=cap.sessao_estudo,
            iniciar=cap.iniciar_sessao_estudo, abrir_hoje=abrir,
            relogio=cap.agora)
    servidor.jarvis_config_local = config_local
    # Sprint 9.4 — injeção OPCIONAL do MemoryEngine nos especialistas (migração
    # gradual). Default: cada especialista tem `memory=None` e funciona sem memória;
    # aqui, quando há persistência, ligamos o engine para efeitos colaterais seguros
    # (ex.: registrar a última pesquisa). O JarvisCore continua agnóstico à persistência.
    _injetar_memory_engine(servidor.jarvis_core, servidor.jarvis_store)
    restaurar_aprovacao_pendente(servidor.jarvis_core, servidor.jarvis_store)
    servidor.jarvis_anexos, servidor.jarvis_anexos_reconciliacao = _iniciar_anexos(
        servidor.jarvis_store, raiz_de_anexos)


def _iniciar_anexos(store, raiz):
    """M1C.1 (DEC-067): attachments da Conversa — registro neste banco, arquivo na raiz de
    anexos. Uma reconciliação determinística ANTES de servir (sem thread). Se ela falhar, só os
    anexos ficam desligados (None): excluir conversa com anexo falha fechado pela FK."""
    from .attachments import AttachmentStore
    try:
        anexos = AttachmentStore(store, raiz)
        return anexos, anexos.reconciliar()
    except (OSError, ValueError, PersistenceError):
        return None, {"erro": "reconciliacao_falhou"}


def _injetar_memory_engine(core, store) -> None:
    """Liga um MemoryEngine (opcional) aos especialistas que o aceitam. Best-effort e
    totalmente aditivo: especialistas sem o atributo `memory` são ignorados."""
    if store is None:
        return
    engine = MemoryEngine(store)
    especialistas = getattr(core, "especialistas", None) or {}
    for esp in especialistas.values():
        if hasattr(esp, "memory"):
            esp.memory = engine


def servir(host: str = HOST_PADRAO, port: int = PORT_PADRAO, db_path: str = None) -> int:
    # G0.1A (DEC-060): o próprio processo lê `config.json` (não secreto), então Terminal,
    # Jarvis.app e LaunchAgent recebem a mesma configuração; o ambiente explícito vence e
    # `os.environ` não é alterado.
    from .config_local import ambiente_efetivo, carregar, diagnostico
    from .config_openai import resolver_openai
    config = carregar()
    # DEC-082 (082.2): qualquer `JARVIS_BRAIN_OPENAI_*` no ambiente vence em bloco e o
    # `brain_openai.json` nem é aberto; senão o arquivo decide. Nunca levanta exceção.
    openai = resolver_openai()
    from .capturas import criar_capturas_producao
    servidor = criar_servidor(host, port, db_path=db_path,
                              briefing_env=ambiente_efetivo(config=config),
                              config_local=diagnostico(config), openai_resolucao=openai,
                              capturas=criar_capturas_producao)
    real_host, real_port = servidor.server_address[0], servidor.server_address[1]
    print(f"[{SERVICE_NAME}] runtime {RUNTIME_VERSION} em http://{real_host}:{real_port} "
          f"(GET /health, /executions, /history; POST /process). "
          f"Banco: {servidor.jarvis_store.caminho}. Configuração local: {config.estado}. "
          f"OpenAI: {openai.source}. "
          f"Ctrl-C para encerrar.")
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
        elif a == "--host":
            if i + 1 >= len(args):
                print("bind recusado: --host sem valor (use 127.0.0.1 ou localhost). "
                      "O Runtime não iniciou.", file=sys.stderr)
                return 2
            host = args[i + 1]   # M1A.2 (DEC-068): só 127.0.0.1 ou localhost, ver validar_bind
        elif a == "--db" and i + 1 < len(args):
            db_path = args[i + 1]   # sobrescreve JARVIS_DB_PATH / caminho padrão
    try:
        validar_bind(host)
    except ValueError as erro:
        print(f"{erro}. O Runtime não iniciou.", file=sys.stderr)
        return 2
    try:
        raizes_documentos()      # M1A.4: raiz de uploads inválida → não sobe (sem traceback)
    except ValueError as erro:
        print(f"raiz de uploads recusada ({raiz_uploads()!r}): {erro}. O Runtime não iniciou.",
              file=sys.stderr)
        return 2
    try:
        raiz_anexos_do_banco(banco_customizado(db_path))   # M1C.1: vínculo banco × raiz
    except ValueError as erro:
        print(f"raiz de anexos recusada ({raiz_anexos()!r}): {erro}. O Runtime não iniciou.",
              file=sys.stderr)
        return 2
    try:
        return servir(host, port, db_path)
    except TravaDoBancoErro as erro:       # DEC-078: um Runtime por banco (sem traceback)
        print(f"banco recusado ({erro.codigo}): {erro}. O Runtime não iniciou.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
