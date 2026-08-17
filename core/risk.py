"""Avaliação de risco e necessidade de aprovação.

Regras derivadas de CORE_CONTRACT.md ("Regras de aprovação") e DEC-006.
Componente TROCÁVEL: o Core depende apenas do protocolo `RiskAssessor`.
Nesta fase a heurística é por palavras-chave; pode evoluir sem tocar no Core.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Protocol
import unicodedata


@dataclass
class RiskResult:
    nivel_risco: str            # "baixo" | "medio" | "alto"
    necessidade_aprovacao: bool
    motivos: list = field(default_factory=list)


class RiskAssessor(Protocol):
    def avaliar(self, texto: str, modulo: Optional[str]) -> RiskResult: ...


def _normalizar(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


# Termo -> motivo, alinhado aos gatilhos de aprovação do contrato.
_ALTO_RISCO = {
    "enviar": "envia conteudo a terceiros",
    "mandar": "envia conteudo a terceiros",
    "publicar": "cria publicacao",
    "postar": "cria publicacao",
    "envie": "envia conteudo a terceiros",
    "candidatar": "cria candidatura",
    "candidate-se": "cria candidatura",
    "candidate se": "cria candidatura",
    # "aplicar" só no contexto de vaga (evita casar com "aplicar um conceito").
    "aplicar para": "envia candidatura para vaga",
    "aplicar a vaga": "envia candidatura para vaga",
    "aplicar na vaga": "envia candidatura para vaga",
    "aplicar pra vaga": "envia candidatura para vaga",
    # radical cobre submeter / submeta / submeto / submetido.
    "submet": "submete candidatura",
    "deletar": "remove dados",
    "apagar": "remove dados",
    "excluir": "remove dados",
    "remover": "remove dados",
    "comprar": "gera custo",
    "pagar": "gera custo",
    "assinar": "gera custo",
    "agendar": "cria compromisso externo",
    "atualizar a mkb": "altera conhecimento oficial",
    "alterar a mkb": "altera conhecimento oficial",
}

# Ações que produzem artefato/alteração local, porém reversível.
_MEDIO_RISCO = {
    "gerar": "produz artefato",
    "criar": "produz artefato",
    "modificar": "modifica dados locais",
    "editar": "modifica dados locais",
    "salvar": "grava dados locais",
}


class KeywordRiskAssessor:
    def avaliar(self, texto: str, modulo: Optional[str] = None) -> RiskResult:
        # Fonte única da regra de aprovação: core/policy.exige_aprovacao (Sprint 3). Antes o
        # MÉDIO não bloqueava; agora médio E alto exigem aprovação (critério de aceite 2).
        from .policy import exige_aprovacao
        norm = _normalizar(texto)

        motivos = [m for termo, m in _ALTO_RISCO.items() if termo in norm]
        if motivos:
            nivel = "alto"
        elif [m for termo, m in _MEDIO_RISCO.items() if termo in norm]:
            nivel, motivos = "medio", [m for termo, m in _MEDIO_RISCO.items() if termo in norm]
        else:
            nivel, motivos = "baixo", []
        return RiskResult(nivel, exige_aprovacao(nivel), sorted(set(motivos)))
