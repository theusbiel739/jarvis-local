"""Política conversacional determinística (Sprint 8.6 — fechamento).

FONTE ÚNICA da decisão por turno sobre resultados anteriores de vagas. Decide entre:

    REUSE | TRANSFORM | EXECUTE_TOOL | ASK_CLARIFICATION

usando SOMENTE: o texto do turno, o Artifact ativo (recuperado das `executions`), as
tecnologias de perfil já persistidas e sinais determinísticos reaproveitados do
`reference_resolver` (fonte única de sinais — não há segundo classificador).

A política NÃO: substitui `intent.py`, chama LLM, pesquisa a web, persiste, cria segunda
memória ou planner/DAG. Ela só CLASSIFICA o turno; quem constrói a resposta é o
`reference_resolver`, e quem executa a ferramenta (nova busca) é o Core.

Semântica:
  - EXECUTE_TOOL      → não reusar: atualização explícita ("atualize/refaça/mais recentes"),
    verbo de busca, ou turno que não é referência → o Core age (pode executar nova busca);
  - ASK_CLARIFICATION → referência sem conjunto ativo, deitico sem operação, ou comparação
    sem perfil suficiente → responde pedindo esclarecimento, sem adivinhar e sem busca;
  - TRANSFORM         → "1 de cada site" sobre o conjunto ativo;
  - REUSE             → projeção de links, ordinal, ou comparação determinística (com perfil).

Python 3.9 / stdlib. Sem dependência externa.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from . import reference_resolver as rr
from .conversation_memory import eh_continuacao
from .conversation_state import Artifact

REUSE = "REUSE"
TRANSFORM = "TRANSFORM"
EXECUTE_TOOL = "EXECUTE_TOOL"
ASK_CLARIFICATION = "ASK_CLARIFICATION"


@dataclass(frozen=True)
class PolicyDecision:
    """Decisão determinística de um turno. `op` nomeia a sub-operação; `alvo` carrega a
    posição quando `op == "ordinal"`; `motivo` é um código estável para explicabilidade."""

    acao: str
    op: str = ""
    alvo: Optional[int] = None
    motivo: str = ""


def decidir(texto: str, artifact: Optional[Artifact],
            perfil_tecnologias=None) -> PolicyDecision:
    pal = rr._palavras(texto)
    if not pal:
        return PolicyDecision(EXECUTE_TOOL, op="nenhum", motivo="texto_vazio")

    # 1) Atualização explícita ou verbo de busca → EXECUTE_TOOL (nova execução da ferramenta).
    #    Vence qualquer referência: "atualize essas vagas" NÃO é reuso.
    if rr._tem_atualizar(pal) or any(p in rr._VERBOS_BUSCA for p in pal):
        return PolicyDecision(EXECUTE_TOOL, op="atualizar", motivo="atualizacao_explicita")

    # 2) Detecção determinística de referência (sinais únicos do reference_resolver).
    tem_projecao = any(p in rr._PROJECAO for p in pal)
    ordinal = rr._ordinal(pal)
    tem_transform = rr._tem_transform_site(pal)
    tem_comparacao = any(p in rr._COMPARACAO for p in pal)
    tem_deitico = any(p in rr._DEITICOS for p in pal)
    if not (tem_projecao or ordinal is not None or tem_transform or tem_comparacao or tem_deitico):
        return PolicyDecision(EXECUTE_TOOL, op="nenhum", motivo="nao_referencia")

    # Anti-sequestro cross-domain: se o turno é uma CONTINUAÇÃO reconhecida do foco
    # conversacional atual (`conversation_memory.eh_continuacao` — ex.: "aprofunde esse tópico",
    # "quais assuntos vêm primeiro?"), ele pertence à memória conversacional 9.2/9.3, NÃO ao
    # reuso de vagas. Genéricos como "primeiro"/"esse" NÃO devem ser lidos como ordinal/deitico
    # de vaga. Reusa a FONTE ÚNICA de detecção de continuação (sem duplicar sinais).
    if eh_continuacao(texto):
        return PolicyDecision(EXECUTE_TOOL, op="nenhum", motivo="continuacao_conversacional")

    # 3) É referência ao conjunto. Sem conjunto ativo → clarificação (fail-closed).
    if artifact is None or len(artifact) == 0:
        return PolicyDecision(ASK_CLARIFICATION, op="sem_conjunto", motivo="sem_conjunto_ativo")

    # 4) Comparação: determinística se houver perfil; senão clarificação.
    if tem_comparacao:
        if perfil_tecnologias:
            return PolicyDecision(REUSE, op="comparacao", motivo="comparacao_deterministica")
        return PolicyDecision(ASK_CLARIFICATION, op="comparacao", motivo="perfil_insuficiente")

    # 5) Transformação, projeção, ordinal.
    if tem_transform:
        return PolicyDecision(TRANSFORM, op="por_site", motivo="transform_por_site")
    if tem_projecao:
        return PolicyDecision(REUSE, op="links", motivo="projecao_links")
    if ordinal is not None:
        return PolicyDecision(REUSE, op="ordinal", alvo=ordinal, motivo="ordinal")

    # 6) Deitico sem operação reconhecível → clarificação (não adivinha).
    return PolicyDecision(ASK_CLARIFICATION, op="deitico", motivo="deitico_sem_operacao")
