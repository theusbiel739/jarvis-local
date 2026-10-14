"""ClaudeSubscriptionProvider — Claude Code CLI pela assinatura Claude (Sprint 1.5.1; DEC-049).

Primeiro provider externo REAL do Brain Gateway. Executa o binário oficial `claude`, sem
modificação, em modo não interativo, autenticado pela assinatura do próprio usuário (login
feito pelo fluxo da Anthropic e guardado pelo CLI). Não usa Anthropic API, API key nem créditos.

Garantias:
- `subprocess` sem shell; executável por configuração explícita ou `shutil.which("claude")`;
- diretório de trabalho temporário e vazio, fora do repositório, apagado ao fim;
- ambiente por LISTA PERMITIDA: `ANTHROPIC_*`, `CLAUDE_CODE_*` e qualquer credencial do host
  nunca chegam ao CLI;
- verificação prévia (`claude auth status --json`): só segue com `loggedIn=true`,
  `authMethod=claude.ai` e `apiProvider=firstParty`; qualquer outra configuração (Console/API
  key, Bedrock/Vertex, não logado) é recusada antes de enviar o pedido;
- flags obrigatórias: `-p --safe-mode --tools "" --disallowedTools "*" --max-turns 1
  --no-session-persistence --output-format json` — sem ferramentas, MCP, skills, plugins,
  hooks, CLAUDE.md ou sessão salva; o pedido vai pelo stdin (não aparece em `ps`);
- só o JSON final é lido; o texto do campo `result` é a resposta. `total_cost_usd` vira
  `usage_equivalent_usd` (observabilidade): NÃO é dinheiro cobrado;
- custo monetário incremental 0 (cobrança `subscription`). Pré-condição humana: usage credits
  desligados na conta (com `--output-format json` o overage não é observável).

Não tem autoridade: a resposta é texto; o provider não executa tool, não aprova, não muda rota.

Sprint 1.5.3 (DEC-050) — uso controlado pelo Runtime:
- `SubscriptionSettings.from_env`: flag master `JARVIS_BRAIN_CLAUDE_SUBSCRIPTION` (desligada por
  padrão), modelo OBRIGATÓRIO `JARVIS_BRAIN_CLAUDE_MODEL`, limite `JARVIS_BRAIN_CLAUDE_DAILY_LIMIT`
  (padrão 5) e caminho opcional `JARVIS_BRAIN_CLAUDE_CLI`. Valor inválido = desligado;
- `ClaudeDailyQuota`: cada geração REAL (pedido enviado ao CLI) vira um evento em
  `operational_events`; verificação de login não conta. Contagem desde a meia-noite local;
  lock em memória serializa verificar → gerar → registrar. Falha de contagem ou registro =
  sem Claude (fail-closed).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional, Tuple

from .brain_contract import (
    BILLING_MODE_SUBSCRIPTION, PROVIDER_CLAUDE_SUBSCRIPTION, REASON_QUOTA_EXHAUSTED,
)
from .brain_provider import (
    ERROR, INVALID_RESPONSE, RATE_LIMITED, SUCCESS, TIMEOUT, UNAVAILABLE, CloudPayload,
    ProviderResponse,
)

# Validadas manualmente pelo humano com o CLI nativo (2026-10-01). Ordem e valores fixos.
REQUIRED_FLAGS = ("-p", "--safe-mode", "--tools", "", "--disallowedTools", "*",
                  "--max-turns", "1", "--no-session-persistence", "--output-format", "json")
ENV_ALLOWLIST = ("HOME", "PATH", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR")
REQUIRED_AUTH = (("loggedIn", True), ("authMethod", "claude.ai"), ("apiProvider", "firstParty"))

_NOT_LOGGED = ("not logged in", "please run /login", "login expired")
_USAGE_LIMIT = ("hit your", "usage limit", "spend limit")
_SUBTYPES = ("error_max_turns", "error_during_execution", "error_max_budget_usd")
_MODEL_RE = re.compile(r"^[A-Za-z0-9._:\-\[\]]{1,100}$")


ENV_FLAG = "JARVIS_BRAIN_CLAUDE_SUBSCRIPTION"
ENV_MODEL = "JARVIS_BRAIN_CLAUDE_MODEL"
ENV_DAILY_LIMIT = "JARVIS_BRAIN_CLAUDE_DAILY_LIMIT"
ENV_CLI = "JARVIS_BRAIN_CLAUDE_CLI"
CONFIG_ENV = (ENV_FLAG, ENV_MODEL, ENV_DAILY_LIMIT, ENV_CLI)
DEFAULT_DAILY_LIMIT = 5
_ON = ("1", "true", "yes", "on", "sim")


@dataclass(frozen=True)
class SubscriptionSettings:
    """Configuração do Runtime. `blocked_reason` None = pode injetar o provider."""

    flag: bool = False
    model: Optional[str] = None
    daily_limit: int = DEFAULT_DAILY_LIMIT
    executable: Optional[str] = None
    invalid: Tuple[str, ...] = ()

    @classmethod
    def from_env(cls, env=None) -> "SubscriptionSettings":
        env = os.environ if env is None else env
        invalid = []
        model = (env.get(ENV_MODEL) or "").strip() or None
        if model is not None and not _MODEL_RE.match(model):
            invalid.append("invalid_model")
            model = None
        bruto = (env.get(ENV_DAILY_LIMIT) or "").strip()
        limite = DEFAULT_DAILY_LIMIT
        if bruto:
            try:
                limite = int(bruto)
            except ValueError:
                limite = -1
            if limite < 0:
                invalid.append("invalid_daily_limit")
                limite = 0
        return cls(flag=str(env.get(ENV_FLAG) or "").strip().lower() in _ON, model=model,
                   daily_limit=limite, executable=(env.get(ENV_CLI) or "").strip() or None,
                   invalid=tuple(invalid))

    @property
    def blocked_reason(self) -> Optional[str]:
        if not self.flag:
            return "flag_off"
        if self.invalid:
            return self.invalid[0]
        if not self.model:
            return "model_not_configured"
        return None


class ClaudeDailyQuota:
    """Limite diário de gerações Claude, persistido em `operational_events` (sem schema novo)."""

    EVENT = "brain_claude_generation"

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
        """Serializa verificar → gerar → registrar. Entrega None se há cota, senão o motivo
        (`quota_exhausted`, `quota_unavailable` ou `quota_record_failed`)."""
        with self._lock:
            yield self._block_reason()

    def _block_reason(self) -> Optional[str]:
        if self._broken:
            return "quota_record_failed"
        try:
            usadas = self.used_today()
        except Exception:  # noqa: BLE001 — sem contagem confiável, sem Claude
            return "quota_unavailable"
        return None if usadas < self.daily_limit else REASON_QUOTA_EXHAUSTED

    def record(self, request_id, model, status, error) -> None:
        """Uma geração enviada = uma unidade. Só metadados; nunca prompt ou resposta."""
        detalhe = json.dumps({"provider": PROVIDER_CLAUDE_SUBSCRIPTION, "model": model,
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


def clean_env(source=None) -> dict:
    """Ambiente mínimo para o CLI: só nomes da lista permitida, nada de credenciais."""
    source = os.environ if source is None else source
    return {k: source[k] for k in ENV_ALLOWLIST if source.get(k)}


def render_prompt(payload: CloudPayload) -> str:
    """Mesmo formato do provider local: trechos (já minimizados) + pedido."""
    blocos = ["[%s]\n%s" % (kind, text) for kind, text in payload.context]
    return "\n\n".join(blocos + [payload.task])


class ClaudeSubscriptionProvider:
    """Provider externo por assinatura. Só existe por injeção explícita no Gateway."""

    name = PROVIDER_CLAUDE_SUBSCRIPTION
    simulated = False
    billing_mode = BILLING_MODE_SUBSCRIPTION

    def __init__(self, executable: Optional[str] = None, model: Optional[str] = None,
                 timeout_s: float = 120.0, auth_timeout_s: float = 15.0,
                 runner=None, which=None) -> None:
        self.executable = executable
        self._model = model                    # None = default da conta no Claude Code
        self.model = model or "default"
        self.timeout_s = float(timeout_s)
        self.auth_timeout_s = float(auth_timeout_s)
        self._run = runner or subprocess.run
        self._which = which or shutil.which

    def argv(self, executable: str) -> list:
        extra = ["--model", self._model] if self._model else []
        return [executable, *REQUIRED_FLAGS, *extra]

    def generate(self, payload: CloudPayload) -> ProviderResponse:
        # M1D.1 (DEC-080) — segunda barreira, DENTRO do provider: conversa protegida nunca sai,
        # mesmo que um chamador pule o Gateway. Nada é resolvido nem executado.
        if getattr(payload, "privacy_state", "standard") != "standard":
            return _resp(UNAVAILABLE, False, error="privacy_blocked")
        executable = self.executable or self._which("claude")
        if not executable:
            return _resp(UNAVAILABLE, False, error="cli_missing")
        env = clean_env()
        try:
            with tempfile.TemporaryDirectory(prefix="jarvis-claude-") as cwd:
                motivo = self._preflight(executable, env, cwd)
                if motivo:
                    return _resp(UNAVAILABLE, False, error=motivo)
                try:
                    proc = self._run(self.argv(executable), input=render_prompt(payload),
                                     env=env, cwd=cwd, capture_output=True, text=True,
                                     timeout=self.timeout_s, check=False)
                except subprocess.TimeoutExpired:
                    return _resp(TIMEOUT, True, error="timeout")
                except OSError:
                    return _resp(UNAVAILABLE, False, error="cli_missing")
                return _interpret(proc)
        except OSError:
            return _resp(UNAVAILABLE, False, error="workdir_error")

    def _preflight(self, executable: str, env: dict, cwd: str) -> Optional[str]:
        """Recusa tudo que não seja login de assinatura claude.ai (fail-closed)."""
        try:
            proc = self._run([executable, "auth", "status", "--json"], env=env, cwd=cwd,
                             capture_output=True, text=True, timeout=self.auth_timeout_s,
                             check=False)
        except subprocess.TimeoutExpired:
            return "auth_check_timeout"
        except OSError:
            return "cli_missing"
        data = _json(proc.stdout)
        if data is None:
            return "auth_check_failed"
        if data.get("loggedIn") is not True:
            return "not_logged_in"
        if any(data.get(k) != v for k, v in REQUIRED_AUTH):
            return "auth_not_subscription"
        return None


def _json(text) -> Optional[dict]:
    if not isinstance(text, str) or not text.strip():
        return None
    for candidato in (text.strip(), text.strip().splitlines()[-1]):
        try:
            data = json.loads(candidato)
        except ValueError:
            continue
        return data if isinstance(data, dict) else None
    return None


def _meta(data: dict) -> dict:
    """Só metadados seguros: tokens, modelo (nome validado) e estimativa equivalente."""
    usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    tokens = {k: usage.get(k) for k in ("input_tokens", "output_tokens")
              if isinstance(usage.get(k), int) and not isinstance(usage.get(k), bool)}
    modelos = data.get("modelUsage") if isinstance(data.get("modelUsage"), dict) else {}
    model = next((m for m in modelos if isinstance(m, str) and _MODEL_RE.match(m)), None)
    custo = data.get("total_cost_usd")
    equiv = float(custo) if isinstance(custo, (int, float)) and not isinstance(custo, bool) else None
    return dict(tokens, model=model, usage_equivalent_usd=equiv)


def _interpret(proc) -> ProviderResponse:
    data = _json(proc.stdout)
    if data is None:
        if proc.returncode != 0:
            return _resp(ERROR, True, error="process_error")
        return _resp(INVALID_RESPONSE, True, error="malformed_json")
    meta = _meta(data)
    texto = data.get("result")
    baixo = texto.lower() if isinstance(texto, str) else ""
    if data.get("is_error") is not False or proc.returncode != 0 or data.get("subtype") != "success":
        if any(m in baixo for m in _NOT_LOGGED):
            return _resp(UNAVAILABLE, False, error="not_logged_in")
        if any(m in baixo for m in _USAGE_LIMIT):
            return _resp(RATE_LIMITED, True, error="usage_limit", **meta)
        subtype = data.get("subtype")
        return _resp(ERROR, True, error=subtype if subtype in _SUBTYPES else "process_error",
                     **meta)
    if data.get("permission_denials"):
        return _resp(INVALID_RESPONSE, True, error="tool_attempted", **meta)
    if not isinstance(texto, str) or not texto.strip():
        return _resp(INVALID_RESPONSE, True, error="empty_result", **meta)
    return _resp(SUCCESS, True, text=texto, **meta)


def _resp(status, dispatched, text=None, error=None, **meta) -> ProviderResponse:
    """Assinatura: custo monetário incremental sempre 0 (a cota não é dinheiro)."""
    return ProviderResponse(status=status, dispatched=dispatched, cost_micros=0, text=text,
                            input_tokens=meta.get("input_tokens"),
                            output_tokens=meta.get("output_tokens"), model=meta.get("model"),
                            usage_equivalent_usd=meta.get("usage_equivalent_usd"), error=error)
