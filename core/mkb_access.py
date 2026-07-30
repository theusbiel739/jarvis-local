"""MKB Access — leitura e busca simples na MKB (Sprint 3.3).

Somente leitura de arquivos `.md` dentro de uma pasta base (ex.: 02_MKB).
Busca por palavra-chave (sem diferenciar maiúsculas/minúsculas) e devolve os
trechos mais relevantes, com resultado estruturado. Nenhum arquivo é alterado.

Fora de escopo (não implementado aqui): edição, embeddings, banco vetorial,
indexação persistente, IA de busca, sincronização e leitura de PDF/DOCX/planilhas.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

_MAX_TRECHO = 200


@dataclass
class Trecho:
    arquivo: str   # caminho relativo dentro da MKB
    termo: str
    trecho: str

    def to_dict(self) -> dict:
        return {"arquivo": self.arquivo, "termo": self.termo, "trecho": self.trecho}


@dataclass
class ResultadoBuscaMKB:
    status: str          # "sucesso" | "erro"
    termo: str
    trechos: list        # list[Trecho]
    lacunas: list

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "termo": self.termo,
            "trechos": [t.to_dict() for t in self.trechos],
            "lacunas": self.lacunas,
        }


class MKBAccess:
    def __init__(self, base_dir: str = "02_MKB") -> None:
        self.base = Path(base_dir).resolve()

    def buscar(self, termo: str, max_resultados: int = 5) -> ResultadoBuscaMKB:
        alvo = (termo or "").strip()
        if not alvo:
            return ResultadoBuscaMKB("erro", termo, [], ["termo_vazio"])
        if not self.base.exists() or not self.base.is_dir():
            return ResultadoBuscaMKB("erro", alvo, [], ["mkb_inexistente"])

        arquivos = [p for p in sorted(self.base.rglob("*.md")) if p.is_file()]
        if not arquivos:
            return ResultadoBuscaMKB("erro", alvo, [], ["mkb_vazia"])

        alvo_low = alvo.lower()
        candidatos = []  # (ocorrencias, Trecho)
        for p in arquivos:
            # Confinamento: ignora qualquer caminho que escape da base (ex.: symlink).
            try:
                rel = p.resolve().relative_to(self.base)
            except ValueError:
                continue
            try:
                texto = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            ocorrencias = texto.lower().count(alvo_low)
            if ocorrencias == 0:
                continue
            candidatos.append((ocorrencias, Trecho(str(rel), alvo, self._extrair_trecho(texto, alvo_low))))

        if not candidatos:
            return ResultadoBuscaMKB("sucesso", alvo, [], ["nenhum_resultado"])

        # Mais relevantes primeiro (mais ocorrências); limita a quantidade.
        candidatos.sort(key=lambda c: c[0], reverse=True)
        trechos = [t for _, t in candidatos[:max_resultados]]
        return ResultadoBuscaMKB("sucesso", alvo, trechos, [])

    @staticmethod
    def _extrair_trecho(texto: str, alvo_low: str) -> str:
        for linha in texto.splitlines():
            if alvo_low in linha.lower():
                s = linha.strip()
                return s if len(s) <= _MAX_TRECHO else s[:_MAX_TRECHO] + "…"
        return ""
