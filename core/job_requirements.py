"""Requisitos da vaga (Sprint 5.3, Fase B).

Estrutura separada do candidato: representa o que a VAGA pede, classificado em
obrigatórios, desejáveis e diferenciais. A extração é **determinística** (parse
por seções/linhas do texto da vaga) — não depende da IA. Tecnologias da vaga
NUNCA viram competências do candidato (isso é responsabilidade do MatchAnalysis,
e sempre exige evidência no inventário).

Somente biblioteca padrão.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .candidate_facts import _sem_acento, detectar_tecnologias, normalizar_tech

# Cabeçalhos que introduzem cada classe de requisito.
_MARCA_OBRIG = ("requisito", "requisitos", "obrigatorio", "obrigatorios", "exigencia",
                "exigencias", "necessario", "qualificacoes", "o que buscamos",
                "voce precisa", "pre-requisitos", "pré-requisitos")
_MARCA_DESEJ = ("desejavel", "desejaveis", "desejável", "desejáveis", "sera um diferencial",
                "nice to have", "bonus", "bônus", "valorizamos")
_MARCA_DIFER = ("diferencial", "diferenciais", "plus")
_MARCA_RESP = ("responsabilidade", "responsabilidades", "atividades", "voce vai fazer",
               "o que voce vai fazer", "sobre a vaga", "atribuicoes")
# Cabeçalhos de seções que NÃO são requisito nem responsabilidade (introdução,
# benefícios, processo seletivo, cultura). Em vagas longas o conteúdo dessas
# seções não pode contar como requisito — senão dilui a aderência (bug 5.3.2-b).
_MARCA_IGNORAR = ("informacoes adicionais", "informacao adicional", "beneficios",
                  "beneficio", "o que oferecemos", "nossos beneficios", "vantagens",
                  "sobre a empresa", "sobre nos", "sobre a magalu", "quem somos",
                  "nossa cultura", "cultura", "nosso time", "sobre o time",
                  "processo seletivo", "etapas do processo", "etapas", "como sera",
                  "local de trabalho", "modelo de trabalho", "modalidade",
                  "diversidade", "diversidade e inclusao", "venha ser", "vem ser",
                  "faixa salarial", "remuneracao", "horario")

# Cabeçalhos de requisito adicionais comuns em vagas reais (além de "Requisitos").
_MARCA_OBRIG_EXTRA = ("o que esperamos", "o que esperamos de voce", "o que buscamos em voce",
                      "habilidades tecnicas", "conhecimentos necessarios",
                      "conhecimentos tecnicos", "para se dar bem", "para voce se destacar",
                      "voce tem", "voce possui")

# Palavras comportamentais (para tipar o requisito).
_COMPORTAMENTAL = ("comunicacao", "trabalho em equipe", "proatividade", "lideranca",
                   "organizacao", "colaboracao", "autonomia", "resiliencia",
                   "flexibilidade", "adaptabilidade", "aprendizado", "relacionamento")


# Marcadores de paginação inseridos pelo DocumentReader ("[Página N]", "[Parte N]").
# NUNCA podem ser confundidos com cargo/título nem virar requisito (Bloqueador 4).
_MARCADOR_PAGINA = re.compile(
    r'^\[\s*(?:parte|p[áa]gina|pagina|page|part)\s+\d+\s*\]$', re.IGNORECASE)


def _eh_marcador_pagina(linha: str) -> bool:
    return bool(_MARCADOR_PAGINA.match((linha or "").strip()))


@dataclass(frozen=True)
class Requisito:
    texto: str
    tecnologia: str = ""          # tecnologia canônica, se houver
    tipo: str = "tecnico"         # tecnico | comportamental


@dataclass(frozen=True)
class JobRequirements:
    cargo: str
    obrigatorios: tuple
    desejaveis: tuple
    diferenciais: tuple
    tecnologias_vaga: tuple
    responsabilidades: tuple
    fonte: str = "vaga"

    def to_dict(self) -> dict:
        return {
            "cargo": self.cargo,
            "obrigatorios": [vars(r) for r in self.obrigatorios],
            "desejaveis": [vars(r) for r in self.desejaveis],
            "diferenciais": [vars(r) for r in self.diferenciais],
            "tecnologias_vaga": list(self.tecnologias_vaga),
            "responsabilidades": list(self.responsabilidades),
            "fonte": self.fonte,
        }

    def todos(self) -> list:
        return list(self.obrigatorios) + list(self.desejaveis) + list(self.diferenciais)


def _classe_de_cabecalho(linha: str):
    n = _sem_acento(linha).strip(" :#*-").strip()
    # match por conteúdo do cabeçalho (curto)
    if len(n) > 60:
        return None
    for termo in _MARCA_DESEJ:
        if _sem_acento(termo) in n:
            return "desejaveis"
    for termo in _MARCA_DIFER:
        if _sem_acento(termo) in n:
            return "diferenciais"
    for termo in _MARCA_OBRIG:
        if _sem_acento(termo) in n:
            return "obrigatorios"
    for termo in _MARCA_OBRIG_EXTRA:
        if _sem_acento(termo) in n:
            return "obrigatorios"
    for termo in _MARCA_RESP:
        if _sem_acento(termo) in n:
            return "responsabilidades"
    for termo in _MARCA_IGNORAR:
        if _sem_acento(termo) in n:
            return "ignorar"
    return None


def _tipo_requisito(texto: str) -> str:
    n = _sem_acento(texto)
    if any(c in n for c in _COMPORTAMENTAL):
        return "comportamental"
    return "tecnico"


def _mk_requisito(texto: str) -> Requisito:
    texto = texto.strip(" -–—•*·.")
    techs = detectar_tecnologias(texto)
    return Requisito(texto=texto, tecnologia=techs[0] if techs else "",
                     tipo=_tipo_requisito(texto))


def _cargo_de(texto: str) -> str:
    """Título/cargo da vaga. Ignora marcadores de paginação; nunca os retorna como
    cargo. Se não houver título determinável, devolve "" (o chamador usa uma
    expressão neutra). Nunca inventa cargo (Bloqueador 4)."""
    for ln in texto.splitlines():
        s = ln.strip(" #*-")
        if not s or _eh_marcador_pagina(s):
            continue
        m = re.match(r'(?i)^(vaga|cargo|posicao|posição|título|titulo)\s*[:\-]\s*(.+)$', s)
        if m:
            cand = m.group(2).strip()[:80]
            return "" if _eh_marcador_pagina(cand) else cand
        # Fallback: 1ª linha não vazia como título — MAS só se não for um cabeçalho
        # de seção (Requisitos:, Responsabilidades:, ...) nem terminar com ':'.
        # Sem título explícito determinável → "" (o chamador usa "esta oportunidade").
        if _classe_de_cabecalho(s) is not None or s.endswith(":"):
            return ""
        return s[:80]
    return ""


def extrair_requisitos(vaga_texto: str) -> JobRequirements:
    """Extrai `JobRequirements` do texto da vaga, de forma determinística."""
    texto = vaga_texto or ""
    cargo = _cargo_de(texto)
    baldes = {"obrigatorios": [], "desejaveis": [], "diferenciais": [],
              "responsabilidades": [], "ignorar": []}
    # Padrão = "ignorar": o texto antes do primeiro cabeçalho reconhecido é
    # introdução/descrição da empresa, não requisito. As tecnologias eventualmente
    # citadas aí continuam contando via `tecnologias_vaga` (detectadas no texto
    # inteiro), então nenhuma competência real é perdida — apenas a prosa deixa de
    # inflar a aderência (correção 5.3.2 do parser de vagas longas).
    atual = "ignorar"
    viu_cabecalho = False
    _CARGO_RE = re.compile(r'(?i)^(vaga|cargo|posicao|posição|título|titulo)\s*[:\-]')
    for linha in texto.splitlines():
        s = linha.strip()
        if not s or _eh_marcador_pagina(s):   # marcador de paginação nunca é requisito
            continue
        # A linha de cargo/título não é um requisito.
        if _CARGO_RE.match(s) or (not viu_cabecalho and not baldes["obrigatorios"] and s == cargo):
            continue
        classe = _classe_de_cabecalho(s)
        # Cabeçalho puro (linha curta, termina em ':' ou é Markdown/curta).
        eh_cabecalho = classe is not None and (
            s.endswith(":") or s.startswith("#") or len(s) <= 45 or ":" not in s)
        if eh_cabecalho:
            atual = classe
            viu_cabecalho = True
            # conteúdo inline após ':'
            resto = s.split(":", 1)[1].strip() if ":" in s else ""
            if resto:
                baldes[atual].append(resto)
            continue
        baldes[atual].append(s)

    # Vaga em PROSA, sem nenhum cabeçalho de seção reconhecido: o corpo não é
    # introdução institucional — é a descrição da vaga. Passa para responsabilidades
    # (contexto) em vez de "ignorar", para não perder o sinal (redes, tickets, SLA,
    # local/escala…). Vagas COM cabeçalho seguem inalteradas (Sprint 11, item 2 QA).
    if not viu_cabecalho and baldes["ignorar"]:
        baldes["responsabilidades"].extend(baldes["ignorar"])
        baldes["ignorar"] = []

    def _requisitos(chave):
        vistos, out = set(), []
        for item in baldes[chave]:
            for parte in re.split(r'\s*[;•]\s*', item):
                parte = parte.strip(" -–—•*·.")
                k = _sem_acento(parte)
                if parte and k not in vistos and len(parte) >= 3:
                    vistos.add(k)
                    out.append(_mk_requisito(parte))
        return tuple(out)

    obrig = _requisitos("obrigatorios")
    desej = _requisitos("desejaveis")
    difer = _requisitos("diferenciais")
    resp = tuple(dict.fromkeys(r.strip(" -–—•*·.") for r in baldes["responsabilidades"] if r.strip()))

    # Tecnologias da vaga: detectadas em todos os requisitos + responsabilidades.
    corpo = " ".join([r.texto for r in obrig + desej + difer] + list(resp) + [texto])
    tecnologias_vaga = tuple(detectar_tecnologias(corpo))

    return JobRequirements(
        cargo=cargo, obrigatorios=obrig, desejaveis=desej, diferenciais=difer,
        tecnologias_vaga=tecnologias_vaga, responsabilidades=resp, fonte="vaga",
    )
