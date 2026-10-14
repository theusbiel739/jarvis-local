"""Histórico elegível para o OpenAI General (DEC-081, seções 5 e 6 — M1D.1).

Monta, a partir das mensagens de UMA conversa na ordem gravada, os itens de contexto que podem
acompanhar um pedido `@openai`. Ordem obrigatória para cada par:

    texto completo → proveniência → Privacy Barrier sobre o conteúdo completo
      → proibido: o par inteiro sai → permitido: só então o limite de tamanho

- Par = mensagem `user` com proveniência `user_input` seguida IMEDIATAMENTE de uma mensagem do
  assistant. Assistant `local_plain` ou `openai_general` pode entrar; `claude`,
  `derived_blocked`, `system_flow` e `NULL` excluem o par. Mensagem órfã ou ordem inesperada nunca
  entra (fail closed). Nada de `request_id`.
- A barreira olha o texto INTEIRO das duas metades: segredo, path ou nome de arquivo depois do
  ponto de corte reprova o par. Nada é redigido, mascarado ou "limpo".
- Depois: recorte determinístico (prefixo de até 1.500 caracteres por item), do par mais recente
  para o mais antigo, no máximo 4 pares e 6.000 caracteres; um par entra inteiro ou não entra, e o
  primeiro que não cabe encerra a seleção.

Função pura: recebe as mensagens, não lê o banco e não chama provider.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

from .brain_contract import BrainContextItem
from .brain_privacy import (HIST_MAX_ITEM_CHARS, HIST_MAX_PARES, HIST_MAX_TOTAL_CHARS,
                            PROIBIDOS_PAYLOAD, detect_payload)
from .proveniencia import ELEGIVEIS_HISTORICO, USER_INPUT

ROLE_USER = "user"
ROLE_ASSISTANT = "jarvis"          # papel gravado pelo Runtime para a resposta do Jarvis
KIND_USER = "turn_user"
KIND_ASSISTANT = "turn_assistant"
KIND_MODE = "mode"

# Rótulos do modo atual (o que vai para a cloud é só o nome do modo, nunca o estado da conversa).
_ROTULO_MODO = {"automatic": "Automático", "study": "Estudos"}


@dataclass(frozen=True)
class RelatorioHistorico:
    """Contagens da montagem (observabilidade e testes). Nunca carrega texto."""

    pares_candidatos: int = 0
    excluidos_proveniencia: int = 0
    excluidos_privacidade: int = 0
    excluidos_orcamento: int = 0
    mensagens_anomalas: int = 0
    pares_incluidos: int = 0
    caracteres: int = 0


def _par(msg_user: dict, msg_assist: dict) -> Optional[Tuple[str, str, Optional[str]]]:
    texto_u, texto_a = msg_user.get("texto"), msg_assist.get("texto")
    if not isinstance(texto_u, str) or not isinstance(texto_a, str):
        return None
    if not texto_u.strip() or not texto_a.strip():
        return None
    return texto_u, texto_a, msg_assist.get("proveniencia")


def _pares(mensagens: Sequence[dict]):
    """Pares adjacentes (usuário, assistant) na ordem gravada; anomalias contadas e puladas."""
    pares, anomalas, i = [], 0, 0
    while i < len(mensagens):
        atual = mensagens[i]
        prox = mensagens[i + 1] if i + 1 < len(mensagens) else None
        if (atual.get("role") == ROLE_USER and prox is not None
                and prox.get("role") == ROLE_ASSISTANT):
            par = _par(atual, prox)
            if par is None:
                anomalas += 2
            else:
                pares.append((atual.get("proveniencia"),) + par)
            i += 2
            continue
        anomalas += 1                  # órfã: usuário sem resposta, assistant sem usuário, papel
        i += 1                         # desconhecido — nunca entra
    return pares, anomalas


def montar_historico(mensagens: Iterable[dict], known_secrets: Iterable[str] = ()
                     ) -> Tuple[Tuple[BrainContextItem, ...], RelatorioHistorico]:
    """Itens de contexto do histórico elegível, em ordem cronológica, e o relatório."""
    msgs = [m for m in mensagens if isinstance(m, dict)]
    segredos = tuple(known_secrets)
    pares, anomalas = _pares(msgs)
    exc_prov = exc_priv = 0
    validos: List[Tuple[str, str]] = []
    for prov_user, texto_u, texto_a, prov_assist in pares:
        if prov_user != USER_INPUT or prov_assist not in ELEGIVEIS_HISTORICO:
            exc_prov += 1
            continue
        # Barreira sobre o texto INTEIRO das duas metades, antes de qualquer recorte.
        if (detect_payload(texto_u, segredos) | detect_payload(texto_a, segredos)) \
                & PROIBIDOS_PAYLOAD:
            exc_priv += 1
            continue
        validos.append((texto_u, texto_a))
    escolhidos: List[Tuple[str, str]] = []
    total = 0
    for texto_u, texto_a in reversed(validos):          # do mais recente para o mais antigo
        if len(escolhidos) >= HIST_MAX_PARES:
            break
        corte_u, corte_a = texto_u[:HIST_MAX_ITEM_CHARS], texto_a[:HIST_MAX_ITEM_CHARS]
        custo = len(corte_u) + len(corte_a)
        if total + custo > HIST_MAX_TOTAL_CHARS:
            break                                       # o primeiro que não cabe encerra
        escolhidos.append((corte_u, corte_a))
        total += custo
    escolhidos.reverse()
    itens: List[BrainContextItem] = []
    for corte_u, corte_a in escolhidos:
        itens.append(BrainContextItem(kind=KIND_USER, text=corte_u))
        itens.append(BrainContextItem(kind=KIND_ASSISTANT, text=corte_a))
    relatorio = RelatorioHistorico(
        pares_candidatos=len(pares), excluidos_proveniencia=exc_prov,
        excluidos_privacidade=exc_priv, excluidos_orcamento=len(validos) - len(escolhidos),
        mensagens_anomalas=anomalas, pares_incluidos=len(escolhidos), caracteres=total)
    return tuple(itens), relatorio


def item_modo(mode: str) -> Optional[BrainContextItem]:
    """O modo atual da conversa como item de contexto (só o nome; modo desconhecido = nenhum)."""
    rotulo = _ROTULO_MODO.get(mode)
    return BrainContextItem(kind=KIND_MODE, text="Modo da conversa: " + rotulo) if rotulo else None
