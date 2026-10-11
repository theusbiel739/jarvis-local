"""Um Runtime por banco — trava de processo do Runtime (DEC-078, fechamento da concorrência).

O `jarvis_lock` serializa os turnos DENTRO de um Runtime: a marca `attachment_derived` e os
efeitos sensíveis de um turno (cloud, web, memória, aprovação, Developer) nunca se intercalam.
Esta trava fecha o que falta: OUTRO processo sobre o mesmo banco. Antes de migrar o schema,
reconciliar anexos ou abrir o socket, o Runtime toma um `flock` exclusivo e não bloqueante num
arquivo auxiliar ao lado do banco — nunca no próprio arquivo SQLite — e o segura por toda a sua
vida. Se outro processo já o segura, o Runtime não sobe e não toca no banco.

- Identidade do banco: `realpath` do caminho. Caminho relativo, `..`, barra repetida e symlink
  (de pasta ou do próprio arquivo) caem no MESMO arquivo de trava.
- O descritor fica aberto até `liberar()`. Se o processo morre, o sistema operacional solta a
  trava: um arquivo de trava que sobrou no disco não significa instância ativa, e ele não é
  apagado no encerramento.
- Arquivo privado (0600), aberto sem seguir symlink, vazio: nada é escrito nele.

Só biblioteca padrão (`fcntl`: macOS/Unix).
"""
from __future__ import annotations

import errno
import fcntl
import os
import stat

SUFIXO = ".runtime.lock"
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_CLOEXEC = getattr(os, "O_CLOEXEC", 0)


class TravaDoBancoErro(RuntimeError):
    """O Runtime não pode subir sobre este banco. `codigo` diz por quê, sem caminho."""

    codigo = "trava_invalida"


class BancoEmUso(TravaDoBancoErro):
    """Outro Runtime já segura a trava deste banco."""

    codigo = "banco_em_uso"


def caminho_da_trava(db_path: str) -> str:
    """Arquivo de trava do banco: o caminho CANÔNICO do banco + `.runtime.lock`."""
    if not isinstance(db_path, str) or not db_path or "\x00" in db_path:
        raise TravaDoBancoErro("caminho do banco inválido")
    return os.path.realpath(os.path.abspath(db_path)) + SUFIXO


class TravaDoBanco:
    """A trava tomada. Guarda o descritor aberto; `liberar()` é idempotente."""

    def __init__(self, fd: int, caminho: str) -> None:
        self.fd, self.caminho = fd, caminho

    @property
    def ativa(self) -> bool:
        return self.fd is not None

    def liberar(self) -> None:
        fd, self.fd = self.fd, None
        if fd is None:
            return
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass                           # fechar o descritor já solta a trava
        finally:
            os.close(fd)                   # o arquivo fica no disco, de propósito


def adquirir(db_path: str) -> TravaDoBanco:
    """Toma a trava exclusiva do banco, sem esperar. `BancoEmUso` se outro processo (ou outro
    Runtime neste processo) a segura; `TravaDoBancoErro` se o arquivo de trava não pode ser
    aberto com segurança. Não abre, não cria e não altera o arquivo do banco."""
    caminho = caminho_da_trava(db_path)
    try:
        os.makedirs(os.path.dirname(caminho), exist_ok=True)
        fd = os.open(caminho, os.O_RDWR | os.O_CREAT | _NOFOLLOW | _CLOEXEC, 0o600)
    except OSError as e:                   # symlink no lugar (ELOOP), pasta, sem permissão…
        raise TravaDoBancoErro("o arquivo de trava do banco não pôde ser aberto "
                               f"({errno.errorcode.get(e.errno, 'erro')})") from None
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise TravaDoBancoErro("o arquivo de trava do banco não é um arquivo regular")
        if stat.S_IMODE(info.st_mode) != 0o600:
            os.fchmod(fd, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            if e.errno in (errno.EWOULDBLOCK, errno.EAGAIN):
                raise BancoEmUso("outro Runtime já está usando este banco") from None
            raise
        agora = os.stat(caminho, follow_symlinks=False)
        if (agora.st_dev, agora.st_ino) != (info.st_dev, info.st_ino):
            raise TravaDoBancoErro("o arquivo de trava do banco foi trocado durante a abertura")
    except TravaDoBancoErro:
        os.close(fd)
        raise
    except OSError as e:
        os.close(fd)
        raise TravaDoBancoErro("a trava do banco não pôde ser tomada "
                               f"({errno.errorcode.get(e.errno, 'erro')})") from None
    return TravaDoBanco(fd, caminho)
