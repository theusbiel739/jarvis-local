"""Contrato do Attachment v1 — Chat Attachments local-only (M1C.1, DEC-067).

Só constantes FECHADAS e validadores puros. Quem grava o registro é `core.persistence`
(tabela `attachments`); quem grava o arquivo e conduz o lifecycle é `core.attachments`.

Registro (nomes da DEC-067): `attachment_id`, `conversation_id`, `filename` (sanitizado, só
para exibição), `media_type`, `size`, `storage_ref` (relativo à raiz de anexos, um componente
só, nomeado pelo próprio id), `sha256`, `created_at`, `processing_state` e `error_code`. Nunca
persiste caminho absoluto, conteúdo, texto extraído, segredo, token nem dado de cloud.

Somente biblioteca padrão; compatível com Python 3.9 (bundle py2app).
"""
from __future__ import annotations

import re
import uuid
from typing import Optional
from urllib.parse import unquote_to_bytes

from .file_boundary import MAX_UPLOAD_BYTES_LEGADO

# Limites congelados da DEC-076, sem configuração alternativa: o arquivo usa o limite físico da
# M1A; quantidade e total valem por conversa (não há cota global).
MAX_BYTES_POR_ARQUIVO = MAX_UPLOAD_BYTES_LEGADO              # 15 MiB
MAX_ANEXOS_POR_CONVERSA = 10
MAX_BYTES_POR_CONVERSA = 64 * 1024 * 1024                    # 64 MiB

# Objeto público da DEC-076: só estes campos saem pela API. Nunca `storage_ref` nem `sha256`.
CAMPOS_PUBLICOS = ("attachment_id", "conversation_id", "filename", "media_type", "size",
                   "created_at", "processing_state", "error_code")

# Formatos da v1 (DEC-067): extensão → media_type. O media_type sai da extensão já validada
# pela File Boundary e da assinatura conferida no conteúdo; nunca do que o cliente declara.
MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
EXTENSOES = frozenset(MEDIA_TYPES)

# processing_state: uploading → ready | error; `deleted` = remoção em curso (o registro já é
# inutilizável; sai do banco assim que o arquivo sai do disco).
UPLOADING = "uploading"
READY = "ready"
ERROR = "error"
DELETED = "deleted"
ESTADOS = (UPLOADING, READY, ERROR, DELETED)

# error_code persistido: conjunto FECHADO, só com códigos que já existem na File Boundary da
# M1A (`core.file_boundary` / `core.upload_seguro`). A lista pública da API fica para a M1C.2.
ERROS = frozenset({
    "conteudo_invalido",       # assinatura não confere com a extensão (ou ZIP recusado)
    "arquivo_incompleto",      # corpo menor que o anunciado / gravação interrompida
    "falha_ao_salvar",         # erro de E/S ao gravar
    "arquivo_inexistente",     # registro `ready` sem arquivo no disco
    "arquivo_trocado",         # arquivo presente, mas não é o gravado (symlink, tipo, tamanho, hash)
})

_ID = re.compile(r"att-[0-9a-f]{32}")
_STORAGE_REF = re.compile(r"(att-[0-9a-f]{32})(\.(?:pdf|docx|txt|md|csv|xlsx))")


def novo_attachment_id() -> str:
    """`att-<uuid4 em hex>`: gerado só pelo servidor."""
    return "att-" + uuid.uuid4().hex


def id_valido(valor) -> bool:
    return isinstance(valor, str) and _ID.fullmatch(valor) is not None


def storage_ref_de(attachment_id: str, extensao: str) -> str:
    """Nome físico = id + extensão da v1. Nunca o nome original nem a conversa."""
    ref = attachment_id + extensao
    if not storage_ref_valido(ref):
        raise ValueError("storage_ref fora do contrato")
    return ref


def storage_ref_valido(ref, attachment_id: str = None) -> bool:
    """Um componente só (`att-<hex>.<ext da v1>`), sem `/`, `..` nem caminho absoluto; com
    `attachment_id`, também confere que o nome físico é o do próprio registro."""
    m = _STORAGE_REF.fullmatch(ref) if isinstance(ref, str) else None
    return m is not None and (attachment_id is None or m.group(1) == attachment_id)


def objeto_publico(registro: dict) -> dict:
    """A projeção pública de um registro (DEC-076): só `CAMPOS_PUBLICOS`."""
    return {campo: registro.get(campo) for campo in CAMPOS_PUBLICOS}


_PERCENT = re.compile(r"(?:[^%]|%[0-9A-Fa-f]{2})*")


def nome_do_cabecalho(valor) -> Optional[str]:
    """`X-Filename` da DEC-076: UTF-8 com percent-encoding (o `encodeURIComponent` da página),
    decodificado EXATAMENTE uma vez. None se o cabeçalho não for ASCII, tiver `%` mal formado ou
    não for UTF-8 válido. A sanitização estrita da File Boundary vem depois, sobre o resultado."""
    if not isinstance(valor, str) or not valor.isascii() or not _PERCENT.fullmatch(valor):
        return None
    try:
        return unquote_to_bytes(valor).decode("utf-8")
    except UnicodeDecodeError:
        return None
