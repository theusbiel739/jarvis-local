"""Leitor de PDF de texto (Sprint 4.1).

Extrai texto por página, preserva a numeração e permite montar um texto
paginado limitado (para não estourar o prompt). Resiliente: PDF inexistente,
inválido/corrompido, sem texto (escaneado) ou leitor ausente devolvem um
resultado estruturado de erro — nunca uma exceção para o Core.

Dependência: pypdf (livre, local), importado de forma lazy — se ausente,
retorna erro estruturado. Fora de escopo: OCR, PDFs escaneados, edição.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Pagina:
    numero: int
    texto: str


@dataclass
class ResultadoPDF:
    status: str        # "sucesso" | "erro"
    caminho: str
    paginas: list      # list[Pagina]
    lacunas: list

    @property
    def total_paginas(self) -> int:
        return len(self.paginas)

    def texto_paginado(self, max_chars: int = 8000):
        """Concatena páginas com marcador [Página N], limitando o tamanho.

        Retorna (texto, paginas_usadas, total_paginas, truncado).
        """
        partes, usados, usadas = [], 0, 0
        for pag in self.paginas:
            marcador = f"[Página {pag.numero}]\n{pag.texto.strip()}"
            if usadas > 0 and usados + len(marcador) + 2 > max_chars:
                break
            partes.append(marcador)
            usados += len(marcador) + 2
            usadas += 1
        texto = "\n\n".join(partes)
        truncado = usadas < len(self.paginas)
        if len(texto) > max_chars:
            texto = texto[:max_chars] + "…"
            truncado = True
        return texto, usadas, len(self.paginas), truncado


class PDFReader:
    def ler(self, caminho: str, dados: bytes = None) -> ResultadoPDF:
        """`dados` (M1A.4): bytes já lidos dentro da raiz autorizada por quem chama
        (DocumentReader/ingestão) — o PDF é aberto deles, sem reabrir o caminho."""
        p = Path(caminho)
        if dados is None and (not p.exists() or not p.is_file()):
            return ResultadoPDF("erro", str(caminho), [], ["pdf_inexistente"])
        if p.suffix.lower() != ".pdf":
            return ResultadoPDF("erro", str(caminho), [], ["nao_e_pdf"])

        try:
            import pypdf as _lib
        except ImportError:
            try:
                import PyPDF2 as _lib
            except ImportError:
                return ResultadoPDF("erro", str(caminho), [], ["leitor_pdf_indisponivel"])

        try:
            leitor = _lib.PdfReader(io.BytesIO(dados) if dados is not None else str(p))
            paginas = [Pagina(i, (pg.extract_text() or "").strip())
                       for i, pg in enumerate(leitor.pages, 1)]
        except Exception as e:  # PDF corrompido/criptografado/malformado
            return ResultadoPDF("erro", str(caminho), [], ["pdf_invalido", type(e).__name__])

        if not any(pg.texto for pg in paginas):
            # Sem texto extraível (provável PDF escaneado) — fora do escopo.
            return ResultadoPDF("erro", str(caminho), paginas, ["pdf_sem_texto"])
        return ResultadoPDF("sucesso", str(caminho), paginas, [])
