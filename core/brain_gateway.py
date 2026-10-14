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
consultado para pedidos elegíveis. Pedido local não passa por orçamento (custo 0).

Sprint 1.4 (DEC-048): com um provider SIMULADO injetado explicitamente (`cloud_provider`; o
runtime nunca injeta), um pedido com `allow_cloud=True` segue
Privacy → orçamento ligado → circuit breaker → `reserve()` → provider → reconciliação →
fallback local. Regras de cobrança: custo conhecido → `complete(real)`; certeza de custo zero →
`fail()` (devolve a reserva); custo desconhecido → `complete()` pelo estimado
(`cost_uncertain`), nunca apagado. Retry: no máximo 1, só após falha transitória com custo
zero certo. Fallback só cloud → local.

Sprint 1.5.1 (DEC-049): além dos simulados, só um provider real é aceito — o da allowlist
`claude_subscription`, com `billing_mode="subscription"` (cota da assinatura, sem dinheiro).
Ele não passa por Budget/Ledger, tem UMA tentativa e segue Privacy, circuito e fallback local.
Provider real pay-as-you-go continua recusado (`provider_not_allowed`).

M1D.1 (DEC-080/DEC-081): de UM `cloud_provider` para um REGISTRO interno por nome
(`claude_subscription`, `openai_subscription`), cada um com circuito e cota próprios. Pedido com
`provider` explícito usa exatamente esse provider ou nenhum: provider fora do registro, modelo,
esforço ou profile fora do que ele declarou = fail closed, sem fallback para outro modelo ou
provider. `provider=None` mantém o caminho legado (o provider injetado por `cloud_provider`, com o
circuito e a cota históricos do Gateway). `privacy_state="local_protected"` é bloqueado aqui e de
novo dentro do provider.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from time import perf_counter
from typing import Optional, Tuple

from .brain_contract import (
    BILLING_MODE_SUBSCRIPTION, BILLING_NONE, BILLING_RECONCILED, BILLING_RELEASED,
    BILLING_SUBSCRIPTION, BILLING_UNCERTAIN, ERROR_CLOUD_NOT_USED, ERROR_GATEWAY,
    PRIVACY_STANDARD, PROVIDER_NONE, SUBSCRIPTION_PROVIDERS,
    ERROR_INTERNAL, ERROR_LOCAL_UNAVAILABLE, PROVIDER_LOCAL, REASON_BUDGET_BLOCKED,
    REASON_CIRCUIT_OPEN, REASON_CLOUD_SUCCESS, REASON_CLOUD_UNAVAILABLE, REASON_LOCAL_ONLY,
    REASON_PRIVACY_BLOCKED, REASON_PROVIDER_ERROR, REASON_PROVIDER_INVALID,
    REASON_PROVIDER_RATE_LIMITED, REASON_PROVIDER_TIMEOUT, REASON_PROVIDER_UNAVAILABLE,
    SIMULATED_PREFIX, STATUS_FAILED, STATUS_SUCCESS, TASK_ORIGIN_USER, BrainObservation,
    BrainRequest, BrainResult, safe_error,
)
from .brain_privacy import REASON_ERROR, PrivacyAssessment, assess
from .brain_provider import (
    ERROR, INVALID_RESPONSE, MAX_ATTEMPTS, RATE_LIMITED, RETRYABLE, SERVER_ERROR, SUCCESS,
    TIMEOUT, UNAVAILABLE, CircuitBreaker, CloudPayload, ProviderResponse,
)
from .ollama import OllamaError
from .secrets import SecretProvider


GATE_NOT_REQUESTED = "not_requested"
GATE_PRIVACY_BLOCKED = "privacy_blocked"
GATE_BUDGET_UNAVAILABLE = "budget_unavailable"
GATE_BUDGET_ZERO = "budget_zero"
GATE_NO_PROVIDER = "no_provider"
# Sprint 1.4 — só com provider simulado injetado.
GATE_PROVIDER_NOT_ALLOWED = "provider_not_allowed"
GATE_CIRCUIT_OPEN = "circuit_open"
GATE_BUDGET_DENIED = "budget_denied"
GATE_DISPATCHED = "dispatched"
# M1D.1 — registro de providers: fail closed antes de qualquer chamada.
GATE_PROVIDER_UNKNOWN = "provider_unknown"
GATE_MODEL_NOT_ALLOWED = "model_not_allowed"
GATE_EFFORT_NOT_ALLOWED = "effort_not_allowed"
GATE_PROFILE_NOT_ALLOWED = "profile_not_allowed"

_FAILURE_REASON = {
    TIMEOUT: REASON_PROVIDER_TIMEOUT, RATE_LIMITED: REASON_PROVIDER_RATE_LIMITED,
    SERVER_ERROR: REASON_PROVIDER_ERROR, ERROR: REASON_PROVIDER_ERROR,
    INVALID_RESPONSE: REASON_PROVIDER_INVALID, UNAVAILABLE: REASON_PROVIDER_UNAVAILABLE,
}
_BILLING_ORDER = (BILLING_NONE, BILLING_SUBSCRIPTION, BILLING_RELEASED, BILLING_RECONCILED,
                  BILLING_UNCERTAIN)
COST_UNCERTAIN = "cost_uncertain"


def _is_subscription(provider) -> bool:
    """Sprint 1.5.1: só o provider da allowlist, real e declarado `subscription`."""
    return (getattr(provider, "simulated", None) is False
            and getattr(provider, "billing_mode", None) == BILLING_MODE_SUBSCRIPTION
            and str(getattr(provider, "name", "")) in SUBSCRIPTION_PROVIDERS)


def _provider_allowed(provider) -> bool:
    """Simulado `sim-*` (1.4) ou assinatura da allowlist (1.5.1). Real pay-as-you-go: não."""
    simulado = (getattr(provider, "simulated", False) is True
                and str(getattr(provider, "name", "")).startswith(SIMULATED_PREFIX))
    return simulado or _is_subscription(provider)


def route(request: BrainRequest) -> Tuple[str, str]:
    """Rota determinística, sem LLM. Nesta Sprint o único provider existente é o local."""
    return PROVIDER_LOCAL, (REASON_CLOUD_UNAVAILABLE if request.allow_cloud else REASON_LOCAL_ONLY)


def _local_prompt(request: BrainRequest) -> str:
    """O provider local vê tudo (não sai da máquina). Pedido estruturado: trechos + pedido."""
    if not request.context:
        return request.task
    blocos = ["[%s]\n%s" % (item.kind, item.text) for item in request.context]
    return "\n\n".join(blocos + [request.task])


@dataclass
class _CloudTrace:
    """Rastro interno de uma tentativa cloud (só metadados)."""

    gate: str
    reason: Optional[str] = None       # sobrescreve o motivo local quando há provider
    text: Optional[str] = None         # resposta cloud em caso de sucesso
    fallback: bool = False
    attempts: int = 0
    billing: str = BILLING_NONE
    reserved: int = 0
    cost: int = 0
    budget_reason: Optional[str] = None
    meta: Optional[dict] = None        # metadados seguros da última resposta (1.5.1)
    entrada: Optional["_Entrada"] = None   # M1D.1: o provider registrado escolhido


@dataclass
class _Entrada:
    """Um provider no registro, com circuito e cota próprios e o que ele aceita por pedido.
    `legado=True`: o provider injetado por `cloud_provider` — usa o circuito e a cota
    históricos do Gateway (`circuit`, `subscription_quota`) e não aceita modelo por pedido."""

    provider: object
    circuit: Optional[CircuitBreaker] = None
    quota: object = None
    modelos: Optional[Tuple[str, ...]] = None       # None = não aceita `model` por pedido
    esforcos: dict = field(default_factory=dict)    # modelo → níveis aceitos
    perfis: Optional[Tuple[str, ...]] = None        # None = não aceita `profile`
    legado: bool = False


class BrainGateway:
    """Encaminha um `BrainRequest` ao provider local e registra metadados bounded em RAM."""

    def __init__(self, local_client, max_observations: int = 100, secrets=None,
                 budget=None, cloud_provider=None, circuit=None) -> None:
        self.local = local_client
        self._observations = deque(maxlen=max(1, int(max_observations)))
        # Valores reais de segredos locais (JARVIS_SECRET_*) só para detecção por conteúdo;
        # nunca guardados no resultado nem na observação.
        self._secrets = secrets if secrets is not None else SecretProvider()
        # Budget Gate (Sprint 1.3). Ausente = cloud negada (fail-closed).
        self.budget = budget
        # Sprint 1.4 — provider cloud só por injeção explícita (testes/QA). M1D.1: registro por
        # nome; `cloud_provider` continua sendo o provider LEGADO (padrão de `provider=None`).
        self.circuit = circuit or CircuitBreaker()
        self._registro = {}
        self._padrao = None
        self.cloud_provider = cloud_provider
        # Sprint 1.5.3 — cota diária da assinatura (`ClaudeDailyQuota`), injetada pelo runtime.
        # Ausente = sem limite, só em uso isolado/testes com provider injetado à mão.
        self.subscription_quota = None
        # DEC-078 — o Core liga `somente_local` durante o turno de uma conversa protegida: todo
        # pedido com `allow_cloud=True` é tratado como bloqueado por privacidade, sem provider.
        self.somente_local = False

    @property
    def observations(self) -> list:
        return list(self._observations)

    # -- registro de providers (M1D.1) ---------------------------------------------------
    @property
    def cloud_provider(self):
        """O provider LEGADO: o que atende pedidos com `provider=None` (DEC-048–051)."""
        entrada = self._registro.get(self._padrao) if self._padrao is not None else None
        return entrada.provider if entrada is not None else None

    @cloud_provider.setter
    def cloud_provider(self, provider) -> None:
        if self._padrao is not None:
            self._registro.pop(self._padrao, None)
            self._padrao = None
        if provider is None:
            return
        nome = str(getattr(provider, "name", ""))
        self._registro[nome] = _Entrada(provider, legado=True)
        self._padrao = nome

    def registrar_provider(self, provider, *, modelos=None, esforcos=None, perfis=None,
                           circuit=None, quota=None) -> None:
        """Registra um provider por nome, com circuito e cota PRÓPRIOS. Só simulado `sim-*` ou
        assinatura da allowlist; qualquer outro é recusado aqui (fail closed)."""
        if not _provider_allowed(provider):
            raise ValueError("provider não permitido no registro")
        nome = str(provider.name)
        if nome == self._padrao:
            self._padrao = None
        self._registro[nome] = _Entrada(
            provider, circuit or CircuitBreaker(), quota,
            tuple(modelos) if modelos is not None else None,
            {m: tuple(v) for m, v in (esforcos or {}).items()},
            tuple(perfis) if perfis is not None else None)

    def providers(self) -> Tuple[str, ...]:
        return tuple(sorted(self._registro))

    def _circuito(self, entrada: "_Entrada") -> CircuitBreaker:
        return self.circuit if entrada.legado else entrada.circuit

    def _cota(self, entrada: "_Entrada"):
        return self.subscription_quota if entrada.legado else entrada.quota

    def _entrada_do_pedido(self, request: BrainRequest):
        """(entrada, gate). `provider=None` → o legado (ou nenhum). Explícito → exatamente ele,
        e só com modelo, esforço e profile que ele declarou; o resto é fail closed."""
        if request.provider is None:
            entrada = self._registro.get(self._padrao) if self._padrao is not None else None
            return entrada, None
        entrada = self._registro.get(request.provider)
        if entrada is None:
            return None, GATE_PROVIDER_UNKNOWN
        modelos = entrada.modelos or ()
        if modelos and request.model is None:
            return entrada, GATE_MODEL_NOT_ALLOWED          # modelo sempre explícito
        if request.model is not None and request.model not in modelos:
            return entrada, GATE_MODEL_NOT_ALLOWED
        if request.reasoning_effort is not None and request.reasoning_effort not in \
                entrada.esforcos.get(request.model, ()):
            return entrada, GATE_EFFORT_NOT_ALLOWED
        perfis = entrada.perfis or ()
        if (perfis and request.profile not in perfis) or (not perfis and request.profile):
            return entrada, GATE_PROFILE_NOT_ALLOWED
        return entrada, None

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
        cloud = self._cloud(request, privacy)
        self._note_subscription_block(request, cloud)
        if cloud.text is not None:
            result = self._cloud_result(request, started, cloud)
        elif request.cloud_only:             # DEC-051: sem geração local; o chamador decide
            result = BrainResult(
                request_id=request.request_id, status=STATUS_FAILED, provider=PROVIDER_NONE,
                model=None, reason=cloud.reason or REASON_CLOUD_UNAVAILABLE,
                latency_ms=round((perf_counter() - started) * 1000, 3),
                fallback_used=False, estimated_cost_usd=cloud.cost / 1_000_000,
                error_code=ERROR_CLOUD_NOT_USED, error_message=ERROR_CLOUD_NOT_USED,
                **self._cloud_fields(cloud))
        else:
            try:
                provider, reason = route(request)
                reason = cloud.reason or reason
                kwargs = {}
                if request.max_output_tokens is not None:
                    kwargs["num_predict"] = request.max_output_tokens
                if request.output_format == "json":
                    kwargs["format_json"] = True
                provider_called = True
                text = self.local.generate(_local_prompt(request), **kwargs)
                result = self._result(request, started, reason, STATUS_SUCCESS, text=text,
                                      cloud=cloud)
            except OllamaError as e:
                exc = e
                result = self._result(request, started, reason, STATUS_FAILED,
                                      error_code=ERROR_LOCAL_UNAVAILABLE, error=e, cloud=cloud)
            except Exception as e:  # noqa: BLE001 — falha vira resultado seguro
                exc = e
                code = ERROR_INTERNAL if provider_called else ERROR_GATEWAY
                result = self._result(request, started, reason, STATUS_FAILED,
                                      error_code=code, error=e, cloud=cloud)
        try:
            entrada = cloud.entrada
            if entrada is None and request.provider is None and self._padrao is not None:
                entrada = self._registro.get(self._padrao)
            prov = entrada.provider if entrada is not None else None
            self._observations.append(BrainObservation.from_result(
                request, result, privacy, cloud.gate,
                cloud_provider=getattr(prov, "name", None) if cloud.attempts else None,
                circuit_state=self._circuito(entrada).state if entrada is not None else None,
                budget_reason=cloud.budget_reason, cloud_meta=cloud.meta))
        except Exception:  # noqa: BLE001 — observabilidade nunca afeta a resposta
            pass
        return result, exc

    # -- caminho cloud (Sprint 1.4) ----------------------------------------------------
    def _cloud(self, request: BrainRequest, privacy: PrivacyAssessment) -> _CloudTrace:
        # DEC-078 / M1D.1: turno somente local ou conversa protegida — nunca sai da máquina.
        if request.allow_cloud and (self.somente_local
                                    or request.privacy_state != PRIVACY_STANDARD):
            return _CloudTrace(GATE_PRIVACY_BLOCKED, REASON_PRIVACY_BLOCKED)
        entrada, gate = self._entrada_do_pedido(request)
        if gate is not None:             # fail closed: nenhum outro provider nem modelo
            return _CloudTrace(gate, entrada=entrada)
        if entrada is None:
            return _CloudTrace(gate=self._cloud_gate(request, privacy))     # igual à 1.3
        provider = entrada.provider
        if not request.allow_cloud:
            return _CloudTrace(GATE_NOT_REQUESTED, entrada=entrada)
        if not _provider_allowed(provider):
            return _CloudTrace(GATE_PROVIDER_NOT_ALLOWED, entrada=entrada)
        if not privacy.cloud_eligible:
            return _CloudTrace(GATE_PRIVACY_BLOCKED, REASON_PRIVACY_BLOCKED, entrada=entrada)
        subscription = _is_subscription(provider)
        if not subscription:                     # assinatura não gasta dinheiro: sem Budget
            gate = self._budget_gate()
            if gate is not None:
                return _CloudTrace(gate, REASON_BUDGET_BLOCKED, entrada=entrada)
        trace = _CloudTrace(GATE_DISPATCHED, entrada=entrada)
        try:
            if subscription:
                self._subscription_attempt(request, privacy, entrada, trace)
            else:
                self._attempts(request, privacy, entrada, trace)
        except Exception:  # noqa: BLE001 — bug no caminho cloud: reservas abertas seguem contando
            trace.reason, trace.text = REASON_PROVIDER_ERROR, None
            trace.billing = BILLING_UNCERTAIN if trace.attempts else trace.billing
        if trace.text is None and trace.attempts:
            trace.fallback = True                                            # cloud → local
        return trace

    def _attempts(self, request, privacy, entrada, trace: _CloudTrace) -> None:
        provider, circuito = entrada.provider, self._circuito(entrada)
        payload = _payload(request, privacy)
        for _ in range(MAX_ATTEMPTS):
            if not circuito.allow():                 # antes da reserva: nada é reservado
                if not trace.attempts:
                    trace.gate, trace.reason = GATE_CIRCUIT_OPEN, REASON_CIRCUIT_OPEN
                return
            decision = self.budget.reserve(
                provider=provider.name, model=provider.model,
                input_tokens=payload.input_tokens_upper_bound(),
                max_output_tokens=request.max_output_tokens, request_id=request.request_id)
            if not decision.allowed:
                trace.budget_reason = decision.reason
                if not trace.attempts:
                    trace.gate, trace.reason = GATE_BUDGET_DENIED, REASON_BUDGET_BLOCKED
                return
            trace.attempts += 1
            trace.reserved += decision.estimated_micros
            response = self._call_noted(provider, payload, trace)
            billing, counted = self._reconcile(decision, response)
            trace.cost += counted
            trace.billing = max(trace.billing, billing, key=_BILLING_ORDER.index)
            if response.status == SUCCESS:
                circuito.record_success()
                trace.reason, trace.text = REASON_CLOUD_SUCCESS, response.text
                return
            circuito.record_failure()
            trace.reason = _FAILURE_REASON[response.status]
            if not (response.status in RETRYABLE and response.cost_micros == 0):
                return                                   # custo incerto/cobrado: sem retry

    def _subscription_attempt(self, request, privacy, entrada, trace: _CloudTrace) -> None:
        """DEC-049: assinatura = cota, não dinheiro. Sem reserva nem ledger; UMA tentativa
        (retry gastaria cota de novo); circuito, privacidade e fallback local valem igual. M1D.1:
        circuito e cota são os do provider escolhido."""
        if not self._circuito(entrada).allow():
            trace.gate, trace.reason = GATE_CIRCUIT_OPEN, REASON_CIRCUIT_OPEN
            return
        payload = _payload(request, privacy)
        quota = self._cota(entrada)
        if quota is None:
            self._subscription_generate(request, payload, entrada, trace, None)
            return
        with quota.slot() as bloqueio:             # DEC-050: verificar → gerar → registrar
            if bloqueio:                           # quota_exhausted | _unavailable | _record_failed
                trace.gate, trace.reason = bloqueio, bloqueio
                return
            self._subscription_generate(request, payload, entrada, trace, quota)

    def _subscription_generate(self, request, payload, entrada, trace, quota) -> None:
        trace.attempts, trace.billing = 1, BILLING_SUBSCRIPTION
        circuito = self._circuito(entrada)
        response = self._call_noted(entrada.provider, payload, trace)
        if quota is not None and response.dispatched:   # só geração enviada consome cota
            quota.record(request.request_id, response.model, response.status, response.error)
        if response.status == SUCCESS:
            circuito.record_success()
            trace.reason, trace.text = REASON_CLOUD_SUCCESS, response.text
            return
        circuito.record_failure()
        trace.reason = _FAILURE_REASON[response.status]

    def _note_subscription_block(self, request: BrainRequest, cloud: _CloudTrace) -> None:
        """Último motivo seguro (código curto) que impediu uma resposta da assinatura."""
        entrada = cloud.entrada
        if entrada is None and request.provider is None and self._padrao is not None:
            entrada = self._registro.get(self._padrao)
        quota = self._cota(entrada) if entrada is not None else None
        if (quota is None or not request.allow_cloud or cloud.text is not None
                or not _is_subscription(entrada.provider)):
            return
        erro = (cloud.meta or {}).get("cloud_error")
        quota.note_block(erro or (cloud.reason if cloud.gate == GATE_DISPATCHED else cloud.gate))

    def _call_noted(self, provider, payload: CloudPayload, trace: _CloudTrace):
        started = perf_counter()
        response = self._call(provider, payload)
        trace.meta = dict(
            billing_mode=getattr(provider, "billing_mode", None), cloud_model=response.model,
            cloud_latency_ms=round((perf_counter() - started) * 1000, 3),
            cloud_input_tokens=response.input_tokens, cloud_output_tokens=response.output_tokens,
            usage_equivalent_usd=response.usage_equivalent_usd, cloud_error=response.error,
            cloud_profile=payload.profile, cloud_reasoning_effort=payload.reasoning_effort)
        return response

    @staticmethod
    def _call(provider, payload: CloudPayload) -> ProviderResponse:
        """Exceção do provider = não sabemos se cobrou → custo desconhecido."""
        try:
            response = provider.generate(payload)
            if isinstance(response, ProviderResponse):
                return response
        except Exception:  # noqa: BLE001
            pass
        return ProviderResponse(status=ERROR, dispatched=True, cost_micros=None)

    def _reconcile(self, decision, response: ProviderResponse):
        """DEC-047: conhecido → complete(real); zero certo → fail(); desconhecido →
        complete(estimado, cost_uncertain). Se o ledger não fechar, a reserva fica aberta
        (contando o pior caso) e o pedido é tratado como incerto."""
        rid, cost = decision.reservation_id, response.cost_micros
        tokens = dict(input_tokens=response.input_tokens, output_tokens=response.output_tokens)
        if cost is None:
            ok = self.budget.complete(rid, reason=COST_UNCERTAIN, **tokens)
            billing, counted = BILLING_UNCERTAIN, decision.estimated_micros
        elif cost == 0 and response.status != SUCCESS:
            ok = self.budget.fail(rid, reason=response.status)
            billing, counted = BILLING_RELEASED, 0
        else:
            ok = self.budget.complete(rid, actual_micros=cost, **tokens)
            billing, counted = BILLING_RECONCILED, cost
        if not ok:
            return BILLING_UNCERTAIN, decision.estimated_micros
        return billing, counted

    def _budget_gate(self) -> Optional[str]:
        try:
            if self.budget is None:
                return GATE_BUDGET_UNAVAILABLE
            if not self.budget.cloud_enabled():
                return GATE_BUDGET_ZERO
        except Exception:  # noqa: BLE001 — falha do orçamento = cloud negada
            return GATE_BUDGET_UNAVAILABLE
        return None

    def _cloud_gate(self, request: BrainRequest, privacy: PrivacyAssessment) -> str:
        """Sem provider (Sprint 1.3): Privacy antes de Budget; restrito nunca chega ao orçamento."""
        if not request.allow_cloud:
            return GATE_NOT_REQUESTED
        if not privacy.cloud_eligible:
            return GATE_PRIVACY_BLOCKED
        return self._budget_gate() or GATE_NO_PROVIDER

    def _assess(self, request: BrainRequest) -> PrivacyAssessment:
        """Fail-closed: qualquer falha da barreira vira restricted; o pedido local segue."""
        try:
            known = ()
            if request.task_origin == TASK_ORIGIN_USER:
                known = tuple(self._secrets.get(n) for n in self._secrets.nomes())
            return assess(request, known_secrets=known)
        except Exception:  # noqa: BLE001
            return PrivacyAssessment.blocked(REASON_ERROR, len(request.context))

    def _cloud_fields(self, cloud: _CloudTrace) -> dict:
        prov = cloud.entrada.provider if cloud.entrada is not None else self.cloud_provider
        simulado = getattr(prov, "simulated", False) is True
        return dict(simulated=bool(cloud.attempts) and simulado, cloud_attempts=cloud.attempts,
                    cloud_billing=cloud.billing, cloud_reserved_micros=cloud.reserved,
                    cloud_cost_micros=cloud.cost)

    def _cloud_result(self, request, started, cloud: _CloudTrace) -> BrainResult:
        provider = cloud.entrada.provider
        modelo = (cloud.meta or {}).get("cloud_model") or provider.model
        return BrainResult(
            request_id=request.request_id, status=STATUS_SUCCESS, provider=provider.name,
            model=modelo, reason=REASON_CLOUD_SUCCESS,
            latency_ms=round((perf_counter() - started) * 1000, 3), text=cloud.text,
            estimated_cost_usd=cloud.cost / 1_000_000, **self._cloud_fields(cloud))

    def _result(self, request, started, reason, status, text=None, error_code=None,
                error=None, cloud: _CloudTrace = None) -> BrainResult:
        failed = status == STATUS_FAILED
        cloud = cloud or _CloudTrace(GATE_NOT_REQUESTED)
        return BrainResult(
            request_id=request.request_id, status=status,
            provider=PROVIDER_LOCAL, model=getattr(self.local, "modelo", None),
            reason=reason, latency_ms=round((perf_counter() - started) * 1000, 3),
            text=text, fallback_used=cloud.fallback, estimated_cost_usd=cloud.cost / 1_000_000,
            error_code=error_code if failed else None,
            error_message=(safe_error(error) or error_code) if failed else None,
            **self._cloud_fields(cloud))


def _payload(request: BrainRequest, privacy: PrivacyAssessment) -> CloudPayload:
    """O que sai para o provider: só o payload da barreira + o que o pedido escolheu."""
    return CloudPayload(task=privacy.cloud_task, context=privacy.cloud_context,
                        output_format=request.output_format,
                        max_output_tokens=request.max_output_tokens,
                        privacy_state=request.privacy_state, model=request.model,
                        reasoning_effort=request.reasoning_effort, profile=request.profile)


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
