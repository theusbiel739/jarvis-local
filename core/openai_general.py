"""OpenAI General no Runtime (M1D.4; DEC-080, seções 4, 5, 7 e 8; DEC-081).

`@openai` no INÍCIO da mensagem é o opt-in explícito NESTA mensagem — nunca da conversa:

    Automático sem marcador   → local (como sempre)
    Automático + @openai      → OpenAI General
    Estudos    + @openai      → OpenAI General
    Estudos    + @claude      → Claude (DEC-051, sem mudança)
    demais modos + @openai    → local, com aviso de que o OpenAI não foi usado

Bloqueios sem nenhuma chamada: conversa protegida (🔒 Local), pedido com anexos, confirmação
pendente na conversa, mensagem vazia, OpenAI não habilitado neste Jarvis — e, em Automático e
em Estudos, pedido que exige web ou informação atual (o OpenAI General não tem web: o turno segue
em Pesquisa, ou em Vagas quando o pedido é de vagas).

O pedido leva SÓ: a mensagem atual sem o marcador, o histórico ELEGÍVEL da mesma conversa
(montador da DEC-081, sobre as mensagens persistidas, com a Privacy Barrier no texto inteiro) e o
modo atual. Nada de MKB, anexos, Fontes/Grafo, ferramentas, arquivos ou contexto implícito. A
Privacy Barrier confere tudo de novo no Gateway e o provider recusa conversa protegida por dentro.

M1D.5 — modelo e esforço POR MENSAGEM (campo opcional `openai` do `/process`, só junto do opt-in):
`validar_escolha` é a única leitura do campo (vocabulário fechado, sem correção). O que faltar é o
padrão da configuração. Vale só para esta mensagem: nada fica na memória, na conversa ou em outro
pedido. Gateway e provider validam de novo (registro, allowlist do provider e catálogo do CLI).

OpenAI pedido e não usado → a resposta é a LOCAL de sempre, com o motivo visível e a causa
específica em `resultado.cerebro` — nunca outro cérebro (Claude) no lugar.

Somente biblioteca padrão.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

from .brain_contract import (PROFILE_OPENAI_GENERAL, PROVIDER_OPENAI_SUBSCRIPTION,
                             TASK_ORIGIN_USER, BrainRequest)
from .brain_provider_openai import (ALLOWLIST_V1, DEFAULT_EFFORT, DEFAULT_MODEL, ESFORCOS_V1,
                                    STATE_UNAVAILABLE, USAGE_EXHAUSTED, estado_operacional)
from .contract import Resposta, Solicitacao
from .historico_cloud import ROLE_USER, item_modo, montar_historico
from .proveniencia import PRODUTOR_OPENAI, SYSTEM_FLOW, Linhagem
from .roteamento_conversa import sem_marcador_cerebro

MARCADOR_RE = re.compile(r"^\s*@openai\b[\s,:;.\-]*", re.IGNORECASE)
MODOS_OPENAI = ("automatic", "study")
CALLER = "openai_general"
RESTRICAO_CEREBRO = "cerebro_openai_general"

# Causa específica → (estado operacional da DEC-080, texto visível). Recusas do pedido (modo,
# conversa protegida, privacidade...) não têm estado operacional: o OpenAI continua disponível.
_CAUSAS = {
    "modo_nao_suportado": (None, "OpenAI não foi usado: o @openai vale só nos modos Automático "
                                 "e Estudos."),
    "conversa_protegida": (None, "OpenAI não foi usado: esta conversa é protegida (🔒 Local) e "
                                 "nada sai da máquina."),
    "pedido_com_anexos": (None, "OpenAI não foi usado: pedidos com anexos são sempre locais."),
    "confirmacao_pendente": (None, "OpenAI não foi usado: há uma confirmação pendente nesta "
                                   "conversa."),
    "mensagem_vazia": (None, "OpenAI não foi usado: escreva a pergunta depois de @openai."),
    # Truthfulness (M1D.4): o OpenAI General não tem web — pesquisa e informação atual ficam na
    # Pesquisa (ou em Vagas), nunca respondidas pelo conhecimento do modelo como se fossem busca.
    "pedido_de_pesquisa": (None, "OpenAI não foi usado: o OpenAI General não tem acesso à web; "
                                 "o pedido seguiu para Pesquisa."),
    "pedido_de_vagas": (None, "OpenAI não foi usado: o OpenAI General não tem acesso à web; "
                              "o pedido seguiu para Vagas & Carreira."),
    "openai_desabilitado": (None, "OpenAI não está habilitado neste Jarvis."),
    "privacy_blocked": (None, "OpenAI não foi usado: a mensagem ou o histórico tem dado que não "
                              "pode sair da máquina."),
    "quota_exhausted": (USAGE_EXHAUSTED, "OpenAI não foi usado: o limite diário do Jarvis para o "
                                         "OpenAI foi atingido."),
    "usage_exhausted": (USAGE_EXHAUSTED, "OpenAI não foi usado: o limite de uso da conta ChatGPT "
                                         "foi atingido."),
    # M1D.5 — modelo ou esforço recusado (Gateway: fora do registro; provider: fora da allowlist ou
    # do catálogo do CLI). Recusa do PEDIDO: o OpenAI continua disponível; nada é trocado.
    "model_not_allowed": (None, "OpenAI não foi usado: o modelo escolhido não está disponível "
                                "neste Jarvis."),
    "model_not_available": (None, "OpenAI não foi usado: o modelo escolhido não está disponível "
                                  "neste Jarvis."),
    "effort_not_allowed": (None, "OpenAI não foi usado: o nível de raciocínio escolhido não está "
                                 "disponível para esse modelo."),
    "effort_not_supported": (None, "OpenAI não foi usado: o nível de raciocínio escolhido não "
                                   "está disponível para esse modelo."),
}
_POR_ESTADO = {
    "auth_required": "OpenAI não foi usado: o login do ChatGPT no perfil do Jarvis precisa ser "
                     "refeito.",
    "usage_exhausted": "OpenAI não foi usado: o limite de uso da conta ChatGPT foi atingido.",
    "rate_limited": "OpenAI não foi usado: o serviço está com alta demanda; tente de novo em "
                    "instantes.",
    "timeout": "OpenAI não respondeu a tempo.",
    "unavailable": "OpenAI indisponível nesta tentativa.",
}


def extrair_opt_in_openai(texto) -> Tuple[bool, str]:
    """("@openai ..."): (True, texto sem o marcador). Senão (False, texto intacto)."""
    texto = texto if isinstance(texto, str) else ""
    m = MARCADOR_RE.match(texto)
    return (True, texto[m.end():]) if m else (False, texto)


# -- escolha por mensagem (M1D.5) ------------------------------------------------------------
ESCOLHA_CHAVES = ("model", "reasoning_effort")
ERRO_ESCOLHA = "openai_opcoes_invalidas"
ERRO_MODELO = "openai_modelo_invalido"
ERRO_ESFORCO = "openai_esforco_invalido"


def validar_escolha(valor):
    """(escolha, None) ou (None, código). Objeto com `model` e/ou `reasoning_effort`, strings
    EXATAS do vocabulário (allowlist v1; low/medium/high). Nada é aparado nem corrigido: `null`,
    `{}`, chave desconhecida ou valor fora do vocabulário é recusado."""
    if not isinstance(valor, dict) or not valor or any(k not in ESCOLHA_CHAVES for k in valor):
        return None, ERRO_ESCOLHA
    model, effort = valor.get("model"), valor.get("reasoning_effort")
    if any(v is not None and not isinstance(v, str) for v in (model, effort)) or \
            any(k in valor and valor[k] is None for k in ESCOLHA_CHAVES):
        return None, ERRO_ESCOLHA
    if model is not None and model not in ALLOWLIST_V1:
        return None, ERRO_MODELO
    if effort is not None and effort not in ESFORCOS_V1:
        return None, ERRO_ESFORCO
    return {"model": model, "reasoning_effort": effort}, None


def escolha_efetiva(gateway, escolha=None) -> Tuple[str, str]:
    """(modelo, esforço) pedidos nesta mensagem: o escolhido; o que faltar, o padrão da
    configuração canônica (`openai_settings`); sem configuração, o padrão do código."""
    cfg = getattr(gateway, "openai_settings", None)
    escolha = escolha or {}
    return (escolha.get("model") or getattr(cfg, "model", None) or DEFAULT_MODEL,
            escolha.get("reasoning_effort") or getattr(cfg, "reasoning_effort", None)
            or DEFAULT_EFFORT)


def estado_e_texto(causa: str) -> Tuple[Optional[str], str]:
    """(estado operacional ou None, texto visível) para a causa de o OpenAI não ter sido usado."""
    if causa in _CAUSAS:
        return _CAUSAS[causa]
    estado = estado_operacional(causa) or STATE_UNAVAILABLE
    return estado, _POR_ESTADO.get(estado, _POR_ESTADO["unavailable"])


def _causa_da_observacao(obs) -> str:
    """Código curto do motivo, lido da observação do Gateway (nunca texto do provider)."""
    gate = getattr(obs, "cloud_gate", None)
    if gate == "dispatched":
        return getattr(obs, "cloud_error", None) or "provider_error"
    if gate in ("privacy_blocked", "quota_exhausted"):
        return gate
    if gate == "provider_unknown":
        return "openai_desabilitado"
    return gate or "provider_error"            # circuit_open, quota_unavailable, model_not_…


def _segredos(gateway):
    fonte = getattr(gateway, "_secrets", None)
    try:
        return tuple(v for v in (fonte.get(n) for n in fonte.nomes()) if v) if fonte else ()
    except Exception:  # noqa: BLE001 — sem lista de segredos: a barreira do Gateway ainda vale
        return ()


def responder(core, store, conversation_id, texto: str, modo: str, request_id=None,
              escolha=None):
    """(Interacao do OpenAI, None) ou (None, causa). Uma chamada; só cloud (`cloud_only`): se o
    OpenAI não responder, quem chamou segue o caminho local de sempre e anota a causa. `escolha`
    (já validada) vale só para esta mensagem; o Gateway e o provider a conferem de novo."""
    gateway = getattr(core, "brain", None)
    if gateway is None or PROVIDER_OPENAI_SUBSCRIPTION not in gateway.providers():
        return None, "openai_desabilitado"
    model, effort = escolha_efetiva(gateway, escolha)
    mensagens = []
    if store is not None and conversation_id:
        mensagens = [dict(m, texto=sem_marcador_cerebro(m.get("texto")))
                     if m.get("role") == ROLE_USER else m
                     for m in store.mensagens_para_historico(conversation_id)]
    itens, relatorio = montar_historico(mensagens, known_secrets=_segredos(gateway))
    modo_item = item_modo(modo)
    contexto = itens + ((modo_item,) if modo_item is not None else ())
    pedido = BrainRequest(
        task=texto.strip(), caller=CALLER, task_origin=TASK_ORIGIN_USER, context=contexto,
        allow_cloud=True, cloud_only=True, request_id=request_id,
        provider=PROVIDER_OPENAI_SUBSCRIPTION, model=model, reasoning_effort=effort,
        profile=PROFILE_OPENAI_GENERAL, opt_in=True)
    try:
        resultado = gateway.think(pedido)
    except Exception:  # noqa: BLE001 — qualquer falha: caminho local de sempre, com o motivo
        return None, "provider_error"
    if resultado.status != "success" or not resultado.text:
        obs = gateway.observations[-1] if gateway.observations else None
        return None, _causa_da_observacao(obs)
    return _interacao(texto, modo, model, effort, resultado.text,
                      relatorio.pares_incluidos), None


def _interacao(texto: str, modo: str, model: str, effort: str, gerado: str, pares: int):
    from .jarvis_core import Interacao
    sol = Solicitacao(intencao="conversa_openai_general", contexto_autorizado={},
                      modulo="study" if modo == "study" else "core",
                      restricoes=[RESTRICAO_CEREBRO], nivel_risco="baixo",
                      necessidade_aprovacao=False)
    rodape = "\n\n— Respondido por OpenAI (%s, assinatura ChatGPT)." % model
    resultado = {
        "tipo": "resposta_openai", "depende_ia": True,
        "como_sera_tratado": "gerado pelo OpenAI General (assinatura ChatGPT), a pedido explícito "
                             "nesta mensagem",
        "mkb_utilizada": False, "historico_utilizado": pares > 0, "documento_utilizado": False,
        "conteudo": gerado.strip() + rodape,
        "mensagem": "Resposta gerada pelo OpenAI (%s)." % model,
        # Markdown: o OpenAI formata com negrito, listas e código (renderização na M1D.5).
        "formato_texto": "markdown",
        # M1D.5: modelo e esforço são os SOLICITADOS (o `exec` não informa o efetivo, DEC-080).
        "cerebro": {"solicitado": "openai", "usado": "openai", "estado": "available",
                    "provider": PROVIDER_OPENAI_SUBSCRIPTION, "modelo": model,
                    "reasoning_effort": effort},
    }
    resposta = Resposta(
        id=sol.id, status="sucesso", confianca="media", fontes=[], evidencias=[],
        # Produzido pelo OpenAI; o rodapé fixo do Jarvis entra como fluxo do sistema — na
        # precedência da DEC-081, o OpenAI vence: a mensagem fica `openai_general`.
        linhagem=Linhagem(PRODUTOR_OPENAI, completa=True).com(insumos=(SYSTEM_FLOW,)),
        lacunas=["conteudo_gerado_por_ia_externa_sem_validacao_mkb"], resultado=resultado,
        proxima_acao_sugerida={"acao": "revisar_conteudo", "necessidade_aprovacao": False})
    return Interacao(sol, resposta)


def anotar_nao_usado(inter, causa: str, model: Optional[str] = None,
                     effort: Optional[str] = None) -> None:
    """OpenAI pedido e não usado: a resposta é a local de sempre + o motivo visível + a causa
    específica em `resultado.cerebro`. Não troca o conteúdo nem chama outro cérebro."""
    resposta = getattr(inter, "resposta", None)
    if resposta is not None:
        anotar_resposta(resposta, causa, model, effort)


def anotar_resposta(resposta, causa: str, model: Optional[str] = None,
                    effort: Optional[str] = None):
    from .specialists import _com_texto_do_sistema
    estado, texto = estado_e_texto(causa)
    if not isinstance(resposta.resultado, dict):
        resposta.resultado = {}
    res = resposta.resultado
    res["cerebro"] = {"solicitado": "openai", "usado": "local", "estado": estado,
                      "causa": causa, "provider": PROVIDER_OPENAI_SUBSCRIPTION}
    if model:
        res["cerebro"]["modelo"] = model
    if effort:                                       # M1D.5: o esforço SOLICITADO
        res["cerebro"]["reasoning_effort"] = effort
    nota = "\n\n— Respondido localmente. " + texto
    for chave in ("conteudo", "mensagem"):
        if isinstance(res.get(chave), str):
            res[chave] = res[chave].rstrip() + nota
            break
    else:
        prox = resposta.proxima_acao_sugerida if isinstance(
            resposta.proxima_acao_sugerida, dict) else {}
        if isinstance(prox.get("sugestao"), str):
            prox["sugestao"] = prox["sugestao"].rstrip() + nota
        else:
            res["mensagem"] = texto
    return _com_texto_do_sistema(resposta)
