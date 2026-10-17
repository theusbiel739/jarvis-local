"""OpenAISubscriptionProvider — OpenAI pelo Codex CLI com a conta ChatGPT (M1D.2; DEC-080/081).

    transport = codex_cli · auth = chatgpt_subscription · profile = openai_general

Segundo provider externo por assinatura do Brain Gateway (`openai_subscription`). Executa o
binário oficial `codex`, sem modificação, em modo não interativo, autenticado pelo login ChatGPT
que o HUMANO fez no perfil dedicado. Não usa OpenAI API, API key, créditos nem Responses API
direta; o Jarvis nunca lê, copia nem persiste credencial (só define `CODEX_HOME`, um caminho).

Garantias, nesta ordem, em `generate` — tudo o que pode ser recusado sem processo é recusado
antes de qualquer subprocesso:
1. `privacy_state != "standard"` → recusa (DEC-080, seção 8): nem o executável é resolvido;
2. profile só `openai_general`; formato só texto; modelo da allowlist e esforço do teto v1,
   validados pelo Jarvis (o CLI não valida nada);
3. executável por configuração explícita ou `shutil.which("codex")`, NATIVO (um script com
   `#!` — o wrapper `sh` do ChatGPT.app, o wrapper Node do npm — é recusado: sem shell, nunca)
   e ÍNTEGRO: SHA-256 completo igual ao do binário fixado (M1D.3), conferido antes do 1º processo;
4. `CODEX_HOME` dedicado, existente, diferente de `~/.codex` e limpo (sem `AGENTS.md`, skills
   nem plugins: a menção `$skill` injetaria o corpo de qualquer skill que estivesse ali, DEC-081);
5. preflight: `codex --version` igual à versão FIXADA; `codex login status` precisa dizer
   EXATAMENTE `Logged in using ChatGPT` (o texto sai no stderr; é comparado em memória e
   descartado); `codex debug models` precisa listar o modelo com o esforço pedido;
6. `codex exec` com as flags de isolamento da DEC-080/DEC-081, pedido pelo stdin, JSONL no
   stdout, última mensagem por `-o`; stderr nunca registrado;
7. ambiente filho mínimo: `HOME`, `TMPDIR` e cwd temporários e VAZIOS (o `$HOME` real nunca
   chega ao subprocesso), `CODEX_HOME` dedicado, `PATH` fixo; `OPENAI_API_KEY`,
   `OPENAI_ADMIN_KEY`, `CODEX_API_KEY`, `CODEX_ACCESS_TOKEN` e `OPENAI_BASE_URL` removidos
   explicitamente;
8. tempo máximo do Jarvis encerra o GRUPO de processos (SIGTERM, depois SIGKILL); UMA tentativa;
   custo monetário 0 (cota da assinatura, não dinheiro).

O provider não busca contexto: recebe só o `CloudPayload` do Gateway e devolve texto. Não tem
autoridade — nenhuma ferramenta, aprovação ou mudança de rota. Ferramenta tentada no JSONL
reprova a resposta.

Estados operacionais (DEC-080, seção 10): `estado_operacional(codigo)` traduz o código curto que
sai em `ProviderResponse.error` (e daí em `BrainObservation.cloud_error` e na cota) para
`available | auth_required | usage_exhausted | rate_limited | unavailable | timeout`.

Somente biblioteca padrão. Nenhuma chamada real nos testes: o executor de subprocessos é
injetável e a suíte nunca liga a flag.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional, Tuple

from .brain_contract import (BILLING_MODE_SUBSCRIPTION, PRIVACY_STANDARD, PROFILE_OPENAI_GENERAL,
                             PROVIDER_OPENAI_SUBSCRIPTION, REASON_QUOTA_EXHAUSTED)
from .brain_provider import (ERROR, INVALID_RESPONSE, RATE_LIMITED, SERVER_ERROR, SUCCESS,
                             TIMEOUT, UNAVAILABLE, CloudPayload, ProviderResponse)
# DEC-082 (seção 5): o contrato fechado do prefixo — segredo, nome suspeito, variável desconhecida.
from .config_openai import (API_KEY_NOT_ACCEPTED, SECRET_NOT_ACCEPTED, UNKNOWN_SETTING,
                            motivo_das_variaveis)

TRANSPORT = "codex_cli"
AUTH = "chatgpt_subscription"

# Versão FIXADA (M1D.3): a stable standalone oficial `rust-v0.162.1` (GitHub "Latest", 09/10/2026),
# binário nativo arm64 assinado e notarizado (Developer ID OpenAI OpCo, 2DC432GLL2). Fixada depois
# de refazer nela as provas de isolamento da DEC-081/M1D.2. Trocar de versão = novo gate: refazer
# as provas e mudar esta constante; o adapter recusa qualquer outra (`cli_version_mismatch`).
CLI_VERSION_FIXADA = "0.162.1"
# Integridade (M1D.3): SHA-256 COMPLETO do executável nativo da release 0.162.1 — o arquivo
# `codex-aarch64-apple-darwin` de dentro de `codex-aarch64-apple-darwin.tar.gz` (o tar conferiu
# com o SHA-256 publicado, b293a0fc…7fd1fe). A versão impressa sozinha não basta: um binário
# trocado que diga `codex-cli 0.162.1` falha aqui (`cli_hash_mismatch`), antes de qualquer processo.
CLI_SHA256_FIXADO = "74c6a6d263f40d65f99c27a815275f5b4ed0bcc2baecc396b4cf3255498bdfc0"

# Modelo e esforço (DEC-080, seção 6). Padrões de CONFIGURAÇÃO; a autoridade final é o
# catálogo do CLI cruzado com a allowlist. `gpt-6-astra` fica fora da v1 (decisão humana).
ALLOWLIST_V1 = ("gpt-5.6-sol", "gpt-6.1-sol", "gpt-5.6-terra", "gpt-5.6-luna")
DEFAULT_MODEL = "gpt-5.6-sol"
# Teto `high`: os níveis acima (`xhigh`, `max`, `ultra`) gastam a mesma janela do Codex de
# programação. Padrão `medium` EXPLÍCITO: o padrão do catálogo muda com a fonte (o catálogo
# embutido no CLI diz `low` para `gpt-5.6-sol`; o da conta dizia `medium`).
ESFORCOS_V1 = ("low", "medium", "high")
DEFAULT_EFFORT = "medium"
DEFAULT_DAILY_LIMIT = 5
DEFAULT_TIMEOUT_S = 120
TIMEOUT_MIN_S, TIMEOUT_MAX_S = 10, 600
PERFIL_DEDICADO = ".codex-jarvis-general"            # dentro do HOME do usuário (DEC-080)

ENV_FLAG = "JARVIS_BRAIN_OPENAI_SUBSCRIPTION"
ENV_CLI = "JARVIS_BRAIN_OPENAI_CLI"
ENV_CODEX_HOME = "JARVIS_BRAIN_OPENAI_CODEX_HOME"
ENV_MODEL = "JARVIS_BRAIN_OPENAI_MODEL"
ENV_MODELS = "JARVIS_BRAIN_OPENAI_MODELS"
ENV_EFFORT = "JARVIS_BRAIN_OPENAI_REASONING_EFFORT"
ENV_DAILY_LIMIT = "JARVIS_BRAIN_OPENAI_DAILY_LIMIT"
ENV_TIMEOUT = "JARVIS_BRAIN_OPENAI_TIMEOUT"
CONFIG_ENV = (ENV_FLAG, ENV_CLI, ENV_CODEX_HOME, ENV_MODEL, ENV_MODELS, ENV_EFFORT,
              ENV_DAILY_LIMIT, ENV_TIMEOUT)
_PREFIXO_ENV = "JARVIS_BRAIN_OPENAI_"
_ON = ("1", "true", "yes", "on", "sim")
_OFF = ("0", "false", "no", "off", "nao", "não")
INVALID_SUBSCRIPTION = "invalid_subscription"
# Recusas que valem mesmo com a flag desligada (DEC-082): o grupo inteiro é inválido.
_RECUSAS_DO_GRUPO = (SECRET_NOT_ACCEPTED, API_KEY_NOT_ACCEPTED, UNKNOWN_SETTING,
                     INVALID_SUBSCRIPTION)
_ID_RE = re.compile(r"^[A-Za-z0-9._\-]{1,100}$")

# Ambiente filho: só o mínimo. HOME, TMPDIR e CODEX_HOME são do Jarvis; PATH é fixo.
PATH_FILHO = "/usr/bin:/bin:/usr/sbin:/sbin"
ENV_HERDADO = ("USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE")
ENV_PROIBIDO = ("OPENAI_API_KEY", "OPENAI_ADMIN_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN",
                "OPENAI_BASE_URL")

# Isolamento do `exec` (DEC-080, seção 5, e DEC-081, seção 8). Valores TOML fixos.
CONFIG_ISOLAMENTO = (
    ("default_permissions", '"jarvis_general"'),
    ("permissions.jarvis_general.filesystem", '{":minimal"="read"}'),
    ("approval_policy", '"never"'),
    ("web_search", '"disabled"'),
    ("project_doc_max_bytes", "0"),
    ("include_environment_context", "false"),
    ("include_permissions_instructions", "false"),
    ("include_apps_instructions", "false"),
    ("include_collaboration_mode_instructions", "false"),
    ("check_for_update_on_startup", "false"),
    ("forced_login_method", '"chatgpt"'),
    ("cli_auth_credentials_store", '"file"'),
    ("skills.include_instructions", "false"),
    ("skills.bundled.enabled", "false"),
    ("mcp_servers", "{}"),
    # M1D.3: com login real o `exec` enviava métricas (Statsig/OTLP) a `ab.chatgpt.com`; a chave
    # oficial desliga a telemetria e o fluxo de feedback do Codex neste perfil.
    ("analytics.enabled", "false"),
    ("feedback.enabled", "false"),
)
FEATURES_DESLIGADAS = (
    "shell_tool", "unified_exec", "unified_exec_tty", "code_mode_host", "multi_agent",
    "multi_agent_v2", "apps", "plugins", "remote_plugin", "plugin_sharing", "memories",
    "skill_search", "skill_mcp_dependency_install", "tool_suggest", "sleep_tool", "goals",
    "image_generation", "view_image", "browser_use", "browser_use_external",
    "browser_use_full_cdp_access", "in_app_browser", "computer_use", "hooks",
    "workspace_dependencies", "worktrees", "shell_snapshot", "realtime_conversation",
    "daemon_auto_start", "tool_call_mcp_elicitation", "auth_elicitation",
)
FLAGS_EXEC = ("--ephemeral", "--skip-git-repo-check", "--ignore-user-config", "--ignore-rules",
              "--color", "never", "--json")
LOGIN_CHATGPT = "Logged in using ChatGPT"
_PERFIL_PROIBIDO = ("AGENTS.md", "AGENTS.override.md")
# Pastas que não podem ter nada no perfil dedicado: skills (injetáveis por `$skill`, DEC-081) e
# plugins (M1D.3: com `plugins`/`apps` ligados, o CLI baixa plugins curados remotos para cá).
_PASTAS_PROIBIDAS = ("skills", "plugins")

# Tempos dos comandos auxiliares; o do `exec` é configuração.
VERSION_TIMEOUT_S = 10.0
AUTH_TIMEOUT_S = 15.0
CATALOG_TIMEOUT_S = 30.0
KILL_GRACE_S = 3.0

# -- estados operacionais (DEC-080, seção 10) ----------------------------------------------
AVAILABLE = "available"
AUTH_REQUIRED = "auth_required"
USAGE_EXHAUSTED = "usage_exhausted"
STATE_RATE_LIMITED = "rate_limited"
STATE_UNAVAILABLE = "unavailable"
STATE_TIMEOUT = "timeout"
ESTADOS = (AVAILABLE, AUTH_REQUIRED, USAGE_EXHAUSTED, STATE_RATE_LIMITED, STATE_UNAVAILABLE,
           STATE_TIMEOUT)
_ESTADO_DO_CODIGO = {
    "not_logged_in": AUTH_REQUIRED, "auth_not_chatgpt": AUTH_REQUIRED,
    "auth_check_failed": AUTH_REQUIRED, "auth_rejected": AUTH_REQUIRED,
    "usage_exhausted": USAGE_EXHAUSTED, "quota_exhausted": USAGE_EXHAUSTED,
    "rate_limited": STATE_RATE_LIMITED,
    "timeout": STATE_TIMEOUT, "auth_check_timeout": STATE_TIMEOUT,
    "version_check_timeout": STATE_TIMEOUT, "catalog_timeout": STATE_TIMEOUT,
}
# Recusas do PEDIDO, não estado do provider: o cérebro continua disponível para outro pedido.
# M1D.5: os portões do Gateway para modelo/esforço fora do registro também são do pedido.
_RECUSAS_DO_PEDIDO = ("privacy_blocked", "profile_not_allowed", "output_format_not_supported",
                      "model_not_available", "effort_not_supported", "model_not_allowed",
                      "effort_not_allowed")


def estado_operacional(codigo: Optional[str]) -> Optional[str]:
    """Estado da DEC-080 para o código curto de uma resposta ou de um gate da cota. `None` na
    entrada = sucesso (`available`); recusa do pedido = `None` (o provider não mudou de estado)."""
    if codigo is None:
        return AVAILABLE
    if codigo in _RECUSAS_DO_PEDIDO:
        return None
    return _ESTADO_DO_CODIGO.get(codigo, STATE_UNAVAILABLE)


# -- configuração ---------------------------------------------------------------------------
@dataclass(frozen=True)
class OpenAISubscriptionSettings:
    """Configuração do Runtime (variáveis `JARVIS_BRAIN_OPENAI_*`). `blocked_reason` None = pode
    criar o provider. Valor inválido = desligado; API key nunca é configuração aceita."""

    flag: bool = False
    executable: Optional[str] = None
    codex_home: Optional[str] = None
    model: str = DEFAULT_MODEL
    models: Tuple[str, ...] = ALLOWLIST_V1
    reasoning_effort: str = DEFAULT_EFFORT
    daily_limit: int = DEFAULT_DAILY_LIMIT
    timeout_s: int = DEFAULT_TIMEOUT_S
    invalid: Tuple[str, ...] = ()

    @classmethod
    def from_env(cls, env=None) -> "OpenAISubscriptionSettings":
        """Contrato fechado do prefixo (DEC-082, seção 5): nome conhecido, valor sem correção (nada
        de aparar espaço ou adivinhar) e nenhum padrão de segredo. Toda recusa é um código
        fechado — nunca o nome recebido nem o valor. Vazio continua sendo o padrão (M1D.2)."""
        env = os.environ if env is None else env
        invalid = []
        recusa = motivo_das_variaveis(env, CONFIG_ENV)     # segredo, nome suspeito, desconhecida
        if recusa:
            invalid.append(recusa)
        flag = False
        bruto_flag = _bruto(env, ENV_FLAG)
        if bruto_flag is _INVALIDO or (bruto_flag is not None
                                       and bruto_flag.lower() not in _ON + _OFF):
            invalid.append(INVALID_SUBSCRIPTION)
        elif bruto_flag is not None:
            flag = bruto_flag.lower() in _ON
        executavel = _bruto(env, ENV_CLI)
        if executavel is _INVALIDO or (executavel is not None and not os.path.isabs(executavel)):
            invalid.append("invalid_cli_path")
            executavel = None
        home = (env.get("HOME") or "").strip()
        bruto = _bruto(env, ENV_CODEX_HOME)
        if bruto is _INVALIDO:
            codex_home = None
        elif not bruto:
            codex_home = os.path.join(home, PERFIL_DEDICADO) if home else None
        elif bruto == "~" or bruto.startswith("~/"):      # o `~` é o HOME DESTE ambiente
            codex_home = (home + bruto[1:]) if home else None
        else:
            codex_home = bruto
        if codex_home is None or not os.path.isabs(codex_home):
            invalid.append("invalid_codex_home")
            codex_home = None
        elif home and _mesmo_caminho(codex_home, os.path.join(home, ".codex")):
            invalid.append("codex_home_shared")
            codex_home = None
        modelos = ALLOWLIST_V1
        lista = _bruto(env, ENV_MODELS)
        if lista is not None:                     # `, ` separa; item vazio ou repetido recusa
            itens = [] if lista is _INVALIDO else [m.strip() for m in lista.split(",")]
            modelos = tuple(itens)
            if (not itens or any(not m or m not in ALLOWLIST_V1 for m in itens)
                    or len(set(itens)) != len(itens)):
                invalid.append("invalid_models")
                modelos = ()
        modelo = _bruto(env, ENV_MODEL)
        if modelo is _INVALIDO or (modelo or DEFAULT_MODEL) not in modelos:
            invalid.append("invalid_model")
        modelo = modelo if isinstance(modelo, str) else DEFAULT_MODEL
        esforco = _bruto(env, ENV_EFFORT)
        if esforco is _INVALIDO or (esforco or DEFAULT_EFFORT) not in ESFORCOS_V1:
            invalid.append("invalid_reasoning_effort")
        esforco = esforco if isinstance(esforco, str) else DEFAULT_EFFORT
        limite = _inteiro(_bruto(env, ENV_DAILY_LIMIT), DEFAULT_DAILY_LIMIT)
        if limite is None or limite < 0:
            invalid.append("invalid_daily_limit")
            limite = 0
        tempo = _inteiro(_bruto(env, ENV_TIMEOUT), DEFAULT_TIMEOUT_S)
        if tempo is None or not TIMEOUT_MIN_S <= tempo <= TIMEOUT_MAX_S:
            invalid.append("invalid_timeout")
            tempo = DEFAULT_TIMEOUT_S
        return cls(flag=flag, executable=executavel, codex_home=codex_home, model=modelo,
                   models=modelos, reasoning_effort=esforco, daily_limit=limite,
                   timeout_s=tempo, invalid=tuple(invalid))

    @property
    def blocked_reason(self) -> Optional[str]:
        """Recusa do grupo (segredo, nome suspeito, variável desconhecida, flag ilegível) vence a
        flag desligada; formato inválido de uma variável conhecida só aparece com a flag ligada."""
        for codigo in self.invalid:
            if codigo in _RECUSAS_DO_GRUPO:
                return codigo
        if not self.flag:
            return "flag_off"
        if self.invalid:
            return self.invalid[0]
        return None

    def provider(self, **kw) -> "OpenAISubscriptionProvider":
        return OpenAISubscriptionProvider(
            executable=self.executable, codex_home=self.codex_home, model=self.model,
            models=self.models, reasoning_effort=self.reasoning_effort,
            timeout_s=self.timeout_s, **kw)


_INVALIDO = object()


def _bruto(env, nome):
    """Valor da variável SEM correção: None se ausente ou vazia (= o padrão); `_INVALIDO` se não
    é texto, tem espaço nas pontas ou caractere de controle; senão o próprio texto."""
    valor = env.get(nome)
    if valor is None or valor == "":
        return None
    if (not isinstance(valor, str) or valor != valor.strip()
            or any(ord(c) < 32 or ord(c) == 127 for c in valor)):
        return _INVALIDO
    return valor


def _inteiro(bruto, padrao):
    """`padrao` se ausente; None se não for um inteiro decimal sem sinal (sem `int()` tolerante:
    espaço, sinal e dígitos de outros alfabetos recusam)."""
    if bruto is None:
        return padrao
    if bruto is _INVALIDO or not re.fullmatch(r"[0-9]+", bruto):
        return None
    return int(bruto)


def _mesmo_caminho(a: str, b: str) -> bool:
    return os.path.realpath(a) == os.path.realpath(b)


class OpenAIDailyQuota:
    """Limite diário LOCAL do OpenAI General (padrão 5), persistido em `operational_events`: o
    mecanismo da DEC-050 com evento PRÓPRIO — a cota do Claude e a do OpenAI nunca se misturam.
    Cada geração ENVIADA conta (preflight recusado não conta); contagem desde a meia-noite local;
    lock em memória serializa verificar → gerar → registrar; falha de contagem ou de registro =
    sem OpenAI (fail closed). Mesma interface da `ClaudeDailyQuota` (o Gateway usa as duas), mas
    sem importar o módulo do Claude: só o Runtime referencia aquele provider (Sprint 1.5.3)."""

    EVENT = "brain_openai_generation"

    def __init__(self, store, daily_limit: int = DEFAULT_DAILY_LIMIT, clock=None) -> None:
        self.store = store
        self.daily_limit = max(0, int(daily_limit))
        self._clock = clock or (lambda: datetime.now().astimezone())
        self._lock = threading.Lock()
        self._broken = False
        self.last_block_reason: Optional[str] = None

    def _since(self) -> str:
        meia_noite = self._clock().replace(hour=0, minute=0, second=0, microsecond=0)
        return meia_noite.astimezone(timezone.utc).isoformat()

    def used_today(self) -> int:
        return int(self.store.contar_eventos(self.EVENT, self._since()))

    @contextmanager
    def slot(self):
        """Entrega None se há cota, senão o motivo (`quota_exhausted`, `quota_unavailable` ou
        `quota_record_failed`)."""
        with self._lock:
            yield self._block_reason()

    def _block_reason(self) -> Optional[str]:
        if self._broken:
            return "quota_record_failed"
        try:
            usadas = self.used_today()
        except Exception:  # noqa: BLE001 — sem contagem confiável, sem OpenAI
            return "quota_unavailable"
        return None if usadas < self.daily_limit else REASON_QUOTA_EXHAUSTED

    def record(self, request_id, model, status, error) -> None:
        """Uma geração enviada = uma unidade. Só metadados; nunca pedido nem resposta."""
        detalhe = json.dumps({"provider": PROVIDER_OPENAI_SUBSCRIPTION, "model": model,
                              "status": status, "error": error}, sort_keys=True)
        try:
            self.store.salvar_evento(request_id, modulo="brain", evento=self.EVENT,
                                     detalhe=detalhe)
        except Exception:  # noqa: BLE001 — sem registro confiável: bloqueia novas chamadas
            self._broken = True
            self.note_block("quota_record_failed")

    def note_block(self, reason: Optional[str]) -> None:
        self.last_block_reason = reason

    def snapshot(self) -> dict:
        try:
            usadas = self.used_today()
        except Exception:  # noqa: BLE001
            usadas = None
        restante = 0 if usadas is None or self._broken else max(0, self.daily_limit - usadas)
        return {"daily_limit": self.daily_limit, "used_today": usadas, "remaining": restante,
                "last_block_reason": self.last_block_reason}


def render_prompt(payload: CloudPayload) -> str:
    """O mesmo formato do Claude e do provider local: trechos (já minimizados) + pedido."""
    blocos = ["[%s]\n%s" % (kind, text) for kind, text in payload.context]
    return "\n\n".join(blocos + [payload.task])


# -- subprocesso ----------------------------------------------------------------------------
@dataclass(frozen=True)
class Execucao:
    """Saída de um comando. `stderr` só existe em memória: nunca é registrado nem devolvido."""

    returncode: int
    stdout: str
    stderr: str


class TempoEsgotado(Exception):
    """O tempo máximo do Jarvis estourou; o grupo de processos já foi encerrado."""

    def __init__(self, stdout: str = "") -> None:
        super().__init__("tempo esgotado")
        self.stdout = stdout


def executar_em_grupo(argv, *, env, cwd, entrada, timeout, grace=KILL_GRACE_S) -> Execucao:
    """`Popen` sem shell, em sessão própria (grupo de processos próprio). No tempo máximo:
    SIGTERM ao grupo, espera curta, SIGKILL ao grupo — o Codex não sai sozinho sem rede e pode
    ter filhos."""
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, env=env, cwd=cwd, text=True,
                            start_new_session=True, close_fds=True)
    try:
        saida, erro = proc.communicate(entrada, timeout=timeout)
    except subprocess.TimeoutExpired:
        _encerrar_grupo(proc, grace)
        try:                                 # um neto que escapou do grupo não trava o Jarvis
            saida, _erro = proc.communicate(timeout=grace)
        except subprocess.TimeoutExpired:
            proc.kill()
            saida = ""
        raise TempoEsgotado(saida or "")
    return Execucao(proc.returncode, saida or "", erro or "")


def _encerrar_grupo(proc, grace: float) -> None:
    for sinal in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(proc.pid, sinal)
        except (ProcessLookupError, PermissionError):
            return
        if sinal == signal.SIGTERM:
            limite = time.monotonic() + grace
            while proc.poll() is None and time.monotonic() < limite:
                time.sleep(0.05)


_HASH_CACHE = {}
_HASH_LOCK = threading.Lock()


def sha256_do_executavel(caminho: str) -> str:
    """SHA-256 do arquivo REAL (symlinks resolvidos). Cache pela identidade do arquivo (dispositivo,
    inode, tamanho, mtime e ctime): trocar ou editar o binário muda a chave e força nova leitura;
    o binário de 246 MB não é relido a cada geração. OSError sobe (vira `cli_hash_unreadable`)."""
    real = os.path.realpath(caminho)
    st = os.stat(real)
    chave = (real, st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    with _HASH_LOCK:
        if chave in _HASH_CACHE:
            return _HASH_CACHE[chave]
    soma = hashlib.sha256()
    with open(real, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            soma.update(bloco)
    digest = soma.hexdigest()
    with _HASH_LOCK:
        _HASH_CACHE[chave] = digest
    return digest


def executavel_nativo(caminho: str) -> bool:
    """Binário executável que NÃO é script: `#!` significaria um interpretador (sh, node) entre
    o Jarvis e o CLI."""
    try:
        real = os.path.realpath(caminho)
        if not os.path.isfile(real) or not os.access(real, os.X_OK):
            return False
        with open(real, "rb") as f:
            return f.read(2) != b"#!"
    except OSError:
        return False


# -- provider -------------------------------------------------------------------------------
class OpenAISubscriptionProvider:
    """Provider externo por assinatura. Só existe por injeção explícita no Gateway."""

    name = PROVIDER_OPENAI_SUBSCRIPTION
    simulated = False
    billing_mode = BILLING_MODE_SUBSCRIPTION
    transport = TRANSPORT
    profile = PROFILE_OPENAI_GENERAL

    def __init__(self, executable: Optional[str] = None, codex_home: Optional[str] = None,
                 model: str = DEFAULT_MODEL, models=ALLOWLIST_V1,
                 reasoning_effort: str = DEFAULT_EFFORT, timeout_s: float = DEFAULT_TIMEOUT_S,
                 expected_version: str = CLI_VERSION_FIXADA,
                 expected_sha256: str = CLI_SHA256_FIXADO, executor=None, which=None,
                 native=None, hasher=None, environ=None, home_real=None) -> None:
        self.executable = executable
        self.codex_home = codex_home
        self.models = tuple(models)
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.timeout_s = float(timeout_s)
        self.expected_version = expected_version
        self.expected_sha256 = expected_sha256
        self._executar = executor or executar_em_grupo
        self._hash = hasher or sha256_do_executavel
        self._which = which or shutil.which
        self._nativo = native or executavel_nativo
        self._environ = environ                     # None = os.environ, lido na hora
        self._home_real = home_real

    def registro(self) -> dict:
        """O que o Gateway registra para este provider (M1D.1): modelos, esforços e profile."""
        return {"modelos": self.models,
                "esforcos": {m: ESFORCOS_V1 for m in self.models},
                "perfis": (PROFILE_OPENAI_GENERAL,)}

    # -- argumentos --------------------------------------------------------------------
    def argv_exec(self, executable: str, model: str, effort: str, saida: str) -> list:
        args = [executable, "exec", *FLAGS_EXEC, "-o", saida, "-m", model,
                "-c", 'model_reasoning_effort="%s"' % effort]
        for chave, valor in self._config_isolamento():
            args += ["-c", "%s=%s" % (chave, valor)]
        for feature in FEATURES_DESLIGADAS:
            args += ["--disable", feature]
        args.append("-")                            # o pedido vem do stdin, nunca do argv
        return args

    def _config_isolamento(self):
        return CONFIG_ISOLAMENTO

    @staticmethod
    def argv_login(executable: str) -> list:
        return [executable, "login", "status", "-c", 'cli_auth_credentials_store="file"']

    @staticmethod
    def argv_catalogo(executable: str) -> list:
        return [executable, "debug", "models", "-c", 'cli_auth_credentials_store="file"']

    # -- geração -----------------------------------------------------------------------
    def generate(self, payload: CloudPayload) -> ProviderResponse:
        # DEC-080, seção 8 — terceira barreira, DENTRO do provider e na primeira linha: conversa
        # protegida nunca sai. Nada é resolvido nem executado.
        if getattr(payload, "privacy_state", PRIVACY_STANDARD) != PRIVACY_STANDARD:
            return _resp(UNAVAILABLE, False, error="privacy_blocked")
        recusa = self._recusa_do_pedido(payload)
        if recusa:
            return _resp(UNAVAILABLE, False, error=recusa)
        model = payload.model or self.model
        effort = payload.reasoning_effort or self.reasoning_effort
        executable = self.executable or self._which("codex")
        if not executable:
            return _resp(UNAVAILABLE, False, error="cli_missing")
        if not self._nativo(executable):
            return _resp(UNAVAILABLE, False, error="cli_not_native")
        motivo = self._integridade(executable)
        if motivo:                                  # antes de qualquer processo, até do --version
            return _resp(UNAVAILABLE, False, error=motivo)
        motivo = self._perfil_invalido()
        if motivo:
            return _resp(UNAVAILABLE, False, error=motivo)
        try:
            with tempfile.TemporaryDirectory(prefix="jarvis-openai-") as raiz:
                pastas = {n: os.path.join(raiz, n) for n in ("home", "cwd", "tmp", "saida")}
                for pasta in pastas.values():
                    os.mkdir(pasta, 0o700)
                env = self.ambiente(pastas["home"], pastas["tmp"])
                motivo = self._preflight(executable, env, pastas["cwd"], model, effort)
                if motivo:
                    return _resp(UNAVAILABLE, False, error=motivo)
                saida = os.path.join(pastas["saida"], "ultima.txt")
                try:
                    proc = self._executar(self.argv_exec(executable, model, effort, saida),
                                          env=env, cwd=pastas["cwd"],
                                          entrada=render_prompt(payload), timeout=self.timeout_s)
                except TempoEsgotado:
                    return _resp(TIMEOUT, True, error="timeout", model=model)
                except OSError:
                    return _resp(UNAVAILABLE, False, error="cli_missing")
                return interpretar(proc, _ler_saida(saida), model)
        except OSError:
            return _resp(UNAVAILABLE, False, error="workdir_error")

    def _integridade(self, executable: str) -> Optional[str]:
        """O executável é EXATAMENTE o binário fixado (SHA-256 completo). Sem valor esperado =
        falha fechada: não há como desligar a conferência."""
        esperado = self.expected_sha256
        if not isinstance(esperado, str) or not re.fullmatch(r"[0-9a-f]{64}", esperado):
            return "cli_hash_mismatch"
        try:
            atual = self._hash(executable)
        except OSError:
            return "cli_hash_unreadable"
        return None if atual == esperado else "cli_hash_mismatch"

    def _recusa_do_pedido(self, payload) -> Optional[str]:
        if getattr(payload, "profile", None) != PROFILE_OPENAI_GENERAL:
            return "profile_not_allowed"
        if getattr(payload, "output_format", "text") != "text":
            return "output_format_not_supported"        # `--output-schema` fica fora da v1
        model = payload.model or self.model
        if not isinstance(model, str) or model not in self.models or not _ID_RE.match(model):
            return "model_not_available"
        effort = payload.reasoning_effort or self.reasoning_effort
        if effort not in ESFORCOS_V1:
            return "effort_not_supported"
        return None

    def _perfil_invalido(self) -> Optional[str]:
        """O perfil dedicado existe, não é o `~/.codex` do usuário e não tem AGENTS nem skills.
        Só NOMES são olhados: nenhum arquivo do perfil é aberto (nem o de credencial)."""
        perfil = self.codex_home
        if not perfil or not os.path.isabs(perfil):
            return "codex_home_invalid"
        home = self._home_real if self._home_real is not None else os.path.expanduser("~")
        if home and _mesmo_caminho(perfil, os.path.join(home, ".codex")):
            return "codex_home_shared"
        if not os.path.isdir(perfil):
            return "codex_home_missing"
        try:
            nomes = set(os.listdir(perfil))
            if nomes & set(_PERFIL_PROIBIDO) or any(
                    os.path.isdir(os.path.join(perfil, p)) and os.listdir(os.path.join(perfil, p))
                    for p in _PASTAS_PROIBIDAS):
                return "codex_home_not_clean"
        except OSError:
            return "codex_home_invalid"
        return None

    def ambiente(self, home: str, tmp: str) -> dict:
        """Ambiente filho: lista mínima, sem nada do HOME real e sem credencial."""
        origem = os.environ if self._environ is None else self._environ
        env = {k: origem[k] for k in ENV_HERDADO if origem.get(k)}
        env.update(HOME=home, TMPDIR=tmp, PATH=PATH_FILHO, CODEX_HOME=self.codex_home)
        for nome in ENV_PROIBIDO:            # mesmo que a lista herdada mude um dia
            env.pop(nome, None)
        return env

    def _preflight(self, executable, env, cwd, model, effort) -> Optional[str]:
        """Versão, login ChatGPT e catálogo — nessa ordem, cada um fail closed."""
        try:
            versao = self._executar([executable, "--version"], env=env, cwd=cwd, entrada="",
                                    timeout=VERSION_TIMEOUT_S)
        except TempoEsgotado:
            return "version_check_timeout"
        except OSError:
            return "cli_missing"
        motivo = self._versao_invalida(versao)
        if motivo:
            return motivo
        try:
            login = self._executar(self.argv_login(executable), env=env, cwd=cwd, entrada="",
                                   timeout=AUTH_TIMEOUT_S)
        except TempoEsgotado:
            return "auth_check_timeout"
        except OSError:
            return "cli_missing"
        motivo = avaliar_login(login)
        if motivo:
            return motivo
        try:
            catalogo = self._executar(self.argv_catalogo(executable), env=env, cwd=cwd,
                                      entrada="", timeout=CATALOG_TIMEOUT_S)
        except TempoEsgotado:
            return "catalog_timeout"
        except OSError:
            return "cli_missing"
        return avaliar_catalogo(catalogo, model, effort)

    def _versao_invalida(self, versao: Execucao) -> Optional[str]:
        achada = re.fullmatch(r"codex-cli (\S+)", (versao.stdout or "").strip())
        if versao.returncode != 0 or not achada:
            return "cli_version_unreadable"
        if achada.group(1) != self.expected_version:
            return "cli_version_mismatch"
        return None


def avaliar_login(login: Execucao) -> Optional[str]:
    """`codex login status` precisa dizer EXATAMENTE `Logged in using ChatGPT`, com código 0 e
    nada mais. API key, access token, workload identity, Bedrock, não logado ou texto inesperado
    = fail closed. O texto (que, para API key, traz a chave mascarada) é comparado e descartado."""
    linhas = [l.strip() for l in ((login.stdout or "") + "\n" + (login.stderr or "")).splitlines()
              if l.strip()]
    if any(l.startswith("Logged in using") and not l.startswith(LOGIN_CHATGPT) for l in linhas):
        return "auth_not_chatgpt"                   # API key, token, workload identity, Bedrock
    if login.returncode == 0 and linhas == [LOGIN_CHATGPT]:
        return None
    if any(l.startswith("Not logged in") for l in linhas):
        return "not_logged_in"
    return "auth_check_failed"


def avaliar_catalogo(catalogo: Execucao, model: str, effort: str) -> Optional[str]:
    """`codex debug models`: o modelo precisa estar listado (`visibility=list`) e declarar o
    esforço pedido. Catálogo ilegível = provider indisponível (DEC-080, seção 6)."""
    try:
        dados = json.loads(catalogo.stdout or "")
        modelos = dados["models"]
        assert isinstance(modelos, list)
    except (ValueError, KeyError, TypeError, AssertionError):
        return "catalog_unreadable"
    if catalogo.returncode != 0:
        return "catalog_unreadable"
    item = next((m for m in modelos if isinstance(m, dict) and m.get("slug") == model), None)
    if item is None or item.get("visibility") != "list":
        return "model_not_available"
    niveis = {n.get("effort") for n in item.get("supported_reasoning_levels") or []
              if isinstance(n, dict)}
    if effort not in niveis:
        return "effort_not_supported"
    return None


def _ler_saida(caminho: str) -> Optional[str]:
    try:
        with open(caminho, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


# -- leitura do JSONL ---------------------------------------------------------------------
# Marcadores do texto de `turn.failed` (o código de saída é sempre 1, DEC-080). A ordem importa:
# o aviso de limite de uso também diz "try again later".
_AUTH = ("401", "unauthorized", "not logged in", "missing bearer", "token_expired",
         "token expired", "log in again", "sign in again")
_USO = ("usage limit", "hit your", "purchase more credits", "credits", "usage_limit_reached",
        "quota")
_DEMANDA = ("high demand", "rate limit", "rate_limit", "too many requests", "429", "overloaded",
            "capacity")
# Itens que não são ferramenta: a resposta, o raciocínio e avisos do próprio CLI.
_ITENS_TEXTO = ("agent_message", "reasoning", "error")
_AVISO_MODELO = "model metadata"


def classificar_falha(mensagem: str) -> Tuple[str, str]:
    """(status do provider, código curto) para a mensagem de `turn.failed`. Nunca guarda o
    texto (ele traz URLs e ids da OpenAI)."""
    baixo = (mensagem or "").lower()
    if any(m in baixo for m in _AUTH):
        return UNAVAILABLE, "auth_rejected"
    if any(m in baixo for m in _USO):
        return RATE_LIMITED, "usage_exhausted"
    if any(m in baixo for m in _DEMANDA):
        return RATE_LIMITED, "rate_limited"
    return SERVER_ERROR, "provider_error"


def interpretar(proc: Execucao, ultima: Optional[str], model: str) -> ProviderResponse:
    """O JSONL do `codex exec --json` → resposta. Fail closed em tudo o que não for um turno
    completo, sem ferramenta, com texto não vazio."""
    eventos = []
    for linha in (proc.stdout or "").splitlines():
        if not linha.strip():
            continue
        try:
            evento = json.loads(linha)
        except ValueError:
            return _resp(INVALID_RESPONSE, True, error="malformed_jsonl", model=model)
        if not isinstance(evento, dict) or not isinstance(evento.get("type"), str):
            return _resp(INVALID_RESPONSE, True, error="malformed_jsonl", model=model)
        eventos.append(evento)
    tipos = [e["type"] for e in eventos]
    enviado = "turn.started" in tipos
    if not eventos:
        if proc.returncode != 0:
            return _resp(ERROR, False, error="process_error", model=model)
        return _resp(INVALID_RESPONSE, False, error="incomplete_output", model=model)
    if "turn.failed" in tipos:
        falha = next(e for e in eventos if e["type"] == "turn.failed")
        erro = falha.get("error") if isinstance(falha.get("error"), dict) else {}
        status, codigo = classificar_falha(str(erro.get("message") or ""))
        return _resp(status, True, error=codigo, model=model)
    itens = [e.get("item") for e in eventos if e["type"] == "item.completed"]
    itens = [i for i in itens if isinstance(i, dict)]
    if any(i.get("type") not in _ITENS_TEXTO for i in itens):
        return _resp(INVALID_RESPONSE, enviado, error="tool_attempted", model=model)
    if any(i.get("type") == "error" and _AVISO_MODELO in str(i.get("message") or "").lower()
           for i in itens):
        return _resp(INVALID_RESPONSE, enviado, error="model_metadata_missing", model=model)
    fim = [e for e in eventos if e["type"] == "turn.completed"]
    if proc.returncode != 0:
        return _resp(ERROR, enviado, error="process_error", model=model)
    if not fim or not enviado:
        return _resp(INVALID_RESPONSE, enviado, error="incomplete_output", model=model)
    mensagens = [i.get("text") for i in itens if i.get("type") == "agent_message"]
    texto = ultima if isinstance(ultima, str) and ultima.strip() else (
        mensagens[-1] if mensagens and isinstance(mensagens[-1], str) else None)
    if not isinstance(texto, str) or not texto.strip():
        return _resp(INVALID_RESPONSE, True, error="empty_result", model=model)
    uso = fim[-1].get("usage") if isinstance(fim[-1].get("usage"), dict) else {}
    tokens = {k: uso.get(k) for k in ("input_tokens", "output_tokens")
              if isinstance(uso.get(k), int) and not isinstance(uso.get(k), bool)}
    return _resp(SUCCESS, True, text=texto.strip(), model=model, **tokens)


def _resp(status, dispatched, text=None, error=None, model=None, **tokens) -> ProviderResponse:
    """Assinatura: custo monetário incremental sempre 0. `model` = o SOLICITADO (o JSONL do
    `exec` não informa o modelo efetivamente usado)."""
    return ProviderResponse(status=status, dispatched=dispatched, cost_micros=0, text=text,
                            input_tokens=tokens.get("input_tokens"),
                            output_tokens=tokens.get("output_tokens"), model=model, error=error)
