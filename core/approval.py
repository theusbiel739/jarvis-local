"""Human Approval Gate (Sprint 2.2).

Transforma a sinalização `necessidade_aprovacao` do Core em um fluxo
conversacional real de confirmação humana.

Regras de segurança (PRINCIPLES.md 3, 6, 12 e DEC-006):
- toda aprovação é vinculada ao `id` da Solicitação;
- uma decisão é registrada UMA vez e não pode ser reutilizada;
- entrada ambígua NUNCA é interpretada como aprovação;
- recusa (ou ausência de decisão) bloqueia o fluxo;
- nada é executado aqui — não há n8n, especialistas ou ações externas.

Componentes trocáveis: `ApprovalGate` (armazenamento/estado) e
`ApprovalParser` (interpretação da resposta do usuário).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional
import unicodedata

from .contract import Solicitacao

# Status explícito da aprovação (fonte de verdade semântica da decisão).
PENDENTE = "pendente"
APROVADA = "aprovada"
RECUSADA = "recusada"


@dataclass
class RegistroAprovacao:
    """Registro de aprovação vinculado a uma Solicitação específica."""

    solicitacao: Solicitacao          # guarda a Solicitação original (linkagem pelo id)
    status: str = PENDENTE
    motivos: list = field(default_factory=list)

    @property
    def solicitacao_id(self) -> str:
        return self.solicitacao.id

    @property
    def decidido(self) -> bool:
        return self.status != PENDENTE

    def to_dict(self) -> dict:
        return {
            "solicitacao_id": self.solicitacao_id,
            "status": self.status,
            "motivos": self.motivos,
        }


class ApprovalGate:
    """Armazena e resolve pendências de aprovação por `id` de Solicitação."""

    def __init__(self) -> None:
        self._registros: dict[str, RegistroAprovacao] = {}

    def criar_pendencia(self, solicitacao: Solicitacao, motivos: Optional[list] = None) -> RegistroAprovacao:
        if solicitacao.id in self._registros:
            raise ValueError(f"já existe aprovação registrada para o id {solicitacao.id}")
        reg = RegistroAprovacao(solicitacao=solicitacao, status=PENDENTE, motivos=list(motivos or []))
        self._registros[solicitacao.id] = reg
        return reg

    def registrar_decisao(self, solicitacao_id: str, aprovado: bool) -> RegistroAprovacao:
        reg = self._registros.get(solicitacao_id)
        if reg is None:
            raise KeyError(f"nenhuma pendência de aprovação para o id {solicitacao_id}")
        if reg.decidido:
            # Impede reutilização/redecisão de uma aprovação já resolvida.
            raise ValueError(
                f"aprovação do id {solicitacao_id} já foi decidida ({reg.status}); não é reutilizável"
            )
        reg.status = APROVADA if aprovado else RECUSADA
        return reg

    def registro(self, solicitacao_id: str) -> Optional[RegistroAprovacao]:
        return self._registros.get(solicitacao_id)

    def status(self, solicitacao_id: str) -> Optional[str]:
        reg = self._registros.get(solicitacao_id)
        return reg.status if reg else None

    def esta_aprovada(self, solicitacao_id: str) -> bool:
        reg = self._registros.get(solicitacao_id)
        return bool(reg and reg.status == APROVADA)


def _normalizar(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto.lower().strip())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


class ApprovalParser:
    """Interpreta a resposta do usuário como 'sim', 'nao' ou 'ambiguo'.

    Segurança: só retorna 'sim' com afirmação clara e sem sinal de negação.
    Qualquer incerteza vira 'ambiguo' (nunca aprovação).
    """

    _SIM = {"sim", "aprovo", "aprovar", "aprovado", "aprova", "confirmo",
            "confirmar", "confirmado", "ok", "autorizo", "autorizar", "concordo", "pode"}
    _NAO = {"nao", "recuso", "recusar", "recusado", "recusa", "negar", "negado",
            "nega", "cancela", "cancelar", "cancelado", "para", "abortar"}
    _AMBIGUO = ("nao sei", "sei la", "talvez", "depende", "pode ser",
                "acho que", "nao tenho certeza", "em duvida")

    def interpretar(self, texto: str) -> str:
        norm = _normalizar(texto)
        if not norm:
            return "ambiguo"
        # Frases de incerteza têm prioridade (ex.: "não sei" contém "nao").
        if any(frase in norm for frase in self._AMBIGUO):
            return "ambiguo"
        tokens = set(norm.split())
        sim = bool(tokens & self._SIM)
        nao = bool(tokens & self._NAO)
        if sim and not nao:
            return "sim"
        if nao and not sim:
            return "nao"
        return "ambiguo"  # contradição (sim e não) ou nenhum sinal claro
