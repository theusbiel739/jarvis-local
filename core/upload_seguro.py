"""Gravação segura do `/upload` legado (M1A.4, DEC-068/DEC-074).

A M1A.3 fechou a parte HTTP do `/upload`; aqui fica a parte de sistema de arquivos, sem mudar
o contrato da página (nomes legados, slots, "substituir" e formato da resposta):

  - destino sempre DENTRO da raiz de uploads: slot e nome conferidos por `resolver_relativo`
    (realpath + commonpath) e TODAS as operações seguintes (criar o `.part`, conferir, trocar,
    limpar) feitas relativas aos descritores da raiz e do slot, abertos com `O_NOFOLLOW` — um
    slot trocado por symlink no meio do caminho é recusado e nada segue symlink depois da
    checagem; symlink/pasta/FIFO no lugar do arquivo de destino é recusado, nunca seguido;
  - diretórios privados (0700, inclusive os que já existiam) e arquivo privado (0600);
  - o corpo é gravado em streaming num `.part` exclusivo (`O_EXCL`, `O_NOFOLLOW`), contando os
    bytes REAIS contra o Content-Length (corpo curto → recusa) e com teto próprio;
  - assinatura conferida com a extensão (PDF, DOCX pela validação de ZIP da DEC-074, texto
    que não seja binário conhecido), sobre o que de fato foi gravado;
  - `fsync` + `os.replace` atômico (mesmo padrão de `skills/registry.py`), substituindo o
    arquivo anterior inteiro ou nada;
  - qualquer falha remove o `.part`; `.part` órfãos de uma queda são limpos no start.
"""
from __future__ import annotations

import errno
import os
import re
import stat
import uuid
from typing import Iterable

from .file_boundary import (LIMITES_DOCX, MAX_UPLOAD_BYTES_LEGADO, DecisaoArquivo,
                            normalizar_raiz, resolver_relativo, validar_zip_bytes)

_BLOCO = 64 * 1024
_PARTE = re.compile(r"\.jarvis-[0-9a-f]{32}\.part")
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
_FLAGS_DIR = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | _NOFOLLOW | _CLOEXEC
# Binários conhecidos que não podem chegar como .txt/.md (PDF, ZIP, ELF, Mach-O).
_MAGICAS_BINARIAS = (b"%PDF-", b"PK\x03\x04", b"\x7fELF", b"\xcf\xfa\xed\xfe",
                     b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xfe\xed\xfa\xcf")


def _recusa(motivo: str) -> DecisaoArquivo:
    return DecisaoArquivo(False, motivo, None)


def _componente_unico(nome) -> bool:
    return (isinstance(nome, str) and nome not in ("", ".", "..")
            and "/" not in nome and "\x00" not in nome)


def _abrir_dir_privado(nome: str, dir_fd=None, criar: bool = True) -> int:
    """Descritor de um diretório aberto SEM seguir symlink (relativo a `dir_fd`), criado 0700
    se faltar e apertado para 0700 se já existia. Symlink no lugar → OSError (ENOTDIR/ELOOP)."""
    if criar:
        try:
            os.mkdir(nome, 0o700, dir_fd=dir_fd)
        except FileExistsError:
            pass
    fd = os.open(nome, _FLAGS_DIR, dir_fd=dir_fd)
    try:
        info = os.fstat(fd)
        if not stat.S_ISDIR(info.st_mode):
            raise NotADirectoryError(errno.ENOTDIR, "não é diretório", nome)
        if stat.S_IMODE(info.st_mode) != 0o700:
            os.fchmod(fd, 0o700)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _abrir_raiz(raiz: str) -> int:
    raiz_real = normalizar_raiz(raiz)                 # ValueError: `/`, relativa, NUL
    os.makedirs(raiz_real, mode=0o700, exist_ok=True)
    return _abrir_dir_privado(raiz_real, criar=False)


def preparar_raiz_uploads(raiz: str, slots: Iterable[str]) -> int:
    """Start do Dashboard: raiz criada ou apertada para 0700 (os arquivos antigos ficam
    privados por ela), slots existentes apertados para 0700 sem seguir symlink e `.part`
    órfãos de uma queda removidos — só os nomes `.jarvis-<hex>.part` que este módulo cria e só
    arquivos regulares. Devolve quantos `.part` removeu. OSError/ValueError propagam."""
    removidos = 0
    rfd = _abrir_raiz(raiz)
    try:
        for slot in slots:
            if not _componente_unico(slot):
                continue
            try:
                sfd = _abrir_dir_privado(slot, dir_fd=rfd, criar=False)
            except OSError:             # slot ainda não existe ou virou symlink: nada a limpar
                continue
            try:
                for nome in os.listdir(sfd):
                    if not _PARTE.fullmatch(nome):
                        continue
                    try:
                        if stat.S_ISREG(os.stat(nome, dir_fd=sfd, follow_symlinks=False).st_mode):
                            os.unlink(nome, dir_fd=sfd)
                            removidos += 1
                    except FileNotFoundError:
                        pass
            finally:
                os.close(sfd)
    finally:
        os.close(rfd)
    return removidos


def _escrever_tudo(fd: int, dados: bytes) -> None:
    vista = memoryview(dados)
    while vista:
        vista = vista[os.write(fd, vista):]


def _ler_tudo(fd: int) -> bytes:
    os.lseek(fd, 0, os.SEEK_SET)
    partes = []
    while True:
        pedaco = os.read(fd, 1024 * 1024)
        if not pedaco:
            return b"".join(partes)
        partes.append(pedaco)


def _assinatura_confere(ext: str, fd: int) -> bool:
    """Confere o que FOI GRAVADO no `.part` (não o que o cliente declarou)."""
    if ext == ".docx":
        return bool(validar_zip_bytes(_ler_tudo(fd), LIMITES_DOCX))
    os.lseek(fd, 0, os.SEEK_SET)
    inicio = os.read(fd, 1024)
    if ext == ".pdf":
        return b"%PDF-" in inicio
    return not inicio.startswith(_MAGICAS_BINARIAS)          # .txt / .md


def gravar_upload(raiz: str, slot: str, nome: str, leitor, tamanho: int,
                  max_bytes: int = MAX_UPLOAD_BYTES_LEGADO) -> DecisaoArquivo:
    """Grava `tamanho` bytes de `leitor` em `<raiz>/<slot>/<nome>` (nome e slot já validados
    pelo legado; aqui conferidos de novo). `valor` = caminho real gravado. Motivos:
    `destino_invalido`, `arquivo_vazio`, `arquivo_muito_grande`, `arquivo_incompleto`,
    `conteudo_invalido`, `falha_ao_salvar`."""
    if not _componente_unico(slot) or not _componente_unico(nome):
        return _recusa("destino_invalido")
    if not isinstance(tamanho, int) or isinstance(tamanho, bool) or tamanho < 1:
        return _recusa("arquivo_vazio")
    if tamanho > max_bytes:
        return _recusa("arquivo_muito_grande")
    try:
        raiz_real = normalizar_raiz(raiz)
        destino = resolver_relativo(raiz_real, f"{slot}/{nome}")
    except ValueError:
        return _recusa("destino_invalido")
    pasta = os.path.join(raiz_real, slot)
    if not destino or os.path.dirname(destino.valor) != pasta:
        return _recusa("destino_invalido")          # slot/arquivo é symlink para outro lugar

    rfd = sfd = fd = None
    parte = f".jarvis-{uuid.uuid4().hex}.part"
    try:
        try:
            rfd = _abrir_raiz(raiz_real)
            sfd = _abrir_dir_privado(slot, dir_fd=rfd)
        except OSError as e:
            invalido = e.errno in (errno.ENOTDIR, errno.ELOOP)
            return _recusa("destino_invalido" if invalido else "falha_ao_salvar")
        try:
            atual = os.stat(nome, dir_fd=sfd, follow_symlinks=False)
        except FileNotFoundError:
            atual = None
        except OSError:
            return _recusa("falha_ao_salvar")
        if atual is not None and not stat.S_ISREG(atual.st_mode):
            return _recusa("destino_invalido")      # symlink/pasta/FIFO: nunca seguido
        try:
            fd = os.open(parte, os.O_RDWR | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _CLOEXEC,
                         0o600, dir_fd=sfd)
        except OSError:
            return _recusa("falha_ao_salvar")
        gravados = 0
        while gravados < tamanho:
            try:
                bloco = leitor.read(min(_BLOCO, tamanho - gravados))
            except OSError:                          # cliente caiu/estourou o tempo
                return _recusa("arquivo_incompleto")
            if not bloco:
                return _recusa("arquivo_incompleto")      # corpo menor que o anunciado
            try:
                _escrever_tudo(fd, bloco)
            except OSError:
                return _recusa("falha_ao_salvar")
            gravados += len(bloco)
        try:
            if not _assinatura_confere(os.path.splitext(nome)[1].lower(), fd):
                return _recusa("conteudo_invalido")
            os.fsync(fd)
            fechar, fd = fd, None            # fechado uma vez só, mesmo se o close falhar
            os.close(fechar)
            os.replace(parte, nome, src_dir_fd=sfd, dst_dir_fd=sfd)   # tudo ou nada; substitui
        except OSError:
            return _recusa("falha_ao_salvar")
        return DecisaoArquivo(True, "", os.path.join(pasta, nome))
    finally:
        if fd is not None:
            os.close(fd)
        if sfd is not None:
            try:
                os.unlink(parte, dir_fd=sfd)
            except OSError:           # já virou o destino; se sobrar, o próximo start limpa
                pass
            os.close(sfd)
        if rfd is not None:
            os.close(rfd)
