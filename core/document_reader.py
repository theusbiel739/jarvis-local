"""Leitor de documentos de estudo (Sprint 4.2).

Mesma filosofia do PDFReader: extrai texto, permite montar um texto
paginado limitado e é resiliente (erro estruturado, nunca exceção).

Suporta .pdf (delegando ao PDFReader), .docx (stdlib: zipfile + xml),
.txt e .md. Preserva estrutura quando possível: DOCX por parágrafos,
TXT integral, Markdown com títulos. Detecta o tipo pela extensão.

Fora de escopo: OCR, XLSX, PPTX, imagens, edição, múltiplos documentos.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .pdf_reader import PDFReader


@dataclass
class Segmento:
    numero: int
    texto: str


@dataclass
class ResultadoDoc:
    status: str        # "sucesso" | "erro"
    caminho: str
    tipo: str          # "pdf" | "docx" | "txt" | "md" | extensão crua
    segmentos: list    # list[Segmento]
    lacunas: list

    @property
    def total(self) -> int:
        return len(self.segmentos)

    def texto_paginado(self, max_chars: int = 8000):
        """Concatena segmentos com marcador, limitando o tamanho.

        Retorna (texto, usadas, total, truncado). PDF usa [Página N];
        outros formatos usam [Parte N].
        """
        rotulo = "Página" if self.tipo == "pdf" else "Parte"
        partes, usados, usadas = [], 0, 0
        for seg in self.segmentos:
            marcador = f"[{rotulo} {seg.numero}]\n{seg.texto.strip()}"
            if usadas > 0 and usados + len(marcador) + 2 > max_chars:
                break
            partes.append(marcador)
            usados += len(marcador) + 2
            usadas += 1
        texto = "\n\n".join(partes)
        truncado = usadas < len(self.segmentos)
        if len(texto) > max_chars:
            texto = texto[:max_chars] + "…"
            truncado = True
        return texto, usadas, len(self.segmentos), truncado


class DocumentReader:
    _SUPORTADOS = {".pdf", ".docx", ".txt", ".md"}

    def __init__(self, pdf_reader=None) -> None:
        self.pdf_reader = pdf_reader or PDFReader()

    def ler(self, caminho: str) -> ResultadoDoc:
        p = Path(caminho)
        ext = p.suffix.lower()
        tipo = ext.lstrip(".") or "?"
        if ext not in self._SUPORTADOS:
            return ResultadoDoc("erro", str(caminho), tipo, [], ["tipo_nao_suportado"])
        if not p.exists() or not p.is_file():
            return ResultadoDoc("erro", str(caminho), tipo, [], ["documento_inexistente"])

        if ext == ".pdf":
            rp = self.pdf_reader.ler(caminho)  # reaproveita o PDFReader
            segs = [Segmento(pg.numero, pg.texto) for pg in rp.paginas]
            return ResultadoDoc(rp.status, str(caminho), "pdf", segs, rp.lacunas)

        try:
            texto = self._ler_docx(p) if ext == ".docx" else p.read_text(encoding="utf-8", errors="ignore")
        except Exception as e:  # zip inválido, xml malformado, etc.
            return ResultadoDoc("erro", str(caminho), tipo, [], ["documento_invalido", type(e).__name__])

        texto = (texto or "").strip()
        if not texto:
            return ResultadoDoc("erro", str(caminho), tipo, [], ["documento_sem_texto"])
        return ResultadoDoc("sucesso", str(caminho), tipo, [Segmento(1, texto)], [])

    @staticmethod
    def _ler_docx(p: Path) -> str:
        # DOCX é um zip; o texto está em word/document.xml, por parágrafos (w:p).
        import zipfile
        import xml.etree.ElementTree as ET
        W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        with zipfile.ZipFile(str(p)) as z:
            xml = z.read("word/document.xml")
        raiz = ET.fromstring(xml)
        paragrafos = []
        for par in raiz.iter(f"{W}p"):
            linha = "".join(t.text or "" for t in par.iter(f"{W}t")).strip()
            if linha:
                paragrafos.append(linha)
        return "\n".join(paragrafos)
