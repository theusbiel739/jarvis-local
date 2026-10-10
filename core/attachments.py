"""Chat Attachments v1 — arquivo físico e lifecycle (M1C.1, DEC-067/DEC-068).

O Runtime é o dono do registro (`core.persistence`, tabela `attachments`) e do arquivo. As
rotas HTTP (M1C.2, DEC-076) ficam no Runtime e usam só os métodos daqui; o `/process` com
`attachment_ids` é da M1C.3.

Layout: `<raiz de anexos>/<attachment_id><ext>` — plano, nomeado só pelo id. Nenhum caminho é
montado a partir de `conversation_id`, que pode vir do cliente (DEC-068). A raiz não está em
`raizes_documentos()`: o conteúdo só sai por `ler(conversation_id, attachment_id)`.

Ownership: todo método pedido em nome de uma conversa exige o `conversation_id`, e o registro
de outra conversa é indistinguível de inexistente. Não existe mover nem reaproveitar.

Ordem banco × disco (nunca `ready` sem arquivo):
  - criar: conversa → nome → tipo → corpo vazio → reserva atômica das cotas da DEC-076 (10 por
    conversa, 64 MiB por conversa) com o registro `uploading` → `.part` exclusivo 0600 com os
    bytes REAIS e o sha256 → assinatura conferida → fsync → segunda verificação das cotas →
    rename atômico → `ready`. Qualquer falha → `error` + código fechado, sem arquivo.
  - remover: `deleted` (inutilizável na hora) → unlink → registro apagado.
  - excluir conversa: registros, mensagens e conversa numa transação só (tudo ou nada) → unlink
    depois do commit. O que sobrar no disco vira órfão e sai na reconciliação.
  - reconciliar (start do Runtime, antes de servir; sem thread nem serviço em background):
    `.part` → removido; `uploading` → `error/arquivo_incompleto`; `ready` sem arquivo →
    `error/arquivo_inexistente`; `ready` trocado (symlink, não regular, tamanho) →
    `error/arquivo_trocado`; `error` → sem arquivo; `deleted` → arquivo e registro removidos;
    arquivo `att-…` sem registro → removido. Um banco por raiz de anexos.

Reaproveita a File Boundary da M1A sem alterá-la: raiz (`normalizar_raiz`), contenção
(`resolver_relativo`), nome (`sanitizar_nome_arquivo`, modo estrito), tamanho, leitura confinada
(`ler_arquivo_regular`), ZIP da DEC-074 e os helpers de diretório privado/`.part`/assinatura do
`/upload` legado. Nada aqui registra log nem devolve caminho absoluto.
"""
from __future__ import annotations

import hashlib
import os
import stat
import threading
import uuid

from .attachment_contract import (DELETED, ERROR, ERROS, EXTENSOES, MAX_ANEXOS_POR_CONVERSA,
                                  MAX_BYTES_POR_ARQUIVO, MAX_BYTES_POR_CONVERSA, MEDIA_TYPES,
                                  READY, UPLOADING, id_valido, novo_attachment_id,
                                  storage_ref_de, storage_ref_valido)
from .file_boundary import (LIMITES_XLSX, DecisaoArquivo, LimitesUpload, ler_arquivo_regular,
                            normalizar_raiz, resolver_relativo, sanitizar_nome_arquivo,
                            tamanho_upload_permitido, validar_zip_bytes)
from .persistence import PersistenceError
# Helpers do `/upload` legado (M1A.4), reutilizados sem alteração.
from .upload_seguro import (_PARTE, _abrir_dir_privado, _assinatura_confere, _escrever_tudo,
                            _ler_tudo)

# Limite físico por arquivo que a M1A já aplica (15 MiB; o mesmo `max_bytes_arquivo` dos ZIP da
# DEC-074). Quantidade e total por conversa: DEC-076 (`attachment_contract`).
MAX_BYTES_ANEXO = MAX_BYTES_POR_ARQUIVO

_BLOCO = 64 * 1024
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_CLOEXEC = getattr(os, "O_CLOEXEC", 0)


def _recusa(motivo: str) -> DecisaoArquivo:
    return DecisaoArquivo(False, motivo, None)


def _conteudo_confere(ext: str, fd: int) -> bool:
    """Assinatura do que FOI GRAVADO: XLSX pelo ZIP da DEC-074; PDF, DOCX e texto (TXT, MD,
    CSV) pela mesma regra do `/upload` legado."""
    if ext == ".xlsx":
        return bool(validar_zip_bytes(_ler_tudo(fd), LIMITES_XLSX))
    return _assinatura_confere(ext, fd)


class AttachmentStore:
    """Attachments de UMA raiz, ligados a UM banco. Um lock serializa as transições de estado
    (registro, conclusão, remoção, exclusão da conversa); os bytes são gravados fora dele."""

    def __init__(self, store, raiz: str) -> None:
        self.store = store
        self.raiz = normalizar_raiz(raiz)            # ValueError: `/`, relativa, NUL
        self._lock = threading.Lock()

    # -- leitura em nome de uma conversa ------------------------------------
    def obter(self, conversation_id, attachment_id) -> dict:
        if not id_valido(attachment_id) or not isinstance(conversation_id, str):
            return None
        return self.store.anexo_obter(conversation_id, attachment_id)

    def listar(self, conversation_id) -> list:
        if not isinstance(conversation_id, str):
            return []
        return self.store.anexos_listar(conversation_id)

    def ler(self, conversation_id, attachment_id) -> DecisaoArquivo:
        """Bytes de um attachment `ready` DESTA conversa, conferidos contra tamanho e sha256.
        Arquivo ausente ou trocado deixa o registro em `error`; ilegível agora não persiste."""
        reg = self.obter(conversation_id, attachment_id)
        if reg is None:
            return _recusa("arquivo_inexistente")          # inexistente ou de outra conversa
        if reg["processing_state"] != READY:
            return _recusa(reg["error_code"] or "arquivo_incompleto")
        ref = reg["storage_ref"]
        if not storage_ref_valido(ref, attachment_id):
            return self._invalidar(reg, "arquivo_trocado")
        if os.path.realpath(self.raiz) != self.raiz:
            return _recusa("arquivo_ilegivel")             # a RAIZ mudou: não lê nem persiste
        destino = resolver_relativo(self.raiz, ref)        # realpath + commonpath
        if not destino or destino.valor != os.path.join(self.raiz, ref):
            return self._invalidar(reg, "arquivo_trocado")  # symlink: nunca seguido
        lido = ler_arquivo_regular(destino.valor, MAX_BYTES_ANEXO)
        if not lido:
            if lido.motivo == "arquivo_ilegivel":
                return _recusa("arquivo_ilegivel")
            if lido.motivo == "arquivo_inexistente":
                return self._invalidar(reg, "arquivo_inexistente")
            return self._invalidar(reg, "arquivo_trocado")
        if (len(lido.valor) != reg["size"]
                or hashlib.sha256(lido.valor).hexdigest() != reg["sha256"]):
            return self._invalidar(reg, "arquivo_trocado")
        return lido

    # -- criação ------------------------------------------------------------
    def criar(self, conversation_id, filename, leitor, tamanho) -> DecisaoArquivo:
        """Grava `tamanho` bytes de `leitor` como attachment da conversa. `valor` = registro.
        Na ordem da DEC-076, conversa, nome, extensão, tamanho e cotas são recusados antes de
        qualquer escrita, sem registro. Se a falha vem depois de o registro existir, `valor` é
        o registro em `error` (ou None, se ele já saiu: removido ou conversa excluída)."""
        if not isinstance(conversation_id, str) or not conversation_id:
            return _recusa("conversation_id_invalido")
        if self.store.buscar_conversa(conversation_id, com_mensagens=False) is None:
            return _recusa("conversa_nao_encontrada")
        nome = sanitizar_nome_arquivo(filename, EXTENSOES)
        if not nome:
            return nome
        tam = tamanho_upload_permitido(tamanho, LimitesUpload(MAX_BYTES_ANEXO))
        if not tam:
            return tam
        ext = os.path.splitext(nome.valor)[1].lower()
        attachment_id = novo_attachment_id()
        ref = storage_ref_de(attachment_id, ext)
        with self._lock:
            motivo = self.store.anexo_reservar(attachment_id, conversation_id, nome.valor,
                                               MEDIA_TYPES[ext], ref, tamanho,
                                               MAX_ANEXOS_POR_CONVERSA, MAX_BYTES_POR_CONVERSA)
        if motivo:
            return _recusa(motivo)
        try:
            gravado = self._gravar(attachment_id, conversation_id, ref, ext, leitor, tamanho)
        except Exception:   # noqa: BLE001 — nunca deixa `uploading` abandonado
            self._apagar_refs([ref])
            gravado = self._falhar(attachment_id, "falha_ao_salvar")
        if not gravado:
            reg = (self.store.anexo_obter(conversation_id, attachment_id)
                   if gravado.motivo in ERROS else None)
            return DecisaoArquivo(False, gravado.motivo, reg)
        return DecisaoArquivo(True, "", self.store.anexo_obter(conversation_id, attachment_id))

    def _gravar(self, attachment_id, conversation_id, ref, ext, leitor, tamanho):
        rfd = fd = None
        parte = f".jarvis-{uuid.uuid4().hex}.part"
        try:
            try:
                rfd = self._abrir_raiz(criar=True)
                if rfd is None:
                    raise FileNotFoundError("raiz de anexos sumiu")
                fd = os.open(parte, os.O_RDWR | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _CLOEXEC,
                             0o600, dir_fd=rfd)
            except OSError:
                return self._falhar(attachment_id, "falha_ao_salvar")
            soma = hashlib.sha256()
            gravados = 0
            while gravados < tamanho:
                try:
                    bloco = leitor.read(min(_BLOCO, tamanho - gravados))
                except OSError:
                    return self._falhar(attachment_id, "arquivo_incompleto")
                if not bloco:
                    return self._falhar(attachment_id, "arquivo_incompleto")
                try:
                    _escrever_tudo(fd, bloco)
                except OSError:
                    return self._falhar(attachment_id, "falha_ao_salvar")
                soma.update(bloco)
                gravados += len(bloco)
            try:
                if not _conteudo_confere(ext, fd):
                    return self._falhar(attachment_id, "conteudo_invalido")
                os.fsync(fd)
                fechar, fd = fd, None
                os.close(fechar)
            except OSError:
                return self._falhar(attachment_id, "falha_ao_salvar")
            with self._lock:
                try:
                    estourou = self._cota_estourada(conversation_id)
                except PersistenceError:
                    return self._falhar(attachment_id, "falha_ao_salvar")
                if estourou:                    # 2ª verificação da DEC-076: nunca `ready`
                    self._descartar(conversation_id, attachment_id)
                    return _recusa("limite_total")
                try:
                    os.replace(parte, ref, src_dir_fd=rfd, dst_dir_fd=rfd)
                except OSError:
                    return self._falhar(attachment_id, "falha_ao_salvar")
                try:
                    concluido = self.store.anexo_concluir(attachment_id, gravados,
                                                          soma.hexdigest())
                except PersistenceError:
                    concluido = None
                if concluido:
                    return DecisaoArquivo(True, "", None)
                self._apagar(rfd, ref)                 # `ready` nunca sem arquivo, nem o inverso
                if concluido is None:
                    return self._falhar(attachment_id, "falha_ao_salvar")
            # removido ou conversa excluída durante a gravação
            if self.store.buscar_conversa(conversation_id, com_mensagens=False) is None:
                return _recusa("conversa_nao_encontrada")
            return _recusa("arquivo_inexistente")
        finally:
            if fd is not None:
                os.close(fd)
            if rfd is not None:
                self._apagar(rfd, parte)
                os.close(rfd)

    def _cota_estourada(self, conversation_id) -> bool:
        """Segunda verificação das cotas (DEC-076), sob o mesmo lock da reserva: com este
        attachment ainda `uploading` (pelo tamanho declarado), a conversa cabe nos limites?"""
        quantidade, total = self.store.anexo_uso(conversation_id)
        return quantidade > MAX_ANEXOS_POR_CONVERSA or total > MAX_BYTES_POR_CONVERSA

    def _descartar(self, conversation_id, attachment_id) -> None:
        """Registro sai antes de existir arquivo (o `.part` sai no `finally` da gravação)."""
        try:
            if self.store.anexo_marcar_removido(conversation_id, attachment_id) is not None:
                self.store.anexo_apagar(attachment_id)
        except PersistenceError:
            pass                       # fica `uploading`/`deleted`: a reconciliação do start fecha

    def _falhar(self, attachment_id, codigo) -> DecisaoArquivo:
        try:
            self.store.anexo_falhar(attachment_id, codigo)
        except PersistenceError:
            pass                       # fica `uploading`: a reconciliação do start fecha
        return _recusa(codigo)

    def _invalidar(self, reg, codigo) -> DecisaoArquivo:
        """`ready` → `error`, e um registro em erro não guarda arquivo."""
        with self._lock:
            self._falhar(reg["attachment_id"], codigo)
            if storage_ref_valido(reg["storage_ref"], reg["attachment_id"]):
                self._apagar_refs([reg["storage_ref"]])
        return _recusa(codigo)

    # -- remoção --------------------------------------------------------------
    def remover(self, conversation_id, attachment_id) -> bool:
        """Remove um attachment DESTA conversa. False se inexistente, de outra conversa ou já
        removido (idempotente). Se o arquivo não sair agora, o registro fica `deleted`
        (inutilizável) e a reconciliação do start conclui."""
        if not id_valido(attachment_id) or not isinstance(conversation_id, str):
            return False
        with self._lock:
            ref = self.store.anexo_marcar_removido(conversation_id, attachment_id)
            if ref is None:
                return False
            if self._apagar_refs([ref]):
                self.store.anexo_apagar(attachment_id)
        return True

    def excluir_conversa(self, conversation_id) -> bool:
        """Exclui a conversa com seus attachments: registros + mensagens + conversa numa
        transação (tudo ou nada); depois, os arquivos. False se a conversa não existia."""
        with self._lock:
            refs = self.store.excluir_conversa_com_anexos(conversation_id)
            if refs is None:
                return False
            self._apagar_refs(refs)
        return True

    # -- disco ----------------------------------------------------------------
    def _abrir_raiz(self, criar: bool):
        """Descritor da raiz FIXADA na construção, aberta com O_NOFOLLOW e apertada para 0700:
        um symlink posto depois no lugar dela é recusado, nunca seguido (o `/upload` legado
        re-resolve a raiz a cada gravação; aqui, não). None se ela ainda não existe."""
        if criar:
            os.makedirs(self.raiz, mode=0o700, exist_ok=True)
        try:
            return _abrir_dir_privado(self.raiz, criar=False)
        except FileNotFoundError:
            return None

    @staticmethod
    def _apagar(rfd, nome) -> bool:
        """unlink relativo à raiz (nunca segue symlink: remove o próprio link). Ausente = ok."""
        try:
            os.unlink(nome, dir_fd=rfd)
        except FileNotFoundError:
            pass
        except OSError:
            return False
        return True

    def _apagar_refs(self, refs) -> bool:
        if not refs:
            return True
        try:
            rfd = self._abrir_raiz(criar=False)
        except OSError:
            return False
        if rfd is None:
            return True
        try:
            ok = True
            for ref in refs:
                ok = storage_ref_valido(ref) and self._apagar(rfd, ref) and ok
            return ok
        finally:
            os.close(rfd)

    # -- reconciliação do start -------------------------------------------------
    def reconciliar(self) -> dict:
        """Uma passada determinística no start do Runtime, antes de servir. Devolve só
        contagens (sem nome, caminho ou conteúdo). OSError/PersistenceError propagam."""
        contagem = {"partes": 0, "incompletos": 0, "ausentes": 0, "trocados": 0,
                    "removidos": 0, "orfaos": 0}
        with self._lock:
            rfd = self._abrir_raiz(criar=False)
            try:
                conhecidos = set()
                for reg in self.store.anexos_para_reconciliar():
                    aid, ref = reg["attachment_id"], reg["storage_ref"]
                    estado = reg["processing_state"]
                    conhecidos.add(ref)
                    if not storage_ref_valido(ref, aid):
                        continue                       # o CHECK e o contrato já impedem
                    if estado == UPLOADING:
                        if rfd is not None:
                            self._apagar(rfd, ref)
                        self.store.anexo_falhar(aid, "arquivo_incompleto")
                        contagem["incompletos"] += 1
                    elif estado == DELETED:
                        if rfd is None or self._apagar(rfd, ref):
                            self.store.anexo_apagar(aid)
                            contagem["removidos"] += 1
                    elif estado == ERROR:
                        if rfd is not None:
                            self._apagar(rfd, ref)
                    elif estado == READY:
                        problema = self._conferir(rfd, ref, reg["size"])
                        if problema:
                            if rfd is not None:
                                self._apagar(rfd, ref)
                            self.store.anexo_falhar(aid, problema)
                            contagem["ausentes" if problema == "arquivo_inexistente"
                                     else "trocados"] += 1
                if rfd is not None:
                    for nome in os.listdir(rfd):
                        if _PARTE.fullmatch(nome):
                            chave = "partes"
                        elif storage_ref_valido(nome) and nome not in conhecidos:
                            chave = "orfaos"
                        else:
                            continue
                        try:
                            if stat.S_ISDIR(os.stat(nome, dir_fd=rfd,
                                                    follow_symlinks=False).st_mode):
                                continue
                        except FileNotFoundError:
                            continue
                        if self._apagar(rfd, nome):
                            contagem[chave] += 1
            finally:
                if rfd is not None:
                    os.close(rfd)
        return contagem

    @staticmethod
    def _conferir(rfd, ref, tamanho):
        """Problema de um `ready` no disco, sem ler o conteúdo (o sha256 é conferido em `ler`)."""
        if rfd is None:
            return "arquivo_inexistente"
        try:
            info = os.stat(ref, dir_fd=rfd, follow_symlinks=False)
        except FileNotFoundError:
            return "arquivo_inexistente"
        if not stat.S_ISREG(info.st_mode) or info.st_size != tamanho:
            return "arquivo_trocado"
        return None
