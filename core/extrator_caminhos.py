"""Caminhos de documento citados no TEXTO (M1A.4 — correção do P1 de caminhos com espaço).

Candidatura, Estudos/Documentos, Carreira e o roteamento do JobHunter recebem o documento
dentro da frase ("... meu curriculo em <caminho> e considere ..."). O extrator legado
(`[^\\s"']+\\.(pdf|docx|txt|md)`) cortava no primeiro espaço — e no Jarvis.app a raiz de
uploads é `~/Library/Application Support/Jarvis/data/uploads`. Regras:

  - SOB a raiz autorizada (`raizes_documentos()`, escrita como no ambiente, como realpath ou
    como `~/…`), o caminho pode ter espaços e acentos: vai do prefixo da raiz até a PRIMEIRA
    extensão da allowlist do leitor seguida de fronteira, sem atravessar quebra de linha,
    aspas, o começo de outro caminho nem outra ocorrência da raiz. Sob a raiz sem extensão
    permitida, nada é extraído (nem pedaço);
  - FORA dela vale só o token legado SEM espaço, como antes — o DocumentReader o recusa com a
    mensagem honesta da M1A.4. Caminho externo com espaço nunca é montado aqui;
  - aqui só se lê o texto: o confinamento final (realpath + commonpath, `..`, symlink) segue
    no DocumentReader, que recebe o caminho extraído.
"""
from __future__ import annotations

import os
import re
from typing import Iterable, List, Optional, Tuple

from .document_reader import EXTENSOES_DOCUMENTO
from .raizes_locais import raizes_documentos

_EXTS = "|".join(sorted(e.lstrip(".") for e in EXTENSOES_DOCUMENTO))
# Token legado (sem espaço): o MESMO contrato de antes, para o que está fora das raízes.
_LEGADO = re.compile(r'([^\s"\']+\.(?:' + _EXTS + r'))', re.IGNORECASE)
# Fim de um caminho sob a raiz: extensão permitida seguida de fim, espaço, pontuação de
# fechamento ou ponto final de frase (`cv.pdf.` fecha; `cv.pdf.exe` não).
_FIM = re.compile(r"\.(?:" + _EXTS + r")(?=$|[\s,;:!?)\]}>»”’]|\.(?:$|\s))", re.IGNORECASE)
# O caminho não atravessa quebra de linha, aspas nem o começo de outro caminho.
_CORTE = re.compile(r"[\r\n\"'`«»“”‘’]| /| ~/")
_ANTES = frozenset(" \t\r\n\"'`([{<:=,;«“‘")      # o que pode vir antes de um caminho


def _grafias(raizes: Iterable[str]) -> List[Tuple[str, str]]:
    """(como a raiz pode aparecer no texto, base absoluta que ela representa), da grafia mais
    longa para a mais curta: no ambiente, realpath e `~/…` (raiz dentro da pasta pessoal)."""
    casa = os.path.expanduser("~").rstrip(os.sep)
    grafias = {}
    for raiz in raizes:
        for base in dict.fromkeys((os.path.abspath(raiz), os.path.realpath(raiz))):
            grafias.setdefault(base, base)
            if os.path.isabs(casa) and base.startswith(casa + os.sep):
                grafias.setdefault("~" + base[len(casa):], base)
    return sorted(grafias.items(), key=lambda g: -len(g[0]))


def _ocorrencias(texto: str, trecho: str):
    i = texto.find(trecho)
    while i != -1:
        yield i
        i = texto.find(trecho, i + 1)


def caminhos_no_texto(texto: str, raizes: Optional[Iterable[str]] = None) -> List[Tuple[int, int, str]]:
    """[(início, fim, caminho)] dos documentos citados, na ordem do texto. `raizes` None = as
    do ambiente, resolvidas a cada chamada (como no DocumentReader); raiz mal configurada →
    só o token legado (o leitor recusa com `raiz_invalida`)."""
    texto = texto if isinstance(texto, str) else ""
    if raizes is None:
        try:
            raizes = raizes_documentos()
        except ValueError:
            raizes = []
    grafias = _grafias(raizes)
    # onde a raiz COMEÇA um caminho (início do texto ou depois de espaço/aspas/pontuação);
    # `/var/…` dentro de `/private/var/…` é meio de token, não começo
    inicios = sorted({i for g, _b in grafias for i in _ocorrencias(texto, g + "/")
                      if i == 0 or texto[i - 1] in _ANTES})
    achados, ocupado = [], []
    for grafia, base in grafias:
        for inicio in _ocorrencias(texto, grafia + "/"):
            if inicio not in inicios or any(a <= inicio < b for a, b in ocupado):
                continue                      # meio de outro token, ou já coberto
            corpo = inicio + len(grafia) + 1
            corte = _CORTE.search(texto, corpo)
            limite = min([corte.start() if corte else len(texto)] + [i for i in inicios if i > inicio])
            fim = _FIM.search(texto, corpo, limite)
            if fim:
                achados.append((inicio, fim.end(), base + texto[inicio + len(grafia):fim.end()]))
                ocupado.append((inicio, fim.end()))
            else:
                ocupado.append((inicio, limite))   # sob a raiz sem extensão permitida: nada
    for m in _LEGADO.finditer(texto):
        if not any(a < m.end() and m.start() < b for a, b in ocupado):
            achados.append((m.start(), m.end(), m.group(1)))
    return sorted(achados)


def primeiro_caminho(texto: str, raizes: Optional[Iterable[str]] = None) -> Optional[str]:
    """O primeiro documento citado (um por pedido, como nos especialistas), ou None."""
    achados = caminhos_no_texto(texto, raizes)
    return achados[0][2] if achados else None


def remover_caminhos(texto: str, troca: str = " ", raizes: Optional[Iterable[str]] = None) -> str:
    """O texto sem os caminhos citados (cada um vira `troca`) — sem sobrar pedaço de caminho."""
    texto = texto if isinstance(texto, str) else ""
    partes, pos = [], 0
    for inicio, fim, _caminho in caminhos_no_texto(texto, raizes):
        partes.extend((texto[pos:inicio], troca))
        pos = fim
    partes.append(texto[pos:])
    return "".join(partes)
