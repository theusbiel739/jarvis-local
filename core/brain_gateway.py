"""Brain Gateway — Sprint 1.1: provider local, cloud inexistente (DEC-044).

Fluxo: Especialista → `BrainClient.generate()` → `BrainGateway` → provider local
(`OllamaClient` existente, payload inalterado). Torna o provider de inteligência substituível
sem mudar o contrato dos especialistas, que continuam chamando `generate(prompt, num_predict,
format_json) -> str` e tratando `OllamaError` como hoje.

INTELIGÊNCIA interpreta; GOVERNANÇA autoriza. Este módulo só gera texto: não importa Approval
Gate, policy, Developer, executores, orchestrator, workspace ou persistência; não chama tool,
não aprova, não escreve arquivo, não faz Git, não envia mensagem e não abre rede por conta
própria (a única I/O é a do `OllamaClient` local injetado).

Não existe provider cloud: a rota é sempre `local`, inclusive com `allow_cloud=True`. Ativar
cloud exige gate humano e resolve antes os bloqueios da DEC-044. Sprint 1.2: cada pedido passa
pela barreira de dados (`brain_privacy.assess`), que só informa sensibilidade e
`cloud_eligible` — não escolhe provider nem altera a rota. Falha da barreira = restricted.
Sprint 1.3: `cloud_gate` registra até onde um pedido de cloud chegaria (Privacy → Budget →
provider inexistente). O Budget (`brain_budget.CostBudget`, injetado pelo runtime) só é
consultado para pedidos elegíveis e nunca reserva aqui: sem provider não há o que reservar.
Pedido local não passa por orçamento (custo 0).
"""
from __future__ import annotations

from collections import deque
from time import perf_counter
from typing import Optional, Tuple

from .brain_contract import (
    ERROR_GATEWAY, ERROR_INTERNAL, ERROR_LOCAL_UNAVAILABLE, PROVIDER_LOCAL,
    REASON_CLOUD_UNAVAILABLE, REASON_LOCAL_ONLY, STATUS_FAILED, STATUS_SUCCESS,
    TASK_ORIGIN_USER, BrainObservation, BrainRequest, BrainResult, safe_error,
)
from .brain_privacy import REASON_ERROR, PrivacyAssessment, assess
from .ollama import OllamaError
from .secrets import SecretProvider


GATE_NOT_REQUESTED = "not_requested"
GATE_PRIVACY_BLOCKED = "privacy_blocked"
GATE_BUDGET_UNAVAILABLE = "budget_unavailable"
GATE_BUDGET_ZERO = "budget_zero"
GATE_NO_PROVIDER = "no_provider"


def route(request: BrainRequest) -> Tuple[str, str]:
    """Rota determinística, sem LLM. Nesta Sprint o único provider existente é o local."""
    return PROVIDER_LOCAL, (REASON_CLOUD_UNAVAILABLE if request.allow_cloud else REASON_LOCAL_ONLY)


def _local_prompt(request: BrainRequest) -> str:
    """O provider local vê tudo (não sai da máquina). Pedido estruturado: trechos + pedido."""
    if not request.context:
        return request.task
    blocos = ["[%s]\n%s" % (item.kind, item.text) for item in request.context]
    return "\n\n".join(blocos + [request.task])


class BrainGateway:
    """Encaminha um `BrainRequest` ao provider local e registra metadados bounded em RAM."""

    def __init__(self, local_client, max_observations: int = 100, secrets=None,
                 budget=None) -> None:
        self.local = local_client
        self._observations = deque(maxlen=max(1, int(max_observations)))
        # Valores reais de segredos locais (JARVIS_SECRET_*) só para detecção por conteúdo;
        # nunca guardados no resultado nem na observação.
        self._secrets = secrets if secrets is not None else SecretProvider()
        # Budget Gate (Sprint 1.3). Ausente = cloud negada (fail-closed).
        self.budget = budget

    @property
    def observations(self) -> list:
        return list(self._observations)

    def think(self, request: BrainRequest) -> BrainResult:
        return self._run(request)[0]

    def client(self, caller: str, task_class: str = "standard") -> "BrainClient":
        return BrainClient(self, caller=caller, task_class=task_class)

    def _run(self, request: BrainRequest) -> Tuple[BrainResult, Optional[BaseException]]:
        """Devolve o resultado e, em falha, a exceção original (só para o adapter preservar
        o comportamento legado; ela nunca entra no resultado nem na observação)."""
        started = perf_counter()
        provider_called = False
        exc = None
        reason = REASON_LOCAL_ONLY
        privacy = self._assess(request)
        try:
            provider, reason = route(request)
            kwargs = {}
            if request.max_output_tokens is not None:
                kwargs["num_predict"] = request.max_output_tokens
            if request.output_format == "json":
                kwargs["format_json"] = True
            provider_called = True
            text = self.local.generate(_local_prompt(request), **kwargs)
            result = self._result(request, started, reason, STATUS_SUCCESS, text=text)
        except OllamaError as e:
            exc = e
            result = self._result(request, started, reason, STATUS_FAILED,
                                  error_code=ERROR_LOCAL_UNAVAILABLE, error=e)
        except Exception as e:  # noqa: BLE001 — falha vira resultado seguro
            exc = e
            code = ERROR_INTERNAL if provider_called else ERROR_GATEWAY
            result = self._result(request, started, reason, STATUS_FAILED,
                                  error_code=code, error=e)
        try:
            self._observations.append(BrainObservation.from_result(
                request, result, privacy, self._cloud_gate(request, privacy)))
        except Exception:  # noqa: BLE001 — observabilidade nunca afeta a resposta
            pass
        return result, exc

    def _cloud_gate(self, request: BrainRequest, privacy: PrivacyAssessment) -> str:
        """Ordem fixa: Privacy antes de Budget. Pedido restrito nunca chega ao orçamento."""
        if not request.allow_cloud:
            return GATE_NOT_REQUESTED
        if not privacy.cloud_eligible:
            return GATE_PRIVACY_BLOCKED
        try:
            if self.budget is None:
                return GATE_BUDGET_UNAVAILABLE
            if not self.budget.cloud_enabled():
                return GATE_BUDGET_ZERO
        except Exception:  # noqa: BLE001 — falha do orçamento = cloud negada
            return GATE_BUDGET_UNAVAILABLE
        return GATE_NO_PROVIDER

    def _assess(self, request: BrainRequest) -> PrivacyAssessment:
        """Fail-closed: qualquer falha da barreira vira restricted; o pedido local segue."""
        try:
            known = ()
            if request.task_origin == TASK_ORIGIN_USER:
                known = tuple(self._secrets.get(n) for n in self._secrets.nomes())
            return assess(request, known_secrets=known)
        except Exception:  # noqa: BLE001
            return PrivacyAssessment.blocked(REASON_ERROR, len(request.context))

    def _result(self, request, started, reason, status, text=None, error_code=None,
                error=None) -> BrainResult:
        failed = status == STATUS_FAILED
        return BrainResult(
            request_id=request.request_id, status=status,
            provider=PROVIDER_LOCAL, model=getattr(self.local, "modelo", None),
            reason=reason, latency_ms=round((perf_counter() - started) * 1000, 3),
            text=text, fallback_used=False, estimated_cost_usd=0.0,
            error_code=error_code if failed else None,
            error_message=(safe_error(error) or error_code) if failed else None)


class BrainClient:
    """Adapter com a assinatura que os especialistas já usam (`OllamaClient.generate`).

    Equivalência com o cliente direto: repassa `num_predict`/`format_json` só quando o
    chamador os informou (mesmo formato de chamada de antes) e, em falha do provider,
    relança a exceção ORIGINAL (mesma mensagem e tipo que o especialista já trata). Se o
    Gateway falhar antes de chamar o provider, cai para o cliente local direto (fail-open
    local; nunca cloud).
    """

    def __init__(self, gateway: BrainGateway, caller: str, task_class: str = "standard") -> None:
        self.gateway = gateway
        self.caller = caller
        self.task_class = task_class

    def generate(self, prompt: str, num_predict: int = None, format_json: bool = False) -> str:
        try:
            request = BrainRequest(task=prompt, caller=self.caller, task_class=self.task_class,
                                   max_output_tokens=num_predict,
                                   output_format="json" if format_json else "text")
        except Exception:  # noqa: BLE001 — contrato recusou: comportamento legado direto
            return self._direto(prompt, num_predict, format_json)
        result, exc = self.gateway._run(request)
        if result.status == STATUS_SUCCESS:
            return result.text
        if result.error_code == ERROR_GATEWAY:
            return self._direto(prompt, num_predict, format_json)
        raise exc

    def _direto(self, prompt, num_predict, format_json):
        kwargs = {}
        if num_predict is not None:
            kwargs["num_predict"] = num_predict
        if format_json:
            kwargs["format_json"] = True
        return self.gateway.local.generate(prompt, **kwargs)
