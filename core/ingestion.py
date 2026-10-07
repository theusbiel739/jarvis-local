"""Ingestão multimodal de arquivos (Sprint 5) — evidência rastreável e reversível.

Uma fonte ingerida é EVIDÊNCIA, não fato oficial: nunca escreve na MKB. O catálogo
(`ingested_source`) + `source_chunk` + índice FTS5 são a verdade operacional do estado de
ingestão; os BYTES ficam no `uploads_dir`. Proveniência ponta-a-ponta:
arquivo → sha256 → parser → locator(página/parágrafo/linha/sheet+row/timecode) → chunk → índice.

Princípios: local-first; falha isolada por formato (um arquivo malformado NUNCA derruba o
serviço); dedup por conteúdo (hash); exclusão = tombstone da fonte + hard delete dos
derivados; OCR/transcrição OPCIONAIS (enabled/disabled/unavailable); policy/AuditTrail da
Sprint 3. Reusa PDFReader/DocumentReader existentes. Sem vector DB, sem KG, sem agentes.

M1A.4 (DEC-068/DEC-074): ingestão CONFINADA — só caminhos dentro das raízes autorizadas
(`realpath` + `commonpath`; sem raiz configurada, nada é ingerido). O arquivo é lido uma vez
(sem seguir symlink, só arquivo regular, teto de 15 MiB) e hash + parser usam essa cópia.
DOCX/XLSX passam pela validação de ZIP da DEC-074 antes do parser e o XML só é lido pelo
defusedxml (openpyxl com `DEFUSEDXML` ativo) — sem fallback para parser inseguro."""
from __future__ import annotations

import hashlib
import io
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from . import policy, xml_seguro
from .audit import AuditTrail, PERMITIDO, NEGADO, APROVADO
from .document_reader import (LACUNA_PARSER_INSEGURO, MAX_DOCUMENTO_BYTES, DocxRecusado,
                              ler_docx_bytes)
from .file_boundary import (LIMITES_XLSX, caminho_em_raizes, ler_arquivo_regular,
                            validar_zip_bytes)
from .pdf_reader import PDFReader

# -- estados da fonte (status persistido) -----------------------------------
PENDING = "pending"
PROCESSING = "processing"
READY = "ready"
FAILED = "failed"
QUARANTINED = "quarantined"
CANCELLED = "cancelled"
DELETED = "deleted"          # tombstone

# -- estados de OCR/transcrição ---------------------------------------------
OCR_ENABLED = "enabled"
OCR_DISABLED = "disabled"
OCR_UNAVAILABLE = "unavailable"

# Vídeo (Sprint 5): o arquivo é apenas CATALOGADO como evidência e seu processamento
# (transcrição/frames) fica `disabled`/`unavailable` — nunca derruba o serviço. O
# processamento REAL — demux da TRILHA DE ÁUDIO p/ transcrição e SELEÇÃO DE FRAMES p/
# OCR — é escopo FUTURO explicitamente adiado (sem FFmpeg/Whisper/OCR nesta Sprint). O
# seam `_extrair_video` preserva esse limite sem empacotar backend pesado.
VIDEO_ESCOPO_FUTURO = ("trilha_de_audio", "frames_selecionados")

RISCO_INGESTAO = "baixo"
RISCO_EXCLUSAO = "medio"    # excluir fonte → exige aprovação (policy Sprint 3)

# extensão → media_type
_EXT_MEDIA = {
    ".txt": "txt", ".md": "md", ".markdown": "md", ".pdf": "pdf", ".docx": "docx",
    ".csv": "csv", ".xlsx": "xlsx",
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".gif": "image", ".bmp": "image",
    ".wav": "audio", ".mp3": "audio", ".m4a": "audio",
    ".mp4": "video", ".mov": "video", ".mkv": "video",
}
_MAX_TEXTO_CHUNK = 4000


class IngestaoErro(Exception):
    """Falha acionável de ingestão (ACL/estado inválido) — nunca deixa o serviço cair."""


@dataclass
class Chunk:
    ord: int
    locator: dict
    texto: str


@dataclass
class Extracao:
    status: str          # "ok" | "vazio" | "sem_texto" | "erro" | "indisponivel"
    chunks: list = field(default_factory=list)
    parser: str = ""
    parser_version: str = ""
    ocr: str = None
    erro: str = ""


def media_type_de(path: str) -> str:
    return _EXT_MEDIA.get(os.path.splitext(path)[1].lower(), "desconhecido")


def sha256_arquivo(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for bloco in iter(lambda: f.read(65536), b""):
            h.update(bloco)
    return h.hexdigest()


def _blocos_texto(texto: str):
    """Divide texto em blocos por linhas em branco, preservando o intervalo de linhas."""
    linhas = (texto or "").splitlines()
    blocos, atual, ini = [], [], 1
    for i, ln in enumerate(linhas, 1):
        if ln.strip():
            if not atual:
                ini = i
            atual.append(ln)
        elif atual:
            blocos.append((ini, i - 1, "\n".join(atual)))
            atual = []
    if atual:
        blocos.append((ini, len(linhas), "\n".join(atual)))
    return blocos


# -- adapters (nunca levantam exceção; devolvem Extracao) --------------------
def _bytes_de(path, dados):
    """Bytes do arquivo: os já lidos e confinados por `ingerir` ou, numa chamada direta,
    uma leitura segura (sem symlink, só arquivo regular, com teto)."""
    if dados is not None:
        return dados
    lido = ler_arquivo_regular(os.path.realpath(path), MAX_DOCUMENTO_BYTES)
    if not lido:
        raise OSError(lido.motivo)
    return lido.valor


def _extrair_texto_puro(path, media, dados=None):
    try:
        texto = _bytes_de(path, dados).decode("utf-8", errors="ignore")
    except OSError as e:
        return Extracao("erro", parser=media, parser_version="stdlib/1", erro=type(e).__name__)
    blocos = _blocos_texto(texto)
    if not blocos:
        return Extracao("vazio", parser=media, parser_version="stdlib/1")
    chunks = [Chunk(i, {"line_start": a, "line_end": b}, t[:_MAX_TEXTO_CHUNK])
              for i, (a, b, t) in enumerate(blocos, 1)]
    return Extracao("ok", chunks, parser=media, parser_version="stdlib/1")


def _extrair_pdf(path, reader=None, dados=None):
    try:
        r = (reader or PDFReader()).ler(path, dados=_bytes_de(path, dados))
    except OSError as e:
        return Extracao("erro", parser="pdf", parser_version="pypdf", erro=type(e).__name__)
    if r.status != "sucesso":
        # pdf_sem_texto → provável escaneado (candidato a OCR); demais → erro/quarentena
        if "pdf_sem_texto" in r.lacunas:
            return Extracao("sem_texto", parser="pdf", parser_version="pypdf")
        if "leitor_pdf_indisponivel" in r.lacunas:
            return Extracao("indisponivel", parser="pdf", parser_version="pypdf",
                            erro="leitor_pdf_indisponivel")
        return Extracao("erro", parser="pdf", parser_version="pypdf",
                        erro=";".join(r.lacunas))
    chunks = [Chunk(pg.numero, {"page": pg.numero}, (pg.texto or "")[:_MAX_TEXTO_CHUNK])
              for pg in r.paginas if (pg.texto or "").strip()]
    if not chunks:
        return Extracao("sem_texto", parser="pdf", parser_version="pypdf")
    return Extracao("ok", chunks, parser="pdf", parser_version="pypdf")


def _extrair_docx(path, dados=None):
    versao = f"defusedxml/{xml_seguro.VERSAO_DEFUSEDXML}"
    try:
        texto = ler_docx_bytes(_bytes_de(path, dados))   # o mesmo parser do DocumentReader
    except DocxRecusado as e:      # ZIP fora da DEC-074, entidade XML ou parser seguro ausente
        status = "indisponivel" if e.lacuna == LACUNA_PARSER_INSEGURO else "erro"
        return Extracao(status, parser="docx", parser_version=versao, erro=e.lacuna)
    except Exception as e:   # noqa: BLE001 — zip/xml malformado
        return Extracao("erro", parser="docx", parser_version=versao, erro=type(e).__name__)
    paras = [p for p in (texto or "").split("\n") if p.strip()]
    if not paras:
        return Extracao("vazio", parser="docx", parser_version=versao)
    chunks = [Chunk(i, {"paragraph": i}, p[:_MAX_TEXTO_CHUNK]) for i, p in enumerate(paras, 1)]
    return Extracao("ok", chunks, parser="docx", parser_version=versao)


def _extrair_csv(path, dados=None):
    import csv
    try:
        chunks = []
        texto = _bytes_de(path, dados).decode("utf-8", errors="ignore")
        with io.StringIO(texto, newline="") as f:
            for i, linha in enumerate(csv.reader(f), 1):
                texto = " | ".join(c.strip() for c in linha if c.strip())
                if texto:
                    chunks.append(Chunk(i, {"row": i}, texto[:_MAX_TEXTO_CHUNK]))
    except (OSError, csv.Error) as e:
        return Extracao("erro", parser="csv", parser_version="stdlib/1", erro=type(e).__name__)
    if not chunks:
        return Extracao("vazio", parser="csv", parser_version="stdlib/1")
    return Extracao("ok", chunks, parser="csv", parser_version="stdlib/1")


def _motivo_xlsx(e) -> str:
    """Código do erro do XLSX. Recusa do defusedxml (entidade/DTD), que o openpyxl EMBRULHA num
    ValueError genérico, vira `xml_com_entidade_recusado` — o mesmo código do DOCX."""
    atual, vistos = e, 0
    while atual is not None and vistos < 10:
        if xml_seguro.ERROS_XML_RECUSADO and isinstance(atual, xml_seguro.ERROS_XML_RECUSADO):
            return "xml_com_entidade_recusado"
        atual, vistos = atual.__cause__ or atual.__context__, vistos + 1
    return type(e).__name__


def _extrair_xlsx(path, dados=None):
    try:
        dados = _bytes_de(path, dados)
    except OSError as e:
        return Extracao("erro", parser="xlsx", parser_version="openpyxl", erro=type(e).__name__)
    decisao = validar_zip_bytes(dados, LIMITES_XLSX)      # DEC-074, antes de qualquer XML
    if not decisao:
        return Extracao("erro", parser="xlsx", parser_version="openpyxl", erro=decisao.motivo)
    try:
        openpyxl = xml_seguro.openpyxl_seguro()           # DEFUSEDXML ativo e LXML desligado
    except ImportError:
        return Extracao("indisponivel", parser="xlsx", parser_version="openpyxl",
                        erro="openpyxl_indisponivel")
    except xml_seguro.ParserXmlInseguro:
        return Extracao("indisponivel", parser="xlsx", parser_version="openpyxl",
                        erro=LACUNA_PARSER_INSEGURO)
    try:
        wb = openpyxl.load_workbook(io.BytesIO(dados), read_only=True, data_only=True)
    except Exception as e:   # noqa: BLE001 — xlsx corrompido ou XML recusado
        return Extracao("erro", parser="xlsx", parser_version="openpyxl", erro=_motivo_xlsx(e))
    chunks, ordem = [], 0
    try:
        for aba in wb.worksheets:
            for r, linha in enumerate(aba.iter_rows(values_only=True), 1):
                vals = [str(c) for c in linha if c is not None and str(c).strip()]
                if vals:
                    ordem += 1
                    chunks.append(Chunk(ordem, {"sheet": aba.title, "row": r},
                                        " | ".join(vals)[:_MAX_TEXTO_CHUNK]))
    except Exception as e:   # noqa: BLE001 — read_only lê a planilha aqui (XML recusado/inválido)
        return Extracao("erro", parser="xlsx", parser_version="openpyxl", erro=_motivo_xlsx(e))
    finally:
        wb.close()
    if not chunks:
        return Extracao("vazio", parser="xlsx", parser_version="openpyxl")
    return Extracao("ok", chunks, parser="xlsx", parser_version="openpyxl")


def _extrair_midia(path, media, backend, estado_desligado):
    """Imagem/áudio/vídeo — OCR/transcrição OPCIONAL. `backend`: None (unavailable) |
    False (disabled) | callable(path)->texto|None (enabled)."""
    if backend is False:
        return Extracao("indisponivel", parser=media, parser_version="—", ocr=estado_desligado)
    if backend is None or not callable(backend):
        return Extracao("indisponivel", parser=media, parser_version="—", ocr=OCR_UNAVAILABLE)
    try:
        texto = backend(path)
    except Exception as e:   # noqa: BLE001 — backend externo não pode derrubar
        return Extracao("erro", parser=media, parser_version="backend", ocr=OCR_ENABLED,
                        erro=type(e).__name__)
    texto = (texto or "").strip()
    if not texto:
        return Extracao("sem_texto", parser=media, parser_version="backend", ocr=OCR_ENABLED)
    chunks = [Chunk(1, {"whole": True}, texto[:_MAX_TEXTO_CHUNK])]
    return Extracao("ok", chunks, parser=media, parser_version="backend", ocr=OCR_ENABLED)


def _extrair_video(path, backend, estado_desligado=OCR_DISABLED):
    """Vídeo — suporte arquitetural MÍNIMO (Sprint 5): apenas cataloga a evidência.

    O processamento real (transcrição da TRILHA DE ÁUDIO + OCR de FRAMES selecionados,
    ver `VIDEO_ESCOPO_FUTURO`) é ADIADO — nenhum backend pesado é empacotado. Delega a
    `_extrair_midia`, herdando os estados `enabled`/`disabled`/`unavailable` e a garantia
    de que um backend externo (quando existir) nunca derruba o serviço."""
    return _extrair_midia(path, "video", backend, estado_desligado)


class IngestionEngine:
    """Motor de ingestão. `store` (PersistenceStore v6), `uploads_dir` (bytes), `auditoria`
    (AuditTrail), `dirs_autorizados` (ACL), `ocr`/`transcricao` (backends opcionais)."""

    def __init__(self, store, uploads_dir=None, auditoria: AuditTrail = None,
                 actor: str = "usuario_local", dirs_autorizados=None,
                 ocr=None, transcricao=None, max_bytes: int = MAX_DOCUMENTO_BYTES) -> None:
        self.store = store
        self.max_bytes = max_bytes
        self.uploads_dir = os.path.realpath(uploads_dir) if uploads_dir else None
        self.auditoria = auditoria if auditoria is not None else AuditTrail()
        self.actor = actor
        raizes = list(dirs_autorizados or [])
        if self.uploads_dir:
            raizes.append(self.uploads_dir)
        self.dirs_autorizados = [os.path.realpath(d) for d in raizes]
        self.ocr = ocr                # None|False|callable
        self.transcricao = transcricao
        self._cancelados = set()

    # -- auditoria (Sprint 3) --------------------------------------------
    def _auditar(self, correlation_id, intent, decision, status, risk) -> bool:
        try:
            self.auditoria.registrar(correlation_id=correlation_id, actor=self.actor,
                                     intent=intent, capability="ingestion", risk=risk,
                                     decision=decision, status=status)
            return True
        except Exception:   # noqa: BLE001
            return False

    # -- ACL / segurança de path (M1A.4) ----------------------------------
    def _confinar(self, path):
        """`caminho_em_raizes` (realpath + commonpath; symlink que escapa, `..`, relativo e
        pasta irmã por prefixo recusados). Sem raiz configurada → recusa (fail-closed: não há
        mais modo permissivo). Raiz inválida (`/`) → recusa."""
        if not self.dirs_autorizados:
            return None
        try:
            return caminho_em_raizes(path, self.dirs_autorizados)
        except ValueError:
            return None

    def ocr_estado(self) -> str:
        return OCR_ENABLED if callable(self.ocr) else (
            OCR_DISABLED if self.ocr is False else OCR_UNAVAILABLE)

    # -- ingestão ---------------------------------------------------------
    def ingerir(self, path: str, correlation_id: str = None) -> dict:
        cid = correlation_id or "ing-" + uuid.uuid4().hex[:12]
        self._auditar(cid, "ingestion_requested", PERMITIDO, "sucesso", RISCO_INGESTAO)
        if isinstance(path, os.PathLike):
            path = os.fspath(path)
        dentro = self._confinar(path) if isinstance(path, str) else None
        if not dentro:
            self._auditar(cid, "ingestion_failed", NEGADO, "erro", RISCO_INGESTAO)
            raise IngestaoErro("arquivo fora dos diretórios autorizados (ACL)")
        real = dentro.valor
        lido = ler_arquivo_regular(real, self.max_bytes)   # uma leitura: hash e parser usam ela
        if not lido:
            self._auditar(cid, "ingestion_failed", NEGADO, "erro", RISCO_INGESTAO)
            if lido.motivo in ("arquivo_inexistente", "nao_e_arquivo_regular"):
                raise IngestaoErro(f"arquivo inexistente: {path}")
            raise IngestaoErro(f"arquivo recusado ({lido.motivo})")
        dados = lido.valor

        h = hashlib.sha256(dados).hexdigest()
        existente = self.store.fonte_por_hash(h)
        if existente:                      # dedup por conteúdo: reingestão idêntica = no-op
            self._auditar(cid, "ingestion_deduplicated", PERMITIDO, "sucesso", RISCO_INGESTAO)
            return existente

        media = media_type_de(real)
        sid = "src-" + uuid.uuid4().hex[:12]
        self.store.fonte_inserir(id=sid, hash=h, display_name=os.path.basename(real),
                                 path=real, media_type=media, size=len(dados),
                                 status=PROCESSING, correlation_id=cid, ocr=self.ocr_estado())
        self._auditar(cid, "ingestion_started", PERMITIDO, "sucesso", RISCO_INGESTAO)

        try:
            ext = self._extrair(real, media, dados)
        except Exception as e:   # noqa: BLE001 — QUALQUER erro de parser é isolado (quarentena)
            self.store.fonte_atualizar(sid, status=QUARANTINED, error=type(e).__name__)
            self._auditar(cid, "ingestion_failed", NEGADO, "erro", RISCO_INGESTAO)
            return self.store.fonte_obter(sid)

        if sid in self._cancelados:
            self._cancelados.discard(sid)
            self.store.fonte_atualizar(sid, status=CANCELLED)
            self._auditar(cid, "ingestion_cancelled", NEGADO, "erro", RISCO_INGESTAO)
            return self.store.fonte_obter(sid)

        return self._finalizar(sid, cid, ext, media)

    def _extrair(self, path, media, dados=None) -> Extracao:
        if media in ("txt", "md"):
            return _extrair_texto_puro(path, media, dados)
        if media == "pdf":
            return _extrair_pdf(path, dados=dados)
        if media == "docx":
            return _extrair_docx(path, dados)
        if media == "csv":
            return _extrair_csv(path, dados)
        if media == "xlsx":
            return _extrair_xlsx(path, dados)
        if media == "image":
            return _extrair_midia(path, media, self.ocr, OCR_DISABLED)
        if media == "audio":
            return _extrair_midia(path, media, self.transcricao, OCR_DISABLED)
        if media == "video":   # seam dedicado: cataloga; trilha de áudio/frames = futuro
            return _extrair_video(path, self.transcricao)
        return Extracao("erro", parser=media, parser_version="—", erro="tipo_nao_suportado")

    def _finalizar(self, sid, cid, ext: Extracao, media) -> dict:
        campos = {"parser": ext.parser, "parser_version": ext.parser_version}
        if ext.ocr is not None:
            campos["ocr"] = ext.ocr
        if ext.status == "erro":
            estado = QUARANTINED if media in ("pdf", "docx", "xlsx") else FAILED
            self.store.fonte_atualizar(sid, status=estado, error=ext.erro, **campos)
            self._auditar(cid, "ingestion_failed", NEGADO, "erro", RISCO_INGESTAO)
            return self.store.fonte_obter(sid)
        # 'vazio'/'sem_texto'/'indisponivel' → a fonte fica READY (catalogada), sem/os chunks
        # que existirem; 'ok' → grava chunks + índice.
        for ch in ext.chunks:
            cidc = "chk-" + uuid.uuid4().hex[:12]
            hc = hashlib.sha256((ch.texto or "").encode("utf-8")).hexdigest()[:16]
            self.store.chunk_inserir(id=cidc, source_id=sid, ord=ch.ord, locator=ch.locator,
                                     texto=ch.texto, hash_chunk=hc)
        motivo = None if ext.status == "ok" else ext.status
        self.store.fonte_atualizar(sid, status=READY, error=motivo,
                                   ingested_at=_agora_seguro(), **campos)
        # Sprint 11: enriquecimento do Knowledge Graph com CONCEITOS do documento. Best-effort e
        # ISOLADO — falha aqui NÃO derruba a ingestão. Semântica de READY: conteúdo (chunks+FTS)
        # concluído; o grafo é enriquecimento aditivo sobre o conteúdo já persistido.
        if ext.status == "ok":
            self._popular_grafo_conceitos(sid)
        self._auditar(cid, "ingestion_completed", PERMITIDO, "sucesso", RISCO_INGESTAO)
        return self.store.fonte_obter(sid)

    def _popular_grafo_conceitos(self, sid) -> None:
        """Popula `graph_entity`(conceito)/`graph_relation`(source --evidences--> conceito) com
        proveniência (source_id + chunk/locator). Determinístico, sem IA, sem hardcode. Isolado:
        qualquer erro é engolido (a fonte permanece READY com o conteúdo)."""
        try:
            from .graph_store import GraphStore
            from .graph_contract import (Entity, Relation, Evidence, EV_SOURCE, OBSERVED,
                                         PROPOSED, sanitizar_propostas)
            from .graph_extractor import source_entity_id
            from .concept_extractor import extrair_conceitos
            fonte = self.store.fonte_obter(sid)
            chunks = self.store.chunks_de(sid)
            if not fonte or not chunks:
                return
            # une por quebra de linha (não espaço): preserva a estrutura de linhas
            # para a heurística de "palavras-chave:" do extrator de conceitos.
            texto = "\n".join((c.get("texto") or "") for c in chunks)
            conceitos = extrair_conceitos(texto)
            if not conceitos:
                return
            gs = GraphStore(self.store)
            src = Entity("source", fonte.get("display_name") or sid, ref=sid,
                         id=source_entity_id(sid))
            gs.upsert_entity(src)
            relacoes = []
            for termo in conceitos:
                ent = Entity("conceito", termo)
                gs.upsert_entity(ent)
                alvo = termo.lower()
                ev_ch = next((c for c in chunks if alvo in (c.get("texto") or "").lower()),
                             chunks[0])
                ev = Evidence(kind=EV_SOURCE, source_id=sid, chunk_id=ev_ch.get("id"),
                              locator=ev_ch.get("locator"))
                relacoes.append(Relation(src.id, "evidences", ent.id, OBSERVED,
                                         evidence=[ev], confidence="media", status=PROPOSED))
            for r in sanitizar_propostas(relacoes):
                try:
                    gs.upsert_relation(r)
                except Exception:   # noqa: BLE001 — conflito/duplicata não derruba a ingestão
                    pass
        except Exception:   # noqa: BLE001 — grafo é enriquecimento; nunca derruba a ingestão
            pass

    # -- catálogo / consulta ---------------------------------------------
    def catalogo(self, status=None, media_type=None) -> list:
        return self.store.fontes_listar(status=status, media_type=media_type)

    def fonte(self, id) -> dict:
        f = self.store.fonte_obter(id)
        if f:
            f = dict(f)
            f["chunks"] = len(self.store.chunks_de(id))
        return f

    def cancelar(self, id) -> dict:
        f = self.store.fonte_obter(id)
        if f is None:
            raise IngestaoErro(f"fonte inexistente: {id}")
        if f["status"] in (READY, FAILED, QUARANTINED, DELETED, CANCELLED):
            return f          # já terminal; nada a cancelar
        self._cancelados.add(id)
        atualizado = self.store.fonte_atualizar(id, status=CANCELLED)
        self._auditar(f.get("correlation_id") or id, "ingestion_cancelled", NEGADO,
                      "erro", RISCO_INGESTAO)
        return atualizado

    # -- exclusão (reversível): tombstone + hard delete dos derivados ----
    def excluir(self, id, aprovado: bool = False, correlation_id: str = None) -> dict:
        f = self.store.fonte_obter(id)
        if f is None:
            raise IngestaoErro(f"fonte inexistente: {id}")
        cid = correlation_id or f.get("correlation_id") or id
        decision = APROVADO if aprovado else NEGADO
        audit_ok = self._auditar(cid, "source_deleted", decision,
                                 "sucesso" if aprovado else "erro", RISCO_EXCLUSAO)
        # médio risco → exige aprovação E auditoria (fail-closed); nada é apagado sem isso.
        if not policy.pode_executar(RISCO_EXCLUSAO, aprovado=aprovado, auditoria_ok=audit_ok):
            raise IngestaoErro("exclusão de fonte (risco médio) exige aprovação humana e "
                               "auditoria — nada foi removido")
        self.store.apagar_derivados(id)                    # hard delete chunks + índice
        return self.store.fonte_atualizar(id, status=DELETED)   # tombstone (preserva proveniência)

    def buscar(self, q, media_type=None, source_id=None, limite: int = 20) -> list:
        return self.store.buscar_conteudo(q, media_type=media_type, source_id=source_id,
                                          limite=limite)


def _agora_seguro():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()
