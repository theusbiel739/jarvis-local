"""Identificação de intenção (Fase 2: baseada em regras determinísticas).

Desenhado como componente TROCÁVEL: `JarvisCore` depende apenas do
protocolo `IntentClassifier`. Um classificador apoiado na IA local
(Ollama) poderá substituir `RuleBasedIntentClassifier` sem alterar o Core,
respeitando o princípio "IA decide" e a arquitetura modular.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Protocol
import re
import unicodedata


@dataclass
class IntentResult:
    categoria: str          # "geral" | "especialista" | "desconhecida"
    intencao: str           # descrição normalizada do que o usuário quer
    modulo: Optional[str]   # módulo alvo (None quando desconhecida)
    confianca: str          # "alta" | "media" | "baixa"
    termos: list = field(default_factory=list)


class IntentClassifier(Protocol):
    def classificar(self, texto: str) -> IntentResult: ...


def _normalizar(texto: str) -> str:
    """minúsculas + remoção de acentos, para casar palavras-chave de forma robusta."""
    texto = texto.lower().strip()
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


# Saudações / pedidos de ajuda tratados pelo próprio Core (conversa geral).
# Verificado APÓS os especialistas, para não capturar palavras comuns
# (ex.: "ajuda" em "me ajuda a montar um plano de estudo").
_SAUDACAO_EXATA = {
    "oi", "ola", "eai", "e ai", "menu", "ajuda", "help",
    "obrigado", "valeu", "bom dia", "boa tarde", "boa noite",
}
_SAUDACAO_PREFIXO = (
    "bom dia", "boa tarde", "boa noite", "o que voce faz",
    "o que voce pode", "quem e voce",
)
_SAUDACAO_TOKEN_INICIAL = {"oi", "ola", "eai"}


def _eh_saudacao(norm: str) -> bool:
    if norm in _SAUDACAO_EXATA:
        return True
    tokens = norm.split()
    if tokens and tokens[0] in _SAUDACAO_TOKEN_INICIAL and len(tokens) <= 3:
        return True
    return any(norm.startswith(p) for p in _SAUDACAO_PREFIXO)


# Conversa geral/contextual CLARA (não é saudação e não casou especialista): perguntas
# sobre o próprio assistente/contexto e pedidos amplos de ajuda. Só é consultado quando
# NENHUM especialista pontuou — então não afrouxa roteamento nem segurança; apenas evita a
# resposta robótica "reescreva mencionando o domínio..." para mensagens conversacionais.
# Casos genuinamente ambíguos (que não casam aqui) seguem em "desconhecida" (pede reformular).
_CONVERSA_GERAL_PREFIXO = (
    "o que voce sabe", "o que voce lembra", "o que voce conhece",
    "o que voce tem sobre mim", "o que sabe sobre mim", "o que lembra",
    "o que podemos fazer", "o que da pra fazer", "o que da para fazer",
    "o que tem pra hoje", "o que temos pra hoje", "o que tem para hoje",
    "me ajuda", "me ajude", "pode me ajudar", "voce pode me ajudar",
    "como voce pode me ajudar", "o que voce pode fazer por mim",
)


def _eh_conversa_geral(norm: str) -> bool:
    return any(norm.startswith(p) for p in _CONVERSA_GERAL_PREFIXO)

# Palavras-chave por especialista. Livres de acento (o input é normalizado).
_REGRAS = {
    # Explicações, questionários, resumos para estudo e planos vão para study.
    # "o que e " (explicação) pertence a study, não a research.
    "study": ["estud", "aprend", "revisa", "materia", "prova", "exercicio",
              "plano de estudo", "entender", "explic", "explique",
              "questionario", "quiz", "o que e ", "resumo da aula"],
    "research": ["pesquis", "investig", "fonte", "referencia", "artigo",
                 "compar", "novidade", "o que ha de novo", "estado da arte"],
    # career ANTES de job_hunter: enquanto o Job Hunter não está implementado,
    # análise de vaga/currículo/aderência/comparação vai para o CareerSpecialist.
    # Em empate, career vence job_hunter (ordem de inserção). Descoberta de vaga
    # ("achar/candidatar uma vaga") continua no job_hunter por ter mais termos.
    "career": ["carreira", "linkedin", "portfolio", "entrevista", "networking",
               "objetivo profissional", "salario", "promocao", "competencia",
               "aderencia", "plano de carreira", "recolocacao",
               "analis", "compar", "compatibilidade", "curriculo"],
    "job_hunter": ["vaga", "emprego", "candidat", "curriculo", "resume ",
                   "compatibilidade", "recrut", "processo seletivo",
                   "vagas", "ache vagas", "procure vagas", "encontre vagas",
                   "vagas de", "vagas para", "vagas em", "vagas remotas"],
    "document": ["pdf", "documento", "arquivo", "extrair", "converter",
                 "resumir documento", "ler o texto", "gerar documento"],
    "personal_organization": ["tarefa", "lembrete", "rotina", "organiz",
                              "prioridade", "agenda", "compromisso", "to-do",
                              "todo", "checklist"],
}

_INTENCAO_LABEL = {
    "study": "apoio a estudos",
    "research": "pesquisa e sintese",
    "job_hunter": "descoberta e analise de vagas",
    "career": "apoio de carreira",
    "document": "leitura ou producao de documentos",
    "personal_organization": "organizacao pessoal",
}


# Códigos de motivo do roteamento (explicabilidade — Sprint 8.2). Determinísticos, estáveis.
REASON_KEYWORD_MATCH = "keyword_match"              # casou palavra-chave de especialista
# Comando de pesquisa explícito no INÍCIO da mensagem (o verbo do usuário manda).
_COMANDO_PESQUISA_RE = re.compile(r"^\s*(?:pesquis\w*|busque|buscar|investig\w*)\b")
# ...exceto quando o alvo é claramente vaga/emprego (segue o roteamento normal).
_ALVO_VAGA_RE = re.compile(r"\b(?:vaga|vagas|emprego|empregos)\b")
REASON_GENERAL_CONVERSATION = "general_conversation"  # saudação/conversa geral (fallback)
REASON_NO_SPECIALIST_MATCH = "no_specialist_match"  # nenhuma regra suficiente (fallback)


class RuleBasedIntentClassifier:
    """Classificador determinístico por pontuação de palavras-chave."""

    def __init__(self, regras: Optional[dict] = None) -> None:
        self._regras = regras if regras is not None else _REGRAS

    def _avaliar(self, norm: str) -> dict:
        """Decisão + sinais brutos do roteamento (fonte única). Mesma lógica homologada;
        `classificar` e `pontuar` consomem daqui para não divergirem."""
        # 0) COMANDO EXPLÍCITO DE PESQUISA no início ("pesquise…", "pesquise e responda…",
        #    "busque…") força RESEARCH — mesmo que a QUESTÃO cite palavras de outro domínio
        #    ("Explique…", "analise…"). O verbo do usuário manda sobre o conteúdo citado.
        #    Não captura pedidos de vaga ("pesquise vagas") — esses seguem o placar normal.
        if _COMANDO_PESQUISA_RE.match(norm) and not _ALVO_VAGA_RE.search(norm):
            # Sinais = keywords REAIS de research presentes (mantém a coerência dos sinais).
            reais = [t.strip() for t in self._regras.get("research", ()) if t in norm]
            if not reais:
                reais = ["pesquis"]
            return {"categoria": "especialista",
                    "intencao": _INTENCAO_LABEL.get("research", "research"),
                    "modulo": "research", "confianca": "alta", "termos": reais,
                    "placar": {"research": reais}, "ordenado": [("research", reais)],
                    "reason_code": REASON_KEYWORD_MATCH}
        # 1) Especialistas primeiro: pontua cada módulo pelos termos presentes.
        placar = {}
        for modulo, termos in self._regras.items():
            achados = [t.strip() for t in termos if t in norm]
            if achados:
                placar[modulo] = achados

        # 2) Sem especialista? Pode ser conversa geral (saudação/ajuda/pergunta contextual).
        if not placar:
            if _eh_saudacao(norm) or _eh_conversa_geral(norm):
                return {"categoria": "geral", "intencao": "conversa_geral", "modulo": "core",
                        "confianca": "alta", "termos": [], "placar": placar, "ordenado": [],
                        "reason_code": REASON_GENERAL_CONVERSATION}
            return {"categoria": "desconhecida", "intencao": "intencao_nao_reconhecida",
                    "modulo": None, "confianca": "baixa", "termos": [], "placar": placar,
                    "ordenado": [], "reason_code": REASON_NO_SPECIALIST_MATCH}

        ordenado = sorted(placar.items(), key=lambda kv: len(kv[1]), reverse=True)
        melhor_mod, melhor_termos = ordenado[0]
        segundo = len(ordenado[1][1]) if len(ordenado) > 1 else 0

        # Confiança pela margem sobre o segundo colocado.
        margem = len(melhor_termos) - segundo
        if margem >= 2:
            confianca = "alta"
        elif margem == 1:
            confianca = "media"
        else:
            confianca = "baixa"  # empate técnico entre módulos

        return {"categoria": "especialista", "intencao": _INTENCAO_LABEL.get(melhor_mod, melhor_mod),
                "modulo": melhor_mod, "confianca": confianca, "termos": melhor_termos,
                "placar": placar, "ordenado": ordenado, "reason_code": REASON_KEYWORD_MATCH}

    def classificar(self, texto: str) -> IntentResult:
        a = self._avaliar(_normalizar(texto))
        return IntentResult(a["categoria"], a["intencao"], a["modulo"], a["confianca"], a["termos"])

    def pontuar(self, texto: str) -> dict:
        """Sinais brutos + decisão para EXPLICABILIDADE (Sprint 8.2). Read-only, determinístico,
        NÃO altera a decisão de `classificar` (ambos derivam de `_avaliar`)."""
        return self._avaliar(_normalizar(texto))
