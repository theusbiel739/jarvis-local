"""Contrato do Morning Briefing read-only (Sprint 2.0 — Contract Gate; DEC-052).

Só tipos imutáveis e validação, sem I/O. Um briefing é uma sequência de SEÇÕES; cada seção vem de
no máximo UMA fonte somente leitura e diz, com origem e horário, se a fonte trouxe itens (`ok`),
respondeu sem nada (`empty`), não pôde ser consultada (`unavailable`) ou falhou (`error`). Item
só existe quando a fonte o devolveu: falha nunca vira item, e ausência de dados nunca vira erro.
A mensagem de cada seção é derivada do estado (texto fixo): nada que a fonte escreva, nem texto
de exceção, chega a ela.

Sem autoridade: nenhum campo carrega ApprovalProof, Solicitação, segredo, tool, callback ou objeto
operacional. Uma fonte expõe só `section`, `origin` e `fetch(query)` e recebe só a consulta
imutável (`check_read_only_source` recusa qualquer outro membro público e nomes de escrita/envio).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Optional, Protocol, Tuple

# Seções canônicas (ordem = ordem padrão de exibição).
SECTION_AGENDA = "agenda"
SECTION_EMAILS = "emails_relevantes"
SECTION_WEATHER = "clima"
SECTION_NEWS = "noticias"
SECTION_TASKS = "tarefas_pendencias"
SECTION_MKB = "mkb"
SECTIONS = (SECTION_AGENDA, SECTION_EMAILS, SECTION_WEATHER, SECTION_NEWS, SECTION_TASKS,
            SECTION_MKB)

# Estado de uma seção.
STATUS_OK = "ok"                    # a fonte respondeu com ao menos um item
STATUS_EMPTY = "empty"              # a fonte respondeu: não há nada (não é falha)
STATUS_UNAVAILABLE = "unavailable"  # não foi possível consultar (não configurada, desligada...)
STATUS_ERROR = "error"              # a consulta foi tentada e falhou
SECTION_STATUSES = (STATUS_OK, STATUS_EMPTY, STATUS_UNAVAILABLE, STATUS_ERROR)

# Códigos curtos (sem conteúdo).
CODE_NOT_CONFIGURED = "not_configured"          # nenhuma fonte registrada para a seção
CODE_SOURCE_UNAVAILABLE = "source_unavailable"  # a fonte declarou que não pode responder agora
CODE_AUTH_REQUIRED = "auth_required"            # autorização ausente, expirada ou revogada (2.3A)
CODE_TIMEOUT = "timeout"                        # prazo da fonte ou do engine esgotado
CODE_SOURCE_ERROR = "source_error"              # exceção da fonte (mensagem nunca exposta)
CODE_INVALID_OUTPUT = "invalid_output"          # a fonte devolveu algo fora deste contrato
UNAVAILABLE_CODES = (CODE_NOT_CONFIGURED, CODE_SOURCE_UNAVAILABLE, CODE_AUTH_REQUIRED)
ERROR_CODES = (CODE_TIMEOUT, CODE_SOURCE_ERROR, CODE_INVALID_OUTPUT)

# Estado agregado da execução.
RUN_COMPLETE = "complete"        # toda seção ok/empty, nenhuma parcial
RUN_PARTIAL = "partial"          # ao menos uma seção lida e ao menos uma degradada
RUN_UNAVAILABLE = "unavailable"  # nenhuma seção pôde ser lida

# Briefing é curto: tetos por item e por seção.
MAX_ITEMS = 20
DEFAULT_MAX_ITEMS = 10
MAX_TITLE_CHARS = 200
MAX_DETAIL_CHARS = 500
MAX_REF_CHARS = 200
DEFAULT_SOURCE_TIMEOUT_S = 5.0
MAX_SOURCE_TIMEOUT_S = 30.0

# Origem é identificador, não texto livre: sem "@", "/" ou espaço, não carrega e-mail nem caminho.
_ORIGIN_RE = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,63}$")
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")

# Fonte é somente leitura: o único método público é `fetch`; e nenhum membro, nem privado, pode ter
# nome de escrita, criação, exclusão ou envio (barreira contra mutação acidental).
READ_ONLY_MEMBERS = frozenset({"section", "origin", "fetch"})
MUTATION_WORDS = frozenset({
    "write", "create", "delete", "remove", "update", "insert", "save", "send", "post", "put",
    "patch", "upload", "reply", "forward", "archive", "trash", "move", "mark", "modify", "edit",
    "set", "add", "drop", "publish", "schedule", "accept", "decline", "cancel", "purge",
    "commit", "push",
    "escrever", "criar", "apagar", "excluir", "deletar", "remover", "gravar", "salvar",
    "atualizar", "alterar", "editar", "inserir", "enviar", "responder", "encaminhar",
    "arquivar", "agendar", "mover", "marcar", "publicar", "cancelar", "aceitar", "recusar",
})
_CAMEL_RE = re.compile(r"([a-z0-9])([A-Z])")   # sendEmail → send_Email

_MESSAGES = {
    (STATUS_EMPTY, None): "Nenhum item nesta seção.",
    (STATUS_UNAVAILABLE, CODE_NOT_CONFIGURED): "Fonte não configurada.",
    (STATUS_UNAVAILABLE, CODE_SOURCE_UNAVAILABLE): "Fonte indisponível no momento.",
    (STATUS_UNAVAILABLE, CODE_AUTH_REQUIRED): "Autorização necessária: reconecte a fonte.",
    (STATUS_ERROR, CODE_TIMEOUT): "A fonte não respondeu a tempo.",
    (STATUS_ERROR, CODE_SOURCE_ERROR): "Falha ao consultar a fonte.",
    (STATUS_ERROR, CODE_INVALID_OUTPUT): "A fonte devolveu dados fora do contrato.",
}
_MESSAGE_PARTIAL = "Dados parciais: parte da fonte não respondeu."
_MESSAGE_TRUNCATED = "Mostrando só os primeiros itens."


class BriefingContractError(ValueError):
    """Violação do contrato do briefing (construção inválida ou fonte com escrita)."""


class BriefingSourceUnavailable(Exception):
    """A fonte não pode ser consultada agora (desligada, sem conexão, sem autorização).
    Vira `unavailable`; a mensagem da exceção nunca é exposta."""


class BriefingSourceAuthRequired(BriefingSourceUnavailable):
    """A fonte exige autorização do usuário (token ausente, expirado ou revogado). Vira
    `unavailable/auth_required`; nada é tentado de novo sem ação humana."""


class BriefingSourceTimeout(Exception):
    """A fonte esgotou o próprio prazo. Vira `error`/`timeout`; a mensagem nunca é exposta."""


def _aware(value) -> bool:
    return isinstance(value, datetime) and value.utcoffset() is not None


def _short_text(value, limit: int, campo: str, required: bool) -> None:
    if value is None and not required:
        return
    if not isinstance(value, str) or not value.strip():
        raise BriefingContractError("%s deve ser texto não vazio" % campo)
    if len(value) > limit:
        raise BriefingContractError("%s excede %d caracteres" % (campo, limit))


@dataclass(frozen=True)
class BriefingItem:
    """Um fato devolvido pela fonte. `at` = horário do item (evento, recebimento, prazo), com
    fuso; `ref` = id opaco do item na fonte, para rastreá-lo até a origem."""

    title: str
    detail: Optional[str] = None
    at: Optional[datetime] = None
    ref: Optional[str] = None

    def __post_init__(self) -> None:
        _short_text(self.title, MAX_TITLE_CHARS, "title", True)
        _short_text(self.detail, MAX_DETAIL_CHARS, "detail", False)
        _short_text(self.ref, MAX_REF_CHARS, "ref", False)
        if self.at is not None and not _aware(self.at):
            raise BriefingContractError("at deve ser datetime com fuso")


@dataclass(frozen=True)
class BriefingQuery:
    """Tudo o que uma fonte recebe: nenhum store, gateway, credencial ou objeto operacional."""

    section: str
    day: date
    max_items: int


@dataclass(frozen=True)
class BriefingSourceData:
    """Resposta de uma fonte. `as_of` = quando a FONTE diz que os dados valem (ex.: última
    sincronização); None = desconhecido, e o engine não o inventa. `partial` = parte da fonte não
    respondeu; exige ao menos um item (sem item, a fonte deve levantar exceção)."""

    items: Tuple[BriefingItem, ...] = ()
    as_of: Optional[datetime] = None
    partial: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.items, tuple) or not all(
                isinstance(i, BriefingItem) for i in self.items):
            raise BriefingContractError("items deve ser tupla de BriefingItem")
        if self.as_of is not None and not _aware(self.as_of):
            raise BriefingContractError("as_of deve ser datetime com fuso")
        if not isinstance(self.partial, bool):
            raise BriefingContractError("partial deve ser booleano")
        if self.partial and not self.items:
            raise BriefingContractError("partial exige ao menos um item")


class BriefingSource(Protocol):
    """Fonte somente leitura de UMA seção. Não tem e não pode ganhar escrita, criação,
    exclusão ou envio (`check_read_only_source`)."""

    section: str
    origin: str

    def fetch(self, query: BriefingQuery) -> BriefingSourceData: ...


def check_read_only_source(source) -> None:
    """Recusa (BriefingContractError) fonte com membro público além de section/origin/fetch,
    membro com nome de escrita/envio, `fetch` ausente, seção desconhecida ou origem inválida."""
    nomes = [n for n in dir(source) if not (n.startswith("__") and n.endswith("__"))]
    extras = sorted({n for n in nomes if not n.startswith("_")} - READ_ONLY_MEMBERS)
    if extras:
        raise BriefingContractError("fonte de briefing só expõe section, origin e fetch: %s"
                                    % ", ".join(extras))
    escrita = sorted(n for n in nomes if set(
        _CAMEL_RE.sub(r"\1_\2", n).lower().strip("_").split("_")) & MUTATION_WORDS)
    if escrita:
        raise BriefingContractError("fonte de briefing é somente leitura: %s" % ", ".join(escrita))
    if not callable(getattr(source, "fetch", None)):
        raise BriefingContractError("fonte de briefing precisa de fetch(query)")
    if getattr(source, "section", None) not in SECTIONS:
        raise BriefingContractError("seção desconhecida: %r" % (getattr(source, "section", None),))
    origin = getattr(source, "origin", None)
    if not isinstance(origin, str) or not _ORIGIN_RE.match(origin):
        raise BriefingContractError("origin inválida: %r" % (origin,))


@dataclass(frozen=True)
class BriefingRequest:
    """Pedido manual de briefing. Sem scheduler: quem chama decide quando."""

    sections: Tuple[str, ...] = SECTIONS
    request_id: Optional[str] = None
    day: Optional[date] = None
    max_items: int = DEFAULT_MAX_ITEMS
    source_timeout_s: float = DEFAULT_SOURCE_TIMEOUT_S

    def __post_init__(self) -> None:
        if not isinstance(self.sections, tuple) or not self.sections:
            raise BriefingContractError("sections deve ser tupla não vazia")
        if any(s not in SECTIONS for s in self.sections):
            raise BriefingContractError("seção desconhecida em %r" % (self.sections,))
        if len(set(self.sections)) != len(self.sections):
            raise BriefingContractError("seção repetida em %r" % (self.sections,))
        if self.request_id is not None and (
                not isinstance(self.request_id, str) or not _REQUEST_ID_RE.match(self.request_id)):
            raise BriefingContractError("request_id inválido")
        if self.day is not None and (not isinstance(self.day, date)
                                     or isinstance(self.day, datetime)):
            raise BriefingContractError("day deve ser date")
        if (isinstance(self.max_items, bool) or not isinstance(self.max_items, int)
                or not 1 <= self.max_items <= MAX_ITEMS):
            raise BriefingContractError("max_items deve estar entre 1 e %d" % MAX_ITEMS)
        if (isinstance(self.source_timeout_s, bool)
                or not isinstance(self.source_timeout_s, (int, float))
                or not 0 < self.source_timeout_s <= MAX_SOURCE_TIMEOUT_S):
            raise BriefingContractError("source_timeout_s deve estar em (0, %s]"
                                        % MAX_SOURCE_TIMEOUT_S)


@dataclass(frozen=True)
class BriefingSection:
    """Uma seção do briefing com origem, horários e estado coerentes entre si."""

    section: str
    status: str
    origin: Optional[str]                 # None só quando não há fonte (`not_configured`)
    fetched_at: datetime                  # quando o Jarvis consultou (ou constatou a ausência)
    as_of: Optional[datetime] = None      # validade declarada pela fonte; só em ok/empty
    items: Tuple[BriefingItem, ...] = ()
    error_code: Optional[str] = None
    partial: bool = False
    truncated: bool = False
    duration_ms: Optional[float] = None   # None quando nenhuma fonte foi chamada

    def __post_init__(self) -> None:
        if self.section not in SECTIONS:
            raise BriefingContractError("seção desconhecida: %r" % (self.section,))
        if self.status not in SECTION_STATUSES:
            raise BriefingContractError("status inválido: %r" % (self.status,))
        if not isinstance(self.items, tuple) or not all(
                isinstance(i, BriefingItem) for i in self.items):
            raise BriefingContractError("items deve ser tupla de BriefingItem")
        if len(self.items) > MAX_ITEMS:
            raise BriefingContractError("items excede %d" % MAX_ITEMS)
        lida = self.status in (STATUS_OK, STATUS_EMPTY)
        if (self.status == STATUS_OK) != bool(self.items):
            raise BriefingContractError("ok exige itens; empty, unavailable e error não têm itens")
        validos = {STATUS_UNAVAILABLE: UNAVAILABLE_CODES, STATUS_ERROR: ERROR_CODES}
        if lida and self.error_code is not None:
            raise BriefingContractError("%s não tem error_code" % self.status)
        if not lida and self.error_code not in validos[self.status]:
            raise BriefingContractError("error_code inválido para %s: %r"
                                        % (self.status, self.error_code))
        if self.origin is None:
            if self.error_code != CODE_NOT_CONFIGURED:
                raise BriefingContractError("origin é obrigatória quando há fonte")
        elif not isinstance(self.origin, str) or not _ORIGIN_RE.match(self.origin):
            raise BriefingContractError("origin inválida: %r" % (self.origin,))
        if not _aware(self.fetched_at):
            raise BriefingContractError("fetched_at deve ser datetime com fuso")
        if self.as_of is not None and (not lida or not _aware(self.as_of)):
            raise BriefingContractError("as_of só em ok/empty e com fuso")
        for flag in ("partial", "truncated"):
            valor = getattr(self, flag)
            if not isinstance(valor, bool) or (valor and self.status != STATUS_OK):
                raise BriefingContractError("%s só vale em ok" % flag)
        if self.duration_ms is not None and (
                isinstance(self.duration_ms, bool)
                or not isinstance(self.duration_ms, (int, float)) or self.duration_ms < 0):
            raise BriefingContractError("duration_ms deve ser número não negativo")

    @property
    def degraded(self) -> bool:
        return self.status in (STATUS_UNAVAILABLE, STATUS_ERROR) or self.partial

    @property
    def message(self) -> Optional[str]:
        """Mensagem segura e fixa, derivada do estado (nunca texto da fonte ou da exceção)."""
        if self.status != STATUS_OK:
            return _MESSAGES[(self.status, self.error_code)]
        partes = [m for flag, m in ((self.partial, _MESSAGE_PARTIAL),
                                    (self.truncated, _MESSAGE_TRUNCATED)) if flag]
        return " ".join(partes) or None


@dataclass(frozen=True)
class BriefingResult:
    """Briefing estruturado de uma execução manual."""

    request_id: str
    day: date
    started_at: datetime
    finished_at: datetime
    duration_ms: float
    sections: Tuple[BriefingSection, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.request_id, str) or not _REQUEST_ID_RE.match(self.request_id):
            raise BriefingContractError("request_id inválido")
        if not isinstance(self.sections, tuple) or not self.sections or not all(
                isinstance(s, BriefingSection) for s in self.sections):
            raise BriefingContractError("sections deve ser tupla não vazia de BriefingSection")
        nomes = [s.section for s in self.sections]
        if len(set(nomes)) != len(nomes):
            raise BriefingContractError("seção repetida no resultado")
        if not _aware(self.started_at) or not _aware(self.finished_at):
            raise BriefingContractError("started_at/finished_at devem ter fuso")

    @property
    def overall(self) -> str:
        lidas = [s for s in self.sections if s.status in (STATUS_OK, STATUS_EMPTY)]
        if not lidas:
            return RUN_UNAVAILABLE
        return RUN_PARTIAL if any(s.degraded for s in self.sections) else RUN_COMPLETE

    def to_diagnostics(self) -> dict:
        """Metadados da execução para diagnóstico/histórico operacional: estados, códigos,
        origens, horários, durações e CONTAGENS. Nunca título, detalhe ou ref de item."""
        return {
            "request_id": self.request_id,
            "day": self.day.isoformat(),
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat(),
            "duration_ms": self.duration_ms,
            "overall": self.overall,
            "degraded_sections": [s.section for s in self.sections if s.degraded],
            # Sprint 2.0: o briefing não chama modelo (os módulos nem importam o Brain Gateway).
            "cloud_used": False,
            "model_calls": 0,
            "sections": [{
                "section": s.section, "status": s.status, "error_code": s.error_code,
                "origin": s.origin, "fetched_at": s.fetched_at.isoformat(),
                "as_of": s.as_of.isoformat() if s.as_of else None,
                "duration_ms": s.duration_ms, "items": len(s.items),
                "partial": s.partial, "truncated": s.truncated,
            } for s in self.sections],
        }
