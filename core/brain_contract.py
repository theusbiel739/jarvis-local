"""Contrato mínimo do Brain Gateway (Sprints 1.1 e 1.2 — local, cloud desligada; DEC-044).

Fonte: 01_DOCUMENTATION/BRAIN_GATEWAY_CONTRACT.md. Só o subconjunto em uso: pedido ao cérebro
(com contexto opcional em itens classificáveis, Sprint 1.2), resultado e observação. Sem I/O,
sem autoridade: nenhum campo carrega ApprovalProof, Solicitação, segredo, tool, callback ou
objeto operacional.

Cloud não existe nesta Sprint: `PROVIDERS` contém apenas `local`. `allow_cloud` é aceito para
o contrato ser estável, mas não torna nenhum provider cloud candidato.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional, Tuple

from .audit import redigir

PROVIDER_LOCAL = "local"
PROVIDER_NONE = "none"          # nenhum provider produziu conteúdo
PROVIDERS = (PROVIDER_LOCAL,)   # cloud real entra só com gate humano próprio (Sprint 1.5)
# Sprint 1.4 — provider "cloud" SIMULADO, com nome neste prefixo. Nomes reais (claude, openai...)
# continuam recusados pelo contrato.
SIMULATED_PREFIX = "sim-"
# Sprint 1.5.1 — modo de cobrança do provider (DEC-049). `pay_as_you_go`: custo monetário por
# chamada, passa por Budget/Ledger (invariantes da DEC-047/048). `subscription`: consome a cota
# da assinatura do usuário; custo monetário incremental 0, nunca lançado no ledger como gasto.
BILLING_MODE_PAY_AS_YOU_GO = "pay_as_you_go"
BILLING_MODE_SUBSCRIPTION = "subscription"
# Providers externos reais aceitos, todos por assinatura: Claude Code CLI pela assinatura Claude
# (DEC-049) e, a partir da M1D.1, OpenAI pelo Codex CLI com a conta ChatGPT (DEC-080 — nesta etapa
# só existe como contrato e dublê de teste; nenhum subprocesso Codex).
PROVIDER_CLAUDE_SUBSCRIPTION = "claude_subscription"
PROVIDER_OPENAI_SUBSCRIPTION = "openai_subscription"
SUBSCRIPTION_PROVIDERS = (PROVIDER_CLAUDE_SUBSCRIPTION, PROVIDER_OPENAI_SUBSCRIPTION)
# M1D.1 (DEC-080) — profile: o que a chamada pode fazer. O único conhecido é o OpenAI General.
PROFILE_OPENAI_GENERAL = "openai_general"
PROFILES = (PROFILE_OPENAI_GENERAL,)
# Estado de privacidade do turno (DEC-078/DEC-079): conversa protegida nunca sai da máquina.
PRIVACY_STANDARD = "standard"
PRIVACY_LOCAL_PROTECTED = "local_protected"
PRIVACY_STATES = (PRIVACY_STANDARD, PRIVACY_LOCAL_PROTECTED)

TASK_CLASSES = ("light", "standard", "heavy")
OUTPUT_FORMATS = ("text", "json")

# Sprint 1.2 — sensibilidade (ordem = gravidade). public: pode ser elegível a cloud no futuro;
# personal: só com minimização/redação e opt-in futuro; restricted: nunca sai da máquina.
SENSITIVITIES = ("public", "personal", "restricted")

# Origem do `task`. `opaque_prompt` (padrão): prompt montado pelo chamador, com MKB/histórico/
# documento embutidos — conteúdo desconhecido, logo restricted. `user_request`: só o pedido do
# usuário; o contexto vem em `context`, item a item, classificável.
TASK_ORIGIN_OPAQUE = "opaque_prompt"
TASK_ORIGIN_USER = "user_request"
TASK_ORIGINS = (TASK_ORIGIN_OPAQUE, TASK_ORIGIN_USER)

# O Gateway recebe trechos, nunca MKB/arquivo/histórico inteiros. 8000 = teto de documento que o
# Study já usa (`StudySpecialist.max_doc_chars`).
MAX_CONTEXT_ITEMS = 16
MAX_CONTEXT_ITEM_CHARS = 8000

STATUS_SUCCESS = "success"
STATUS_FAILED = "failed"
BRAIN_STATUS = (STATUS_SUCCESS, STATUS_FAILED)

# Motivos de rota (códigos curtos, sem conteúdo).
REASON_LOCAL_ONLY = "local_only"                 # único caminho existente
REASON_CLOUD_UNAVAILABLE = "cloud_unavailable"   # allow_cloud=True, mas não há provider cloud
# Sprint 1.4 — caminho cloud (só com provider simulado injetado).
REASON_CLOUD_SUCCESS = "cloud_success"
REASON_PRIVACY_BLOCKED = "privacy_blocked"
REASON_BUDGET_BLOCKED = "budget_blocked"
REASON_CIRCUIT_OPEN = "circuit_open"
REASON_PROVIDER_TIMEOUT = "provider_timeout"
REASON_PROVIDER_RATE_LIMITED = "provider_rate_limited"
REASON_PROVIDER_ERROR = "provider_error"
REASON_PROVIDER_INVALID = "provider_invalid_response"
REASON_PROVIDER_UNAVAILABLE = "provider_unavailable"
# Sprint 1.5.3 — cota diária de gerações Claude por assinatura esgotada (DEC-050).
REASON_QUOTA_EXHAUSTED = "quota_exhausted"

# Estado da cobrança cloud do pedido (pior caso entre as tentativas).
BILLING_NONE = "none"              # nenhuma reserva
BILLING_RELEASED = "released"      # certeza de custo zero: reserva devolvida
BILLING_RECONCILED = "reconciled"  # custo conhecido gravado (menor, igual ou acima da reserva)
BILLING_UNCERTAIN = "uncertain"    # custo desconhecido: contado pelo estimado, nunca apagado
BILLING_SUBSCRIPTION = "subscription"  # cota da assinatura; sem ledger monetário (DEC-049)
BILLING_STATES = (BILLING_NONE, BILLING_RELEASED, BILLING_RECONCILED, BILLING_UNCERTAIN,
                  BILLING_SUBSCRIPTION)

# Erros seguros.
ERROR_CLOUD_NOT_USED = "cloud_not_used"          # cloud_only: a cloud não respondeu (DEC-051)
ERROR_LOCAL_UNAVAILABLE = "local_unavailable"    # OllamaError: desligado, timeout, resposta inválida
ERROR_INTERNAL = "internal"                      # falha do provider fora do contrato Ollama
ERROR_GATEWAY = "gateway_internal"               # falha ANTES de chamar o provider

_MAX_ERROR_CHARS = 300
# Nome de modelo / esforço de raciocínio: identificador curto, sem espaço nem caminho.
_ID_RE = re.compile(r"^[A-Za-z0-9._:\-]{1,100}$")


class BrainContractError(ValueError):
    """Violação do contrato do Brain Gateway (construção inválida)."""


@dataclass(frozen=True)
class BrainContextItem:
    """Um trecho de contexto com origem declarada. `sensitivity` do chamador só pode ELEVAR a
    classificação (ex.: marcar local-only com `restricted`); nunca rebaixa."""

    kind: str
    text: str
    sensitivity: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, str) or not self.kind.strip() or len(self.kind) > 40:
            raise BrainContractError("kind é obrigatório (string curta)")
        if not isinstance(self.text, str) or not self.text.strip():
            raise BrainContractError("text é obrigatório (string não vazia)")
        if len(self.text) > MAX_CONTEXT_ITEM_CHARS:
            raise BrainContractError("text excede %d caracteres: envie um trecho"
                                     % MAX_CONTEXT_ITEM_CHARS)
        if self.sensitivity is not None and self.sensitivity not in SENSITIVITIES:
            raise BrainContractError("sensitivity inválida: %r" % (self.sensitivity,))


@dataclass(frozen=True)
class BrainRequest:
    """Pedido ao cérebro. Por padrão `task` é um prompt opaco montado pelo chamador."""

    task: str
    caller: str
    task_class: str = "standard"
    request_id: Optional[str] = None
    max_output_tokens: Optional[int] = None
    output_format: str = "text"
    allow_cloud: bool = False
    task_origin: str = TASK_ORIGIN_OPAQUE
    context: Tuple[BrainContextItem, ...] = ()
    # Sprint 1.5.4 (DEC-051): só cloud. Se a cloud não responder, o Gateway NÃO gera no local
    # (devolve failed) e o chamador usa o próprio caminho local — nunca duas gerações locais.
    cloud_only: bool = False
    # M1D.1 (DEC-080) — escolha EXPLÍCITA do cérebro externo. `provider=None` mantém o caminho
    # legado (o provider injetado por `cloud_provider`, DEC-048–051). Com provider, o Gateway
    # usa exatamente ele ou nenhum: modelo, esforço ou profile fora do registro = fail closed.
    provider: Optional[str] = None
    model: Optional[str] = None
    reasoning_effort: Optional[str] = None
    profile: Optional[str] = None
    # Estado de privacidade do turno: `local_protected` nunca sai (verificado no Gateway e no
    # provider).
    privacy_state: str = PRIVACY_STANDARD
    # Opt-in explícito NESTA mensagem (`@openai`, DEC-080/DEC-081). Libera para a cloud só o
    # payload elegível montado pelo assembler de histórico; nunca restricted.
    opt_in: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.cloud_only, bool):
            raise BrainContractError("cloud_only deve ser booleano")
        if self.privacy_state not in PRIVACY_STATES:
            raise BrainContractError("privacy_state inválido: %r" % (self.privacy_state,))
        if not isinstance(self.opt_in, bool):
            raise BrainContractError("opt_in deve ser booleano")
        if self.provider is not None:
            if not isinstance(self.provider, str) or not (
                    self.provider in SUBSCRIPTION_PROVIDERS
                    or self.provider.startswith(SIMULATED_PREFIX)):
                raise BrainContractError("provider desconhecido: %r" % (self.provider,))
            if not self.allow_cloud:
                raise BrainContractError("provider exige allow_cloud=True")
        for nome in ("model", "reasoning_effort"):
            valor = getattr(self, nome)
            if valor is not None and (not isinstance(valor, str) or not _ID_RE.match(valor)):
                raise BrainContractError("%s inválido" % nome)
        if self.profile is not None and self.profile not in PROFILES:
            raise BrainContractError("profile desconhecido: %r" % (self.profile,))
        if self.provider is None and (self.model or self.reasoning_effort or self.profile
                                      or self.opt_in):
            raise BrainContractError("model, reasoning_effort, profile e opt_in exigem provider")
        if self.cloud_only and not self.allow_cloud:
            raise BrainContractError("cloud_only exige allow_cloud=True")
        if self.task_origin not in TASK_ORIGINS:
            raise BrainContractError("task_origin inválido: %r" % (self.task_origin,))
        if not isinstance(self.context, tuple) or not all(
                isinstance(i, BrainContextItem) for i in self.context):
            raise BrainContractError("context deve ser tupla de BrainContextItem")
        if len(self.context) > MAX_CONTEXT_ITEMS:
            raise BrainContractError("context excede %d itens" % MAX_CONTEXT_ITEMS)
        if self.context and self.task_origin != TASK_ORIGIN_USER:
            raise BrainContractError("context exige task_origin=user_request")
        if not isinstance(self.task, str) or not self.task.strip():
            raise BrainContractError("task é obrigatória (string não vazia)")
        if not isinstance(self.caller, str) or not self.caller.strip():
            raise BrainContractError("caller é obrigatório")
        if self.task_class not in TASK_CLASSES:
            raise BrainContractError("task_class inválida: %r" % (self.task_class,))
        if self.output_format not in OUTPUT_FORMATS:
            raise BrainContractError("output_format inválido: %r" % (self.output_format,))
        if not isinstance(self.allow_cloud, bool):
            raise BrainContractError("allow_cloud deve ser booleano")
        if self.max_output_tokens is not None and (
                isinstance(self.max_output_tokens, bool)
                or not isinstance(self.max_output_tokens, int) or self.max_output_tokens < 1):
            raise BrainContractError("max_output_tokens deve ser inteiro positivo")


@dataclass(frozen=True)
class BrainResult:
    """Resultado do cérebro: conteúdo + metadados. Nunca carrega tool call nem permissão."""

    request_id: Optional[str]
    status: str
    provider: str
    model: Optional[str]
    reason: str
    latency_ms: float
    text: Optional[str] = None
    fallback_used: bool = False
    estimated_cost_usd: float = 0.0   # só exibição; decisões usam micro-USD inteiros
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    # Sprint 1.4 — caminho cloud (zeros quando não houve tentativa).
    simulated: bool = False
    cloud_attempts: int = 0
    cloud_billing: str = BILLING_NONE
    cloud_reserved_micros: int = 0
    cloud_cost_micros: int = 0        # o que segue contado no ledger para este pedido

    def __post_init__(self) -> None:
        if self.status not in BRAIN_STATUS:
            raise BrainContractError("status inválido: %r" % (self.status,))
        if (self.provider not in PROVIDERS + (PROVIDER_NONE,) + SUBSCRIPTION_PROVIDERS
                and not str(self.provider).startswith(SIMULATED_PREFIX)):
            raise BrainContractError("provider inválido: %r" % (self.provider,))
        if self.cloud_billing not in BILLING_STATES:
            raise BrainContractError("cloud_billing inválido: %r" % (self.cloud_billing,))
        if self.status == STATUS_SUCCESS and self.text is None:
            raise BrainContractError("text é obrigatório quando status é success")
        if self.status == STATUS_FAILED and not self.error_code:
            raise BrainContractError("error_code é obrigatório quando status é failed")


@dataclass(frozen=True)
class BrainObservation:
    """Metadados de uma chamada para observabilidade. Sem prompt, sem resposta."""

    request_id: Optional[str]
    caller: str
    task_class: str
    output_format: str
    allow_cloud: bool
    provider: str
    model: Optional[str]
    reason: str
    status: str
    latency_ms: float
    fallback_used: bool
    estimated_cost_usd: float
    error_code: Optional[str]
    # Sprint 1.2 — barreira de dados: só classificação e contagens, nunca conteúdo.
    sensitivity: str
    cloud_eligible: bool
    privacy_reason: str
    privacy_findings: Tuple[str, ...]
    context_items: int
    context_items_dropped: int
    texts_redacted: int
    # Sprint 1.3 — até onde um pedido de cloud chegaria: not_requested | privacy_blocked |
    # budget_unavailable | budget_zero | no_provider. Nunca seleciona provider.
    cloud_gate: str = "not_requested"
    # Sprint 1.4 — tentativa cloud simulada: só metadados (nunca payload nem resposta).
    cloud_provider: Optional[str] = None
    simulated: bool = False
    cloud_attempts: int = 0
    cloud_billing: str = BILLING_NONE
    cloud_reserved_micros: int = 0
    cloud_cost_micros: int = 0
    circuit_state: Optional[str] = None
    budget_reason: Optional[str] = None
    # Sprint 1.5.1 — metadados seguros da última tentativa externa (nunca prompt/resposta).
    billing_mode: Optional[str] = None
    cloud_model: Optional[str] = None
    cloud_latency_ms: Optional[float] = None
    cloud_input_tokens: Optional[int] = None
    cloud_output_tokens: Optional[int] = None
    usage_equivalent_usd: Optional[float] = None   # só observabilidade; NÃO é cobrança
    cloud_error: Optional[str] = None              # código curto, nunca texto do provider
    # M1D.1 (DEC-080) — o que foi pedido ao provider externo (nunca prompt nem resposta).
    cloud_profile: Optional[str] = None
    cloud_reasoning_effort: Optional[str] = None

    @classmethod
    def from_result(cls, request: BrainRequest, result: BrainResult,
                    privacy, cloud_gate: str = "not_requested", *,
                    cloud_provider: Optional[str] = None, circuit_state: Optional[str] = None,
                    budget_reason: Optional[str] = None,
                    cloud_meta: Optional[dict] = None) -> "BrainObservation":
        return cls(request_id=result.request_id, caller=request.caller,
                   task_class=request.task_class, output_format=request.output_format,
                   allow_cloud=request.allow_cloud, provider=result.provider,
                   model=result.model, reason=result.reason, status=result.status,
                   latency_ms=result.latency_ms, fallback_used=result.fallback_used,
                   estimated_cost_usd=result.estimated_cost_usd, error_code=result.error_code,
                   sensitivity=privacy.sensitivity, cloud_eligible=privacy.cloud_eligible,
                   privacy_reason=privacy.reason, privacy_findings=privacy.findings,
                   context_items=privacy.items_received,
                   context_items_dropped=privacy.items_dropped,
                   texts_redacted=privacy.texts_redacted, cloud_gate=cloud_gate,
                   cloud_provider=cloud_provider, simulated=result.simulated,
                   cloud_attempts=result.cloud_attempts, cloud_billing=result.cloud_billing,
                   cloud_reserved_micros=result.cloud_reserved_micros,
                   cloud_cost_micros=result.cloud_cost_micros, circuit_state=circuit_state,
                   budget_reason=budget_reason, **(cloud_meta or {}))


def safe_error(message) -> str:
    """Mensagem de erro curta e redigida (home paths e padrões de segredo mascarados)."""
    text = redigir(str(message or "")).strip()
    return text[:_MAX_ERROR_CHARS]
