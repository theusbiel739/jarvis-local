"""Leitor de documentos de estudo (Sprint 4.2; File Boundary na M1A.4).

Mesma filosofia do PDFReader: extrai texto, permite montar um texto
paginado limitado e é resiliente (erro estruturado, nunca exceção).

Suporta .pdf (delegando ao PDFReader), .docx (zipfile + defusedxml),
.txt e .md. Preserva estrutura quando possível: DOCX por parágrafos,
TXT integral, Markdown com títulos. Detecta o tipo pela extensão.

M1A.4 (DEC-068/DEC-074): só lê dentro das raízes autorizadas (`raizes_locais`) — caminho fora
delas, relativo, com `..` ou symlink que escapa é recusado com a lacuna
`documento_fora_das_pastas_autorizadas`, sem nem conferir se o arquivo existe. O arquivo é lido
uma única vez (sem seguir symlink, só arquivo regular, teto de 15 MiB) e o parser usa essa
cópia em memória. DOCX passa pela validação de ZIP com os limites da DEC-074 antes do XML e o
XML vai pelo `defusedxml` — sem fallback para `xml.etree`.

Fora de escopo: OCR, XLSX, PPTX, imagens, edição, múltiplos documentos.
"""
from __future__ import annotations

import io
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import xml_seguro
from .file_boundary import (LIMITES_DOCX, MAX_UPLOAD_BYTES_LEGADO, caminho_em_raizes,
                            ler_arquivo_regular, validar_zip_bytes)
from .pdf_reader import PDFReader
from .raizes_locais import raizes_documentos

LACUNA_FORA_DA_RAIZ = "documento_fora_das_pastas_autorizadas"
LACUNA_PARSER_INSEGURO = "leitor_xml_seguro_indisponivel"
MAX_DOCUMENTO_BYTES = MAX_UPLOAD_BYTES_LEGADO       # o mesmo teto do upload (15 MiB)
# A allowlist REAL de extensões do leitor (também a do extrator de caminhos no texto).
EXTENSOES_DOCUMENTO = frozenset({".pdf", ".docx", ".txt", ".md"})
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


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


_PRIMARIAS_RECUSA = (LACUNA_FORA_DA_RAIZ, LACUNA_PARSER_INSEGURO)
_LACUNAS_INVALIDO = ("documento_invalido", "pdf_invalido")


def lacunas_de_falha(lacunas, primaria_padrao: str) -> list:
    """Lacunas de uma leitura que falhou, primária na frente e sem repetição. Recusa da
    fronteira ou do parser seguro É a primária (não é "documento inválido"); nas demais
    falhas fica a primária legada de quem chama (`pdf_invalido`/`documento_invalido`)."""
    lacunas = list(lacunas or [])
    primaria = next((l for l in _PRIMARIAS_RECUSA if l in lacunas), primaria_padrao)
    return [primaria] + [l for l in lacunas if l != primaria]


def mensagem_de_falha(lacunas, rotulo: str = "o documento"):
    """Mensagem HONESTA (M1A.4) para fora das pastas autorizadas, leitor seguro de DOCX
    ausente e arquivo inválido/recusado na validação. None nas demais falhas (inexistente,
    PDF sem texto…): quem chama mantém a mensagem que já tinha."""
    lacunas = list(lacunas or [])
    if LACUNA_FORA_DA_RAIZ in lacunas:
        return (f"Não abri {rotulo}: o arquivo está fora das pastas autorizadas do Jarvis. "
                "Por segurança, o Jarvis só lê documentos enviados pelo upload do Dashboard.")
    if LACUNA_PARSER_INSEGURO in lacunas:
        return (f"Não li {rotulo}: o leitor seguro de DOCX não está disponível nesta "
                "instalação do Jarvis (dependência de segurança ausente). Envie o documento "
                "em PDF, TXT ou Markdown.")
    if any(l in lacunas for l in _LACUNAS_INVALIDO):
        detalhe = next((l for l in lacunas if l not in _LACUNAS_INVALIDO), "")
        return (f"Não li {rotulo}: o arquivo é inválido ou não passou na validação de "
                f"segurança" + (f" ({detalhe})." if detalhe else "."))
    return None


class DocxRecusado(Exception):
    """DOCX recusado antes ou durante o XML; `lacuna` é o código estável do motivo."""

    def __init__(self, lacuna: str) -> None:
        super().__init__(lacuna)
        self.lacuna = lacuna


def ler_docx_bytes(dados: bytes) -> str:
    """DOCX já lido (e confinado) em memória → texto por parágrafos (w:p). Valida o ZIP com
    os limites da DEC-074 ANTES de tocar no XML e usa o defusedxml (entidade/DTD externo
    recusados). Qualquer recusa levanta `DocxRecusado`; nunca cai para `xml.etree`."""
    decisao = validar_zip_bytes(dados, LIMITES_DOCX)
    if not decisao:
        raise DocxRecusado(decisao.motivo)
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        try:
            xml = z.read("word/document.xml")
        except KeyError:
            raise DocxRecusado("docx_sem_document_xml") from None
    try:
        raiz = xml_seguro.fromstring(xml)
    except xml_seguro.ParserXmlInseguro:
        raise DocxRecusado(LACUNA_PARSER_INSEGURO) from None
    except xml_seguro.ERROS_XML_RECUSADO:
        raise DocxRecusado("xml_com_entidade_recusado") from None
    paragrafos = []
    for par in raiz.iter(f"{_W}p"):
        linha = "".join(t.text or "" for t in par.iter(f"{_W}t")).strip()
        if linha:
            paragrafos.append(linha)
    return "\n".join(paragrafos)


class DocumentReader:
    _SUPORTADOS = EXTENSOES_DOCUMENTO

    def __init__(self, pdf_reader=None, raizes=None, max_bytes: int = MAX_DOCUMENTO_BYTES) -> None:
        """`raizes`: pastas autorizadas; None = as do ambiente (`raizes_documentos()`),
        resolvidas a cada leitura — no Runtime, o caminho absoluto que o RuntimeManager passa."""
        self.pdf_reader = pdf_reader or PDFReader()
        self.raizes = None if raizes is None else list(raizes)
        self.max_bytes = max_bytes

    def ler(self, caminho: str) -> ResultadoDoc:
        if isinstance(caminho, os.PathLike):
            caminho = os.fspath(caminho)
        p = Path(caminho)
        ext = p.suffix.lower()
        tipo = ext.lstrip(".") or "?"
        if ext not in self._SUPORTADOS:
            return ResultadoDoc("erro", str(caminho), tipo, [], ["tipo_nao_suportado"])
        try:
            raizes = self.raizes if self.raizes is not None else raizes_documentos()
            dentro = caminho_em_raizes(caminho, raizes)
        except ValueError:            # raiz mal configurada (`/`, relativa…): falha fechada
            return ResultadoDoc("erro", str(caminho), tipo, [], [LACUNA_FORA_DA_RAIZ, "raiz_invalida"])
        if not dentro:
            return ResultadoDoc("erro", str(caminho), tipo, [], [LACUNA_FORA_DA_RAIZ, dentro.motivo])
        lido = ler_arquivo_regular(dentro.valor, self.max_bytes)
        if not lido:
            if lido.motivo in ("arquivo_inexistente", "nao_e_arquivo_regular"):
                return ResultadoDoc("erro", str(caminho), tipo, [], ["documento_inexistente"])
            return ResultadoDoc("erro", str(caminho), tipo, [], ["documento_invalido", lido.motivo])
        dados = lido.valor

        if ext == ".pdf":
            rp = self.pdf_reader.ler(caminho, dados=dados)   # reaproveita o PDFReader
            segs = [Segmento(pg.numero, pg.texto) for pg in rp.paginas]
            return ResultadoDoc(rp.status, str(caminho), "pdf", segs, rp.lacunas)

        try:
            texto = ler_docx_bytes(dados) if ext == ".docx" else dados.decode("utf-8", errors="ignore")
        except DocxRecusado as e:
            lacunas = [e.lacuna] if e.lacuna == LACUNA_PARSER_INSEGURO else ["documento_invalido", e.lacuna]
            return ResultadoDoc("erro", str(caminho), tipo, [], lacunas)
        except Exception as e:  # zip inválido, xml malformado, etc.
            return ResultadoDoc("erro", str(caminho), tipo, [], ["documento_invalido", type(e).__name__])

        texto = (texto or "").strip()
        if not texto:
            return ResultadoDoc("erro", str(caminho), tipo, [], ["documento_sem_texto"])
        return ResultadoDoc("sucesso", str(caminho), tipo, [Segmento(1, texto)], [])
