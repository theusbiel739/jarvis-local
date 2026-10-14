"""Contrato mínimo de provider cloud, provider SIMULADO e circuit breaker (Sprint 1.4; DEC-048).

Serve para provar, sem rede e com custo real zero, como o Gateway se comporta diante de
sucesso, timeout, rate limit, erro, resposta inválida e cobrança incerta ANTES de existir um
provider real (Sprint 1.5, com gate humano próprio).

- `CloudPayload`: exatamente o que sairia da máquina (payload minimizado da Privacy Barrier).
- `ProviderResponse`: resultado de UMA tentativa. Custo: `None` = desconhecido (pode ter havido
  cobrança); `0` = certeza de custo zero; `> 0` = conhecido. Pedido não enviado custa 0.
- `BrainProvider`: o que um provider real terá de implementar (`name`, `model`, `simulated`,
  `generate`). Sem plugins, discovery ou registry.
- `SimulatedProvider`: determinístico, guiado por roteiro. Não abre socket, não usa HTTP, não lê
  segredo, não executa processo, não chama o Ollama. Só existe por injeção explícita.
- `CircuitBreaker`: estado em memória (o ledger segue persistente).

Nenhum provider tem autoridade: a resposta é texto/dado, nunca tool call, aprovação ou ação.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Optional, Protocol, Tuple

from .brain_contract import BILLING_MODE_PAY_AS_YOU_GO, SIMULATED_PREFIX

# Status de uma tentativa.
SUCCESS = "success"
TIMEOUT = "timeout"
RATE_LIMITED = "rate_limited"
SERVER_ERROR = "server_error"
INVALID_RESPONSE = "invalid_response"
ERROR = "error"
UNAVAILABLE = "unavailable"
PROVIDER_STATUSES = (SUCCESS, TIMEOUT, RATE_LIMITED, SERVER_ERROR, INVALID_RESPONSE, ERROR,
                     UNAVAILABLE)
# Retry: só falha transitória E com certeza de custo zero (nunca duplica cobrança).
RETRYABLE = frozenset({TIMEOUT, RATE_LIMITED, UNAVAILABLE})
MAX_ATTEMPTS = 2                # 1 tentativa + no máximo 1 retry

_FRAMING_TOKENS = 64            # margem para o envelope da mensagem (papéis, separadores)


@dataclass(frozen=True)
class CloudPayload:
    """O que um provider recebe: só o payload minimizado/redigido, nunca o pedido original."""

    task: str
    context: Tuple[Tuple[str, str], ...]
    output_format: str
    max_output_tokens: Optional[int]
    # M1D.1 (DEC-080) — o que o provider precisa saber do pedido. `privacy_state` é conferido de
    # novo DENTRO do provider: `local_protected` é recusado antes de qualquer subprocesso.
    privacy_state: str = "standard"
    model: Optional[str] = None
    reasoning_effort: Optional[str] = None
    profile: Optional[str] = None

    def input_tokens_upper_bound(self) -> int:
        """Teto de tokens de entrada para a reserva: todo token cobre >= 1 byte, então bytes
        UTF-8 + margem nunca subestimam (superestima, e a diferença é liberada depois)."""
        n = len(self.task.encode("utf-8"))
        n += sum(len(k.encode("utf-8")) + len(t.encode("utf-8")) for k, t in self.context)
        return n + _FRAMING_TOKENS


@dataclass(frozen=True)
class ProviderResponse:
    status: str
    dispatched: bool
    cost_micros: Optional[int]
    text: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    # Sprint 1.5.1 — metadados opcionais para observabilidade (nunca decisão financeira).
    model: Optional[str] = None                   # modelo efetivamente usado, se informado
    usage_equivalent_usd: Optional[float] = None  # estimativa do provider; NÃO é cobrança
    error: Optional[str] = None                   # código curto e seguro (sem texto do provider)

    def __post_init__(self) -> None:
        if self.status not in PROVIDER_STATUSES:
            raise ValueError("status de provider inválido: %r" % (self.status,))
        c = self.cost_micros
        if c is not None and (isinstance(c, bool) or not isinstance(c, int) or c < 0):
            raise ValueError("cost_micros deve ser None ou inteiro >= 0")
        if not self.dispatched and c != 0:
            raise ValueError("pedido não enviado tem custo zero certo")
        if self.status == SUCCESS and (not self.dispatched or not isinstance(self.text, str)
                                       or not self.text.strip()):
            raise ValueError("sucesso exige pedido enviado e texto não vazio")


class BrainProvider(Protocol):
    name: str
    model: str
    simulated: bool
    billing_mode: str          # "pay_as_you_go" (Budget/Ledger) | "subscription" (DEC-049)

    def generate(self, payload: CloudPayload) -> ProviderResponse: ...


# Cenário → (status, enviado?, custo). Custo None = desconhecido.
_SCENARIOS = {
    "success": (SUCCESS, True, None),
    "timeout_before_dispatch": (TIMEOUT, False, 0),
    "timeout_after_dispatch": (TIMEOUT, True, None),
    "rate_limit": (RATE_LIMITED, True, 0),          # recusado pelo provider sem cobrança
    "server_error": (SERVER_ERROR, True, None),
    "malformed_response": (INVALID_RESPONSE, True, None),
    "known_zero_failure": (ERROR, True, 0),
    "unknown_cost_failure": (ERROR, True, None),
    "unavailable": (UNAVAILABLE, False, 0),         # não conectou: nada saiu
}


class SimulatedProvider:
    """Provider fake e determinístico. `script`: cenários por chamada (o último se repete);
    cada item é `"cenário"` ou `("cenário", custo_micros)`. Registra o payload recebido."""

    simulated = True
    billing_mode = BILLING_MODE_PAY_AS_YOU_GO     # simula um provider cobrado por chamada

    def __init__(self, script=("success",), *, name: str = "sim-cloud",
                 model: str = "fake-model-cheap", text: str = "resposta simulada") -> None:
        if not isinstance(name, str) or not name.startswith(SIMULATED_PREFIX):
            raise ValueError("provider simulado deve ter nome com prefixo %r" % SIMULATED_PREFIX)
        passos = []
        for item in script:
            cenario, custo = (item, None) if isinstance(item, str) else item
            if cenario not in _SCENARIOS:
                raise ValueError("cenário desconhecido: %r" % (cenario,))
            passos.append((cenario, custo))
        if not passos:
            raise ValueError("script vazio")
        self.name, self.model, self.text = name, model, text
        self._script = tuple(passos)
        self._lock = threading.Lock()
        self._n = 0
        self.calls = []                  # payloads recebidos (prova do que "sairia")

    def generate(self, payload: CloudPayload) -> ProviderResponse:
        with self._lock:
            cenario, custo = self._script[min(self._n, len(self._script) - 1)]
            self._n += 1
            self.calls.append(payload)
        status, enviado, padrao = _SCENARIOS[cenario]
        custo = padrao if not enviado or custo is None else custo
        return ProviderResponse(status=status, dispatched=enviado, cost_micros=custo,
                                text=self.text if status == SUCCESS else None)


class CircuitBreaker:
    """closed → (N falhas seguidas) → open → (janela) → half_open → sucesso: closed | falha: open.
    Checado ANTES da reserva: chamada bloqueada não cria reserva."""

    CLOSED, OPEN, HALF_OPEN = "closed", "open", "half_open"

    def __init__(self, failure_threshold: int = 3, reset_after_s: float = 60.0,
                 clock=time.monotonic) -> None:
        self.failure_threshold = max(1, int(failure_threshold))
        self.reset_after_s = float(reset_after_s)
        self._clock = clock
        self._lock = threading.Lock()
        self._state = self.CLOSED
        self._failures = 0
        self._opened_at = 0.0

    def allow(self) -> bool:
        with self._lock:
            if self._state == self.OPEN:
                if self._clock() - self._opened_at < self.reset_after_s:
                    return False
                self._state = self.HALF_OPEN
            return True

    def record_success(self) -> None:
        with self._lock:
            self._state, self._failures = self.CLOSED, 0

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._state == self.HALF_OPEN or self._failures >= self.failure_threshold:
                self._state, self._opened_at = self.OPEN, self._clock()

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    def snapshot(self) -> dict:
        with self._lock:
            return {"state": self._state, "consecutive_failures": self._failures}
