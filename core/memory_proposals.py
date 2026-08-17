"""Fila de PROPOSTAS de memória (Sprint 4) — segundo cérebro que NÃO vira fonte de verdade.

Separa INFERÊNCIA/proposta de FATO oficial. Uma proposta:
- NUNCA edita a MKB (fonte externa, autoritativa, read-only) nem vira fato automaticamente;
- carrega PROVENIÊNCIA completa (source, created_at, status, confidence, expires_at,
  correlation_id);
- é confrontada com a MKB (read-first): conflitos são SINALIZADOS, nunca resolvidos.

Controles transversais da Sprint 3 (reuso, sem novo mecanismo):
- `ler`/`propor` = risco BAIXO (auditado, sem aprovação);
- `aceitar`/`corrigir`/`rejeitar`/`esquecer` = risco MÉDIO → exigem aprovação (policy) e são
  auditados (AuditTrail). FAIL-CLOSED: sem aprovação OU sem auditoria, a ação NÃO efetiva.
- `esquecer` é soft (status), nunca apaga histórico; `corrigir` cria uma nova versão vinculada.

`store` é injetável (PersistenceStore com as tabelas Sprint 4, ou um fake nos testes)."""
from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import datetime, timezone

from . import policy
from .audit import AuditTrail, PERMITIDO, APROVADO, NEGADO
from .contract import CONFIANCA   # ("alta", "media", "baixa")

# -- estados da proposta (status persistido) --------------------------------
PENDENTE = "pendente"
ACEITA = "aceita"
REJEITADA = "rejeitada"
CORRIGIDA = "corrigida"
ESQUECIDA = "esquecida"
SUPERSEDED = "superseded"          # efetivo (expiração) — NÃO é terminal persistido
_TERMINAIS = {ACEITA, REJEITADA, CORRIGIDA, ESQUECIDA}   # não podem ser mutados de novo

# -- confronto com a MKB ----------------------------------------------------
NOVO = "novo"                # a MKB não tem fato oficial sobre isto
REDUNDANTE = "redundante"    # a proposta já é o que a MKB diz
CONFLITO = "conflito"        # a proposta difere do fato oficial

# -- risco das operações (via policy Sprint 3) ------------------------------
RISCO_LEITURA = "baixo"
RISCO_MUTACAO = "medio"      # aceitar/corrigir/rejeitar/esquecer


class MemoriaBloqueada(Exception):
    """Ação de memória negada (fail-closed): estado inválido, sem aprovação ou sem auditoria."""


def _novo_id() -> str:
    return "mem-" + uuid.uuid4().hex[:12]


def _agora_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", (s or "").lower())
    return "".join(c for c in s if not unicodedata.combining(c)).strip()


def detectar_conflito(content: str, mkb, min_termo: int = 4):
    """Read-first vs MKB. Devolve (conflito, mkb_ref): NOVO (sem fato oficial) / REDUNDANTE
    (== oficial) / CONFLITO (difere). Determinístico; `mkb` é MKBAccess-like (só `buscar`)."""
    termos = [w for w in re.findall(r"\w+", (content or "").lower()) if len(w) >= min_termo]
    if not termos or mkb is None:
        return NOVO, None
    chave = max(termos, key=len)              # termo mais informativo como chave
    try:
        res = mkb.buscar(chave)
    except Exception:                          # noqa: BLE001 — MKB indisponível não quebra
        return NOVO, None
    trechos = getattr(res, "trechos", None) or []
    if getattr(res, "status", None) != "sucesso" or not trechos:
        return NOVO, None                      # a MKB não afirma nada sobre a chave
    alvo = _norm(content)
    for t in trechos:
        if alvo and alvo in _norm(getattr(t, "trecho", "")):
            return REDUNDANTE, t.to_dict()     # a MKB já diz exatamente isto
    return CONFLITO, trechos[0].to_dict()      # fala do tema, mas difere → conflito sinalizado


class ProposalQueue:
    def __init__(self, store, mkb=None, auditoria: AuditTrail = None,
                 actor: str = "usuario_local", agora_iso=None) -> None:
        self.store = store
        self.mkb = mkb
        # `is not None` (não `or`): AuditTrail define __len__, então uma trilha VAZIA injetada
        # é falsy — `or` a descartaria silenciosamente e criaria outra.
        self.auditoria = auditoria if auditoria is not None else AuditTrail()
        self.actor = actor
        self._agora_iso = agora_iso or _agora_iso

    # -- auditoria transversal (Sprint 3) --------------------------------
    def _auditar(self, correlation_id, intent, decision, status, risk) -> bool:
        try:
            self.auditoria.registrar(correlation_id=correlation_id, actor=self.actor,
                                     intent=intent, capability="memory", risk=risk,
                                     decision=decision, status=status)
            return True
        except Exception:   # noqa: BLE001 — usado no fail-closed; nunca explode o fluxo
            return False

    # -- status efetivo (expiração; NÃO apaga histórico) -----------------
    def _efetivo(self, prop):
        if prop is None:
            return None
        p = dict(prop)
        exp = p.get("expires_at")
        if p.get("status") == PENDENTE and exp and str(exp) <= self._agora_iso():
            p["status_efetivo"] = SUPERSEDED   # vencida → obsoleta (derivado, não destrutivo)
        else:
            p["status_efetivo"] = p.get("status")
        return p

    # -- criar (propor) — risco BAIXO ------------------------------------
    def criar(self, content: str, source: str, kind: str = "fato_proposto",
              confidence: str = "media", expires_at: str = None,
              correlation_id: str = None) -> dict:
        if not content or not content.strip():
            raise MemoriaBloqueada("conteúdo da proposta vazio")
        if confidence not in CONFIANCA:
            confidence = "media"
        cid = correlation_id or _novo_id()
        conflito, mkb_ref = detectar_conflito(content, self.mkb)
        prop = self.store.proposta_inserir(
            id=_novo_id(), correlation_id=cid, source=source, kind=kind,
            content=content.strip(), mkb_ref=mkb_ref, conflito=conflito,
            confidence=confidence, status=PENDENTE, expires_at=expires_at)
        # propor é inferência: NUNCA é fato; só entra na fila como PENDENTE, auditado.
        self._auditar(cid, "propor_memoria", PERMITIDO, "sucesso", RISCO_LEITURA)
        return self._efetivo(prop)

    # -- mutação (aceitar/rejeitar/esquecer) — risco MÉDIO, fail-closed --
    def _mutar(self, id, novo_status, aprovado, correlation_id, intent, novo_content=None):
        prop = self.store.proposta_obter(id)
        if prop is None:
            raise MemoriaBloqueada(f"proposta inexistente: {id}")
        if prop.get("status") in _TERMINAIS:
            raise MemoriaBloqueada(
                f"proposta {id} já decidida ({prop['status']}); não é reutilizável")
        cid = correlation_id or prop.get("correlation_id") or _novo_id()
        decision = APROVADO if aprovado else NEGADO
        audit_ok = self._auditar(cid, intent, decision,
                                 "sucesso" if aprovado else "erro", RISCO_MUTACAO)
        # FAIL-CLOSED: médio só efetiva com aprovação E auditoria registrada.
        if not policy.pode_executar(RISCO_MUTACAO, aprovado=aprovado, auditoria_ok=audit_ok):
            raise MemoriaBloqueada(
                "ação de memória (risco médio) não liberada: exige aprovação humana e "
                "auditoria registrada (nada foi alterado)")
        return self.store.proposta_atualizar(id, status=novo_status, content=novo_content)

    def aceitar(self, id, aprovado: bool = False, correlation_id: str = None) -> dict:
        # Aceitar NÃO edita a MKB: persiste a decisão localmente (status=aceita). A MKB
        # permanece a fonte de verdade externa e intocada.
        return self._efetivo(self._mutar(id, ACEITA, aprovado, correlation_id, "aceitar_memoria"))

    def rejeitar(self, id, aprovado: bool = False, correlation_id: str = None) -> dict:
        return self._efetivo(self._mutar(id, REJEITADA, aprovado, correlation_id, "rejeitar_memoria"))

    def esquecer(self, id, aprovado: bool = False, correlation_id: str = None) -> dict:
        # soft: marca ESQUECIDA (status), preserva o registro — nunca apaga histórico.
        return self._efetivo(self._mutar(id, ESQUECIDA, aprovado, correlation_id, "esquecer_memoria"))

    def corrigir(self, id, novo_content: str, aprovado: bool = False,
                 correlation_id: str = None) -> dict:
        """Marca a original CORRIGIDA (histórico) e cria uma NOVA proposta PENDENTE vinculada
        (`substitui`=id), com sua própria proveniência e reavaliação de conflito."""
        if not novo_content or not novo_content.strip():
            raise MemoriaBloqueada("correção com conteúdo vazio")
        orig = self.store.proposta_obter(id)
        if orig is None:
            raise MemoriaBloqueada(f"proposta inexistente: {id}")
        # gate + auditoria (fail-closed) marcando a original como corrigida
        self._mutar(id, CORRIGIDA, aprovado, correlation_id, "corrigir_memoria")
        cid = correlation_id or orig.get("correlation_id") or _novo_id()
        conflito, mkb_ref = detectar_conflito(novo_content, self.mkb)
        nova = self.store.proposta_inserir(
            id=_novo_id(), correlation_id=cid, source=orig.get("source"),
            kind=orig.get("kind"), content=novo_content.strip(), mkb_ref=mkb_ref,
            conflito=conflito, confidence=orig.get("confidence"), status=PENDENTE, substitui=id)
        return self._efetivo(nova)

    # -- leitura/busca — risco BAIXO -------------------------------------
    def obter(self, id) -> dict:
        return self._efetivo(self.store.proposta_obter(id))

    def listar(self, status=None, source=None, texto=None, desde=None, ate=None) -> list:
        props = self.store.propostas_listar(status=status, source=source, texto=texto,
                                            desde=desde, ate=ate)
        return [self._efetivo(p) for p in props]

    def buscar(self, texto=None, source=None, status=None, desde=None, ate=None,
               min_confianca=None) -> list:
        props = self.store.propostas_listar(status=status, source=source, texto=texto,
                                            desde=desde, ate=ate)
        res = [self._efetivo(p) for p in props]
        if min_confianca:
            rank = {"baixa": 0, "media": 1, "alta": 2}
            alvo = rank.get(min_confianca, 0)
            res = [p for p in res if rank.get(p.get("confidence"), 0) >= alvo]
        return res
