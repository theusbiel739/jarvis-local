"""Disponibilidade persistente do OpenAI pela assinatura — arquivo dedicado (DEC-082).

O Jarvis.app aberto pelo Finder, pelo LaunchAgent ou por "Reiniciar Jarvis" não recebe variáveis de
ambiente, e o `config.json` da DEC-060 recusa chaves de Brain/cloud. A disponibilidade do provider
`openai_subscription` pode morar num arquivo PRÓPRIO, independente do `config.json`:
`~/Library/Application Support/Jarvis/brain_openai.json`.

082.1: leitura e validação, escrita atômica e a CLI. 082.2: `resolver_openai`, a precedência em
bloco que `runtime.servir` usa — qualquer `JARVIS_BRAIN_OPENAI_*` no ambiente faz o grupo vir só
do ambiente e o arquivo nem é aberto; senão, um arquivo válido e habilitado vira a flag, o caminho
do CLI e o limite diário de uma CÓPIA do ambiente, entregue a `OpenAISubscriptionSettings`.

Regras (DEC-082):
- caminho: `JARVIS_OPENAI_CONFIG_FILE` (`off` desliga; caminho absoluto aponta outro arquivo),
  senão `JARVIS_APP_DATA_DIR/brain_openai.json`, senão o padrão. `JARVIS_CONFIG_FILE` não
  interfere;
- documento v1 `{"version": 1, "enabled": bool, "cli_path": str, "daily_limit": int}`, com tipos
  JSON exatos e conjunto de chaves fechado. Modelo, esforço e `CODEX_HOME` nunca são persistidos;
- `cli_path`: validação lexical sempre; existência, arquivo regular, sem symlink e caminho
  resolvido fora do repositório só com `enabled: true`. A leitura NUNCA calcula SHA-256: o hash
  do CLI fixado é conferido no `habilitar` e no provider, antes de qualquer subprocesso;
- segredo nunca: nome suspeito → `forbidden_key`, valor com padrão de segredo →
  `forbidden_value`. O valor nunca é ecoado;
- fail closed, sem aplicação parcial; arquivo regular do próprio usuário, 0600, sem symlink;
- resultado só com vocabulário fechado, sem caminho no `repr` nem no diagnóstico.

CLI (nunca imprime `cli_path` nem valor recebido; nunca executa o Codex):
`python3 -m core.config_openai status | habilitar [CAMINHO_DO_CLI] | desabilitar | limite N |
remover`.
"""
from __future__ import annotations

import errno
import json
import os
import re
import stat
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Iterator, Mapping, Optional, Tuple

ENV_ARQUIVO = "JARVIS_OPENAI_CONFIG_FILE"
ENV_APP_DATA_DIR = "JARVIS_APP_DATA_DIR"
DESLIGADO = "off"
NOME_ARQUIVO = "brain_openai.json"
VERSAO = 1
MAX_BYTES = 4 * 1024
MAX_CAMINHO = 1024
LIMITE_MIN, LIMITE_MAX, LIMITE_PADRAO = 1, 20, 5
CHAVES = ("version", "enabled", "cli_path", "daily_limit")
PREFIXO_ENV = "JARVIS_BRAIN_OPENAI_"
# As três variáveis que um arquivo habilitado preenche (= `brain_provider_openai.ENV_*`).
ENV_FLAG = PREFIXO_ENV + "SUBSCRIPTION"
ENV_CLI = PREFIXO_ENV + "CLI"
ENV_DAILY_LIMIT = PREFIXO_ENV + "DAILY_LIMIT"

# -- vocabulário fechado (DEC-082, seção 7) ---------------------------------------------------
NONE, FILE, ENV = "none", "file", "env"
FONTES = (NONE, FILE, ENV)
ABSENT, VALID, INVALID, DISABLED = "absent", "valid", "invalid", "disabled"
ESTADOS = (ABSENT, VALID, INVALID, DISABLED)
INVALID_JSON = "invalid_json"
INVALID_DOCUMENT = "invalid_document"
UNSUPPORTED_VERSION = "unsupported_version"
NOT_REGULAR_FILE = "not_regular_file"
INSECURE_PERMISSIONS = "insecure_permissions"
UNSUPPORTED_KEY = "unsupported_key"
FORBIDDEN_KEY = "forbidden_key"
FORBIDDEN_VALUE = "forbidden_value"
INVALID_VALUE = "invalid_value"
INVALID_OVERRIDE = "invalid_override"
CONFIG_OFF = "config_off"
ENV_PRECEDENCE = "env_precedence"
NOT_LOADED = "not_loaded"
MOTIVOS = (INVALID_JSON, INVALID_DOCUMENT, UNSUPPORTED_VERSION, NOT_REGULAR_FILE,
           INSECURE_PERMISSIONS, UNSUPPORTED_KEY, FORBIDDEN_KEY, FORBIDDEN_VALUE, INVALID_VALUE,
           INVALID_OVERRIDE, CONFIG_OFF, ENV_PRECEDENCE, NOT_LOADED)
# Recusas das variáveis `JARVIS_BRAIN_OPENAI_*` (DEC-082, seção 5): o vocabulário de `from_env`.
SECRET_NOT_ACCEPTED = "secret_not_accepted"
API_KEY_NOT_ACCEPTED = "api_key_not_accepted"
UNKNOWN_SETTING = "unknown_setting"
FLAG_OFF = "flag_off"
# Com mais de um erro, vale o mais grave (DEC-082, seção 3).
_GRAVIDADE = (FORBIDDEN_KEY, FORBIDDEN_VALUE, INVALID_JSON, UNSUPPORTED_VERSION, UNSUPPORTED_KEY,
              INVALID_VALUE, INVALID_DOCUMENT)

_NOME_SUSPEITO = re.compile(r"SECRET|TOKEN|PASSW|PRIVATE|REFRESH|CREDENTIAL|API_?KEY|"
                            r"(^|_)KEY($|_)|AUTH|BEARER|COOKIE|SESSION")
_VALOR_SUSPEITO = re.compile(
    r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{16,}"                  # OpenAI: sk-, sk-proj-, sk-svcacct-…
    r"|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\."              # JWT
    r"|(?i:(?<![A-Za-z0-9])bearer\s+[A-Za-z0-9._~+/-]{8,})"    # cabeçalho Bearer
    r"|-----BEGIN"                                             # PEM / chave privada
    r"|ya29\.|1//|GOCSPX-")                                    # Google (paridade com a DEC-060)
_LIMITE_RE = re.compile(r"[1-9]|1[0-9]|20")
_SHA256_RE = re.compile(r"[0-9a-f]{64}")
_AQUI = os.path.dirname(os.path.abspath(__file__))
_RAIZES_REPO = tuple(sorted({os.path.normpath(os.path.join(_AQUI, os.pardir)),
                             str(Path(__file__).resolve().parents[1])}))
_NOTA_RUNTIME = ("vale a partir do próximo início do Jarvis; qualquer variável "
                 "JARVIS_BRAIN_OPENAI_* no lançamento faz o grupo vir do ambiente, e não deste "
                 "arquivo")


@dataclass(frozen=True)
class ConfiguracaoOpenAI:
    """Documento v1 aceito. `cli_path` fica fora do `repr`."""
    enabled: bool
    cli_path: Optional[str] = field(default=None, repr=False)
    daily_limit: int = LIMITE_PADRAO


@dataclass(frozen=True)
class ResultadoOpenAI:
    """Leitura do arquivo: `source`, `status` e `reason` do vocabulário fechado; `blocked_reason`
    `None` só quando o arquivo habilita o OpenAI. Nenhum caminho; `settings` fora do `repr`."""
    source: str
    status: str
    reason: Optional[str] = None
    blocked_reason: Optional[str] = FLAG_OFF
    settings: Optional[ConfiguracaoOpenAI] = field(default=None, repr=False)

    def diagnostico(self) -> dict:
        """Só os campos da DEC-082 (seção 7): nunca caminho, `cli_path` ou valor."""
        return {"config_source": self.source, "config_status": self.status,
                "config_reason": self.reason, "config_blocked_reason": self.blocked_reason}


# -- segredo -----------------------------------------------------------------------------------
def nome_suspeito(nome) -> bool:
    """Nome com cara de credencial (comparado em maiúsculas, separadores viram `_`)."""
    if not isinstance(nome, str):
        return False
    return bool(_NOME_SUSPEITO.search(re.sub(r"[^A-Z0-9]", "_", nome.upper())))


def valor_suspeito(texto) -> bool:
    """Texto com padrão de segredo: chave OpenAI, JWT, Bearer, PEM ou token Google."""
    return isinstance(texto, str) and bool(_VALOR_SUSPEITO.search(texto))


def motivo_das_variaveis(env: Mapping[str, str], conhecidas: Iterable[str]) -> Optional[str]:
    """Primeira recusa das variáveis `JARVIS_BRAIN_OPENAI_*` (DEC-082, seção 5) ou None. Função
    pura, ainda sem uso no Runtime: valor com padrão de segredo → `secret_not_accepted`; nome
    desconhecido suspeito → `api_key_not_accepted`; outro desconhecido → `unknown_setting`.
    Devolve só o código, nunca nome ou valor."""
    nomes = sorted(k for k in env if isinstance(k, str) and k.startswith(PREFIXO_ENV))
    if any(valor_suspeito(env.get(k) or "") for k in nomes):
        return SECRET_NOT_ACCEPTED
    conhecidas = set(conhecidas)
    estranhas = [k for k in nomes if k not in conhecidas]
    if any(nome_suspeito(k[len(PREFIXO_ENV):]) for k in estranhas):
        return API_KEY_NOT_ACCEPTED
    return UNKNOWN_SETTING if estranhas else None


# -- caminho -----------------------------------------------------------------------------------
def caminho_openai(env: Optional[Mapping[str, str]] = None
                   ) -> Tuple[Optional[Path], Optional[str], str]:
    """(caminho, motivo, local). `off` → (None, `config_off`, `disabled`); override relativo →
    (None, `invalid_override`, `override`). `JARVIS_CONFIG_FILE` não entra aqui."""
    ambiente = os.environ if env is None else env
    explicito = (ambiente.get(ENV_ARQUIVO) or "").strip()
    if explicito.lower() == DESLIGADO:
        return None, CONFIG_OFF, DISABLED
    if explicito:
        if not os.path.isabs(explicito):
            return None, INVALID_OVERRIDE, "override"
        return Path(explicito), None, "override"
    base = (ambiente.get(ENV_APP_DATA_DIR) or "").strip()
    if base:
        if not os.path.isabs(base):
            return None, INVALID_OVERRIDE, "override"
        return Path(base) / NOME_ARQUIVO, None, "override"
    casa = (ambiente.get("HOME") or "").strip()
    raiz = Path(casa) if os.path.isabs(casa) else Path.home()
    return raiz / "Library" / "Application Support" / "Jarvis" / NOME_ARQUIVO, None, "default"


def _dentro(caminho: str, raiz: str) -> bool:
    """Comparação textual, sem distinção de maiúsculas (o APFS padrão não distingue)."""
    c, r = caminho.casefold(), raiz.rstrip("/").casefold()
    return c == r or c.startswith(r + "/")


def _dentro_do_repositorio(caminho: str) -> bool:
    return any(_dentro(caminho, raiz) for raiz in _RAIZES_REPO)


def cli_path_lexico_valido(valor) -> bool:
    """Forma do `cli_path`, sem tocar o disco: string de 1 a 1024 caracteres, sem espaço nas
    pontas nem controle, absoluta, normalizada, sem `//` inicial (o `normpath` do POSIX preserva
    duas barras) e textualmente fora do repositório. Nunca corrige: só aceita ou recusa."""
    if type(valor) is not str or not valor or len(valor) > MAX_CAMINHO:
        return False
    if valor != valor.strip() or any(ord(c) < 32 or ord(c) == 127 for c in valor):
        return False
    if not valor.startswith("/") or valor.startswith("//"):
        return False
    if os.path.normpath(valor) != valor:
        return False
    return not _dentro_do_repositorio(valor)


def problema_do_cli_no_disco(valor: str) -> Optional[str]:
    """None se o `cli_path` existe, não é symlink, é arquivo regular e, resolvido, continua fora
    do repositório; senão uma frase curta e fixa (sem o caminho). Nunca calcula hash."""
    try:
        info = os.lstat(valor)
    except FileNotFoundError:
        return "não encontrado"
    except OSError:
        return "ilegível"
    if stat.S_ISLNK(info.st_mode):
        return "é symlink"
    if not stat.S_ISREG(info.st_mode):
        return "não é arquivo regular"
    try:
        real = os.path.realpath(valor)
    except (OSError, ValueError):
        return "ilegível"
    if _dentro_do_repositorio(real):
        return "resolve para dentro do repositório"
    return None


# -- leitura -----------------------------------------------------------------------------------
def _sem_duplicatas(pares):
    chaves = [k for k, _ in pares]
    if len(chaves) != len(set(chaves)):
        raise ValueError("chave duplicada")
    return dict(pares)


def _sem_constante(_nome):
    raise ValueError("NaN/Infinity")


def _chaves_e_textos(doc) -> Iterator[Tuple[Optional[str], Optional[str]]]:
    """(chave, None) para cada chave e (None, texto) para cada string, em qualquer profundidade.
    Iterativo: a profundidade do JSON não estoura a pilha do Python."""
    pilha = [doc]
    while pilha:
        atual = pilha.pop()
        if isinstance(atual, dict):
            for chave, valor in atual.items():
                yield chave, None
                pilha.append(valor)
        elif isinstance(atual, list):
            pilha.extend(atual)
        elif isinstance(atual, str):
            yield None, atual


def _mais_grave(erros) -> str:
    for codigo in _GRAVIDADE:
        if codigo in erros:
            return codigo
    return INVALID_DOCUMENT


def analisar(dados: bytes, conferir_cli: bool = True
             ) -> Tuple[Optional[str], Optional[ConfiguracaoOpenAI]]:
    """Valida o conteúdo do documento v1: (motivo, None) na recusa, (None, configuração) no
    aceite. `conferir_cli=False` deixa de fora só as verificações de disco do `cli_path` (usado
    pela CLI para editar um documento cujo binário sumiu). Nunca calcula hash."""
    erros = set()
    try:
        texto = dados.decode("utf-8")
    except UnicodeDecodeError:
        return INVALID_JSON, None
    if valor_suspeito(texto):                                   # pega JSON quebrado e aninhado
        erros.add(FORBIDDEN_VALUE)
    try:
        doc = json.loads(texto, object_pairs_hook=_sem_duplicatas, parse_constant=_sem_constante)
    except (ValueError, RecursionError):
        erros.add(INVALID_JSON)
        return _mais_grave(erros), None
    for chave, texto_valor in _chaves_e_textos(doc):            # escapes `\uXXXX` já decodificados
        if chave is not None and nome_suspeito(chave):
            erros.add(FORBIDDEN_KEY)
        if valor_suspeito(chave) or valor_suspeito(texto_valor):
            erros.add(FORBIDDEN_VALUE)
    if not isinstance(doc, dict):
        erros.add(INVALID_DOCUMENT)
        return _mais_grave(erros), None
    versao = doc.get("version")
    if type(versao) is int and versao != VERSAO:                # as regras v1 não se aplicam
        erros.add(UNSUPPORTED_VERSION)
        return _mais_grave(erros), None
    if set(doc) - set(CHAVES):
        erros.add(UNSUPPORTED_KEY)
    habilitado = doc.get("enabled")
    if "enabled" in doc and type(habilitado) is not bool:
        erros.add(INVALID_VALUE)
    limite = doc.get("daily_limit", LIMITE_PADRAO)
    if type(limite) is not int or not LIMITE_MIN <= limite <= LIMITE_MAX:
        erros.add(INVALID_VALUE)
    cli = doc.get("cli_path")
    if "cli_path" in doc:
        if not cli_path_lexico_valido(cli):
            erros.add(INVALID_VALUE)
        elif habilitado is True and conferir_cli and problema_do_cli_no_disco(cli):
            erros.add(INVALID_VALUE)
    if type(versao) is not int or "enabled" not in doc or (habilitado is True
                                                            and "cli_path" not in doc):
        erros.add(INVALID_DOCUMENT)
    if erros:
        return _mais_grave(erros), None
    return None, ConfiguracaoOpenAI(enabled=habilitado, cli_path=cli, daily_limit=limite)


def _ler_bytes(caminho: Path) -> Tuple[Optional[str], bytes]:
    """(estado, bytes): `absent`, um motivo de recusa ou None (lido). Abre sem seguir symlink e
    sem bloquear em FIFO; confere tipo, dono e permissão pelo próprio descritor."""
    try:
        fd = os.open(str(caminho), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
                     | getattr(os, "O_NONBLOCK", 0))
    except FileNotFoundError:
        return ABSENT, b""
    except OSError as exc:
        if exc.errno in (errno.ELOOP, errno.EACCES, errno.EPERM):
            return INSECURE_PERMISSIONS, b""
        return INVALID_DOCUMENT, b""
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            return NOT_REGULAR_FILE, b""
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
            return INSECURE_PERMISSIONS, b""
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
        return INVALID_DOCUMENT, b""
    return None, b"".join(partes)


def carregar(env: Optional[Mapping[str, str]] = None, conferir_cli: bool = True
             ) -> ResultadoOpenAI:
    """Lê `brain_openai.json` (ou não, se desligado). Nunca levanta exceção de I/O e nunca
    calcula hash."""
    caminho, motivo, _local = caminho_openai(env)
    if motivo == CONFIG_OFF:
        return ResultadoOpenAI(NONE, DISABLED, CONFIG_OFF)
    if motivo:
        return ResultadoOpenAI(NONE, INVALID, motivo)
    try:
        estado, dados = _ler_bytes(caminho)
    except OSError:
        estado, dados = INVALID_DOCUMENT, b""
    if estado == ABSENT:
        return ResultadoOpenAI(NONE, ABSENT)
    if estado:
        return ResultadoOpenAI(NONE, INVALID, estado)
    motivo, cfg = analisar(dados, conferir_cli=conferir_cli)
    if motivo:
        return ResultadoOpenAI(NONE, INVALID, motivo)
    return ResultadoOpenAI(FILE, VALID, None, None if cfg.enabled else FLAG_OFF, cfg)


# -- resolução da fonte (082.2) ------------------------------------------------------------------
@dataclass(frozen=True)
class ResolucaoOpenAI:
    """De onde vem a configuração OpenAI do Runtime (DEC-082, seção 4). `ambiente` é a CÓPIA
    entregue a `OpenAISubscriptionSettings.from_env` (fora do `repr`). Com `source == "env"` o
    estado final depende das settings: `diagnostico` o calcula."""
    source: str
    status: str
    reason: Optional[str]
    ambiente: Mapping[str, str] = field(default_factory=dict, repr=False)

    def sem_ambiente(self) -> "ResolucaoOpenAI":
        """A mesma resolução sem a cópia do ambiente (o que o Runtime guarda depois de usá-la)."""
        return ResolucaoOpenAI(self.source, self.status, self.reason)

    def diagnostico(self, blocked_reason: Optional[str]) -> dict:
        """Os quatro campos `config_*` da DEC-082 (seção 7); `blocked_reason` é o código fechado
        das settings efetivas. Nunca caminho, `cli_path` ou valor."""
        status = self.status
        if self.source == ENV:
            status = (VALID if blocked_reason is None
                      else DISABLED if blocked_reason == FLAG_OFF else INVALID)
        return {"config_source": self.source, "config_status": status,
                "config_reason": self.reason, "config_blocked_reason": blocked_reason}


def ambiente_tem_grupo_openai(env: Mapping[str, str]) -> bool:
    """Alguma variável cujo nome começa EXATAMENTE com `JARVIS_BRAIN_OPENAI_` (mesmo vazia).
    `JARVIS_OPENAI_CONFIG_FILE` não conta."""
    return any(isinstance(k, str) and k.startswith(PREFIXO_ENV) for k in env)


def resolver_openai(env: Optional[Mapping[str, str]] = None, ler_arquivo: bool = True
                    ) -> ResolucaoOpenAI:
    """Precedência em bloco (DEC-082, seção 4). Com qualquer variável do prefixo, o grupo inteiro
    vem do ambiente e o arquivo NÃO é aberto — nada dele completa um ambiente incompleto. Sem
    elas, `ler_arquivo=False` (Runtime criado sem resolução) não abre nada (`not_loaded`); senão o
    arquivo decide e, só se válido E habilitado, preenche `enabled`, `cli_path` e `daily_limit`
    numa cópia do ambiente. Modelo, esforço, perfil e timeout nunca vêm do arquivo. Nunca levanta
    exceção nem calcula hash; `os.environ` nunca muda."""
    copia = dict(os.environ if env is None else env)
    if ambiente_tem_grupo_openai(copia):
        return ResolucaoOpenAI(ENV, VALID, ENV_PRECEDENCE, copia)
    if not ler_arquivo:
        return ResolucaoOpenAI(NONE, DISABLED, NOT_LOADED, copia)
    try:
        resultado = carregar(copia)
    except Exception:                                   # noqa: BLE001 — config nunca derruba
        return ResolucaoOpenAI(NONE, INVALID, INVALID_DOCUMENT, copia)
    cfg = resultado.settings
    if resultado.status == VALID and cfg is not None and cfg.enabled:
        copia[ENV_FLAG] = "1"
        copia[ENV_CLI] = cfg.cli_path
        copia[ENV_DAILY_LIMIT] = str(cfg.daily_limit)
    return ResolucaoOpenAI(resultado.source, resultado.status, resultado.reason, copia)


# -- escrita -----------------------------------------------------------------------------------
def documento(enabled: bool, cli_path: Optional[str], daily_limit: int) -> dict:
    doc = {"version": VERSAO, "enabled": enabled}
    if cli_path is not None:
        doc["cli_path"] = cli_path
    doc["daily_limit"] = daily_limit
    return doc


def _pasta_segura(pasta: Path) -> bool:
    """Pasta real (não symlink), do próprio usuário e sem escrita para grupo/outros."""
    try:
        info = os.lstat(str(pasta))
    except OSError:
        return False
    return (stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
            and not stat.S_IMODE(info.st_mode) & 0o022)


def _fsync_pasta(pasta: Path) -> None:
    try:
        fd = os.open(str(pasta), os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def escrever(caminho: Path, doc: dict) -> None:
    """Grava de forma atômica: temporário 0600 na MESMA pasta, `fsync`, `os.replace` e `fsync` da
    pasta. Pasta nova é criada 0700; pasta existente precisa ser segura. Recusa (ValueError)
    documento que a leitura recusaria, sem contar o disco do `cli_path`."""
    conteudo = (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    motivo, _cfg = analisar(conteudo, conferir_cli=False)
    if motivo:
        raise ValueError(motivo)
    pasta = caminho.parent
    if not os.path.lexists(str(pasta)):
        os.makedirs(str(pasta), mode=0o700)
    if not _pasta_segura(pasta):
        raise PermissionError("pasta da configuração insegura")
    fd, temporario = tempfile.mkstemp(prefix=".brain_openai.", suffix=".tmp", dir=str(pasta))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as arquivo:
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
    _fsync_pasta(pasta)


# ----------------------------------------------------------------- CLI (nunca imprime valor)
USO = ("uso: python3 -m core.config_openai status | habilitar [CAMINHO_DO_CLI] | desabilitar | "
       "limite N | remover")
_ARIDADE = {"habilitar": (1, 2), "desabilitar": (1, 1), "limite": (2, 2), "remover": (1, 1)}


def _exibivel(caminho: Path) -> str:
    casa = str(Path.home())
    texto = str(caminho)
    return "~" + texto[len(casa):] if texto == casa or texto.startswith(casa + os.sep) else texto


def _linha_ambiente() -> str:
    n = sum(1 for k in os.environ if k.startswith(PREFIXO_ENV))
    if not n:
        return "ambiente deste shell: nenhuma variável JARVIS_BRAIN_OPENAI_*"
    return ("ambiente deste shell: %d variável(is) JARVIS_BRAIN_OPENAI_* — pela DEC-082, um "
            "Runtime iniciado daqui usaria o ambiente, e não este arquivo" % n)


def _situacao_cli(cli: Optional[str]) -> str:
    if cli is None:
        return "não definido"
    problema = problema_do_cli_no_disco(cli)
    if problema:
        return "definido · " + problema
    return ("definido · existe, arquivo regular, sem symlink (SHA-256 conferido só no "
            "`habilitar` e pelo provider antes de cada uso)")


def _status(caminho: Optional[Path], motivo: Optional[str], local: str) -> int:
    """Somente leitura: não calcula hash, não executa o Codex e não mostra o `cli_path`."""
    if motivo == CONFIG_OFF:
        print("configuração OpenAI dedicada: desligada (JARVIS_OPENAI_CONFIG_FILE=off)")
        print(_linha_ambiente())
        return 0
    if motivo == INVALID_OVERRIDE:
        print("configuração OpenAI dedicada: recusada (invalid_override) — "
              "JARVIS_OPENAI_CONFIG_FILE e JARVIS_APP_DATA_DIR precisam ser caminhos absolutos")
        return 1
    print("arquivo: %s (%s)" % (_exibivel(caminho), local))
    resultado = carregar()
    print("estado: %s%s" % (resultado.status,
                            " (%s)" % resultado.reason if resultado.reason else ""))
    cfg = resultado.settings
    if resultado.status == INVALID:
        print("nada deste arquivo é aplicado até ele ser corrigido ou removido")
        cfg = carregar(conferir_cli=False).settings     # o documento vale e só o binário falha?
    if cfg is not None:
        print("habilitado: %s" % ("sim" if cfg.enabled else "não"))
        print("CLI: %s" % _situacao_cli(cfg.cli_path))
        print("limite diário: %d" % cfg.daily_limit)
    print(_linha_ambiente())
    print("nota: " + _NOTA_RUNTIME)
    return 0 if resultado.status in (VALID, ABSENT) else 1


def _gravar(caminho: Path, doc: dict) -> bool:
    try:
        escrever(caminho, doc)
    except ValueError as exc:                    # código fechado; nunca o valor
        print("documento recusado (%s): nada alterado" % exc.args[0])
        return False
    except PermissionError:
        print("pasta da configuração insegura (precisa ser do usuário, real e sem escrita de "
              "grupo/outros): nada alterado")
        return False
    except OSError:
        print("falha ao gravar a configuração OpenAI: nada alterado")
        return False
    return True


def _habilitar(caminho: Path, cfg: Optional[ConfiguracaoOpenAI], informado: Optional[str]) -> int:
    """Prova inicial do artefato: caminho válido no disco e SHA-256 igual ao do CLI fixado, só
    lendo o arquivo. Nunca executa o Codex nem confere login."""
    if informado is not None:
        cli = informado
    elif cfg is not None and cfg.cli_path is not None:
        cli = cfg.cli_path
    else:
        print("nenhum caminho de CLI gravado: use `habilitar CAMINHO_DO_CLI`; nada alterado")
        return 1
    if valor_suspeito(cli):
        print("caminho do CLI recusado (%s): nada alterado" % FORBIDDEN_VALUE)
        return 1
    if not cli_path_lexico_valido(cli):
        print("caminho do CLI recusado (%s): precisa ser absoluto, normalizado, sem `//` "
              "inicial e fora do repositório; nada alterado" % INVALID_VALUE)
        return 1
    problema = problema_do_cli_no_disco(cli)
    if problema:
        print("caminho do CLI recusado (%s): %s; nada alterado" % (INVALID_VALUE, problema))
        return 1
    try:                                   # o pin canônico do provider, sem duplicar o valor
        from .brain_provider_openai import CLI_SHA256_FIXADO, sha256_do_executavel
    except ImportError:
        print("pin do CLI indisponível: nada alterado")
        return 1
    if not isinstance(CLI_SHA256_FIXADO, str) or not _SHA256_RE.fullmatch(CLI_SHA256_FIXADO):
        print("pin do CLI inválido: nada alterado")
        return 1
    try:
        atual = sha256_do_executavel(cli)
    except OSError:
        print("CLI ilegível para conferir o SHA-256: nada alterado")
        return 1
    if atual != CLI_SHA256_FIXADO:
        print("o executável não confere com o CLI fixado (SHA-256): nada alterado")
        return 1
    limite = cfg.daily_limit if cfg is not None else LIMITE_PADRAO
    if not _gravar(caminho, documento(True, cli, limite)):
        return 1
    print("OpenAI habilitado na configuração persistente (arquivo 0600; SHA-256 do CLI conferido "
          "sem executá-lo; limite local: %d por dia). Uso só com @openai em Automático e Estudos; "
          "variáveis JARVIS_BRAIN_OPENAI_* no lançamento continuam vencendo o arquivo." % limite)
    print("nota: " + _NOTA_RUNTIME)
    return 0


def _desabilitar(caminho: Path, cfg: Optional[ConfiguracaoOpenAI]) -> int:
    if cfg is None:
        print("nenhum arquivo: o OpenAI já está desabilitado na configuração dedicada; "
              "nada alterado")
        return 0
    if not cfg.enabled:
        print("o OpenAI já estava desabilitado na configuração dedicada: nada alterado")
        return 0
    if not _gravar(caminho, documento(False, cfg.cli_path, cfg.daily_limit)):
        return 1
    print("OpenAI desabilitado na configuração persistente (arquivo 0600; caminho do CLI e "
          "limite preservados)")
    print("nota: " + _NOTA_RUNTIME)
    return 0


def _limite(caminho: Path, cfg: Optional[ConfiguracaoOpenAI], bruto: str) -> int:
    if not _LIMITE_RE.fullmatch(bruto):
        print("limite recusado (%s): use um inteiro de %d a %d; nada alterado"
              % (INVALID_VALUE, LIMITE_MIN, LIMITE_MAX))
        return 1
    limite = int(bruto)
    doc = (documento(cfg.enabled, cfg.cli_path, limite) if cfg is not None
           else documento(False, None, limite))
    if not _gravar(caminho, doc):
        return 1
    print("limite diário do OpenAI gravado: %d por dia (arquivo 0600)" % limite)
    print("nota: " + _NOTA_RUNTIME)
    return 0


def _remover(caminho: Path) -> int:
    """Remove só o arquivo dedicado: nunca uma pasta, nunca outro nome (um override apontado por
    engano para o `config.json` não o apaga) e, se for symlink, só o link."""
    try:
        info = os.lstat(str(caminho))
    except FileNotFoundError:
        print("nenhum arquivo de configuração OpenAI para remover")
        return 0
    except OSError:
        print("não foi possível inspecionar o arquivo de configuração OpenAI: nada removido")
        return 1
    if not (stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)):
        print("o caminho da configuração OpenAI não é um arquivo: nada removido")
        return 1
    os.unlink(str(caminho))
    _fsync_pasta(caminho.parent)
    print("configuração OpenAI removida: o OpenAI volta ao padrão desligado")
    print("nota: " + _NOTA_RUNTIME)
    return 0


def main(argv) -> int:
    args = list(argv[1:])
    comando = args[0] if args else "status"
    caminho, motivo, local = caminho_openai()
    if comando == "status" and len(args) <= 1:
        return _status(caminho, motivo, local)
    minimo, maximo = _ARIDADE.get(comando, (0, -1))
    if not minimo <= len(args) <= maximo:
        print(USO)
        return 2
    if motivo == CONFIG_OFF:
        print("configuração OpenAI dedicada desligada (JARVIS_OPENAI_CONFIG_FILE=off): "
              "nada alterado")
        return 1
    if motivo == INVALID_OVERRIDE:
        print("JARVIS_OPENAI_CONFIG_FILE e JARVIS_APP_DATA_DIR precisam ser caminhos absolutos: "
              "nada alterado")
        return 1
    if caminho.name != NOME_ARQUIVO:
        print("por segurança, a CLI só grava ou remove um arquivo chamado %s: nada alterado"
              % NOME_ARQUIVO)
        return 1
    if comando == "remover":
        return _remover(caminho)
    atual = carregar(conferir_cli=False)          # o estado do binário não é do documento
    if atual.status not in (VALID, ABSENT):
        print("arquivo atual recusado (%s): corrija-o ou use `remover`; nada alterado"
              % atual.reason)
        return 1
    if comando == "habilitar":
        return _habilitar(caminho, atual.settings, args[1] if len(args) == 2 else None)
    if comando == "desabilitar":
        return _desabilitar(caminho, atual.settings)
    return _limite(caminho, atual.settings, args[1])


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
