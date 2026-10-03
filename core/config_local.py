"""Configuração local persistente e NÃO secreta do Jarvis (G0.1A — DEC-060).

O Runtime lia a configuração das integrações só do ambiente do processo; aberto pelo Jarvis.app
(Finder/LaunchAgent) ele não recebe os `export` do shell. Aqui a configuração vive num JSON
privado — `~/Library/Application Support/Jarvis/config.json` — lido pelo PRÓPRIO processo que
a consome (Runtime e CLI do OAuth), qualquer que seja o lançador.

Regras:
- só as 6 chaves de `CHAVES`, todas não secretas, com valor validado por chave. Chave fora da
  allowlist recusa o arquivo inteiro (`unsupported_key`); nome com cara de segredo
  (`forbidden_key`), valor com cara de token (`forbidden_value`) ou valor fora do formato
  (`invalid_value`) também. Nunca há configuração parcialmente aplicada;
- arquivo regular, do próprio usuário, sem permissão para grupo/outros (0600) e sem symlink;
  senão `insecure_permissions`;
- variável presente no ambiente (mesmo vazia) vence o arquivo. `os.environ` nunca é alterado:
  `ambiente_efetivo` devolve uma cópia;
- `JARVIS_CONFIG_FILE` aponta outro arquivo (caminho absoluto) ou `off` desliga a leitura (a
  suíte usa `off`); `JARVIS_APP_DATA_DIR` muda a pasta base, como no Jarvis.app;
- diagnóstico só com estado e NOMES das chaves aplicadas: nunca valor, caminho ou coordenada;
- refresh e access tokens nunca passam por aqui (Keychain e memória). O JSON do cliente OAuth
  fica fora do repositório; local estável recomendado: `~/Library/Application Support/Jarvis/
  oauth/` (pasta 0700, arquivos 0600).

CLI (nunca imprime valor): `python3 -m core.config_local status | set CHAVE VALOR | unset CHAVE |
remove | importar-env`. A mudança vale depois de reiniciar o Jarvis.
"""
from __future__ import annotations

import errno
import json
import math
import os
import re
import stat
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Dict, Mapping, Optional, Tuple

ENV_CONFIG_FILE = "JARVIS_CONFIG_FILE"
ENV_APP_DATA_DIR = "JARVIS_APP_DATA_DIR"
DESLIGADO = "off"
NOME_ARQUIVO = "config.json"
VERSAO = 1
MAX_BYTES = 16 * 1024
MAX_VALOR = 1024
MAX_ITENS = 20                     # = briefing_contract.MAX_ITEMS (módulo sem dependências)

ENV_CALENDAR = "JARVIS_GOOGLE_OAUTH_CLIENT_FILE"
ENV_GMAIL = "JARVIS_GOOGLE_GMAIL_OAUTH_CLIENT_FILE"
ENV_LAT = "JARVIS_BRIEFING_WEATHER_LAT"
ENV_LON = "JARVIS_BRIEFING_WEATHER_LON"
ENV_NEWS = "JARVIS_BRIEFING_NEWS"
ENV_MAX_ITEMS = "JARVIS_BRIEFING_MAX_ITEMS"
CHAVES = (ENV_CALENDAR, ENV_GMAIL, ENV_LAT, ENV_LON, ENV_NEWS, ENV_MAX_ITEMS)
CHAVES_CAMINHO = (ENV_CALENDAR, ENV_GMAIL)

PRESENT, ABSENT, DISABLED = "present", "absent", "disabled"
INVALID, INSECURE = "invalid", "insecure_permissions"
UNSUPPORTED_KEY, FORBIDDEN_KEY = "unsupported_key", "forbidden_key"
FORBIDDEN_VALUE, INVALID_VALUE = "forbidden_value", "invalid_value"
_GRAVIDADE = (FORBIDDEN_KEY, FORBIDDEN_VALUE, UNSUPPORTED_KEY, INVALID_VALUE)

_PREFIXOS_SECRETOS = ("JARVIS_SECRET_", "ANTHROPIC_", "OPENAI_")
_NOME_SECRETO = re.compile(r"SECRET|TOKEN|PASSW|PRIVATE|REFRESH|CREDENTIAL|API_?KEY|"
                           r"(^|_)KEY($|_)")
_VALOR_SECRETO = re.compile(r"ya29\.|1//|GOCSPX-|-----BEGIN")
_INTEIRO = re.compile(r"[0-9]{1,2}")
_REPO = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class ConfigLocal:
    """Resultado da leitura: `estado`, `local` (`default`/`override`/`disabled`) e os valores
    (só quando `estado == present`; fora do `repr`)."""
    estado: str
    local: str = "default"
    valores: Mapping[str, str] = field(default_factory=dict, repr=False)


def caminho_config(env: Optional[Mapping[str, str]] = None) -> Tuple[Optional[Path], str]:
    """(caminho, local). `JARVIS_CONFIG_FILE=off` → (None, `disabled`)."""
    ambiente = os.environ if env is None else env
    explicito = (ambiente.get(ENV_CONFIG_FILE) or "").strip()
    if explicito.lower() == DESLIGADO:
        return None, DISABLED
    if explicito:
        return Path(explicito), "override"
    base = (ambiente.get(ENV_APP_DATA_DIR) or "").strip()
    if base:
        return Path(base) / NOME_ARQUIVO, "override"
    return Path.home() / "Library" / "Application Support" / "Jarvis" / NOME_ARQUIVO, "default"


def validar_chave(chave) -> Optional[str]:
    """None se a chave é suportada; senão `forbidden_key` ou `unsupported_key`."""
    if not isinstance(chave, str):
        return UNSUPPORTED_KEY
    nome = chave.upper()
    if nome.startswith(_PREFIXOS_SECRETOS) or _NOME_SECRETO.search(nome):
        return FORBIDDEN_KEY
    return None if chave in CHAVES else UNSUPPORTED_KEY


def validar_valor(chave: str, valor) -> Optional[str]:
    """None se o valor serve para a chave; senão `forbidden_value` ou `invalid_value`."""
    if not isinstance(valor, str) or not valor or len(valor) > MAX_VALOR:
        return INVALID_VALUE
    if _VALOR_SECRETO.search(valor):
        return FORBIDDEN_VALUE
    if valor != valor.strip() or any(ord(c) < 32 or ord(c) == 127 for c in valor):
        return INVALID_VALUE
    if chave in CHAVES_CAMINHO:                       # caminho absoluto, fora do repositório
        caminho = Path(valor)
        if not caminho.is_absolute():
            return INVALID_VALUE
        try:
            real = caminho.resolve()
        except (OSError, RuntimeError):
            return INVALID_VALUE
        return INVALID_VALUE if real == _REPO or _REPO in real.parents else None
    if chave in (ENV_LAT, ENV_LON):
        try:
            numero = float(valor)
        except ValueError:
            return INVALID_VALUE
        limite = 90 if chave == ENV_LAT else 180
        return None if math.isfinite(numero) and -limite <= numero <= limite else INVALID_VALUE
    if chave == ENV_NEWS:
        return None if valor in ("0", "1") else INVALID_VALUE
    if chave == ENV_MAX_ITEMS:
        return None if _INTEIRO.fullmatch(valor) and 1 <= int(valor) <= MAX_ITENS \
            else INVALID_VALUE
    return INVALID_VALUE


def _sem_duplicatas(pares):
    chaves = [k for k, _ in pares]
    if len(chaves) != len(set(chaves)):
        raise ValueError("chave duplicada")
    return dict(pares)


def _ler(caminho: Path) -> Tuple[str, Dict[str, str]]:
    """(estado, valores). Abre sem seguir symlink e sem bloquear em FIFO; confere dono,
    permissão e tipo pelo próprio descritor aberto."""
    try:
        fd = os.open(str(caminho), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError:
        return ABSENT, {}
    except OSError as exc:
        return (INSECURE if exc.errno == errno.ELOOP else INVALID), {}
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return INVALID, {}
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
            return INSECURE, {}
        partes, total = [], 0
        while total <= MAX_BYTES:
            bloco = os.read(fd, MAX_BYTES + 1 - total)
            if not bloco:
                break
            partes.append(bloco)
            total += len(bloco)
    finally:
        os.close(fd)
    if total > MAX_BYTES:
        return INVALID, {}
    try:
        doc = json.loads(b"".join(partes).decode("utf-8"), object_pairs_hook=_sem_duplicatas)
    except (UnicodeDecodeError, ValueError):
        return INVALID, {}
    versao = doc.get("version") if isinstance(doc, dict) else None
    if not isinstance(doc, dict) or set(doc) != {"version", "env"} \
            or isinstance(versao, bool) or versao != VERSAO or not isinstance(doc["env"], dict):
        return INVALID, {}
    erros = set()
    for chave, valor in doc["env"].items():            # valor com cara de token é visto
        erros.add(validar_chave(chave))                 # mesmo sob chave recusada
        erros.add(validar_valor(chave, valor))
    for codigo in _GRAVIDADE:                          # o erro mais grave decide o estado
        if codigo in erros:
            return codigo, {}
    return PRESENT, dict(doc["env"])


def carregar(env: Optional[Mapping[str, str]] = None) -> ConfigLocal:
    """Lê o arquivo de configuração (ou não, se desligado). Nunca levanta exceção de I/O."""
    caminho, local = caminho_config(env)
    if caminho is None:
        return ConfigLocal(DISABLED, local=DISABLED)
    if not caminho.is_absolute():
        return ConfigLocal(INVALID, local=local)
    try:
        estado, valores = _ler(caminho)
    except OSError:
        return ConfigLocal(INVALID, local=local)
    if estado != PRESENT:
        return ConfigLocal(estado, local=local)
    return ConfigLocal(PRESENT, local=local, valores=MappingProxyType(valores))


def ambiente_efetivo(env: Optional[Mapping[str, str]] = None,
                     config: Optional[ConfigLocal] = None) -> Dict[str, str]:
    """Cópia do ambiente completada com o arquivo: o ambiente vence (mesmo vazio)."""
    ambiente = os.environ if env is None else env
    config = carregar(ambiente) if config is None else config
    efetivo = dict(ambiente)
    if config.estado == PRESENT:
        for chave, valor in config.valores.items():
            efetivo.setdefault(chave, valor)
    return efetivo


def diagnostico(config: ConfigLocal, env: Optional[Mapping[str, str]] = None) -> dict:
    """Só estado e NOMES (da allowlist) das chaves; nunca valor, caminho ou coordenada."""
    ambiente = os.environ if env is None else env
    chaves = sorted(config.valores) if config.estado == PRESENT else []
    return {"file": config.estado, "location": config.local,
            "version": VERSAO if config.estado == PRESENT else None,
            "keys_from_file": [c for c in chaves if c not in ambiente],
            "keys_overridden_by_env": [c for c in chaves if c in ambiente],
            "supported_keys": len(CHAVES)}


# ----------------------------------------------------------------- CLI (nunca imprime valor)
USO = ("uso: python3 -m core.config_local status | set CHAVE VALOR | unset CHAVE | remove | "
       "importar-env")


def _escrever(caminho: Path, valores: Mapping[str, str]) -> None:
    """Grava de forma atômica: arquivo temporário 0600 na mesma pasta + `os.replace`."""
    caminho.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    conteudo = json.dumps({"version": VERSAO, "env": dict(sorted(valores.items()))},
                          indent=2, ensure_ascii=False) + "\n"
    fd, temporario = tempfile.mkstemp(prefix=".config.", suffix=".tmp", dir=str(caminho.parent))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as arquivo:
            arquivo.write(conteudo)
            arquivo.flush()
            os.fsync(arquivo.fileno())
        os.replace(temporario, str(caminho))
    except BaseException:
        try:
            os.unlink(temporario)
        except OSError:
            pass
        raise


def _exibivel(caminho: Path) -> str:
    casa = str(Path.home())
    texto = str(caminho)
    return "~" + texto[len(casa):] if texto == casa or texto.startswith(casa + os.sep) else texto


def _cliente(valor: str) -> str:
    """Situação do JSON do cliente OAuth sem abri-lo: existe? é privado (sem grupo/outros)?"""
    try:
        info = os.stat(valor)
    except OSError:
        return "arquivo do cliente não encontrado"
    privado = stat.S_ISREG(info.st_mode) and not stat.S_IMODE(info.st_mode) & 0o077
    return "arquivo do cliente existe, " + ("privado (0600)" if privado else "permissão aberta")


def _status(caminho: Optional[Path], local: str) -> int:
    config = carregar()
    if caminho is None:
        print("configuração local: desligada (JARVIS_CONFIG_FILE=off)")
    else:
        print("arquivo: %s (%s)" % (_exibivel(caminho), local))
        print("estado: %s" % config.estado)
        if config.estado not in (PRESENT, ABSENT):
            print("nenhuma chave do arquivo é aplicada até ele ser corrigido ou removido")
    efetivo = ambiente_efetivo(config=config)
    for chave in CHAVES:
        if chave in os.environ:
            origem = "sobrescrito pelo ambiente" if chave in config.valores else "só no ambiente"
        elif chave in config.valores:
            origem = "definido no arquivo"
        else:
            origem = "ausente"
        extra = ""
        if chave in CHAVES_CAMINHO and efetivo.get(chave, "").strip():
            extra = " · " + _cliente(efetivo[chave].strip())
        print("%s: %s%s" % (chave, origem, extra))
    return 0 if config.estado in (PRESENT, ABSENT, DISABLED) else 1


def main(argv) -> int:
    args = list(argv[1:])
    comando = args[0] if args else "status"
    caminho, local = caminho_config()
    if comando == "status" and len(args) <= 1:
        return _status(caminho, local)
    if comando not in ("set", "unset", "remove", "importar-env"):
        print(USO)
        return 2
    if caminho is None:
        print("configuração local desligada (JARVIS_CONFIG_FILE=off): nada alterado")
        return 1
    if not caminho.is_absolute():
        print("JARVIS_CONFIG_FILE precisa ser um caminho absoluto: nada alterado")
        return 1
    if comando == "remove":
        if len(args) != 1:
            print(USO)
            return 2
        try:
            info = os.lstat(str(caminho))
        except FileNotFoundError:
            print("nenhum arquivo de configuração para remover")
            return 0
        if stat.S_ISDIR(info.st_mode):
            print("o caminho da configuração é uma pasta: nada removido")
            return 1
        os.remove(str(caminho))
        print("configuração local removida (Keychain intacto); reinicie o Jarvis para aplicar")
        return 0
    atual = carregar()
    if atual.estado not in (PRESENT, ABSENT):
        print("arquivo atual recusado (%s): corrija-o ou use `remove`; nada alterado"
              % atual.estado)
        return 1
    valores = dict(atual.valores)
    if comando == "set":
        if len(args) != 3:
            print(USO)
            return 2
        chave, valor = args[1], args[2]
        erro = validar_chave(chave) or validar_valor(chave, valor)
        if erro:
            print("%s recusado (%s): nada alterado"
                  % (chave if chave in CHAVES else "chave informada", erro))
            return 1
        valores[chave] = valor
        alteradas = [chave]
    elif comando == "unset":
        if len(args) != 2:
            print(USO)
            return 2
        chave = args[1]
        if validar_chave(chave):
            print("chave informada não é suportada: nada alterado")
            return 1
        if chave not in valores:
            print("%s já estava ausente: nada alterado" % chave)
            return 0
        del valores[chave]
        alteradas = [chave]
    else:                                              # importar-env: tudo ou nada
        presentes = [c for c in CHAVES if (os.environ.get(c) or "").strip()]
        ruins = [(c, validar_valor(c, os.environ[c])) for c in presentes]
        ruins = [(c, e) for c, e in ruins if e]
        if ruins:
            print("importação recusada: %s; nada alterado"
                  % ", ".join("%s (%s)" % par for par in ruins))
            return 1
        if not presentes:
            print("nenhuma chave suportada está definida no ambiente: nada alterado")
            return 0
        for chave in presentes:
            valores[chave] = os.environ[chave]
        alteradas = presentes
    _escrever(caminho, valores)
    print("%s: %s (arquivo 0600); reinicie o Jarvis para aplicar"
          % ("removida" if comando == "unset" else "gravada", ", ".join(alteradas)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
