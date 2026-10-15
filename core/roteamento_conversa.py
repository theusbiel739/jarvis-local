"""Conversational Routing v2 (M1D.4) — domínio ativo da conversa e follow-ups contextuais.

No modo Automático, uma mensagem curta que é um follow-up contextual INEQUÍVOCO ("explica melhor",
"e o outro?", "resume isso", "agora faça uma lista", "me faça 5 perguntas") não é reclassificada
do zero por palavra-chave isolada: ela herda o DOMÍNIO ATIVO da conversa (o do último turno de
especialista). Regras, todas determinísticas, sem IA e sem cloud:

- follow-up = mensagem curta (até 8 palavras) com sinal de continuação, anáfora, ou um pedido de
  transformação SEM assunto próprio ("faça uma lista", não "faça uma lista de linguagens");
- mudança EXPLÍCITA vence o domínio ativo: troca de assunto declarada, comando de pesquisa,
  vaga/emprego, ou 2+ termos de outro domínio no classificador. Uma palavra-chave solta
  ("resume", "explic") não vence;
- TRANSFORMAÇÃO da resposta anterior (lista, resumo, perguntas, explicar melhor, simplificar,
  exemplos) é sempre LOCAL, pelo Study, sobre a última resposta desta conversa — qualquer que seja
  o domínio ativo, que não muda;
- sem domínio ativo (conversa nova) não há herança: a ambiguidade é real e o Core clarifica.

O domínio ativo vive só na memória de trabalho da conversa (RAM): não é persistido, não passa de
uma conversa para outra e não sobrevive a um restart — o que persiste é o modo da conversa e as
mensagens. Nada disto autoriza cloud: o `@openai` vale só para a mensagem em que aparece.

Somente biblioteca padrão.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from .context_contract import CONTINUATION_CUE_RE, EXPLICIT_TOPIC_SWITCH_RE, MORE_CUE_RE

DOMINIOS = ("study", "research", "career", "job_hunter")
# Marcas na Solicitação do turno (restricoes): o Study usa a resposta anterior de QUALQUER módulo
# como contexto; o domínio ativo não é trocado por um turno de transformação.
RESTRICAO_TRANSFORMACAO = "followup_transformacao"
RESTRICAO_HERDADO = "followup_dominio_herdado"

_MAX_PALAVRAS = 8
_ANAFORA_RE = re.compile(r"\b(isso|isto|disso|disto|nisso|nisto|desse|dessa|deste|desta|"
                         r"esse|essa|esses|essas|aquilo|aquele|aquela)\b")
_OUTRO_RE = re.compile(r"^(e|mas)\s+(o|a|os|as|sobre|quanto)\b|"
                       r"\b(o|a|os|as)\s+(outr[oa]s?|mesm[oa]s?|primeir[oa]|segund[oa]|"
                       r"terceir[oa]|ultim[oa])\b")
_PEDIDO_RE = re.compile(r"^(agora\s+|entao\s+|e\s+)?(me\s+)?(faca|faz|fazer|crie|cria|gere|gera|"
                        r"monte|monta|liste|lista|listar|resuma|resume|resumir|explica|explique|"
                        r"explicar|simplifica|simplifique|detalhe|detalha|de|da|mostre|mostra|"
                        r"transforme|transforma)\b")
# Palavras que não constituem assunto próprio num pedido de transformação.
_GENERICAS = frozenset("""
agora entao me faca faz fazer crie cria gere gera monte monta liste lista listar resuma resume
resumir explica explique explicar simplifica simplifique detalhe detalha de da do mostre mostra
transforme transforma uma um umas uns em sobre isso isto disso disto nisso melhor mais pouco
novo novamente outra vez forma maneira jeito simples simplificada curta curto resumo resumida
topicos topico perguntas pergunta questoes questao exercicios exercicio exemplos exemplo quiz
teste testes e o a os as outro outros outras mesmo mesma primeiro segundo terceiro ultimo
por favor pf que com para pra no na ao nos das dos esse essa tambem ainda so apenas rapido
rapida detalhes detalhado bem muito algumas alguns tres cinco dez duas dois quatro seis
""".split())
_TRANSFORMACOES = (
    ("questionario", re.compile(r"\b(perguntas|questoes|questionario|quiz|exercicios|simulado)\b")),
    ("resumo", re.compile(r"\b(lista|liste|listar|topicos|resum\w*|sintetiz\w*|sintese)\b")),
    ("explicacao", re.compile(r"\b(explica|explique|explicar|simplific\w*|detalh\w*|"
                              r"aprofund\w*)\b")),
)
_EXEMPLOS_RE = re.compile(r"\bexemplos?\b")      # "dê exemplos" sim; "e o exemplo?" não
# Marcador de cérebro no início da mensagem (`@openai` / `@claude`): é escolha do usuário naquela
# mensagem, nunca conteúdo — não entra no histórico da cloud nem no assunto em foco.
_MARCADOR_CEREBRO_RE = re.compile(r"^\s*@(openai|claude)\b[\s,:;.\-]*", re.IGNORECASE)


def sem_marcador_cerebro(texto):
    return _MARCADOR_CEREBRO_RE.sub("", texto, count=1) if isinstance(texto, str) else texto


_COMANDO_PESQUISA_RE = re.compile(r"^\s*(?:agora\s+)?(?:pesquis\w*|busque|buscar|investig\w*)\b")
_VAGA_RE = re.compile(r"\b(vaga|vagas|emprego|empregos|candidat\w*)\b")


def _normalizar(texto) -> str:
    """Minúsculas, sem acento e SEM pontuação ("Agora, faça uma LISTA." → "agora faca uma lista")."""
    nfkd = unicodedata.normalize("NFKD", str(texto or "").lower().strip())
    sem_acento = "".join(c for c in nfkd if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", sem_acento))


def eh_followup_contextual(texto) -> bool:
    """A mensagem só faz sentido como continuação do turno anterior desta conversa."""
    n = _normalizar(texto)
    palavras = n.split()
    if not palavras or len(palavras) > _MAX_PALAVRAS or EXPLICIT_TOPIC_SWITCH_RE.search(n):
        return False
    if (CONTINUATION_CUE_RE.match(n) or MORE_CUE_RE.match(n) or _ANAFORA_RE.search(n)
            or _OUTRO_RE.search(n)):
        return True
    assunto = [p for p in palavras if p not in _GENERICAS and not p.isdigit()]
    return bool(_PEDIDO_RE.match(n)) and not assunto


def transformacao(texto) -> Optional[str]:
    """Ação do Study para um follow-up de TRANSFORMAÇÃO da resposta anterior, ou None."""
    if not eh_followup_contextual(texto):
        return None
    n = _normalizar(texto)
    acao = next((acao for acao, regex in _TRANSFORMACOES if regex.search(n)), None)
    if acao is None and _PEDIDO_RE.match(n) and _EXEMPLOS_RE.search(n):
        acao = "explicacao"
    return acao


# -- pedidos que exigem web ou informação atual (M1D.4, Truthfulness) ----------------------
# O OpenAI General opera SEM web. Um pedido explícito de pesquisa, de busca na web ou de
# informação fresca não pode ser respondido pelo conhecimento do modelo como se fosse pesquisa.
_PESQUISA_EXPLICITA_RE = re.compile(r"^(agora\s+|entao\s+|por favor\s+)?(me\s+)?(pesquis\w*|busque|"
                                    r"buscar|busca|procure|procurar|investig\w*)\b")
_WEB_RE = re.compile(r"\b(na|pela|da)\s+(web|internet)\b|\bno\s+google\b|"
                     r"\b(pesquisa|busca)\s+(na|pela|online)\b|\bonline\b")
_FRESCOR_RE = re.compile(r"\b(noticias?|manchetes?|novidades?|cotacao|cotacoes|placar|"
                         r"previsao\s+do\s+tempo|mais\s+recentes?|mais\s+atual|ultimas\s+noticias|"
                         r"ultima\s+versao|versao\s+mais\s+recente|em\s+tempo\s+real|ao\s+vivo|"
                         r"fontes|referencias|links)\b")
# Tempo relativo só conta numa PERGUNTA ("quem ganhou o jogo ontem?"), nunca num texto a reescrever.
_TEMPO_RE = re.compile(r"\b(hoje|ontem|agora\s+mesmo|neste\s+momento|nesta\s+semana|esta\s+semana|"
                       r"atualmente)\b")
_PERGUNTA_RE = re.compile(r"^(qual|quais|quanto|quantos|quantas|quando|quem|onde|o\s+que|"
                          r"como\s+esta|como\s+estao|ha|tem|existe)\b")
_CITACAO_RE = re.compile(r"[\"“”'‘’«»].*?[\"“”'‘’«»]", re.DOTALL)


def exige_web(texto) -> bool:
    """O pedido precisa de pesquisa/frescor externo: comando de pesquisa, busca na web, notícias,
    cotação, "mais recentes", fontes — ou tempo relativo numa pergunta. Texto entre aspas (o que
    o usuário quer reescrever ou analisar) não conta. Determinístico, sem cloud."""
    bruto = _CITACAO_RE.sub(" ", str(texto or ""))
    n = _normalizar(bruto)
    if not n:
        return False
    if _PESQUISA_EXPLICITA_RE.match(n) or _WEB_RE.search(n) or _FRESCOR_RE.search(n):
        return True
    return bool(_TEMPO_RE.search(n) and _PERGUNTA_RE.match(n))


def mudanca_explicita(texto, intent, dominio_ativo) -> bool:
    """O usuário NOMEIA outro domínio: troca de assunto, comando de pesquisa, vaga/emprego, ou
    2+ termos de outro especialista. Palavra-chave isolada não conta."""
    n = _normalizar(texto)
    if EXPLICIT_TOPIC_SWITCH_RE.search(n):
        return True
    if (_COMANDO_PESQUISA_RE.match(n) and dominio_ativo != "research") or \
            (_VAGA_RE.search(n) and dominio_ativo != "job_hunter"):
        return True
    return (getattr(intent, "categoria", None) == "especialista"
            and getattr(intent, "modulo", None) not in (None, dominio_ativo)
            and len(getattr(intent, "termos", None) or ()) >= 2)


def dominio_herdado(texto, intent, dominio_ativo) -> Optional[str]:
    """O domínio ativo, quando a mensagem é um follow-up contextual sem mudança explícita."""
    if dominio_ativo not in DOMINIOS or not eh_followup_contextual(texto):
        return None
    if mudanca_explicita(texto, intent, dominio_ativo):
        return None
    return dominio_ativo
