"""Memória Conversacional Inteligente (Sprint 9.2).

Primeira camada arquitetural de memória do Jarvis. É DETERMINÍSTICA (sem LLM) e
transforma referências implícitas de um turno ("continue", "explique melhor",
"adapte isso para 30 minutos", "quais assuntos devo estudar primeiro?") numa
solicitação EXPLÍCITA e autossuficiente, usando apenas o histórico persistido da
conversa. O `JarvisCore` não muda: ele apenas recebe uma solicitação melhor
contextualizada.

Fluxo:  Histórico persistido → ConversationMemory → ConversationInterpreter → Core

Arquitetura pequena e extensível (o "embrião" da memória futura):
- `ConversationMemory` expõe o FOCO da conversa: o assunto corrente, reconstruído
  a partir da última âncora (pedido próprio) + os refinamentos posteriores.
- `ConversationInterpreter` decide se o turno atual é uma CONTINUAÇÃO (referência
  ao foco) ou um pedido NOVO, e — se for continuação — reconstrói a solicitação
  explícita. Toda a "inteligência" está em poucos conjuntos de sinais (não em
  dezenas de regras por frase): anáforas, operações, interrogativos e genéricos de
  contexto. Adicionar um novo gatilho = acrescentar uma palavra a um conjunto.

Somente biblioteca padrão + `candidate_facts` (normalização e detecção de tech).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .candidate_facts import _sem_acento, detectar_tecnologias

# --- conjuntos de sinais (extensíveis; NÃO são regras por frase) -----------
# Anáforas: apontam explicitamente para algo dito antes.
_ANAFORAS = {"isso", "isto", "esse", "essa", "este", "esta", "aquele", "aquela",
             "aquilo", "dele", "dela", "deste", "desse", "disso"}
# Operações sobre um resultado anterior (continuar/detalhar/resumir/adaptar...).
_OPERACOES = {"continue", "continua", "continuar", "continuando", "prossiga",
              "prosseguir", "siga", "seguir", "explique", "explicar", "detalhe",
              "detalhar", "detalhando", "aprofunde", "aprofundar", "elabore",
              "elaborar", "resuma", "resumir", "resumo", "simplifique", "simplificar",
              "adapte", "adaptar", "ajuste", "ajustar", "melhor", "mais", "menos",
              "avancada", "avancado", "avance", "avancar", "simples", "complete",
              "completar", "expanda", "expandir", "reescreva", "refaca", "encurte",
              "alongue", "traduza"}
# Interrogativos.
_INTERROGATIVOS = {"quais", "qual", "quando", "onde", "quanto", "quantos", "quantas",
                   "como", "quem", "porque", "pra", "para"}
# Genéricos que referenciam um contexto anterior sem nomear o assunto.
_GENERICOS_CONTEXTO = {"assunto", "assuntos", "tema", "temas", "topico", "topicos",
                       "ordem", "primeiro", "primeira", "proximo", "proxima", "depois",
                       "antes", "etapa", "etapas", "passo", "passos", "parte", "partes",
                       "seguinte", "final", "resto"}
# Advérbios/conectivos de transição no início de um refinamento.
_ADVERBIOS = {"agora", "entao", "depois", "tambem", "ainda", "ja", "e", "ai", "af"}
# Modificadores genéricos (não são "assunto novo": tempo, formato, referência).
_MODIFICADORES = {"minuto", "minutos", "hora", "horas", "dia", "dias", "semana",
                  "semanas", "versao", "versoes", "plano", "planos", "topico", "tema",
                  "forma", "jeito", "modo", "nivel", "vez", "vezes"}
# Verbos que iniciam um pedido próprio (âncora), quando acompanhados de assunto.
_VERBOS_FRESCO = {"monte", "montar", "crie", "criar", "gere", "gerar", "faca",
                  "faco", "elabore", "escreva", "escrever", "liste", "listar",
                  "planeje", "planejar", "prepare", "preparar", "desenvolva"}
# Sinais de intenção forte e autossuficiente (candidatura, documentos): nunca são
# continuação — preservam o Approval Gate e o pipeline intactos.
_INTENCAO_FORTE = {"candidatura", "candidaturas", "curriculo", "curriculum",
                   "curriculos", "vaga", "vagas", "envie", "enviar", "submeta",
                   "submeter", "candidate", "aplicar"}
_STOPWORDS = {"um", "uma", "uns", "umas", "de", "do", "da", "dos", "das", "para",
              "por", "em", "no", "na", "nos", "nas", "o", "a", "os", "as", "e",
              "que", "com", "sem", "meu", "minha", "meus", "minhas", "seu", "sua",
              "ao", "aos", "num", "numa", "pelo", "pela", "se", "me", "te", "lhe",
              "isso", "esse", "essa", "este", "esta", "devo", "deve", "quero",
              "pode", "poderia", "gostaria", "favor"}
_DOC_RE = re.compile(r"\S+\.(?:pdf|docx|txt|md)", re.IGNORECASE)
_URL_RE = re.compile(r"https?://", re.IGNORECASE)

_LIMITE_PALAVRAS = 12   # turnos "curtos" (referências) têm poucas palavras


def _tokens(texto: str) -> list:
    return re.findall(r"[a-z0-9.]+", _sem_acento(texto))


def _palavras(texto: str) -> list:
    return re.findall(r"[a-z0-9]+", _sem_acento(texto))


def _eh_pergunta(texto: str, palavras: list) -> bool:
    return texto.strip().endswith("?") or (bool(palavras) and palavras[0] in _INTERROGATIVOS)


def _intencao_forte(texto: str, palavras: list) -> bool:
    """Pedido autossuficiente e sensível (candidatura, envio, documento/URL): NUNCA
    é continuação — preserva o Approval Gate e o pipeline de candidatura intactos."""
    return (any(p in _INTENCAO_FORTE for p in palavras)
            or bool(_DOC_RE.search(texto)) or bool(_URL_RE.search(texto)))


def _assunto_nomeado(texto: str, palavras: list) -> bool:
    """True se o turno nomeia um assunto próprio: tecnologia conhecida ou 'o que é X'."""
    if detectar_tecnologias(texto):
        return True
    return bool(re.search(r"\bo que (e|sao|significa|seria)\b", " ".join(palavras)))


def _palavras_novas(palavras: list) -> list:
    """Palavras de conteúdo que NÃO são sinais conhecidos — ou seja, assunto novo."""
    conhecidas = (_OPERACOES | _ANAFORAS | _INTERROGATIVOS | _GENERICOS_CONTEXTO
                  | _ADVERBIOS | _MODIFICADORES | _STOPWORDS | _VERBOS_FRESCO)
    return [p for p in palavras
            if p not in conhecidas and not p.isdigit() and len(p) >= 3]


def eh_continuacao(texto: str) -> bool:
    """Decide, de forma determinística, se `texto` é uma CONTINUAÇÃO (referência ao
    foco) e não um pedido novo. Poucos sinais ortogonais, sem lista de frases.

    Ordem: (1) intenção forte/candidatura/documento → sempre pedido próprio;
    (2) anáfora explícita → continuação; (3) curto + (operação sem assunto novo OU
    pergunta/genérico contextual), desde que não nomeie um assunto próprio."""
    palavras = _palavras(texto)
    if not palavras:
        return False
    if _intencao_forte(texto, palavras):
        return False
    if any(p in _ANAFORAS for p in palavras):
        return True
    if len(palavras) > _LIMITE_PALAVRAS:
        return False
    if _assunto_nomeado(texto, palavras):
        return False
    novas = _palavras_novas(palavras)
    tem_operacao = any(p in _OPERACOES for p in palavras)
    if tem_operacao and not novas:
        return True                              # "continue", "explique melhor", "resuma"
    if _eh_pergunta(texto, palavras) and any(p in _GENERICOS_CONTEXTO for p in palavras):
        return True                              # "quais assuntos...?", "e depois?"
    return False


@dataclass(frozen=True)
class Foco:
    assunto: str            # texto do assunto corrente (ex.: "um plano de estudos de Python...")
    ancora: str             # pedido próprio mais recente
    refinamentos: tuple     # refinamentos aplicados depois da âncora

    def __bool__(self) -> bool:
        return bool(self.assunto)


class ConversationMemory:
    """Memória curta e determinística de uma conversa. Expõe o FOCO (assunto
    corrente) reconstruído a partir do histórico persistido — reutilizável por
    qualquer camada futura."""

    def __init__(self, mensagens: list, limite: int = None) -> None:
        self._msgs = list(mensagens or [])
        self._limite = limite

    def turnos_usuario(self) -> list:
        # Aplica o limite aos TURNOS DO USUÁRIO (não às linhas cruas): assim a
        # âncora original não é descartada por respostas do Jarvis intercaladas.
        users = [(m.get("texto") or "").strip() for m in self._msgs
                 if m.get("role") == "user" and (m.get("texto") or "").strip()]
        return users[-self._limite:] if self._limite else users

    def foco(self) -> Foco:
        users = self.turnos_usuario()
        if not users:
            return Foco("", "", ())
        # Âncora = pedido próprio mais recente (o último que NÃO é continuação).
        ancora_i = 0
        for i in range(len(users) - 1, -1, -1):
            if not eh_continuacao(users[i]):
                ancora_i = i
                break
        ancora = users[ancora_i]
        assunto = _limpar_ancora(ancora)
        vistas = set(_palavras(assunto))
        refinamentos = []
        for r in users[ancora_i + 1:]:
            if not eh_continuacao(r):
                continue
            novo = _parte_nova(r, vistas)
            if novo:
                refinamentos.append(novo)
                assunto = (assunto + " " + novo).strip()
                vistas |= set(_palavras(novo))
        return Foco(assunto.strip(), ancora, tuple(refinamentos))


def _limpar_ancora(texto: str) -> str:
    """Remove um verbo de comando inicial ('monte', 'crie', ...) da âncora,
    preservando o assunto ('um plano de estudos de Python')."""
    palavras = texto.strip().split()
    if palavras and _sem_acento(palavras[0]) in _VERBOS_FRESCO:
        palavras = palavras[1:]
    return " ".join(palavras).strip()


def _parte_nova(texto: str, vistas: set) -> str:
    """Parte NOVA de um refinamento: descarta os tokens iniciais já conhecidos
    (operação/anáfora/advérbio/verbo) ou repetidos do assunto, e devolve o resto."""
    palavras = texto.strip().split()
    descartaveis = _OPERACOES | _ANAFORAS | _ADVERBIOS | _VERBOS_FRESCO | _STOPWORDS
    i = 0
    while i < len(palavras):
        p = _sem_acento(palavras[i]).strip(".,;:!?")
        if p in descartaveis or p in vistas:
            i += 1
            continue
        break
    return " ".join(palavras[i:]).strip()


class ConversationInterpreter:
    """Reconstrói uma mensagem com referências implícitas numa solicitação
    explícita, usando a `ConversationMemory`. Determinístico, sem LLM."""

    def interpretar(self, mensagem: str, memoria: ConversationMemory):
        """Devolve (texto_explicito, foi_reconstruido). Sem foco ou pedido novo,
        devolve a mensagem original inalterada."""
        texto = (mensagem or "").strip()
        if not texto:
            return mensagem, False
        if not eh_continuacao(texto):
            return mensagem, False
        foco = memoria.foco()
        if not foco.assunto:
            return mensagem, False
        return _reconstruir(texto, foco.assunto), True


def _reconstruir(mensagem: str, assunto: str) -> str:
    """Monta a solicitação explícita a partir da referência + do assunto corrente.
    Template uniforme (2 casos), sem regra por frase."""
    base = mensagem.strip()
    palavras = _palavras(base)
    if _eh_pergunta(base, palavras):
        # "quais assuntos devo estudar primeiro?" → "Sobre <assunto>, quais ...?"
        return "Sobre " + assunto + ", " + base
    # "continue" → "Continue <assunto>."; "explique melhor" → "Explique melhor <assunto>."
    corpo = base.rstrip(" .!")
    frase = corpo[0].upper() + corpo[1:] if corpo else corpo
    return frase + " " + assunto + "."
