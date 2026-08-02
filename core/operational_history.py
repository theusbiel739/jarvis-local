"""Operational History — histórico operacional em RAM (Sprint 3.2).

Registra apenas eventos importantes (aprovações, chamadas/erros do Ollama,
erro do Core). Separado da Working Memory: a WM cuida da conversa atual;
aqui ficam os eventos.

Fora de escopo (não implementado aqui): persistência em arquivo, banco de
dados, MKB, busca, filtros complexos, analytics.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
import time

# Tipos de evento.
APROVACAO_CRIADA = "aprovacao_criada"
APROVACAO_CONCEDIDA = "aprovacao_concedida"
APROVACAO_RECUSADA = "aprovacao_recusada"
OLLAMA_CHAMADA = "ollama_chamada"
OLLAMA_ERRO = "ollama_erro"
PDF_LIDO = "pdf_lido"
PDF_ERRO = "pdf_erro"
DOCUMENTO_LIDO = "documento_lido"
DOCUMENTO_ERRO = "documento_erro"
PESQUISA_WEB_INICIADA = "pesquisa_web_iniciada"
PESQUISA_WEB_CONCLUIDA = "pesquisa_web_concluida"
PESQUISA_WEB_ERRO = "pesquisa_web_erro"
CARREIRA_ANALISADA = "carreira_analisada"
CURRICULO_ANALISADO = "curriculo_analisado"
ENTREVISTA_GERADA = "entrevista_gerada"
VAGAS_PESQUISADAS = "vagas_pesquisadas"
VAGAS_ENCONTRADAS = "vagas_encontradas"
VAGAS_NAO_ENCONTRADAS = "vagas_nao_encontradas"
CANDIDATURA_ASSISTIDA_INICIADA = "candidatura_assistida_iniciada"
CANDIDATURA_ASSISTIDA_CONCLUIDA = "candidatura_assistida_concluida"
CANDIDATURA_ASSISTIDA_ERRO = "candidatura_assistida_erro"
CORE_ERRO = "core_erro"


@dataclass
class Evento:
    timestamp: float
    tipo: str
    solicitacao_id: Optional[str]
    modulo: Optional[str]
    descricao: str

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "tipo": self.tipo,
            "solicitacao_id": self.solicitacao_id,
            "modulo": self.modulo,
            "descricao": self.descricao,
        }


class OperationalHistory:
    def __init__(self, relogio=None) -> None:
        self._eventos: list = []
        # relógio injetável (facilita testes determinísticos).
        self._relogio = relogio or time.time

    def registrar(self, tipo: str, solicitacao_id: Optional[str] = None,
                  modulo: Optional[str] = None, descricao: str = "") -> Evento:
        ev = Evento(self._relogio(), tipo, solicitacao_id, modulo, descricao)
        self._eventos.append(ev)
        return ev

    @property
    def eventos(self) -> list:
        return list(self._eventos)

    def to_list(self) -> list:
        return [e.to_dict() for e in self._eventos]

    def __len__(self) -> int:
        return len(self._eventos)
