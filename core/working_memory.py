"""Working Memory — memória temporária de conversa (Sprint 3.1).

Somente em RAM. Guarda o contexto vivo de uma sessão do Jarvis:
última solicitação, última resposta, solicitação pendente (Approval Gate)
e os últimos 5 turnos. Não persiste nada.

Fora de escopo (não implementado aqui): banco de dados, arquivos, MKB,
histórico permanente, embeddings, busca semântica, cache complexo.
"""
from __future__ import annotations

from collections import deque
from typing import Optional


class WorkingMemory:
    def __init__(self, max_turnos: int = 5) -> None:
        self._turnos = deque(maxlen=max_turnos)  # limita automaticamente
        self.ultima_solicitacao = None
        self.ultima_resposta = None
        self.solicitacao_pendente = None  # Solicitação aguardando aprovação (ou None)
        self.clarificacao = None          # {"consulta": str, "opcoes": [str]} ou None
        self.autorizacao_pendente = None  # nome do projeto Developer aguardando CAMINHO (ou None)
        self.mutacao_pendente = None      # Fase 3.2: operação mutável aguardando aprovação (ou None)
        self.debug_sessao = None          # Developer 9: DebugSession da conversa (ou None)
        # M1D.4 — domínio ativo da conversa (study/research/career/job_hunter): o do último turno
        # de especialista. Só RAM, como o resto: não é persistido nem passa entre conversas.
        self.dominio_ativo = None

    # -- turnos -----------------------------------------------------------
    def registrar_turno(self, interacao) -> None:
        self.ultima_solicitacao = interacao.solicitacao
        self.ultima_resposta = interacao.resposta
        self._turnos.append(interacao)

    @property
    def turnos(self) -> list:
        return list(self._turnos)

    @property
    def max_turnos(self) -> int:
        return self._turnos.maxlen

    # -- pendência de aprovação ------------------------------------------
    def definir_pendente(self, solicitacao) -> None:
        self.solicitacao_pendente = solicitacao

    def limpar_pendente(self) -> None:
        self.solicitacao_pendente = None

    def tem_pendencia(self) -> bool:
        return self.solicitacao_pendente is not None

    # -- clarificação pendente (referência ambígua numa pesquisa) --------
    def definir_clarificacao(self, consulta: str, opcoes) -> None:
        self.clarificacao = {"consulta": consulta, "opcoes": list(opcoes)}

    def limpar_clarificacao(self) -> None:
        self.clarificacao = None

    def tem_clarificacao(self) -> bool:
        return bool(self.clarificacao)

    # -- autorização Developer aguardando caminho (Fase 5.1) --------------
    def definir_autorizacao_pendente(self, nome: str) -> None:
        self.autorizacao_pendente = nome

    def limpar_autorizacao_pendente(self) -> None:
        self.autorizacao_pendente = None

    def tem_autorizacao_pendente(self) -> bool:
        return bool(self.autorizacao_pendente)

    # -- mutação Developer aguardando aprovação (Fase 3.2) ----------------
    def definir_mutacao_pendente(self, pend) -> None:
        self.mutacao_pendente = pend

    def limpar_mutacao_pendente(self) -> None:
        self.mutacao_pendente = None

    def tem_mutacao_pendente(self) -> bool:
        return self.mutacao_pendente is not None

    # -- sessão de depuração Developer (Developer 9) ---------------------------
    # Só RAM, como o restante desta memória: após reinício a sessão NÃO é retomada (fail-closed).
    def definir_debug_sessao(self, sessao) -> None:
        self.debug_sessao = sessao

    def limpar_debug_sessao(self) -> None:
        self.debug_sessao = None

    # -- inspeção ---------------------------------------------------------
    def snapshot(self) -> dict:
        return {
            "ultima_solicitacao": self.ultima_solicitacao.to_dict() if self.ultima_solicitacao else None,
            "ultima_resposta": self.ultima_resposta.to_dict() if self.ultima_resposta else None,
            "pendencia": self.solicitacao_pendente.id if self.solicitacao_pendente else None,
            "qtde_turnos": len(self._turnos),
        }
