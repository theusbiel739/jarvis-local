"""Contrato canônico de CONVERSATION MODE (evolução pós-Sprint 11).

Separa DOMÍNIO/CONTEXTO da conversa (persistente, escolhido pelo usuário) da
INTENÇÃO/CAPACIDADE de cada mensagem. O modo tem PRECEDÊNCIA sobre palavras
ambíguas: em `career`, "pesquise vagas" usa pesquisa web como CAPACIDADE mas o
domínio continua career; em `research`, "primeiro emprego dele?" NÃO migra para
career. Ponto único de verdade — nada de strings soltas pelo código.

Somente biblioteca padrão.
"""
from __future__ import annotations

# Valores válidos (conjunto FECHADO). `automatic` é o default e o comportamento atual.
MODES = ("automatic", "research", "study", "career", "documents", "general")
MODE_DEFAULT = "automatic"

# Rótulo + emoji canônicos (DEC-069) — os mesmos do seletor do dashboard. `general` não é
# oferecido para nova escolha (conversa livre não existe); só aparece em conversa antiga.
MODE_LABELS = {
    "automatic": "✨ Automático (escolhe pela mensagem)",
    "research": "🌐 Pesquisa",
    "study": "🎓 Estudos",
    "career": "💼 Vagas & Carreira",
    "documents": "📚 Documentos (leitura local)",
    "general": "💬 Geral",
}

# Domínio → especialista/capability do Core. `automatic` não trava (usa o classifier);
# `general` é conversa livre (resposta geral, sem reclassificação agressiva). `documents`
# usa o especialista de estudo com o contexto documental (RAG/MKB) já existente — sem
# criar uma segunda arquitetura de especialistas.
MODE_TO_MODULE = {
    "research": "research",
    "study": "study",
    "career": "career",
    "documents": "study",
}


# CAPACIDADES permitidas DENTRO de cada domínio: o modo trava o DOMÍNIO, mas admite
# capabilities internas escolhidas pela intenção da mensagem. Ex.: em `career`, buscar
# vagas usa o Job Hunter (busca web real de vagas) sem sair do domínio Career.
MODE_CAPS = {
    "research": {"research"},
    "study": {"study"},
    "career": {"career", "job_hunter"},
    "documents": {"study"},
}


def capabilities_do_modo(mode) -> set:
    """Módulos/capabilities que o modo admite. Vazio quando o modo não trava (automatic/general)."""
    m = normalizar(mode)
    prim = MODE_TO_MODULE.get(m)
    return set(MODE_CAPS.get(m, {prim} if prim else set()))


def normalizar(mode) -> str:
    """Normaliza um valor de modo → um MODE válido. Fail-closed: entrada ausente,
    None, inválida ou de tipo errado cai para o default seguro `automatic`."""
    if not isinstance(mode, str):
        return MODE_DEFAULT
    m = mode.strip().lower()
    return m if m in MODES else MODE_DEFAULT


def valido(mode) -> bool:
    """True se `mode` é exatamente um MODE válido (para validação de API — 400 se não)."""
    return isinstance(mode, str) and mode.strip().lower() in MODES


def modulo_do_modo(mode) -> str:
    """Módulo/especialista que o modo trava, ou "" quando o modo NÃO trava o domínio
    (`automatic` → classifier; `general` → resposta geral)."""
    return MODE_TO_MODULE.get(normalizar(mode), "")
