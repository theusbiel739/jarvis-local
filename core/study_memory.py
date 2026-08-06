"""Memória de Estudo por conversa (Sprint 9.3).

Segunda camada de memória do Jarvis (a 1ª foi a `conversation_memory`, 9.2).
DETERMINÍSTICA (sem LLM): dá ao assistente de estudos a capacidade de CRIAR e
ACOMPANHAR um plano de estudos ligado a uma conversa — persistido, com progresso
por etapa que sobrevive a reinício.

Fluxo:  /process → (9.2 interpreta) → StudyMemory decide:
  • turno de ACOMPANHAMENTO ("marque a etapa 2", "meu progresso", "concluí a etapa 1")
    e há plano ativo  → responde direto, atualizando o plano (o Core não muda);
  • turno que gerou um `plano_estudos` no Core → persiste (novo) ou reusa (mesmo tema),
    anexando à resposta o progresso corrente.

Toda a "inteligência" está em poucos CONJUNTOS DE SINAIS ortogonais (anáforas de
etapa, verbos de conclusão/reabertura, interrogativos de progresso) — não em
dezenas de regras por frase. Adicionar um gatilho = acrescentar uma palavra.

Somente biblioteca padrão + `contract` (Solicitacao/Resposta) e `candidate_facts`
(normalização). A persistência é injetada (`store`); a construção não faz I/O.
"""
from __future__ import annotations

import re
import uuid

from .contract import Solicitacao, Resposta
from .jarvis_core import Interacao
from .candidate_facts import _sem_acento

# --- conjuntos de sinais (extensíveis; NÃO são regras por frase) -----------
# Verbos/expressões de CONCLUSÃO de uma etapa.
_CONCLUIR = {"conclui", "concluida", "concluido", "concluir", "terminei", "terminado",
             "finalizei", "finalizado", "completei", "completa", "completo", "feita",
             "feito", "fiz", "acabei", "pronto", "prontinho", "check", "checar", "ok"}
# Verbos de REABERTURA (desmarcar) de uma etapa.
_REABRIR = {"reabrir", "reabra", "reabre", "desmarcar", "desmarque", "desfazer",
            "desfaca", "voltar", "volte", "retomar", "nao", "ainda"}
# Interrogativos/expressões que perguntam o PROGRESSO do plano.
_PROGRESSO = {"progresso", "andamento", "situacao", "status", "onde", "parei",
              "falta", "faltam", "restam", "restante", "resta", "quanto", "quantas",
              "concluidas", "feitas", "pendentes", "acompanhamento"}
# Palavras que se referem ao objeto "plano" / "etapa".
_PLANO = {"plano", "planos", "cronograma", "roteiro"}
_ETAPA = {"etapa", "etapas", "passo", "passos", "fase", "fases", "item", "itens"}
# Pedido explícito de CONCLUIR/ARQUIVAR o plano inteiro.
_ARQUIVAR = {"arquivar", "arquive", "descartar", "descarte", "encerrar", "encerre",
             "abandonar", "abandone", "cancelar", "cancele"}

_NUM_ETAPA_RE = re.compile(
    r"(?:etapa|passo|fase|item|numero|n[.º°]?)\s*(\d{1,2})", re.IGNORECASE)
_NUM_ORDINAL = {"primeira": 1, "primeiro": 1, "segunda": 2, "segundo": 2,
                "terceira": 3, "terceiro": 3, "quarta": 4, "quarto": 4,
                "quinta": 5, "quinto": 5, "sexta": 6, "sexto": 6, "setima": 7,
                "setimo": 7, "oitava": 8, "oitavo": 8, "ultima": -1, "ultimo": -1}


def _palavras(texto: str) -> list:
    return re.findall(r"[a-z0-9]+", _sem_acento(texto or ""))


def _num_etapa(texto: str, palavras: list) -> int:
    """Extrai o número da etapa referida (1..N). -1 = 'última'. 0 = não identificado."""
    m = _NUM_ETAPA_RE.search(_sem_acento(texto or ""))
    if m:
        return int(m.group(1))
    for p in palavras:
        if p in _NUM_ORDINAL:
            return _NUM_ORDINAL[p]
    # um número isolado curto ("marque a 2 como feita")
    for p in palavras:
        if p.isdigit() and len(p) <= 2:
            return int(p)
    return 0


def detectar_acao_estudo(texto: str) -> dict:
    """Decide, de forma determinística, se `texto` é um turno de ACOMPANHAMENTO de
    plano (e qual). Devolve {"acao": ..., "etapa": n} ou {"acao": None}.

    Ações: 'concluir_etapa' | 'reabrir_etapa' | 'progresso' | 'arquivar'. Poucos
    sinais ortogonais, sem lista de frases. Só faz sentido quando há plano ativo
    (quem chama garante isso)."""
    palavras = _palavras(texto)
    if not palavras:
        return {"acao": None}
    conj = set(palavras)
    fala_de_plano = bool(conj & _PLANO)
    fala_de_etapa = bool(conj & _ETAPA)
    etapa = _num_etapa(texto, palavras)

    # Arquivar/encerrar o plano inteiro.
    if (conj & _ARQUIVAR) and (fala_de_plano or not fala_de_etapa):
        return {"acao": "arquivar", "etapa": 0}
    # Reabrir uma etapa (verbo de reabertura + referência a etapa/nº).
    if (conj & _REABRIR) and (fala_de_etapa or etapa):
        if etapa or fala_de_etapa:
            return {"acao": "reabrir_etapa", "etapa": etapa}
    # Concluir uma etapa (verbo de conclusão + etapa/nº).
    if (conj & _CONCLUIR) and (fala_de_etapa or etapa):
        return {"acao": "concluir_etapa", "etapa": etapa}
    # Pergunta de progresso do plano.
    if (conj & _PROGRESSO) and (fala_de_plano or fala_de_etapa
                                or texto.strip().endswith("?")):
        return {"acao": "progresso", "etapa": 0}
    return {"acao": None}


def _mesmo_tema(a: str, b: str) -> bool:
    """True se dois temas de plano se referem ao mesmo assunto (contido um no outro
    após normalização). Ex.: 'Python' ≈ 'python 30 minutos topico'."""
    na, nb = _sem_acento(a or "").strip(), _sem_acento(b or "").strip()
    if not na or not nb:
        return False
    if na in ("o tema escolhido", "o tema") or nb in ("o tema escolhido", "o tema"):
        return False
    return na in nb or nb in na


def _novo_plan_id() -> str:
    return "plan-" + uuid.uuid4().hex[:12]


class StudyMemory:
    """Memória de estudo determinística de UMA conversa, apoiada na persistência.
    Reutilizável por qualquer camada futura (o 'embrião' da memória de estudo)."""

    def __init__(self, store, conversation_id: str) -> None:
        self.store = store
        self.conversation_id = conversation_id

    # -- leitura ----------------------------------------------------------
    def plano_ativo(self) -> dict:
        if not (self.store and self.conversation_id):
            return None
        return self.store.buscar_plano_ativo(self.conversation_id)

    # -- persistência do plano gerado pelo Core --------------------------
    def registrar_plano(self, resultado: dict, origem: str = "dashboard") -> dict:
        """Recebe o `resultado` de um `plano_estudos` do StudySpecialist e devolve o
        plano PERSISTIDO. Reusa o plano ativo se for do MESMO tema (preserva o
        progresso); senão cria um novo (arquivando o anterior da conversa)."""
        if not (self.store and self.conversation_id):
            return None
        tema = (resultado or {}).get("tema") or ""
        etapas = (resultado or {}).get("plano") or []
        ativo = self.plano_ativo()
        if ativo and _mesmo_tema(ativo.get("tema", ""), tema):
            return ativo   # continuação do mesmo plano — mantém o progresso
        cadencia = (resultado or {}).get("cadencia_sugerida", "")
        return self.store.criar_plano_estudo(
            _novo_plan_id(), self.conversation_id, tema=tema, etapas=etapas,
            cadencia=cadencia, origem=origem)

    # -- âncora de continuação a partir do plano ativo -------------------
    def texto_continuacao(self, texto: str) -> str:
        """Ancora uma continuação ("continue", "explique melhor", "e depois?") no
        TEMA do plano ativo — um foco estável, imune a turnos de acompanhamento no
        histórico. Determinístico: só acrescenta o tema; nunca reescreve o pedido.
        Se não houver tema (ou já estiver no texto), devolve o texto inalterado."""
        plano = self.plano_ativo()
        tema = (plano or {}).get("tema") or ""
        base = (texto or "").strip()
        if not tema or tema.lower() in ("o tema escolhido", "o tema"):
            return base
        if _sem_acento(tema) in _sem_acento(base):
            return base
        return f"{base} um plano de estudos de {tema}"

    # -- turno de acompanhamento (sem passar pelo Core) ------------------
    def responder(self, acao: dict, texto_original: str) -> Interacao:
        """Constrói a Interacao de um turno de acompanhamento, atualizando o plano.
        Só deve ser chamado quando há plano ativo (garantido por quem chama)."""
        plano = self.plano_ativo()
        nome = acao.get("acao")
        if nome == "concluir_etapa":
            return self._mexer_etapa(plano, acao.get("etapa", 0), True)
        if nome == "reabrir_etapa":
            return self._mexer_etapa(plano, acao.get("etapa", 0), False)
        if nome == "arquivar":
            atualizado = self.store.atualizar_status_plano(plano["plan_id"], "arquivado")
            return self._interacao("arquivar", atualizado,
                                   f"Plano de estudos de {atualizado.get('tema') or 'estudo'} "
                                   f"arquivado. Você pode iniciar um novo quando quiser.")
        # progresso (padrão)
        return self._interacao("progresso", plano, _render_progresso(plano))

    def _mexer_etapa(self, plano: dict, numero: int, concluida: bool) -> Interacao:
        etapas = plano.get("etapas", [])
        if numero == -1 and etapas:            # "última"
            numero = max(int(e.get("etapa", 0)) for e in etapas)
        numeros = {int(e.get("etapa", 0)) for e in etapas}
        if not numero or numero not in numeros:
            msg = (f"O plano tem {len(etapas)} etapas (1 a {len(etapas)}). "
                   f"Diga qual etapa marcar — ex.: 'concluí a etapa 2'.")
            return self._interacao("etapa_invalida", plano, msg, status_extra="etapa_inexistente")
        atualizado = self.store.atualizar_progresso_plano(plano["plan_id"], numero, concluida)
        verbo = "concluída" if concluida else "reaberta"
        msg = (f"Etapa {numero} {verbo}. " + _render_progresso(atualizado))
        acao = "concluir_etapa" if concluida else "reabrir_etapa"
        return self._interacao(acao, atualizado, msg)

    # -- montagem da Interacao -------------------------------------------
    def _interacao(self, acao: str, plano: dict, mensagem: str,
                   status_extra: str = None) -> Interacao:
        sol = Solicitacao(
            intencao="acompanhamento_estudo", contexto_autorizado={}, modulo="study",
            restricoes=[], nivel_risco="baixo", necessidade_aprovacao=False)
        resultado = {
            "tipo": "acompanhamento_estudo",
            "acao": acao,
            "depende_ia": False,
            "plano": _plano_publico(plano),
            "mensagem": mensagem,
        }
        resp = Resposta(
            id=sol.id, status="sucesso", confianca="alta", fontes=[],
            lacunas=[status_extra] if status_extra else [],
            resultado=resultado,
            proxima_acao_sugerida={"acao": "revisar_plano", "necessidade_aprovacao": False},
        )
        return Interacao(sol, resp)


# --- helpers de render (texto determinístico, sem IA) ----------------------
def _plano_publico(plano: dict) -> dict:
    """Projeção enxuta do plano para o resultado/Dashboard."""
    if not plano:
        return None
    return {
        "plan_id": plano.get("plan_id"),
        "tema": plano.get("tema"),
        "status": plano.get("status"),
        "cadencia": plano.get("cadencia"),
        "etapas": plano.get("etapas", []),
        "total_etapas": plano.get("total_etapas", len(plano.get("etapas", []))),
        "etapas_concluidas": plano.get("etapas_concluidas",
                                       sum(1 for e in plano.get("etapas", []) if e.get("concluida"))),
    }


def _render_progresso(plano: dict) -> str:
    """Resumo textual do progresso: 'Progresso: 1/4 etapas. Próxima: …'."""
    if not plano:
        return "Não há um plano de estudos ativo nesta conversa."
    etapas = plano.get("etapas", [])
    total = len(etapas)
    feitas = sum(1 for e in etapas if e.get("concluida"))
    tema = plano.get("tema") or "estudo"
    if plano.get("status") == "concluido" or (total and feitas == total):
        return f"Plano de {tema}: todas as {total} etapas concluídas. 🎯"
    proxima = next((e for e in etapas if not e.get("concluida")), None)
    prox_txt = (f" Próxima: etapa {proxima.get('etapa')} — {proxima.get('titulo')}."
                if proxima else "")
    return f"Plano de {tema}: {feitas}/{total} etapas concluídas.{prox_txt}"


def enriquecer_consulta(texto: str, plano: dict) -> str:
    """Combina contexto da conversa (tema do plano ativo) + a consulta de pesquisa,
    quando o tema ainda não aparece no texto. Determinístico e conservador — só
    acrescenta o tema; nunca reescreve o pedido. Usado para pesquisa web integrada."""
    base = (texto or "").strip()
    tema = (plano or {}).get("tema") or ""
    if not tema or tema.lower() in ("o tema escolhido", "o tema"):
        return base
    if _sem_acento(tema) in _sem_acento(base):
        return base
    return (base + " " + tema).strip()
