"""Barreira de dados do Brain Gateway (Sprint 1.2 — privacidade, minimização e redação).

Responde a UMA pergunta: se um provider cloud existisse, o que deste pedido poderia sair da
máquina? Devolve `PrivacyAssessment` (sensibilidade, `cloud_eligible`, motivo, contagens e o
payload minimizado/redigido). NÃO escolhe provider (a rota continua sempre `local`), não faz
rede, não lê arquivo, não executa tool, não aprova nada. Função pura, sem estado.

Regra: local é o padrão; cloud precisa provar que pode receber os dados. Prompt opaco, origem
desconhecida ou qualquer falha → `restricted`. Nunca `unknown → cloud`.

Classificação:
- restricted: segredo/credencial (atribuição `api_key=`, `senha:`, Bearer, prefixos conhecidos
  de chave, JWT, chave privada), valor real de segredo local (`SecretProvider`), ApprovalProof,
  CPF (identificador governamental: utilidade nula para um modelo, vazamento irreversível),
  item marcado `restricted` (local-only), origem desconhecida, prompt opaco, documento enviado
  pelo usuário (inclui currículo) e qualquer pedido de origem Career/Job Hunter (contrato 1.0);
- personal: e-mail, telefone BR, caminho local absoluto e itens de conversa e MKB;
- public: texto sem nenhum dos sinais acima e trechos de busca pública.

Por que não `audit.redigir`: ele é usado pelo ContextBuilder e pelo Semantic (congelados), pelo
Developer (congelado) e pela UI; mudá-lo mudaria esses módulos. E seus padrões são de LOG
(mascaram "authorization" solto e "bearer <palavra>"), destrutivos para conteúdo. Aqui os
detectores exigem forma de credencial. `redigir` segue em erros e diagnostics.

Limitação conhecida: nomes próprios, endereços e contexto pessoal em texto livre NÃO são
detectáveis por padrão; por isso conversa e MKB já nascem `personal`, e documento/Career
`restricted`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Optional, Tuple

from .brain_contract import (PRIVACY_STANDARD, PROFILE_OPENAI_GENERAL,
                             PROVIDER_OPENAI_SUBSCRIPTION, SENSITIVITIES, TASK_ORIGIN_USER,
                             BrainRequest)

PUBLIC, PERSONAL, RESTRICTED = SENSITIVITIES

# Sensibilidade padrão por ORIGEM do item. Fora desta tabela = origem desconhecida = restricted.
KIND_SENSITIVITY = {
    "web_snippet": PUBLIC,          # resultado de busca pública
    "mkb_excerpt": PERSONAL,        # trecho da base pessoal (nunca a MKB inteira)
    "turn": PERSONAL,               # turno da conversa
    "document_excerpt": RESTRICTED,  # documento enviado pelo usuário (currículo, PDF...)
    # M1D.1 (DEC-081) — produzidos SÓ pelo assembler de histórico (`core.historico_cloud`).
    "turn_user": PERSONAL,          # mensagem do usuário de um par elegível
    "turn_assistant": PERSONAL,     # resposta `local_plain`/`openai_general` do mesmo par
    "mode": PUBLIC,                 # modo atual da conversa
}

# Origens (caller) cujo conteúdo é sempre restricted: currículo, fatos de candidato e perfil.
RESTRICTED_CALLERS = frozenset({"career", "job_hunter"})

# Minimização do payload que PODERIA sair (o provider local continua recebendo tudo).
MAX_CLOUD_TURNS = 4             # mesmo recorte do Semantic Interpreter (últimos 4 turnos)
MAX_CLOUD_ITEM_CHARS = 1500
MAX_CLOUD_TOTAL_CHARS = 6000
_MIN_KNOWN_SECRET_CHARS = 8     # valores curtos gerariam falso positivo por coincidência

# Tipos de achado (só o TIPO é observável, nunca o valor).
F_EMAIL, F_PHONE, F_PATH = "email", "phone", "local_path"
F_CPF, F_SECRET, F_KNOWN_SECRET, F_PROOF = "cpf", "secret", "known_secret", "approval_proof"
F_UNKNOWN, F_DECLARED = "unknown_origin", "declared_restricted"
F_ORIGIN = "restricted_origin"   # documento do usuário ou origem Career/Job Hunter
F_FILENAME = "filename"          # nome de arquivo (só no contrato de payload do openai_general)
_PERSONAL_FINDINGS = frozenset({F_EMAIL, F_PHONE, F_PATH})
_RESTRICTED_FINDINGS = frozenset({F_CPF, F_SECRET, F_KNOWN_SECRET, F_PROOF})

# Motivos (códigos curtos). Para restricted, o motivo é o achado mais grave.
REASON_ELIGIBLE = "eligible"
REASON_PERSONAL = "personal_requires_opt_in"   # opt-in por categoria ainda não existe
REASON_OPAQUE = "opaque_prompt"
REASON_ERROR = "privacy_error"
# M1D.1 (DEC-080/DEC-081) — opt-in explícito `@openai`.
REASON_OPT_IN = "opt_in_payload_eligible"
REASON_OPT_IN_KIND = "opt_in_kind_not_allowed"      # item que o assembler não produz
REASON_OPT_IN_BUDGET = "opt_in_payload_over_budget"
# O OpenAI General só existe com `@openai` NESTA mensagem: pedido ao provider sem o opt-in não sai,
# nem com conteúdo público (DEC-080, seção 5 — sem marcador, o Automático é local).
REASON_OPT_IN_REQUIRED = "opt_in_required"
# Conversa protegida (DEC-078): nada sai, com ou sem opt-in. Também conferido no Gateway e no
# provider; aqui é a barreira, que nunca libera payload para esse estado.
REASON_LOCAL_PROTECTED = "local_protected"
_RESTRICTED_PRIORITY = (F_UNKNOWN, F_ORIGIN, F_DECLARED, F_PROOF, F_KNOWN_SECRET, F_SECRET,
                        F_CPF)

# -- detectores ---------------------------------------------------------------------------
# Iguais aos de `semantic_interpreter` (_PROOF_RE, _PATH_RE) e `context_builder`
# (_ABS_PATH_RE); um teste garante que não divergem.
_PROOF_RE = re.compile(r"(?i)approvalproof(?:\([^)]*\)|\S*)")
_PATH_RE = re.compile(r"(?<![\w/:])/(?:[^\s/]+/)+[^\s,;:]+")

_EMAIL_RE = re.compile(r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*"
                       r"\.[A-Za-z]{2,}\b")
# Telefone BR: exige DDD com formatação ou +55, ou celular de 11 dígitos (DDD + 9). Números
# soltos sem esse formato não são telefone.
_PHONE_RE = re.compile(
    r"(?<![\d+])(?<!\d[.,/-])(?:"
    r"\+55\s?\(?[1-9]{2}\)?\s?9?\d{4}[-\s]?\d{4}"
    r"|\(\s?[1-9]{2}\s?\)\s?9?\d{4}[-\s]?\d{4}"
    r"|[1-9]{2}\s9?\d{4}[-\s]\d{4}"
    r"|[1-9]{2}9\d{8}"
    r")(?!\d)(?![.,/-]\d)")
# CPF formatado é CPF pela forma; 11 dígitos soltos só se os dígitos verificadores baterem.
_CPF_FMT_RE = re.compile(r"(?<![\d.])\d{3}\.\d{3}\.\d{3}-\d{2}(?![\d-])")
# Pontuação normal depois do número ("..., monte") não impede; separador + dígito (decimal,
# data, faixa) sim.
_CPF_RAW_RE = re.compile(r"(?<!\d)(?<!\d[.,/-])\d{11}(?!\d)(?![.,/-]\d)")
# Segredos: exigem FORMA de credencial ("tokenização", "o token expira" não casam).
_SECRET_RES = (
    re.compile(r"(?i)(?<![A-Za-z0-9])(?:api[_-]?key|access[_-]?key|secret[_-]?key|client[_-]?secret"
               r"|auth[_-]?token|access[_-]?token|refresh[_-]?token|token|password|passwd|senha"
               r"|authorization)[\"']?\s*[:=]\s*[\"']?\S+"),
    re.compile(r"(?i)\bbearer\s+(?=[A-Za-z0-9._~+/-]*\d)[A-Za-z0-9._~+/-]{12,}"),
    re.compile(r"(?<![\w-])(?:sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}"
               r"|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|xox[abprs]-[A-Za-z0-9-]{10,}"
               r"|AIza[0-9A-Za-z_-]{35})"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)


# Nome de arquivo de documento, planilha, apresentação, imagem ou pacote — os tipos de anexo e os
# vizinhos óbvios. Só entra no contrato de payload do `openai_general`; o resto da barreira não muda.
_FILENAME_RE = re.compile(
    r"(?i)(?<![\w.-])[\w][\w .()-]{0,120}\.(?:pdf|docx?|xlsx?|csv|tsv|txt|md|pptx?|odt|ods|odp"
    r"|rtf|json|xml|png|jpe?g|gif|heic|webp|zip)(?![\w-])")

# Limites do histórico da cloud (DEC-081, seção 6), aplicados DEPOIS da barreira.
HIST_MAX_ITEM_CHARS = 1500
HIST_MAX_PARES = 4
HIST_MAX_TOTAL_CHARS = 6000

# O que o contrato de payload do openai_general nunca deixa sair, nem com opt-in: tudo o que é
# restricted, caminhos locais e nomes de arquivo (DEC-080, seção 4).
PROIBIDOS_PAYLOAD = frozenset({F_CPF, F_SECRET, F_KNOWN_SECRET, F_PROOF, F_PATH, F_FILENAME})
_OPT_IN_KINDS = frozenset({"turn_user", "turn_assistant", "mode"})


def _cpf_valido(digitos: str) -> bool:
    if len(digitos) != 11 or len(set(digitos)) == 1:
        return False
    for n in (9, 10):
        soma = sum(int(d) * (n + 1 - i) for i, d in enumerate(digitos[:n]))
        if (soma * 10 % 11) % 10 != int(digitos[n]):
            return False
    return True


def detect(text: str, known_secrets: Iterable[str] = ()) -> frozenset:
    """Tipos de dado sensível presentes em `text`. Nunca devolve o valor encontrado."""
    found = set()
    if _PROOF_RE.search(text):
        found.add(F_PROOF)
    if any(r.search(text) for r in _SECRET_RES):
        found.add(F_SECRET)
    if any(s in text for s in known_secrets):
        found.add(F_KNOWN_SECRET)
    if _CPF_FMT_RE.search(text) or any(_cpf_valido(m.group()) for m in _CPF_RAW_RE.finditer(text)):
        found.add(F_CPF)
    if _EMAIL_RE.search(text):
        found.add(F_EMAIL)
    if _PHONE_RE.search(text):
        found.add(F_PHONE)
    if _PATH_RE.search(text):
        found.add(F_PATH)
    return frozenset(found)


def detect_payload(text: str, known_secrets: Iterable[str] = ()) -> frozenset:
    """`detect` + nome de arquivo: os achados que decidem o payload do openai_general."""
    found = set(detect(text, known_secrets))
    if _FILENAME_RE.search(text):
        found.add(F_FILENAME)
    return frozenset(found)


def opt_in_openai(request: BrainRequest) -> bool:
    """O pedido carrega o opt-in explícito do OpenAI General (`@openai` nesta mensagem)."""
    return (request.opt_in is True and request.allow_cloud is True
            and request.provider == PROVIDER_OPENAI_SUBSCRIPTION
            and request.profile == PROFILE_OPENAI_GENERAL)


def redact(text: str) -> str:
    """Mascara dados pessoais que podem sair após minimização. Segredos não são mascarados
    aqui: quem os contém é restricted e nunca gera payload."""
    t = _CPF_FMT_RE.sub("[CPF]", text)
    t = _CPF_RAW_RE.sub(lambda m: "[CPF]" if _cpf_valido(m.group()) else m.group(), t)
    t = _EMAIL_RE.sub("[EMAIL]", t)
    t = _PHONE_RE.sub("[TELEFONE]", t)
    return _PATH_RE.sub("[CAMINHO_LOCAL]", t)


def _level(*levels) -> str:
    return max((lv for lv in levels if lv), key=SENSITIVITIES.index, default=PUBLIC)


def _from_findings(findings) -> str:
    if findings & _RESTRICTED_FINDINGS:
        return RESTRICTED
    return PERSONAL if findings & _PERSONAL_FINDINGS else PUBLIC


@dataclass(frozen=True)
class PrivacyAssessment:
    """Decisão da barreira. `cloud_task`/`cloud_context` são o que PODERIA sair — nunca são
    registrados em observação/diagnostics; só existem para um provider futuro."""

    sensitivity: str
    cloud_eligible: bool
    reason: str
    findings: Tuple[str, ...]
    items_received: int
    items_dropped: int
    texts_redacted: int
    cloud_task: Optional[str] = None
    cloud_context: Tuple[Tuple[str, str], ...] = ()

    @classmethod
    def blocked(cls, reason: str, items: int, findings=()) -> "PrivacyAssessment":
        return cls(sensitivity=RESTRICTED, cloud_eligible=False, reason=reason,
                   findings=tuple(sorted(findings)), items_received=items,
                   items_dropped=items, texts_redacted=0)


def assess(request: BrainRequest, known_secrets: Iterable[str] = ()) -> PrivacyAssessment:
    if request.task_origin != TASK_ORIGIN_USER:
        return PrivacyAssessment.blocked(REASON_OPAQUE, len(request.context))
    if request.privacy_state != PRIVACY_STANDARD:
        return PrivacyAssessment.blocked(REASON_LOCAL_PROTECTED, len(request.context))
    secrets = tuple(s for s in known_secrets
                    if isinstance(s, str) and len(s) >= _MIN_KNOWN_SECRET_CHARS)
    if opt_in_openai(request):
        return _assess_opt_in(request, secrets)
    if request.provider == PROVIDER_OPENAI_SUBSCRIPTION:
        return PrivacyAssessment.blocked(REASON_OPT_IN_REQUIRED, len(request.context))
    task_findings = detect(request.task, secrets)
    findings = set(task_findings)
    levels = [_from_findings(task_findings)]
    if request.caller in RESTRICTED_CALLERS:
        findings.add(F_ORIGIN)
        levels.append(RESTRICTED)
    for item in request.context:
        base = KIND_SENSITIVITY.get(item.kind)
        if base is None:
            findings.add(F_UNKNOWN)
            levels.append(RESTRICTED)
            continue
        if base == RESTRICTED:
            findings.add(F_ORIGIN)
        if item.sensitivity == RESTRICTED:
            findings.add(F_DECLARED)
        item_findings = detect(item.text, secrets)
        findings |= item_findings
        levels.append(_level(base, item.sensitivity, _from_findings(item_findings)))
    sensitivity = _level(*levels)
    if sensitivity == RESTRICTED:
        reason = next(f for f in _RESTRICTED_PRIORITY if f in findings)
        return PrivacyAssessment.blocked(reason, len(request.context), findings)
    return _minimized(request, sensitivity, findings)


def _assess_opt_in(request: BrainRequest, secrets) -> PrivacyAssessment:
    """M1D.1 (DEC-080/DEC-081) — `personal` + `@openai` explícito: sai SÓ o payload que o
    assembler de histórico produz (pedido atual, pares elegíveis e modo), verificado de novo aqui
    sobre o texto inteiro. Restricted, caminho ou nome de arquivo bloqueiam o pedido inteiro; item
    de outro tipo (MKB, documento, web, turno cru) também. Nada é redigido nem recortado aqui: o
    que sai é exatamente o que entrou."""
    n = len(request.context)
    if request.caller in RESTRICTED_CALLERS:
        return PrivacyAssessment.blocked(F_ORIGIN, n, {F_ORIGIN})
    findings = set(detect_payload(request.task, secrets))
    turnos = total = 0
    for item in request.context:
        if item.kind not in _OPT_IN_KINDS:
            return PrivacyAssessment.blocked(REASON_OPT_IN_KIND, n, findings | {F_UNKNOWN})
        if item.sensitivity == RESTRICTED:
            return PrivacyAssessment.blocked(F_DECLARED, n, findings | {F_DECLARED})
        findings |= detect_payload(item.text, secrets)
        if item.kind != "mode":
            turnos += 1
            total += len(item.text)
            if len(item.text) > HIST_MAX_ITEM_CHARS:
                return PrivacyAssessment.blocked(REASON_OPT_IN_BUDGET, n, findings)
    if turnos > 2 * HIST_MAX_PARES or total > HIST_MAX_TOTAL_CHARS:
        return PrivacyAssessment.blocked(REASON_OPT_IN_BUDGET, n, findings)
    proibidos = findings & PROIBIDOS_PAYLOAD
    if proibidos:
        motivo = next((f for f in _RESTRICTED_PRIORITY if f in proibidos), sorted(proibidos)[0])
        return PrivacyAssessment.blocked(motivo, n, findings)
    sensitivity = PERSONAL if (turnos or findings & _PERSONAL_FINDINGS) else PUBLIC
    return PrivacyAssessment(
        sensitivity=sensitivity, cloud_eligible=True, reason=REASON_OPT_IN,
        findings=tuple(sorted(findings)), items_received=n, items_dropped=0, texts_redacted=0,
        cloud_task=request.task,
        cloud_context=tuple((item.kind, item.text) for item in request.context))


def _minimized(request, sensitivity, findings) -> PrivacyAssessment:
    """Payload candidato: só (kind, texto) — sem metadados —, últimos turnos, trechos curtos,
    orçamento total, dados pessoais mascarados. Itens fora do recorte são descartados."""
    redacted = 0
    task = redact(request.task)
    redacted += task != request.task
    turns = [i for i, item in enumerate(request.context) if item.kind == "turn"]
    keep_turns = set(turns[-MAX_CLOUD_TURNS:])
    payload, dropped, total = [], 0, 0
    for i, item in enumerate(request.context):
        if item.kind == "turn" and i not in keep_turns:
            dropped += 1
            continue
        text = redact(item.text)
        if len(text) > MAX_CLOUD_ITEM_CHARS:
            text = text[:MAX_CLOUD_ITEM_CHARS - 1].rstrip() + "…"
        if total + len(text) > MAX_CLOUD_TOTAL_CHARS:
            dropped += 1
            continue
        redacted += text != item.text
        total += len(text)
        payload.append((item.kind, text))
    eligible = sensitivity == PUBLIC
    return PrivacyAssessment(
        sensitivity=sensitivity, cloud_eligible=eligible,
        reason=REASON_ELIGIBLE if eligible else REASON_PERSONAL,
        findings=tuple(sorted(findings)), items_received=len(request.context),
        items_dropped=dropped, texts_redacted=redacted, cloud_task=task,
        cloud_context=tuple(payload))
