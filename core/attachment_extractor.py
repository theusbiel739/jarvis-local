"""AttachmentExtractor — texto de anexos da Conversa a partir de BYTES verificados (M1C.3, DEC-077).

Entrada: nome de exibição, `media_type` e os bytes que `AttachmentStore.ler` já conferiu (dono,
estado, tamanho e sha256), mais o orçamento de contexto ainda disponível. Saída: o texto dentro
do orçamento, o indicador de truncado e os caracteres usados. Nada aqui abre caminho, grava
arquivo temporário, registra evento ou persiste o que extrai.

Parsers: só os de bytes que a M1A já protege — PDF (`PDFReader`, sem OCR), DOCX
(`ler_docx_bytes`: ZIP da DEC-074 + defusedxml), TXT e MD (UTF-8), CSV e XLSX (os extratores da
ingestão, sem a persistência; XLSX em `read_only`/`data_only`: valores armazenados, fórmula nunca
avaliada).

Orçamento (DEC-077): 8.000 caracteres por anexo e 8.000 por pedido, consumidos na ordem de
`attachment_ids`. O anexo que passa do limite, ou que encontra o orçamento esgotado, sai marcado
como truncado. Um anexo que não pode ser lido interrompe a extração: o pedido não vai ao modelo.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .attachment_contract import MAX_CHARS_POR_ANEXO, MAX_CHARS_POR_PEDIDO, MEDIA_TYPES
from .document_reader import (LACUNA_PARSER_INSEGURO, DocxRecusado, ResultadoDoc, Segmento,
                              lacunas_de_falha, ler_docx_bytes)
from .ingestion import _extrair_csv, _extrair_xlsx
from .pdf_reader import PDFReader

_TIPO = {media: ext.lstrip(".").upper() for ext, media in MEDIA_TYPES.items()}


@dataclass
class AnexoExtraido:
    """Um anexo pronto para o contexto local. Vive só em memória, durante o pedido."""

    nome: str                 # nome de exibição (já sanitizado no upload)
    tipo: str                 # PDF | DOCX | TXT | MD | CSV | XLSX
    texto: str = ""
    truncado: bool = False
    chars_usados: int = 0
    lacunas: list = field(default_factory=list)      # não vazio = o anexo não pôde ser lido


def _segmentos(tipo: str, dados: bytes):
    """(segmentos, lacunas) do anexo. Lacunas no vocabulário que o leitor de documentos já usa."""
    if tipo == "PDF":
        r = PDFReader().ler("anexo.pdf", dados=dados)
        if r.status != "sucesso":
            return [], lacunas_de_falha(r.lacunas, "pdf_invalido")
        return [Segmento(pg.numero, pg.texto) for pg in r.paginas], []
    if tipo == "DOCX":
        try:
            texto = ler_docx_bytes(dados)
        except DocxRecusado as e:
            return [], ([e.lacuna] if e.lacuna == LACUNA_PARSER_INSEGURO
                        else ["documento_invalido", e.lacuna])
        except Exception as e:   # noqa: BLE001 — zip/xml malformado
            return [], ["documento_invalido", type(e).__name__]
        return _um_segmento(texto)
    if tipo in ("TXT", "MD"):
        return _um_segmento(dados.decode("utf-8", errors="ignore"))
    if tipo == "CSV":
        ext = _extrair_csv("anexo.csv", dados)
        if ext.status != "ok":
            return [], _lacunas_da_extracao(ext)
        return _um_segmento("\n".join(c.texto for c in ext.chunks))
    if tipo == "XLSX":
        ext = _extrair_xlsx("anexo.xlsx", dados)
        if ext.status != "ok":
            return [], _lacunas_da_extracao(ext)
        abas, ordem = {}, []
        for c in ext.chunks:
            aba = c.locator.get("sheet") or ""
            if aba not in abas:
                abas[aba] = []
                ordem.append(aba)
            abas[aba].append(c.texto)
        return [Segmento(i, f"Aba: {aba}\n" + "\n".join(abas[aba]))
                for i, aba in enumerate(ordem, 1)], []
    return [], ["tipo_nao_suportado"]


def _um_segmento(texto: str):
    texto = (texto or "").strip()
    return ([Segmento(1, texto)], []) if texto else ([], ["documento_sem_texto"])


def _lacunas_da_extracao(ext) -> list:
    if ext.status in ("vazio", "sem_texto"):
        return ["documento_sem_texto"]
    if ext.status == "indisponivel":
        return [ext.erro or "leitor_indisponivel"]
    return ["documento_invalido"] + ([ext.erro] if ext.erro else [])


def extrair(nome: str, media_type: str, dados: bytes, orcamento: int) -> AnexoExtraido:
    """Texto de UM anexo, limitado a `min(8.000, orcamento)` caracteres. Com orçamento zero o
    anexo nem é interpretado: sai sem texto e marcado como truncado (não lido)."""
    tipo = _TIPO.get(media_type, "?")
    limite = min(MAX_CHARS_POR_ANEXO, max(0, int(orcamento)))
    if limite == 0:
        return AnexoExtraido(nome, tipo, truncado=True)
    segmentos, lacunas = _segmentos(tipo, dados)
    if lacunas:
        return AnexoExtraido(nome, tipo, lacunas=lacunas)
    texto, _usadas, _total, truncado = ResultadoDoc(
        "sucesso", nome, tipo.lower(), segmentos, []).texto_paginado(limite)
    if len(texto) > limite:                      # corte determinístico, sempre dentro do limite
        texto, truncado = texto[:limite], True
    return AnexoExtraido(nome, tipo, texto, truncado, len(texto))


def extrair_em_ordem(itens) -> list:
    """`itens` = [(nome, media_type, bytes)] na ordem de `attachment_ids`. Aplica o orçamento
    agregado nessa ordem e para no primeiro anexo que não puder ser lido."""
    restante, saida = MAX_CHARS_POR_PEDIDO, []
    for nome, media_type, dados in itens:
        anexo = extrair(nome, media_type, dados, restante)
        saida.append(anexo)
        if anexo.lacunas:
            break
        restante -= anexo.chars_usados
    return saida
