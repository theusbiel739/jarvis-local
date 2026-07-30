"""Construção dos prompts do StudySpecialist (Sprints 2.6, 3.5 e 3.6).

Funções simples, uma por tarefa. Sem contexto nem histórico, retornam
exatamente a mesma string original (comportamento preservado). Podem anexar:
- um bloco de histórico recente da conversa (para continuações);
- um bloco de contexto da MKB.
Os dois podem aparecer juntos. Sem templates complexos, classes ou registry.
"""
from __future__ import annotations


def _montar(base: str, historico=None, contexto=None, documento=None) -> str:
    partes = [base]
    if documento:
        partes.append(
            "Conteúdo do documento (base principal para a tarefa; cada trecho "
            "vem marcado com [Página N] ou [Parte N]):\n" + documento
        )
    if historico:
        linhas = "\n".join(f"- {h}" for h in historico)
        partes.append(
            "Contexto recente da conversa (para entender continuações como "
            "'explique melhor' ou 'resuma novamente'):\n" + linhas
        )
    if contexto:
        linhas = "\n".join(f"- {t}" for t in contexto)
        partes.append(
            "Considere o seguinte contexto da base de conhecimento pessoal (MKB); "
            "use apenas o que for relevante e não invente fatos além dele:\n" + linhas
        )
    return "\n\n".join(partes)


def build_explanation_prompt(texto: str, contexto=None, historico=None, documento=None) -> str:
    base = "Explique de forma didática e objetiva, em português, o seguinte: " + (texto or "").strip()
    return _montar(base, historico, contexto, documento)


def build_summary_prompt(texto: str, contexto=None, historico=None, documento=None) -> str:
    base = "Resuma em português, de forma clara para estudo, o seguinte conteúdo: " + (texto or "").strip()
    return _montar(base, historico, contexto, documento)


def build_quiz_prompt(texto: str, contexto=None, historico=None, documento=None) -> str:
    base = "Crie um questionário de estudo em português, com perguntas e respostas, sobre: " + (texto or "").strip()
    return _montar(base, historico, contexto, documento)


def build_research_prompt(consulta: str, fontes, contexto=None, historico=None) -> str:
    base = (
        "Você é um pesquisador. Responda em português sobre: "
        + (consulta or "").strip()
        + "\n\nBaseie-se APENAS nas fontes abaixo. Produza: (1) um resumo objetivo; "
        "(2) uma comparação entre as fontes; (3) as divergências, se houver. "
        "Cite as fontes pelo domínio. Não invente informações nem fontes."
    )
    linhas = "\n".join(
        f"- [{f.get('dominio')}] {f.get('titulo')}: {f.get('trecho')} ({f.get('url')})"
        for f in (fontes or [])
    )
    base += "\n\nFontes:\n" + linhas
    return _montar(base, historico, contexto, None)


_CAREER_FOCO = {
    "entrevista": "Gere perguntas prováveis de entrevista (técnicas e comportamentais) com base na vaga/perfil.",
    "curriculo": "Analise o currículo: pontos fortes, lacunas e sugestões de melhoria.",
    "carreira": "Analise a vaga e o perfil de carreira, comparando com o currículo quando houver.",
}


def build_career_prompt(acao: str, texto: str, documento=None, contexto=None,
                        historico=None, pesquisa=None) -> str:
    base = (
        "Você é um consultor de carreira. " + _CAREER_FOCO.get(acao, _CAREER_FOCO["carreira"])
        + " Responda em português, de forma estruturada, cobrindo quando aplicável: "
        "resumo da vaga; requisitos principais; competências técnicas; competências "
        "comportamentais; aderência do currículo; pontos fortes; lacunas; sugestões de "
        "melhoria; perguntas de entrevista; plano de estudos. Baseie-se apenas nas "
        "informações fornecidas (texto, documento, MKB e pesquisa); não invente fatos nem "
        "experiências. Se faltar informação, diga o que falta.\n\nPedido do usuário: "
        + (texto or "").strip()
    )
    if documento:
        base += "\n\nDocumento fornecido:\n" + documento
    if pesquisa:
        base += "\n\nContexto de pesquisa web:\n" + pesquisa
    return _montar(base, historico, contexto, None)
