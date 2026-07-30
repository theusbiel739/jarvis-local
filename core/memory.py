"""Provedores de contexto para o Core.

O Core depende apenas do protocolo `ContextProvider`. `MemoryStub` devolve
contexto vazio (usado em testes e como fallback). `MKBContextProvider`
(Sprint 3.4) consulta a MKB por palavras-chave do pedido, apenas leitura,
reutilizando o `MKBAccess`. Sem embeddings, busca semântica, cache ou índice.
"""
from __future__ import annotations

import re
from typing import Optional, Protocol

from .mkb_access import MKBAccess


class ContextProvider(Protocol):
    def contexto_para(self, intencao: str, modulo: Optional[str], texto: str) -> dict: ...
    def fontes_consultadas(self) -> list: ...


class MemoryStub:
    """Não consulta a MKB. Retorna contexto vazio e nenhuma fonte."""

    def contexto_para(self, intencao: str, modulo: Optional[str], texto: str = "") -> dict:
        return {}

    def fontes_consultadas(self) -> list:
        return []


# Palavras curtas/genéricas que não ajudam na busca.
_STOP = {
    "para", "como", "sobre", "uma", "que", "com", "dos", "das", "por", "meu",
    "minha", "este", "esse", "isso", "qual", "quais", "favor", "quero", "preciso",
    "mais", "sua", "seu", "num", "numa", "pelo", "pela", "the", "and",
}


def _palavras_chave(texto: str, limite: int = 5) -> list:
    palavras = re.findall(r"\w+", (texto or "").lower(), re.UNICODE)
    chaves = []
    for w in palavras:
        if len(w) >= 4 and w not in _STOP and w not in chaves:
            chaves.append(w)
    return chaves[:limite]


class MKBContextProvider:
    """Fornece contexto ao Core buscando trechos na MKB (somente leitura)."""

    def __init__(self, mkb: Optional[MKBAccess] = None, max_trechos: int = 5) -> None:
        self.mkb = mkb or MKBAccess()
        self.max_trechos = max_trechos

    def contexto_para(self, intencao: str, modulo: Optional[str], texto: str = "") -> dict:
        palavras = _palavras_chave(texto)
        if not palavras:
            return {}

        encontrados = []
        vistos = set()
        for termo in palavras:
            res = self.mkb.buscar(termo, max_resultados=self.max_trechos)
            # MKB ausente/vazia ou sem resultado => segue sem contexto, sem quebrar.
            if res.status != "sucesso":
                continue
            for t in res.trechos:
                chave = (t.arquivo, t.trecho)
                if chave in vistos:
                    continue
                vistos.add(chave)
                encontrados.append(t.to_dict())

        if not encontrados:
            return {}
        return {"contexto_disponivel": encontrados[: self.max_trechos]}

    def fontes_consultadas(self) -> list:
        return []
