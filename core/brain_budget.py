"""Budget Policy + Cost Ledger do Brain Gateway (Sprint 1.3; DEC-047).

Hard stop financeiro persistente e auditável para uma FUTURA chamada cloud. Não existe
provider cloud: nada aqui chama modelo, rede ou ferramenta. O provider local custa 0 e nunca
passa por aqui.

Fluxo (provider SIMULADO desde a Sprint 1.4; provider real só na 1.5, com gate humano):
    pedido → Privacy Barrier → `reserve()` (pior custo, atômico) → provider
           → `complete()` (custo real) | `release()` / `fail()` (devolve o saldo)

Propriedades:
- dinheiro em micro-USD inteiros (1 USD = 1_000_000): soma exata no SQLite, sem float;
  conversão de texto via `Decimal`; custo arredondado PARA CIMA (conservador);
- defaults = 0 em todos os limites e catálogo de preços vazio: gastar é impossível até um
  gate humano injetar limites e preços;
- nega por: limite por chamada, por tarefa/request, diário, mensal, por provider, preço
  desconhecido, custo incalculável, orçamento zerado e falha do ledger. Nunca
  `erro no ledger → deixa gastar`;
- reserva atômica (`BEGIN IMMEDIATE` no `PersistenceStore`): duas reservas concorrentes não
  gastam o mesmo saldo;
- o ledger recebe só metadados financeiros (ids, provider, modelo, tokens, valores, estado,
  motivo curto) — nunca texto.
"""
from __future__ import annotations

import threading
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Mapping, Optional

from .audit import NEGADO, PERMITIDO

MICROS_PER_USD = 1_000_000
PROVIDER_LOCAL = "local"

# Motivos (códigos curtos; o único dado que explica uma negação).
RESERVED = "reserved"
COST_NOT_COMPUTABLE = "cost_not_computable"
BUDGET_ZERO = "budget_zero"
UNKNOWN_PRICE = "unknown_price"
PER_CALL_LIMIT = "per_call_limit"
TASK_LIMIT = "task_limit"
DAILY_LIMIT = "daily_limit"
MONTHLY_LIMIT = "monthly_limit"
PROVIDER_LIMIT = "provider_limit"
LEDGER_UNAVAILABLE = "ledger_unavailable"

# Estados de alerta (só observabilidade; nenhuma notificação).
ALERT_NORMAL, ALERT_50, ALERT_80, ALERT_HARD_STOP = "normal", "warn_50", "warn_80", "hard_stop"


def usd(value) -> int:
    """'15' | '0.10' | Decimal → micro-USD exatos. Recusa float (binário, inexato) e frações
    menores que 1 micro-USD."""
    if isinstance(value, (float, bool)) or not isinstance(value, (str, int, Decimal)):
        raise ValueError("valor monetário deve ser str, int ou Decimal (nunca float)")
    try:
        micros = Decimal(str(value)) * MICROS_PER_USD
    except InvalidOperation as e:
        raise ValueError("valor monetário inválido: %r" % (value,)) from e
    if micros < 0 or micros != micros.to_integral_value():
        raise ValueError("valor monetário negativo ou abaixo de 1 micro-USD: %r" % (value,))
    return int(micros)


def format_usd(micros: int) -> str:
    return str((Decimal(int(micros)) / MICROS_PER_USD).quantize(Decimal("0.000001")))


@dataclass(frozen=True)
class ModelPrice:
    """Preço em micro-USD por 1 milhão de tokens. Preço zero é recusado: um custo estimado 0
    passaria por qualquer limite."""

    input_per_mtok_micros: int
    output_per_mtok_micros: int

    def __post_init__(self) -> None:
        for v in (self.input_per_mtok_micros, self.output_per_mtok_micros):
            if isinstance(v, bool) or not isinstance(v, int) or v < 1:
                raise ValueError("preço deve ser inteiro positivo (micro-USD por Mtok)")


class PriceCatalog:
    """Só calcula custo. Injetável; vazio por padrão (todo modelo = preço desconhecido). Não
    contém preços reais de nenhum fornecedor."""

    def __init__(self, prices: Mapping = None) -> None:
        self._prices = dict(prices or {})     # (provider, model) -> ModelPrice

    def worst_case_micros(self, provider: str, model: str, input_tokens: int,
                          max_output_tokens: int) -> Optional[int]:
        price = self._prices.get((provider, model))
        if price is None:
            return None
        bruto = (input_tokens * price.input_per_mtok_micros
                 + max_output_tokens * price.output_per_mtok_micros)
        return -(-bruto // 1_000_000)          # teto: nunca subestima


@dataclass(frozen=True)
class BudgetLimits:
    """Limites em micro-USD. Todos 0 por padrão = cloud impossível. Provider ausente de
    `provider_monthly` também tem limite 0. Exemplo de piloto (NÃO ativado):
    BudgetLimits(per_call=usd('0.10'), per_task=usd('0.25'), daily=usd('1'), monthly=usd('15'),
                 provider_monthly={'<provider>': usd('15')})."""

    per_call: int = 0
    per_task: int = 0
    daily: int = 0
    monthly: int = 0
    provider_monthly: Mapping = field(default_factory=dict)

    def __post_init__(self) -> None:
        valores = [self.per_call, self.per_task, self.daily, self.monthly,
                   *dict(self.provider_monthly).values()]
        if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in valores):
            raise ValueError("limites devem ser inteiros >= 0 (micro-USD)")

    @property
    def enabled(self) -> bool:
        return min(self.per_call, self.per_task, self.daily, self.monthly) > 0


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    reason: str
    reservation_id: Optional[str] = None
    estimated_micros: int = 0


def _tokens_ok(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 1


class CostBudget:
    """Budget Gate persistente. `store` = `PersistenceStore` (ledger); `audit` opcional
    registra cada decisão de reserva (permitido/negado) sem conteúdo."""

    def __init__(self, store, limits: BudgetLimits = None, catalog: PriceCatalog = None,
                 clock=None, audit=None) -> None:
        self.store = store
        self.limits = limits or BudgetLimits()
        self.catalog = catalog or PriceCatalog()
        self._clock = clock or (lambda: datetime.now().astimezone())   # dia/mês no fuso local
        self._audit = audit
        self._lock = threading.Lock()
        self._denied = Counter()               # negações desde o início do processo (RAM)

    def cloud_enabled(self) -> bool:
        return self.limits.enabled

    def reserve(self, *, provider: str, model: str, input_tokens: int, max_output_tokens: int,
                request_id: str = None, task_id: str = None) -> BudgetDecision:
        """Reserva o PIOR custo antes de qualquer chamada. Qualquer dúvida ou falha → nega."""
        reservation_id = "rsv-" + uuid.uuid4().hex[:16]
        task_key = task_id or request_id or reservation_id
        estimated = 0
        try:
            if (not isinstance(provider, str) or not provider.strip()
                    or provider == PROVIDER_LOCAL or not isinstance(model, str)
                    or not model.strip() or not _tokens_ok(input_tokens)
                    or not _tokens_ok(max_output_tokens)):
                return self._deny(COST_NOT_COMPUTABLE, provider, request_id, task_key)
            if not self.limits.enabled:
                return self._deny(BUDGET_ZERO, provider, request_id, task_key)
            estimated = self.catalog.worst_case_micros(provider, model, input_tokens,
                                                       max_output_tokens)
            if estimated is None:
                return self._deny(UNKNOWN_PRICE, provider, request_id, task_key)
            if estimated < 1:
                return self._deny(COST_NOT_COMPUTABLE, provider, request_id, task_key)
            if estimated > self.limits.per_call:
                return self._deny(PER_CALL_LIMIT, provider, request_id, task_key, estimated)
            limits = self.limits
            provider_limit = int(dict(limits.provider_monthly).get(provider, 0))

            def decide(uso):
                if uso["task"] + estimated > limits.per_task:
                    return TASK_LIMIT
                if uso["day"] + estimated > limits.daily:
                    return DAILY_LIMIT
                if uso["month"] + estimated > limits.monthly:
                    return MONTHLY_LIMIT
                if uso["provider_month"] + estimated > provider_limit:
                    return PROVIDER_LIMIT
                return None

            now = self._clock()
            motivo = self.store.brain_ledger_reserve({
                "reservation_id": reservation_id, "request_id": request_id,
                "task_id": task_key, "provider": provider, "model": model,
                "day": now.strftime("%Y-%m-%d"), "month": now.strftime("%Y-%m"),
                "estimated_micros": estimated}, decide)
        except Exception:  # noqa: BLE001 — erro no ledger NUNCA deixa gastar
            return self._deny(LEDGER_UNAVAILABLE, provider, request_id, task_key, estimated)
        if motivo:
            return self._deny(motivo, provider, request_id, task_key, estimated)
        self._registrar(PERMITIDO, RESERVED, provider, request_id, task_key)
        return BudgetDecision(True, RESERVED, reservation_id, estimated)

    def complete(self, reservation_id: str, *, actual_micros: int = None,
                 input_tokens: int = None, output_tokens: int = None,
                 reason: str = None) -> bool:
        """Reconcilia com o custo real. Sem custo real conhecido, conta o estimado (use
        `reason="cost_uncertain"` para registrar por quê). Custo acima do reservado é gravado
        (motivo `over_estimate`), nunca escondido."""
        if actual_micros is not None and (isinstance(actual_micros, bool)
                                          or not isinstance(actual_micros, int)
                                          or actual_micros < 0):
            return False
        try:
            row = self.store.brain_ledger_get(reservation_id)
            if not row:
                return False
            reason = ("over_estimate" if actual_micros is not None
                      and actual_micros > int(row["estimated_micros"])
                      else (reason or "completed"))
            ok = self.store.brain_ledger_settle(
                reservation_id, "completed", actual_micros=actual_micros,
                input_tokens=input_tokens, output_tokens=output_tokens, reason=reason)
        except Exception:  # noqa: BLE001 — reserva segue aberta (conta o pior caso)
            return False
        if ok and reason == "over_estimate":
            self._registrar(PERMITIDO, reason, row["provider"], row.get("request_id"),
                            row["task_id"])
        return ok

    def release(self, reservation_id: str, reason: str = "released") -> bool:
        return self._settle(reservation_id, "released", reason)

    def fail(self, reservation_id: str, reason: str = "failed") -> bool:
        """Chamada que não chegou a ser cobrada. Se o provider cobrou, use `complete()`."""
        return self._settle(reservation_id, "failed", reason)

    def summary(self) -> dict:
        """Resumo seguro para diagnostics: só números, estados e motivos."""
        now = self._clock()
        day, month = now.strftime("%Y-%m-%d"), now.strftime("%Y-%m")
        lim = self.limits
        with self._lock:
            denied = dict(self._denied)
        try:
            r = self.store.brain_ledger_resumo(day, month)
        except Exception:  # noqa: BLE001
            return {"ok": False, "reason": LEDGER_UNAVAILABLE, "cloud_enabled": False,
                    "hard_stop": True, "alert": ALERT_HARD_STOP, "denied": denied}
        alert = _alert(r["day_used"], lim.daily, r["month_used"], lim.monthly)
        return {
            "ok": True, "day": day, "month": month, "cloud_enabled": lim.enabled,
            "limits_usd": {"per_call": format_usd(lim.per_call),
                           "per_task": format_usd(lim.per_task),
                           "daily": format_usd(lim.daily), "monthly": format_usd(lim.monthly),
                           "provider_monthly": {p: format_usd(v) for p, v
                                                in dict(lim.provider_monthly).items()}},
            "spent_today_usd": format_usd(r["day_spent"]),
            "spent_month_usd": format_usd(r["month_spent"]),
            "reserved_usd": format_usd(r["month_reserved"]),
            "used_month_pct": _pct(r["month_used"], lim.monthly),
            "used_day_pct": _pct(r["day_used"], lim.daily),
            "alert": alert, "hard_stop": alert == ALERT_HARD_STOP,
            "by_provider_month_usd": {p: format_usd(v) for p, v in r["by_provider"].items()},
            "calls_month": r["states"], "denied": denied,
        }

    # -- internos ----------------------------------------------------------
    def _settle(self, reservation_id, state, reason) -> bool:
        try:
            return self.store.brain_ledger_settle(reservation_id, state, reason=reason)
        except Exception:  # noqa: BLE001 — reserva segue aberta (conservador)
            return False

    def _deny(self, reason, provider, request_id, task_key, estimated=0) -> BudgetDecision:
        with self._lock:
            self._denied[reason] += 1
        self._registrar(NEGADO, reason, provider, request_id, task_key)
        return BudgetDecision(False, reason, None, int(estimated or 0))

    def _registrar(self, decision, status, provider, request_id, task_key) -> None:
        if self._audit is None:
            return
        try:
            self._audit.registrar(
                correlation_id=str(request_id or task_key), actor="brain_gateway",
                intent="cloud_budget", capability="brain:%s" % (provider,), risk="baixo",
                decision=decision, status=status, task_id=str(task_key))
        except Exception:  # noqa: BLE001 — auditoria nunca libera gasto nem derruba a decisão
            pass


def _pct(used: int, limit: int) -> Optional[str]:
    if limit <= 0:
        return None
    return str((Decimal(used) * 100 / limit).quantize(Decimal("0.1")))


def _alert(day_used: int, daily: int, month_used: int, monthly: int) -> str:
    if daily <= 0 or monthly <= 0:
        return ALERT_HARD_STOP
    ratio_bp = max(day_used * 10000 // daily, month_used * 10000 // monthly)
    if ratio_bp >= 10000:
        return ALERT_HARD_STOP
    if ratio_bp >= 8000:
        return ALERT_80
    return ALERT_50 if ratio_bp >= 5000 else ALERT_NORMAL
