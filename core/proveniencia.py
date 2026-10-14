"""Proveniência das mensagens da conversa (DEC-081 — M1D.1).

A proveniência diz de onde veio o CONTEÚDO de uma mensagem, não só qual modelo escreveu o texto.
Ela é decidida ANTES do INSERT, por quem produziu a resposta, a partir de uma `Linhagem`
DECLARADA pelo caminho de código — nunca por análise do texto, por `request_id`, por `executions`
ou por heurística. Sem declaração (ou com erro na propagação) o resultado é `None`, gravado como
`NULL`: desconhecido, portanto inelegível para o histórico da cloud.

Precedência (DEC-081, seção 7) — o primeiro degrau que vale decide:

    usou fonte proibida            → derived_blocked
    senão, produzido pelo Claude   → claude
    senão, produzido pelo OpenAI   → openai_general
    senão, fluxo do sistema        → system_flow
    senão                          → local_plain   (só com a linhagem declarada COMPLETA)

`insumos` são as proveniências dos conteúdos da própria conversa usados como entrada (por exemplo,
a resposta anterior que o Study usou como contexto): eles entram na mesma precedência, de modo que
um texto local escrito a partir de uma resposta do Claude é `claude`, e um insumo desconhecido
(`None`) torna a linhagem não demonstrável.

Somente biblioteca padrão; sem I/O.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional, Tuple

# -- vocabulário fechado (DEC-081, seção 2; o CHECK do schema v13 usa esta mesma tupla) --------
USER_INPUT = "user_input"
LOCAL_PLAIN = "local_plain"
OPENAI_GENERAL = "openai_general"
CLAUDE = "claude"
DERIVED_BLOCKED = "derived_blocked"
SYSTEM_FLOW = "system_flow"
VOCABULARIO = (USER_INPUT, LOCAL_PLAIN, OPENAI_GENERAL, CLAUDE, DERIVED_BLOCKED, SYSTEM_FLOW)

# Respostas do assistant que podem entrar no histórico do OpenAI v1 (DEC-081, seção 5).
ELEGIVEIS_HISTORICO = frozenset({LOCAL_PLAIN, OPENAI_GENERAL})

# -- fontes proibidas (DEC-081, seção 3) ------------------------------------------------------------
FONTE_MEMORY_ENGINE = "memory_engine"
FONTE_PERFIL = "perfil"
FONTE_MKB = "mkb"
FONTE_FONTES_GRAFO = "fontes_grafo"
FONTE_ANEXO = "anexo"
FONTE_WEB = "web"
FONTE_DEVELOPER = "developer"
FONTE_FERRAMENTA = "ferramenta"
FONTE_ARQUIVO_LOCAL = "arquivo_local"
FONTE_CATALOGO_PROJETOS = "catalogo_projetos"
FONTES_PROIBIDAS = frozenset({
    FONTE_MEMORY_ENGINE, FONTE_PERFIL, FONTE_MKB, FONTE_FONTES_GRAFO, FONTE_ANEXO, FONTE_WEB,
    FONTE_DEVELOPER, FONTE_FERRAMENTA, FONTE_ARQUIVO_LOCAL, FONTE_CATALOGO_PROJETOS})

# -- produtores ---------------------------------------------------------------------------------------
PRODUTOR_LOCAL = "local"         # modelo local (Ollama)
PRODUTOR_CLAUDE = "claude"
PRODUTOR_OPENAI = "openai"
PRODUTOR_SISTEMA = "sistema"     # texto fixo ou de fluxo (aprovação, erro, aviso, clarificação)
PRODUTORES = (PRODUTOR_LOCAL, PRODUTOR_CLAUDE, PRODUTOR_OPENAI, PRODUTOR_SISTEMA)


@dataclass(frozen=True)
class Linhagem:
    """O que um caminho de código DECLARA sobre a resposta que produziu.

    `completa=True` afirma que `fontes` e `insumos` listam TUDO o que entrou no conteúdo; só assim
    uma resposta local pode ser `local_plain`. Nomes fora do vocabulário levantam `ValueError`
    (erro de programação, nunca um valor silencioso)."""

    produtor: str
    fontes: frozenset = frozenset()
    insumos: Tuple[Optional[str], ...] = ()
    completa: bool = False

    def __post_init__(self) -> None:
        if self.produtor not in PRODUTORES:
            raise ValueError("produtor desconhecido: %r" % (self.produtor,))
        object.__setattr__(self, "fontes", frozenset(self.fontes))
        desconhecidas = self.fontes - FONTES_PROIBIDAS
        if desconhecidas:
            raise ValueError("fonte desconhecida: %r" % sorted(desconhecidas))
        object.__setattr__(self, "insumos", tuple(self.insumos))
        for insumo in self.insumos:
            if insumo is not None and insumo not in VOCABULARIO:
                raise ValueError("insumo desconhecido: %r" % (insumo,))
        if not isinstance(self.completa, bool):
            raise ValueError("completa deve ser booleano")

    def com(self, fontes: Iterable[str] = (), insumos: Iterable[Optional[str]] = ()) -> "Linhagem":
        """Nova linhagem com fontes e insumos acrescentados (nunca remove nada)."""
        return Linhagem(self.produtor, self.fontes | frozenset(fontes),
                        self.insumos + tuple(insumos), self.completa)


def sistema(fontes: Iterable[str] = ()) -> Linhagem:
    """Mensagem de fluxo do sistema (texto fixo do Jarvis), linhagem completa."""
    return Linhagem(PRODUTOR_SISTEMA, frozenset(fontes), (), True)


def derivada(*fontes: str, produtor: str = PRODUTOR_LOCAL) -> Linhagem:
    """Resposta que usou ao menos uma fonte proibida (conhecida pelo caminho de código)."""
    return Linhagem(produtor, frozenset(fontes), (), False)


def decidir(linhagem: Optional[Linhagem]) -> Optional[str]:
    """A proveniência da resposta pela precedência da DEC-081; `None` = não demonstrável."""
    if not isinstance(linhagem, Linhagem):
        return None
    if linhagem.fontes & FONTES_PROIBIDAS or DERIVED_BLOCKED in linhagem.insumos:
        return DERIVED_BLOCKED
    if any(i is None for i in linhagem.insumos):
        return None                                  # entrada de origem desconhecida
    if linhagem.produtor == PRODUTOR_CLAUDE or CLAUDE in linhagem.insumos:
        return CLAUDE
    if linhagem.produtor == PRODUTOR_OPENAI or OPENAI_GENERAL in linhagem.insumos:
        return OPENAI_GENERAL
    if linhagem.produtor == PRODUTOR_SISTEMA or SYSTEM_FLOW in linhagem.insumos:
        return SYSTEM_FLOW
    if linhagem.produtor == PRODUTOR_LOCAL and linhagem.completa:
        return LOCAL_PLAIN
    return None


def decidir_seguro(linhagem, fontes_extras: Iterable[str] = ()) -> Optional[str]:
    """`decidir` com fontes conhecidas pelo chamador (por exemplo, o turno com anexos). Erro na
    propagação → `None`; fonte proibida conhecida vence mesmo sem linhagem declarada."""
    try:
        extras = frozenset(fontes_extras)
        if extras - FONTES_PROIBIDAS:
            return None
        if isinstance(linhagem, Linhagem):
            return decidir(linhagem.com(fontes=extras))
        return DERIVED_BLOCKED if extras else None
    except Exception:  # noqa: BLE001 — erro de propagação nunca vira proveniência inventada
        return None
