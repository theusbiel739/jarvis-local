"""Fontes reais e locais do Morning Briefing (Sprint 2.2 — DEC-054).

`LocalPendingSource` alimenta a seção `tarefas_pendencias` com as pendências que o Jarvis JÁ
registra localmente, pelas mesmas leituras que o Runtime já usa (sem query nova, sem tabela,
sem rede, sem modelo):
- aprovação aguardando decisão (`approvals` com status `pendente`);
- proposta de memória aguardando revisão (fila da Sprint 4, status efetivo `pendente`, ou seja,
  ainda não vencida);
- plano de estudo ativo → próxima etapa não concluída (`study_plans`).

Cada item leva só o mínimo: título curto e redigido, estado real (risco, confiança, etapas
concluídas), data real quando existe (recebimento da aprovação, vencimento da proposta) e uma
referência técnica (`approval:<id>`, `memory_proposal:<id>`, `study_plan:<id>#etapa-<n>`). Nada
de prazo, prioridade ou conclusão inventados; o conteúdo da proposta de memória nunca entra.

A fonte recebe só FUNÇÕES DE LEITURA, ligadas por `fonte_pendencias_local`; não guarda o store
nem a fila. MKB: nenhuma fonte nesta Sprint — a MKB é externa e não há estrutura de "relevante
para hoje", e o briefing não usa heurística nem busca ampla para preenchê-la (DEC-054).
"""
from __future__ import annotations

import json
from datetime import datetime
from functools import partial
from typing import Callable, Optional

from .audit import redigir
from .briefing_contract import (MAX_DETAIL_CHARS, MAX_REF_CHARS, MAX_TITLE_CHARS, SECTION_TASKS,
                                BriefingContractError, BriefingItem, BriefingQuery,
                                BriefingSourceData, BriefingSourceUnavailable)

ORIGIN_PENDENCIAS = "jarvis:pendencias"
_LIMITE_LEITURA = 200   # teto de linhas lidas por leitura (o briefing mostra bem menos)


def _texto(valor, limite: int) -> Optional[str]:
    """Uma linha, redigida (segredos e caminhos pessoais mascarados) e cortada no limite."""
    texto = " ".join(redigir(str(valor or "")).split())
    if not texto:
        return None
    return texto if len(texto) <= limite else texto[:limite - 1].rstrip() + "…"


def _quando(valor) -> Optional[datetime]:
    """Data real com fuso. Sem fuso, vazia ou inválida → None (nunca inventa fuso nem data)."""
    if not isinstance(valor, str) or not valor.strip():
        return None
    try:
        data = datetime.fromisoformat(valor.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return data if data.utcoffset() is not None else None


def _detalhe(*partes) -> Optional[str]:
    return _texto(" · ".join(p for p in partes if p), MAX_DETAIL_CHARS)


def _aprovacoes(linhas) -> tuple:
    itens, ruins = [], 0
    for linha in linhas or ():
        try:
            if linha.get("status") != "pendente":
                continue
            sol = json.loads(linha.get("solicitacao_json") or "{}")
            modulo, risco = _texto(sol.get("modulo"), 40), _texto(sol.get("nivel_risco"), 20)
            alvo = _texto(sol.get("intencao"), 120) or modulo or "ação"
            itens.append(BriefingItem(
                _texto("Aprovação pendente: " + alvo, MAX_TITLE_CHARS),
                detail=_detalhe(modulo and "módulo " + modulo, risco and "risco " + risco),
                at=_quando(linha.get("criado_em")),
                ref=_texto("approval:" + str(linha["solicitacao_id"]), MAX_REF_CHARS)))
        except Exception:  # noqa: BLE001 — linha malformada: fica de fora e o resultado é parcial
            ruins += 1
    return itens, ruins


def _propostas(linhas) -> tuple:
    itens, ruins = [], 0
    for linha in linhas or ():
        try:
            if linha.get("status_efetivo") != "pendente":   # vencida ou decidida: não é pendência
                continue
            kind = _texto(linha.get("kind"), 40)
            confianca = _texto(linha.get("confidence"), 20)
            itens.append(BriefingItem(
                "Proposta de memória aguardando revisão" + (" (%s)" % kind if kind else ""),
                detail=_detalhe(confianca and "confiança " + confianca),
                at=_quando(linha.get("expires_at")),
                ref=_texto("memory_proposal:" + str(linha["id"]), MAX_REF_CHARS)))
        except Exception:  # noqa: BLE001
            ruins += 1
    return itens, ruins


def _etapas_de_estudo(planos) -> tuple:
    itens, ruins = [], 0
    for plano in planos or ():
        try:
            if plano.get("status") != "ativo":
                continue
            etapas = plano.get("etapas") or []
            proxima = next((e for e in etapas if not e.get("concluida")), None)
            if proxima is None:
                continue
            feitas = sum(1 for e in etapas if e.get("concluida"))
            numero = int(proxima["etapa"])
            tema = _texto(plano.get("tema"), 80) or "plano de estudo"
            titulo_etapa = _texto(proxima.get("titulo"), 100)
            titulo = "Estudo: %s — etapa %d de %d" % (tema, numero, len(etapas))
            itens.append(BriefingItem(
                _texto(titulo + (": " + titulo_etapa if titulo_etapa else ""), MAX_TITLE_CHARS),
                detail="%d de %d etapas concluídas" % (feitas, len(etapas)),
                ref=_texto("study_plan:%s#etapa-%d" % (plano["plan_id"], numero),
                           MAX_REF_CHARS)))
        except Exception:  # noqa: BLE001
            ruins += 1
    return itens, ruins


class _FalhaParcialSemItens(Exception):
    """Parte das leituras falhou e o resto não trouxe item: não dá para afirmar `empty`."""


class LocalPendingSource:
    """Pendências locais para `tarefas_pendencias`. Só lê; ordem fixa: aprovações, propostas
    de memória, etapas de estudo."""

    def __init__(self, *, ler_aprovacoes: Optional[Callable] = None,
                 ler_propostas: Optional[Callable] = None,
                 ler_planos: Optional[Callable] = None) -> None:
        leitores = tuple((conv, ler) for conv, ler in ((_aprovacoes, ler_aprovacoes),
                                                        (_propostas, ler_propostas),
                                                        (_etapas_de_estudo, ler_planos))
                         if ler is not None)
        if not leitores or not all(callable(ler) for _, ler in leitores):
            raise BriefingContractError("fonte de pendências exige ao menos uma leitura")
        self.section = SECTION_TASKS
        self.origin = ORIGIN_PENDENCIAS
        self._leitores = leitores

    def fetch(self, query: BriefingQuery) -> BriefingSourceData:
        itens, falhas, ruins = [], 0, 0
        for converter, ler in self._leitores:
            try:
                novos, ruins_aqui = converter(ler())
            except Exception:  # noqa: BLE001 — leitura indisponível: as demais seguem
                falhas += 1
                continue
            itens.extend(novos)
            ruins += ruins_aqui
        if falhas == len(self._leitores):
            raise BriefingSourceUnavailable("pendências locais inacessíveis")
        parcial = bool(falhas or ruins)
        if parcial and not itens:
            raise _FalhaParcialSemItens("leitura parcial sem itens")
        # um a mais que o pedido: o engine corta e marca `truncated`
        return BriefingSourceData(items=tuple(itens[:query.max_items + 1]), partial=parcial)


def fonte_pendencias_local(store, memory=None) -> Optional[LocalPendingSource]:
    """Liga a fonte às LEITURAS já existentes do store (e da fila de propostas, se houver).
    Sem store não há fonte (a seção fica `not_configured`)."""
    if store is None:
        return None
    listar_propostas = getattr(memory, "listar", None)
    return LocalPendingSource(
        ler_aprovacoes=partial(store.listar_aprovacoes_pendentes, limite=_LIMITE_LEITURA),
        ler_propostas=(partial(listar_propostas, status="pendente")
                       if callable(listar_propostas) else None),
        ler_planos=partial(store.listar_planos, limite=_LIMITE_LEITURA))
