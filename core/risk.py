"""Avaliação de risco e necessidade de aprovação.

Regras derivadas de CORE_CONTRACT.md ("Regras de aprovação") e DEC-006.
Componente TROCÁVEL: o Core depende apenas do protocolo `RiskAssessor`.
Nesta fase a heurística é por palavras-chave; pode evoluir sem tocar no Core.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Protocol
import re
import unicodedata


@dataclass
class RiskResult:
    nivel_risco: str            # "baixo" | "medio" | "alto"
    necessidade_aprovacao: bool
    motivos: list = field(default_factory=list)


class RiskAssessor(Protocol):
    def avaliar(self, texto: str, modulo: Optional[str]) -> RiskResult: ...


def _normalizar(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _contem(termo: str, norm: str) -> bool:
    """Casa `termo` no INÍCIO de uma palavra (fronteira \\b), não como substring solta.
    Evita falsos positivos como 'pagar' dentro de 'apagar' — sem perder radicais/inflexões
    ('submet'→'submeta', 'apag'→'apague'), que são sempre prefixos de palavra."""
    return re.search(r"\b" + re.escape(termo), norm) is not None


# Termo -> motivo, alinhado aos gatilhos de aprovação do contrato. Ações inerentemente
# side-effect (enviam/publicam/geram custo): o simples pedido já é a intenção de executar.
_ALTO_RISCO = {
    "enviar": "envia conteudo a terceiros",
    "mandar": "envia conteudo a terceiros",
    "publicar": "cria publicacao",
    "postar": "cria publicacao",
    "envie": "envia conteudo a terceiros",
    "candidatar": "cria candidatura",
    "candidate-se": "cria candidatura",
    "candidate se": "cria candidatura",
    # "aplicar" só no contexto de vaga (evita casar com "aplicar um conceito").
    "aplicar para": "envia candidatura para vaga",
    "aplicar a vaga": "envia candidatura para vaga",
    "aplicar na vaga": "envia candidatura para vaga",
    "aplicar pra vaga": "envia candidatura para vaga",
    # radical cobre submeter / submeta / submeto / submetido.
    "submet": "submete candidatura",
    "comprar": "gera custo",
    "pagar": "gera custo",
    "assinar": "gera custo",
    "agendar": "cria compromisso externo",
    "atualizar a mkb": "altera conhecimento oficial",
    "alterar a mkb": "altera conhecimento oficial",
}

# Alteração DESTRUTIVA de dados. Radicais cobrem infinitivo E imperativo (exclu →
# excluir/exclua/excluído; apag → apagar/apague; delet → deletar/delete; remov →
# remover/remova/removido). Ao contrário das ações acima, mencionar/estudar/perguntar
# sobre excluir NÃO é executar: só viram ALTO RISCO quando há INTENÇÃO EXECUTÁVEL
# (comando real). Corrige o falso positivo de governança em questões acadêmicas.
_DESTRUTIVO_RADICAIS = {
    "exclu": "remove dados", "apag": "remove dados",
    "delet": "remove dados", "remov": "remove dados",
}

# Distinção-chave (governança): uma ação destrutiva só exige Approval Gate quando é uma
# SOLICITAÇÃO DIRIGIDA AO JARVIS para executá-la — não quando é mencionada, explicada ou
# perguntada de forma hipotética/impessoal/terceira. NÃO é "pergunta vs imperativo": um
# pedido educado em forma de pergunta ("Pode excluir o registro 42?") É executável.
#
# MENÇÃO / explicação / hipótese / risco — nunca é execução (já normalizado, sem acento).
_MENCAO_CUES = (
    "explique", "explica", "explicar", "explicando", "como ", "o que e",
    "o que acontece", "o que sao", "por que", "porque", "por quê", "diferenca",
    "diferencie", "conceito", "exemplo", "significa", "para que serve", "defina",
    "descreva", "suponha", "imagine", "hipotet", "se eu ", "caso eu ", "e se ",
    "risco", "quais os cuidados", "considere", "serve para",
)
# Formas IMPERATIVAS destrutivas (2ª pessoa/comando). Radicais destrutivos no infinitivo
# ("excluir") NÃO entram aqui — infinitivo costuma ser menção/explicação.
_IMPERATIVOS_DESTRUTIVOS = frozenset((
    "exclua", "exclui", "apague", "apaga", "delete", "deleta", "remova", "remove",
))
# Pedido dirigido a você (2ª pessoa) / cortesia / delegação explícita.
_PEDIDO_CUES = ("voce", "vc", "por favor", "para mim", "pra mim",
                "quero que", "preciso que", "gostaria que", "manda ", "faca ")
_SEGUNDA_TOK = frozenset(("voce", "vc", "voces"))
# Modais no INÍCIO da frase ("Pode excluir…?") → pedido dirigido (sujeito 'você' implícito).
_MODAIS_INICIAIS = frozenset((
    "pode", "podes", "poderia", "poderias", "consegue", "conseguiria", "podera",
))
# Modais que, precedidos por um SUJEITO de 3ª pessoa ("um administrador pode excluir"),
# indicam CAPACIDADE de terceiro — menção, não pedido ao Jarvis.
_MODAIS_TERCEIRO = frozenset((
    "pode", "podem", "poderia", "poderiam", "consegue", "conseguem", "conseguiria",
))
# Fronteiras de cláusula/frase — a intenção é avaliada POR CLÁUSULA, para não perder o
# pedido destrutivo numa frase composta ("Agora esqueça X. Pode excluir o registro 42?").
_SENT_SPLIT = re.compile(r"[.!?;\n]+")

# Ações que produzem artefato/alteração local, porém reversível.
_MEDIO_RISCO = {
    "gerar": "produz artefato",
    "criar": "produz artefato",
    "modificar": "modifica dados locais",
    "editar": "modifica dados locais",
    "salvar": "grava dados locais",
}


class KeywordRiskAssessor:
    def avaliar(self, texto: str, modulo: Optional[str] = None) -> RiskResult:
        # Fonte única da regra de aprovação: core/policy.exige_aprovacao (Sprint 3). Antes o
        # MÉDIO não bloqueava; agora médio E alto exigem aprovação (critério de aceite 2).
        from .policy import exige_aprovacao
        norm = _normalizar(texto)

        motivos = [m for termo, m in _ALTO_RISCO.items() if _contem(termo, norm)]
        # Verbos destrutivos só contam como ALTO quando há intenção executável (comando),
        # não em menção/pergunta/estudo — evita disparar aprovação em questões acadêmicas.
        if self._intencao_executavel(norm):
            motivos += [m for rad, m in _DESTRUTIVO_RADICAIS.items() if _contem(rad, norm)]
        if motivos:
            nivel = "alto"
        elif [m for termo, m in _MEDIO_RISCO.items() if _contem(termo, norm)]:
            nivel, motivos = "medio", [m for termo, m in _MEDIO_RISCO.items() if _contem(termo, norm)]
        else:
            nivel, motivos = "baixo", []
        return RiskResult(nivel, exige_aprovacao(nivel), sorted(set(motivos)))

    @staticmethod
    def _intencao_executavel(norm: str) -> bool:
        """True quando ALGUMA cláusula pede ao Jarvis executar uma ação destrutiva
        (imperativo, pedido a 'você'/cortesia, ou modal iniciando a cláusula: 'Pode
        excluir…?') e NÃO é menção/explicação/hipótese/capacidade de terceiro. Avalia
        POR CLÁUSULA para não perder o pedido em frase composta ('Agora esqueça X. Pode
        excluir o registro 42?'). Fail-safe: na dúvida, o pedido dirigido vence (gate)."""
        for clausula in _SENT_SPLIT.split(norm):
            c = clausula.strip()
            if not c or not any(_contem(rad, c) for rad in _DESTRUTIVO_RADICAIS):
                continue                      # cláusula sem verbo destrutivo → ignora
            if (KeywordRiskAssessor._eh_solicitacao_dirigida(c)
                    and not KeywordRiskAssessor._eh_mencao(c)):
                return True
        return False

    @staticmethod
    def _eh_mencao(norm: str) -> bool:
        """Menção/explicação/hipótese/risco, ou CAPACIDADE de terceiro ('um administrador
        pode excluir') — nunca é execução dirigida ao Jarvis."""
        if any(cue in norm for cue in _MENCAO_CUES):
            return True
        return KeywordRiskAssessor._capacidade_de_terceiro(norm)

    @staticmethod
    def _eh_solicitacao_dirigida(norm: str) -> bool:
        """True quando a destruição é pedida ao assistente: verbo no imperativo, 2ª pessoa/
        cortesia/delegação, ou modal iniciando a frase ('Pode apagar…?')."""
        toks = norm.split()
        if any(t in _IMPERATIVOS_DESTRUTIVOS for t in toks):
            return True
        if any(cue in norm for cue in _PEDIDO_CUES):
            return True
        return bool(toks) and toks[0] in _MODAIS_INICIAIS

    @staticmethod
    def _capacidade_de_terceiro(norm: str) -> bool:
        """True quando um modal ('pode'/'consegue') é regido por um SUJEITO de 3ª pessoa
        ('um administrador pode excluir'), e não por 'você' ou pelo início da frase."""
        toks = norm.split()
        for i, t in enumerate(toks):
            if t in _MODAIS_TERCEIRO:
                if i == 0 or toks[i - 1] in _SEGUNDA_TOK:
                    return False          # início da frase ou 'você pode' → dirigido
                return True               # sujeito de 3ª pessoa antes do modal
        return False
