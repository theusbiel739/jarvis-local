"""Segredo único no Keychain do macOS (Sprint 2.3A — DEC-057).

Guarda UM segredo (o refresh token do Google Calendar) como item "generic password" do Keychain
de login, pelo binário do sistema `/usr/bin/security`, sem dependência nova e compatível com o
Python 3.9 do app (py2app). Regras:
- o segredo nunca vai em argv: a gravação usa `security -i` e passa o comando pelo stdin; a
  leitura usa `find-generic-password -w`, com o valor capturado pelo pipe (stdout);
- nada é impresso, registrado em log, SQLite, variável de ambiente ou arquivo; mensagens de erro
  não carregam o segredo nem a saída do comando;
- o segredo só aceita caracteres de token (sem aspas, espaço, barra invertida ou quebra de
  linha), para não haver injeção na linha lida pelo `security -i`;
- serviço e conta são fixos no chamador; sem shell, com timeout.
Na Sprint 2.3A nada usa esta classe em produção: a primeira gravação real depende do gate
humano do OAuth.
"""
from __future__ import annotations

import re
import subprocess
from typing import Callable, Optional

SECURITY = "/usr/bin/security"
TIMEOUT_S = 10.0
_NAO_ENCONTRADO = 44                      # código de saída do `security` para item inexistente
_NOME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_SEGREDO = re.compile(r"^[A-Za-z0-9._~+/=-]{8,4096}$")


class KeychainError(Exception):
    """Falha ao acessar o Keychain (sem detalhes: nunca carrega segredo nem saída)."""


class KeychainSecret:
    """Um segredo identificado por (serviço, conta). Operações: `read`, `write`, `delete`."""

    def __init__(self, service: str, account: str, *, runner: Optional[Callable] = None,
                 timeout_s: float = TIMEOUT_S) -> None:
        if not _NOME.match(service or "") or not _NOME.match(account or ""):
            raise ValueError("serviço e conta devem ser identificadores simples")
        self._service, self._account = service, account
        self._runner = runner or subprocess.run
        self._timeout_s = timeout_s

    def _rodar(self, argv, entrada: Optional[str] = None):
        try:
            return self._runner(argv, input=entrada, capture_output=True, text=True,
                                timeout=self._timeout_s, shell=False, env={"PATH": "/usr/bin"})
        except (OSError, subprocess.SubprocessError):
            raise KeychainError("keychain indisponível") from None

    def read(self) -> Optional[str]:
        """O segredo, ou None se o item não existe."""
        r = self._rodar([SECURITY, "find-generic-password", "-s", self._service,
                         "-a", self._account, "-w"])
        if r.returncode == _NAO_ENCONTRADO:
            return None
        valor = (r.stdout or "").strip()
        if r.returncode != 0 or not _SEGREDO.match(valor):
            raise KeychainError("leitura do keychain falhou")
        return valor

    def write(self, segredo: str) -> None:
        """Cria ou substitui o item. O segredo vai só pelo stdin do `security -i`."""
        if not isinstance(segredo, str) or not _SEGREDO.match(segredo):
            raise ValueError("segredo com formato inesperado")
        comando = 'add-generic-password -U -s "%s" -a "%s" -w "%s"\n' % (
            self._service, self._account, segredo)
        r = self._rodar([SECURITY, "-i"], entrada=comando)
        if r.returncode != 0:
            raise KeychainError("gravação no keychain falhou")
        if self.read() != segredo:          # `security -i` pode sair 0 mesmo se o comando falhar
            raise KeychainError("gravação no keychain não confirmada")

    def delete(self) -> bool:
        """Remove o item. True se removeu, False se não existia."""
        r = self._rodar([SECURITY, "delete-generic-password", "-s", self._service,
                         "-a", self._account])
        if r.returncode == _NAO_ENCONTRADO:
            return False
        if r.returncode != 0:
            raise KeychainError("remoção do keychain falhou")
        return True

    def __repr__(self) -> str:                      # nunca mostra o segredo
        return "KeychainSecret(service=%r, account=%r)" % (self._service, self._account)
