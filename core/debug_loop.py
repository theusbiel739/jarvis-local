"""Jarvis Developer — Developer 9 (Debug Loop v0: análise pós-falha + próxima tentativa).

Quando uma alteração APROVADA e aplicada (Developer 7) termina em `VALIDATION_FAILED`
(Developer 8), este módulo abre uma `DebugSession` que:

    captura a evidência da falha → formula uma hipótese GROUNDED → deixa a próxima tentativa
    PRONTA para proposta → (pedido humano) propõe o patch → NOVA aprovação humana →
    mutação pelo fluxo normal → validação → RESOLVED | nova análise | ESCALATED | STOPPED

REGRA DE OURO (DEC-028): UMA APROVAÇÃO = UMA MUTAÇÃO. Uma falha de teste nunca autoriza outro
patch; este módulo NUNCA escreve, nunca consome `ApprovalProof`, nunca decide permissão e nunca
executa comando. A escrita continua exclusivamente em `DeveloperRuntime.preparar_mutacao` →
Approval Gate → `executar_mutacao_aprovada` (TOCTOU + atômica) e a validação em
`post_patch_validation`. Aqui só há: registro de tentativas, extração de evidência, hipótese,
orçamento, deduplicação e condições de parada.

Hipótese v0 — determinística, sem LLM: `REGRESSAO_DA_TENTATIVA_ANTERIOR`. Só é aceita quando
TODAS as condições são verificáveis no workspace:
  1. a tentativa anterior foi EXECUTED e sua validação falhou com evidência de teste (não timeout);
  2. há VÍNCULO entre a falha e o arquivo alterado (frame de traceback no arquivo, ou módulo de
     teste que falhou importando o módulo alterado — lido em modo read-only);
  3. o arquivo no disco ainda é exatamente o que a tentativa anterior escreveu (`new_sha256`);
  4. reverter a troca reproduz EXATAMENTE o `source_sha256` anterior à tentativa.
Faltando qualquer uma → não inventa: ESCALATED com o motivo.

Estado vive em RAM na `WorkingMemory` da conversa (sem segundo sistema de memória); a trilha de
auditoria sai pelos canais existentes (`AuditTrail`, `OperationalHistory` → `operational_events`,
e o snapshot da sessão dentro da resposta persistida em `executions`). Após reinício a sessão NÃO
é retomada (fail-closed): a próxima ação é humana.

Python 3.9 / stdlib.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import Optional

from .audit import AuditTrail, NEGADO, PERMITIDO, redigir

# -- estados da sessão --------------------------------------------------------
HYPOTHESIS_READY = "HYPOTHESIS_READY"   # hipótese grounded pronta; NENHUMA aprovação aberta
WAITING_APPROVAL = "WAITING_APPROVAL"   # próxima tentativa proposta; aguarda NOVA aprovação
RESOLVED = "RESOLVED"                   # última tentativa validou (exit 0)
ESCALATED = "ESCALATED"                 # parou por orçamento/evidência/repetição → humano decide
STOPPED = "STOPPED"                     # encerrada por decisão humana
TERMINAIS = frozenset({RESOLVED, ESCALATED, STOPPED})

# -- motivos de parada/escalonamento ------------------------------------------
M_VALIDADO = "validacao_verde"
M_BUDGET_TENTATIVAS = "orcamento_tentativas_esgotado"
M_BUDGET_TEMPO = "orcamento_tempo_esgotado"
M_BUDGET_ARQUIVOS = "orcamento_arquivos_esgotado"
M_HIPOTESE_REPETIDA = "hipotese_repetida"
M_PATCH_REPETIDO = "patch_repetido"
M_FALHA_REPETIDA = "falha_repetida"
M_EVIDENCIA_INSUFICIENTE = "evidencia_insuficiente"
M_SEM_VINCULO = "falha_sem_vinculo_com_arquivo_alterado"
M_ARQUIVO_ALTERADO = "arquivo_alterado_fora_da_sessao"
M_HIPOTESE_NAO_VERIFICAVEL = "hipotese_nao_verificavel"
M_PROPOSTA_INVALIDA = "proposta_invalida"
M_VALIDACAO_INDISPONIVEL = "validacao_indisponivel"
M_EXECUCAO_NAO_CONCLUIDA = "execucao_nao_concluida"
M_REJEITADO = "tentativa_rejeitada_pelo_humano"
M_ENCERRADO = "encerrada_pelo_humano"
M_SUBSTITUIDA = "substituida_por_novo_pedido"

H_REGRESSAO = "REGRESSAO_DA_TENTATIVA_ANTERIOR"

# -- orçamento padrão (conservador: o v0 aprende com pouco) --------------------
MAX_TENTATIVAS = 3            # inclui a tentativa original do humano
MAX_DURACAO_S = 1800.0        # 30 min de sessão
MAX_ARQUIVOS = 3              # arquivos DISTINTOS alterados na sessão
MAX_MENSAGENS = 10
MAX_TESTES = 20
MAX_FRAMES = 20
MAX_EXCERTO = 2000
MAX_LEITURA_VINCULO = 64 * 1024


def _sha_texto(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _fp(*partes) -> str:
    return hashlib.sha256(json.dumps(partes, ensure_ascii=False, sort_keys=True)
                          .encode("utf-8")).hexdigest()


def _norm(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (texto or "").lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


@dataclass(frozen=True)
class DebugBudget:
    max_tentativas: int = MAX_TENTATIVAS
    max_duracao_s: float = MAX_DURACAO_S
    max_arquivos: int = MAX_ARQUIVOS

    def to_dict(self) -> dict:
        return {"max_tentativas": self.max_tentativas, "max_duracao_s": self.max_duracao_s,
                "max_arquivos": self.max_arquivos}


# ============================================================================
# Evidência — extraída SOMENTE da saída real da validação (nunca inventada)
# ============================================================================
@dataclass(frozen=True)
class DebugEvidence:
    rc: Optional[int]
    timed_out: bool
    cancelled: bool
    argv: tuple
    testes_falhos: tuple          # ("test_x (mod.Classe)", ...)
    mensagens: tuple              # ("AssertionError: 6 != 8", ...)
    frames: tuple                 # (("test_mod.py", 8, "test_x"), ...) — só DENTRO do workspace
    resumo: str
    excerto: str
    fingerprint: str

    def tem_sinal_de_teste(self) -> bool:
        return bool(self.testes_falhos or self.mensagens or self.frames)

    def to_dict(self) -> dict:
        return {"rc": self.rc, "timed_out": self.timed_out, "cancelled": self.cancelled,
                "argv": list(self.argv), "testes_falhos": list(self.testes_falhos),
                "mensagens": list(self.mensagens),
                "frames": [{"arquivo": a, "linha": ln, "funcao": fn} for a, ln, fn in self.frames],
                "resumo": self.resumo, "excerto": self.excerto, "fingerprint": self.fingerprint}


_RE_UNITTEST = re.compile(r"^(FAIL|ERROR): (\S+) \(([^)]+)\)", re.M)
_RE_PYTEST = re.compile(r"^(?:FAILED|ERROR) (\S+\.py::\S+?)(?: - .*)?$", re.M)
_RE_MSG = re.compile(r"^(\w*(?:Error|Exception)): (.{0,200})", re.M)
_RE_FRAME = re.compile(r'File "([^"]+)", line (\d+), in (\S+)')
_RE_RESUMO = re.compile(r"^(FAILED \(.*\)|OK(?: \(.*\))?|Ran \d+ tests? in .*|=+ .* =+)$", re.M)


def extrair_evidencia(validacao: Optional[dict], raiz: str) -> DebugEvidence:
    """Evidência estruturada a partir do resultado REAL de `post_patch_validation`. Frames fora
    da raiz autorizada são descartados (não vazam caminhos externos nem viram hipótese)."""
    v = validacao or {}
    saida = "%s\n%s" % (v.get("stdout") or "", v.get("stderr") or "")
    testes = []
    for _k, nome, classe in _RE_UNITTEST.findall(saida):
        item = "%s (%s)" % (nome, classe)
        if item not in testes:
            testes.append(item)
    for nome in _RE_PYTEST.findall(saida):
        if nome not in testes:
            testes.append(nome)
    msgs = []
    for tipo, texto in _RE_MSG.findall(saida):
        item = redigir("%s: %s" % (tipo, texto.strip()))
        if item not in msgs:
            msgs.append(item)
    raiz_real = os.path.realpath(raiz) if raiz else ""
    frames = []
    for caminho, linha, func in _RE_FRAME.findall(saida):
        real = os.path.realpath(caminho)
        try:
            dentro = bool(raiz_real) and os.path.commonpath([raiz_real, real]) == raiz_real
        except ValueError:
            dentro = False
        if not dentro:
            continue
        item = (os.path.relpath(real, raiz_real), int(linha), func)
        if item not in frames:
            frames.append(item)
    resumo = " | ".join(m.strip() for m in _RE_RESUMO.findall(saida))[:300]
    testes, msgs, frames = testes[:MAX_TESTES], msgs[:MAX_MENSAGENS], frames[:MAX_FRAMES]
    rc = v.get("rc")
    timed, canc = bool(v.get("timed_out")), bool(v.get("cancelled"))
    fp = _fp(rc, timed, canc, sorted(testes), list(msgs))
    return DebugEvidence(rc=rc, timed_out=timed, cancelled=canc,
                         argv=tuple(v.get("argv") or ()), testes_falhos=tuple(testes),
                         mensagens=tuple(msgs), frames=tuple(frames), resumo=resumo,
                         excerto=redigir(saida.strip()[-MAX_EXCERTO:]), fingerprint=fp)


# ============================================================================
# Hipótese, tentativa, sessão
# ============================================================================
@dataclass(frozen=True)
class DebugHypothesis:
    hipotese_id: str
    tipo: str
    descricao: str
    arquivo: str
    de: str
    para: str
    esperado_sha256: str          # conteúdo resultante EXATO que a proposta deve produzir
    base_sha256: str              # conteúdo do disco sobre o qual a hipótese foi formulada
    evidencias: tuple
    lacunas: tuple
    confianca: str
    derivada_da_tentativa: int
    fingerprint: str

    def op_fingerprint(self) -> str:
        return _fp(self.arquivo, _sha_texto(self.de), _sha_texto(self.para))

    def to_dict(self) -> dict:
        return {"hipotese_id": self.hipotese_id, "tipo": self.tipo, "descricao": self.descricao,
                "arquivo": self.arquivo, "de": self.de, "para": self.para,
                "esperado_sha256": self.esperado_sha256, "base_sha256": self.base_sha256,
                "evidencias": list(self.evidencias), "lacunas": list(self.lacunas),
                "confianca": self.confianca,
                "derivada_da_tentativa": self.derivada_da_tentativa,
                "fingerprint": self.fingerprint}


@dataclass
class DebugAttempt:
    numero: int
    origem: str                            # "humano" | "debug_loop"
    arquivo: str
    de: str
    para: str
    source_sha256: Optional[str]
    new_sha256: Optional[str]
    diff: str = ""
    approval_id: Optional[str] = None
    hipotese: Optional[DebugHypothesis] = None
    estado_mutacao: str = WAITING_APPROVAL
    estado_validacao: Optional[str] = None
    evidencia: Optional[DebugEvidence] = None

    def op_fingerprint(self) -> str:
        return _fp(self.arquivo, _sha_texto(self.de), _sha_texto(self.para))

    def to_dict(self) -> dict:
        return {"numero": self.numero, "origem": self.origem, "arquivo": self.arquivo,
                "de": self.de, "para": self.para, "source_sha256": self.source_sha256,
                "new_sha256": self.new_sha256, "diff": self.diff,
                "approval_id": self.approval_id,
                "hipotese_id": self.hipotese.hipotese_id if self.hipotese else None,
                "estado_mutacao": self.estado_mutacao, "estado_validacao": self.estado_validacao,
                "evidencia": self.evidencia.to_dict() if self.evidencia else None,
                "op_fingerprint": self.op_fingerprint()}


@dataclass
class DebugSession:
    sessao_id: str
    conversation_id: str
    project_id: str
    criada_em: float
    budget: DebugBudget = field(default_factory=DebugBudget)
    status: str = HYPOTHESIS_READY
    motivo: str = ""
    tentativas: list = field(default_factory=list)
    hipoteses: list = field(default_factory=list)      # todas as já formuladas (dedupe)
    hipotese_pendente: Optional[DebugHypothesis] = None

    @property
    def terminal(self) -> bool:
        return self.status in TERMINAIS

    def ultima(self) -> Optional[DebugAttempt]:
        return self.tentativas[-1] if self.tentativas else None

    def arquivos(self) -> set:
        return {t.arquivo for t in self.tentativas if t.estado_mutacao == "EXECUTED"}

    def snapshot(self) -> dict:
        return {"sessao_id": self.sessao_id, "status": self.status, "motivo": self.motivo,
                "conversation_id": self.conversation_id, "project_id": self.project_id,
                "tentativa_atual": len(self.tentativas), "budget": self.budget.to_dict(),
                "tentativas": [t.to_dict() for t in self.tentativas],
                "hipotese_pendente": (self.hipotese_pendente.to_dict()
                                      if self.hipotese_pendente else None),
                "regra": "uma aprovação = uma mutação; falha de teste não autoriza outro patch"}


# ============================================================================
# Hipótese determinística v0 — regressão introduzida pela tentativa anterior
# ============================================================================
def _modulos_candidatos(rel: str) -> set:
    base = rel[:-3] if rel.endswith(".py") else os.path.splitext(rel)[0]
    partes = [p for p in base.replace("\\", "/").split("/") if p]
    out = set()
    if partes:
        out.add(partes[-1])
        out.add(".".join(partes))
    return out


def _importa(texto: str, modulos: set) -> bool:
    for mod in modulos:
        m = re.escape(mod)
        if re.search(r"^\s*(?:from\s+%s\s+import\b|import\s+%s\b)" % (m, m), texto, re.M):
            return True
    return False


def vincular_falha(evidencia: DebugEvidence, arquivo_alterado: str, ler_texto) -> Optional[str]:
    """Vínculo VERIFICÁVEL entre a falha e o arquivo alterado, ou None. `ler_texto(rel)` lê
    dentro do boundary (read-only) e devolve str|None."""
    alvo = arquivo_alterado.replace("\\", "/")
    for rel, linha, _f in evidencia.frames:
        if rel.replace("\\", "/") == alvo:
            return "traceback aponta para %s:%d" % (rel, linha)
    candidatos = []
    for rel, _l, _f in evidencia.frames:
        if rel.endswith(".py") and rel not in candidatos:
            candidatos.append(rel)
    for item in evidencia.testes_falhos:          # "test_x (pkg.test_mod.Classe)" → pkg/test_mod.py
        m = re.search(r"\(([\w.]+)\)", item)
        caminho = m.group(1).rsplit(".", 1)[0] if m else item.split("::")[0]
        rel = caminho if caminho.endswith(".py") else caminho.replace(".", "/") + ".py"
        if rel not in candidatos:
            candidatos.append(rel)
    modulos = _modulos_candidatos(alvo)
    for rel in candidatos[:MAX_FRAMES]:
        if rel.replace("\\", "/") == alvo:
            continue
        texto = ler_texto(rel)
        if texto and _importa(texto[:MAX_LEITURA_VINCULO], modulos):
            return "%s (falhou) importa o módulo alterado %s" % (rel, alvo)
    return None


def formular_hipotese_regressao(sessao: DebugSession, ler_texto):
    """Devolve (DebugHypothesis, None) ou (None, motivo). Nunca inventa: toda afirmação é
    conferida contra a evidência da validação e o conteúdo real do workspace."""
    ult = sessao.ultima()
    if (ult is None or ult.estado_mutacao != "EXECUTED"
            or ult.estado_validacao != "VALIDATION_FAILED" or ult.evidencia is None):
        return None, M_EVIDENCIA_INSUFICIENTE
    ev = ult.evidencia
    if ev.timed_out or ev.cancelled or not ev.tem_sinal_de_teste():
        return None, M_EVIDENCIA_INSUFICIENTE
    if not ult.para or not ult.source_sha256 or not ult.new_sha256:
        return None, M_HIPOTESE_NAO_VERIFICAVEL
    vinculo = vincular_falha(ev, ult.arquivo, ler_texto)
    if vinculo is None:
        return None, M_SEM_VINCULO
    atual = ler_texto(ult.arquivo)
    if atual is None or _sha_texto(atual) != ult.new_sha256:
        return None, M_ARQUIVO_ALTERADO
    revertido = atual.replace(ult.para, ult.de)
    esperado = _sha_texto(revertido)
    if esperado != ult.source_sha256:
        # a troca inversa não reproduz o estado anterior (ex.: texto `para` pré-existente)
        return None, M_HIPOTESE_NAO_VERIFICAVEL
    evid = ["validação `%s` → exit %s" % (" ".join(ev.argv), ev.rc)]
    if ev.testes_falhos:
        evid.append("testes que falharam: %s" % "; ".join(ev.testes_falhos))
    if ev.mensagens:
        evid.append("mensagens: %s" % "; ".join(ev.mensagens))
    evid.append("vínculo: %s" % vinculo)
    evid.append("tentativa %d alterou %s: %r → %r (sha %s → %s)" % (
        ult.numero, ult.arquivo, ult.de, ult.para, ult.source_sha256[:12], ult.new_sha256[:12]))
    evid.append("desfazer a troca reproduz exatamente o sha256 anterior à tentativa %d (%s)"
                % (ult.numero, ult.source_sha256[:12]))
    desc = ("A falha foi introduzida pela tentativa %d: a validação falhou logo após trocar "
            "%r por %r em %s, e a falha está ligada a esse arquivo. Próxima tentativa: restaurar "
            "o trecho anterior." % (ult.numero, ult.de, ult.para, ult.arquivo))
    lac = ("o estado anterior à tentativa %d não foi validado nesta sessão; se ele já falhava, "
           "restaurá-lo não resolverá — o loop detecta a repetição e escala" % ult.numero,)
    fp = _fp(H_REGRESSAO, ult.arquivo, _sha_texto(ult.para), _sha_texto(ult.de),
             ult.new_sha256, esperado)
    return DebugHypothesis(
        hipotese_id="hyp-" + uuid.uuid4().hex[:12], tipo=H_REGRESSAO, descricao=desc,
        arquivo=ult.arquivo, de=ult.para, para=ult.de, esperado_sha256=esperado,
        base_sha256=ult.new_sha256, evidencias=tuple(evid), lacunas=lac, confianca="media",
        derivada_da_tentativa=ult.numero, fingerprint=fp), None


# ============================================================================
# Coordenação (sem I/O próprio de escrita/execução)
# ============================================================================
_RE_CONTINUAR = re.compile(
    r"\b(?:prepar\w*|propo\w*|gere|gerar|mont\w*|faca|fazer|siga|seguir|continu\w*|avanc\w*)\b"
    r".{0,30}\b(?:proxima|nova|segunda|terceira)\s+tentativa\b"
    r"|\bcontinu\w*\s+(?:a\s+|com\s+a\s+)?depura\w*")
_RE_ENCERRAR = re.compile(
    r"\b(?:pare|parar|encerr\w*|cancel\w*|interromp\w*|abandon\w*)\b.{0,25}"
    r"\b(?:depura\w*|debug|sessao de depura\w*|tentativas?)\b")


def detectar_comando_debug(texto: str) -> Optional[str]:
    """'continuar' | 'encerrar' | None. Determinístico; exige cue específico de depuração."""
    n = _norm(texto)
    if _RE_ENCERRAR.search(n):
        return "encerrar"
    if _RE_CONTINUAR.search(n):
        return "continuar"
    return None


class DebugLoop:
    """Orquestra a sessão sobre as capacidades EXISTENTES do `DeveloperRuntime` (leitura com
    boundary, `preparar_mutacao`, Approval Gate). Não escreve, não executa, não aprova."""

    def __init__(self, runtime, audit: Optional[AuditTrail] = None, clock=time.time,
                 budget: Optional[DebugBudget] = None) -> None:
        self.runtime = runtime
        self.audit = audit if audit is not None else AuditTrail()
        self.clock = clock
        self.budget = budget or DebugBudget()

    # -- leitura read-only dentro do boundary --------------------------------
    def _leitor(self, ident):
        from .patch_proposal import _ler_conteudo

        def ler(rel):
            try:
                r = _ler_conteudo(ident, rel)
            except Exception:   # noqa: BLE001 — leitura falha fechado
                return None
            if not r:
                return None
            existe, _sl, _sha, texto, _lim, _av = r
            return texto if existe else None
        return ler

    def _auditar(self, sessao, evento, decision=PERMITIDO, status="sucesso", error=None):
        self.audit.registrar(correlation_id=sessao.sessao_id, task_id=None,
                             actor="developer_debug", intent="developer.debug.%s" % evento,
                             capability="developer.debug", risk="baixo", decision=decision,
                             status=status, error=redigir(error) if error else None)

    def _parar(self, sessao, status, motivo):
        sessao.status, sessao.motivo = status, motivo
        sessao.hipotese_pendente = None
        self._auditar(sessao, status.lower(), decision=PERMITIDO if status == RESOLVED else NEGADO,
                      status="sucesso" if status == RESOLVED else "erro", error=motivo)
        return sessao

    # -- 1) registrar o resultado de uma mutação (humana ou do loop) ---------
    def apos_execucao(self, working, ident, pend, res, conversation_id):
        """Chamado depois de `executar_mutacao_aprovada`. Abre sessão em VALIDATION_FAILED de uma
        mutação humana, ou atualiza a tentativa pendente de uma sessão. Devolve a sessão (ou None
        quando não há nada a depurar). NUNCA dispara nova mutação."""
        sessao = getattr(working, "debug_sessao", None)
        sid = pend.get("debug_session_id")
        if sid:
            if sessao is None or sessao.sessao_id != sid or sessao.status != WAITING_APPROVAL:
                return None                      # sessão perdida/substituída: nada a registrar
            tent = sessao.ultima()
        else:
            # QUALQUER nova mutação humana substitui uma sessão aberta: a hipótese antiga não
            # pode sobreviver a uma alteração que não passou pelo loop.
            if sessao is not None and not sessao.terminal:
                self._parar(sessao, STOPPED, M_SUBSTITUIDA)
            if res.get("estado_validacao") != "VALIDATION_FAILED":
                return None
            sessao = DebugSession(sessao_id="dbg-" + uuid.uuid4().hex[:12],
                                  conversation_id=conversation_id,
                                  project_id=pend.get("project_id"), criada_em=self.clock(),
                                  budget=self.budget)
            tent = DebugAttempt(numero=1, origem="humano", arquivo=pend["arquivo"],
                                de=pend["de"], para=pend["para"],
                                source_sha256=pend.get("source_sha256"),
                                new_sha256=pend.get("new_sha256"), diff=pend.get("diff", ""),
                                approval_id=pend.get("approval_id"))
            sessao.tentativas.append(tent)
            working.definir_debug_sessao(sessao)
            self._auditar(sessao, "sessao_aberta")
        tent.estado_mutacao = res.get("estado") or "FAILED"
        tent.estado_validacao = res.get("estado_validacao")
        if tent.estado_mutacao == "EXECUTED" and res.get("new_sha256"):
            tent.new_sha256 = res.get("new_sha256")
        raiz = ident.caminho if ident is not None else ""
        if tent.estado_validacao == "VALIDATION_FAILED":
            tent.evidencia = extrair_evidencia(res.get("validacao"), raiz)
        self._auditar(sessao, "tentativa_registrada")
        if tent.estado_mutacao != "EXECUTED":
            motivo = M_ARQUIVO_ALTERADO if tent.estado_mutacao == "STALE" else M_EXECUCAO_NAO_CONCLUIDA
            return self._parar(sessao, ESCALATED, motivo)
        if tent.estado_validacao == "VALIDATED":
            return self._parar(sessao, RESOLVED, M_VALIDADO)
        if tent.estado_validacao != "VALIDATION_FAILED":
            return self._parar(sessao, ESCALATED, M_VALIDACAO_INDISPONIVEL)
        return self.analisar(sessao, ident)

    # -- 2) análise pós-falha: hipótese grounded ou parada -------------------
    def analisar(self, sessao, ident):
        b = sessao.budget
        if len(sessao.tentativas) >= b.max_tentativas:
            return self._parar(sessao, ESCALATED, M_BUDGET_TENTATIVAS)
        if self.clock() - sessao.criada_em > b.max_duracao_s:
            return self._parar(sessao, ESCALATED, M_BUDGET_TEMPO)
        falhas = [t for t in sessao.tentativas if t.evidencia is not None]
        if len(falhas) >= 2 and falhas[-1].evidencia.fingerprint == falhas[-2].evidencia.fingerprint:
            return self._parar(sessao, ESCALATED, M_FALHA_REPETIDA)
        if ident is None:
            return self._parar(sessao, ESCALATED, M_EVIDENCIA_INSUFICIENTE)
        hip, motivo = formular_hipotese_regressao(sessao, self._leitor(ident))
        if hip is None:
            return self._parar(sessao, ESCALATED, motivo)
        if any(h.fingerprint == hip.fingerprint for h in sessao.hipoteses):
            return self._parar(sessao, ESCALATED, M_HIPOTESE_REPETIDA)
        ja_falhou = {t.new_sha256 for t in sessao.tentativas
                     if t.estado_validacao == "VALIDATION_FAILED" and t.new_sha256}
        if (hip.op_fingerprint() in {t.op_fingerprint() for t in sessao.tentativas}
                or hip.esperado_sha256 in ja_falhou):
            return self._parar(sessao, ESCALATED, M_PATCH_REPETIDO)
        if len(sessao.arquivos() | {hip.arquivo}) > b.max_arquivos:
            return self._parar(sessao, ESCALATED, M_BUDGET_ARQUIVOS)
        sessao.hipoteses.append(hip)
        sessao.hipotese_pendente = hip
        sessao.status, sessao.motivo = HYPOTHESIS_READY, ""
        self._auditar(sessao, "hipotese_pronta")
        return sessao

    # -- 3) pedido humano: preparar a próxima tentativa (proposta + NOVA aprovação)
    def preparar_proxima(self, sessao, ident, conversation_id):
        """Devolve (prep, sessao). `prep` é o retorno de `preparar_mutacao` (com `pend`
        enriquecido) ou None quando a sessão parou. Nada é escrito aqui."""
        if sessao.status != HYPOTHESIS_READY or sessao.hipotese_pendente is None:
            return None, sessao
        if sessao.conversation_id != conversation_id:
            return None, self._parar(sessao, STOPPED, M_ENCERRADO)
        if self.clock() - sessao.criada_em > sessao.budget.max_duracao_s:
            return None, self._parar(sessao, ESCALATED, M_BUDGET_TEMPO)
        if ident is None or ident.project_id != sessao.project_id:
            return None, self._parar(sessao, ESCALATED, M_EVIDENCIA_INSUFICIENTE)
        hip = sessao.hipotese_pendente
        atual = self._leitor(ident)(hip.arquivo)          # grounding reconferido AGORA
        if atual is None or _sha_texto(atual) != hip.base_sha256:
            return None, self._parar(sessao, ESCALATED, M_ARQUIVO_ALTERADO)
        prep = self.runtime.preparar_mutacao(ident, hip.arquivo, hip.de, hip.para, 0,
                                             conversation_id)
        if not prep.get("ok"):
            return None, self._parar(sessao, ESCALATED, M_PROPOSTA_INVALIDA)
        if prep.get("new_sha256") != hip.esperado_sha256 or prep.get("source_sha256") != hip.base_sha256:
            try:                                          # proposta divergente: retira a pendência
                self.runtime.approval.decidir(prep["approval_id"], False)
            except Exception:   # noqa: BLE001
                pass
            return None, self._parar(sessao, ESCALATED, M_PROPOSTA_INVALIDA)
        pend = prep["pend"]
        numero = len(sessao.tentativas) + 1
        pend["debug_session_id"] = sessao.sessao_id
        pend["tentativa"] = numero
        pend["hipotese_id"] = hip.hipotese_id
        sessao.tentativas.append(DebugAttempt(
            numero=numero, origem="debug_loop", arquivo=hip.arquivo, de=hip.de, para=hip.para,
            source_sha256=prep["source_sha256"], new_sha256=prep["new_sha256"],
            diff=prep.get("diff", ""), approval_id=prep["approval_id"], hipotese=hip))
        sessao.hipotese_pendente = None
        sessao.status = WAITING_APPROVAL
        self._auditar(sessao, "tentativa_proposta")
        return prep, sessao

    # -- 4) decisões humanas --------------------------------------------------
    def registrar_rejeicao(self, working, pend):
        sessao = getattr(working, "debug_sessao", None)
        if (sessao is None or sessao.sessao_id != pend.get("debug_session_id")
                or sessao.status != WAITING_APPROVAL):
            return None
        sessao.ultima().estado_mutacao = "REJECTED"
        return self._parar(sessao, STOPPED, M_REJEITADO)

    def encerrar(self, sessao):
        if sessao is None or sessao.terminal:
            return sessao
        return self._parar(sessao, STOPPED, M_ENCERRADO)


# ============================================================================
# Texto humano (factual; o envelope estruturado vai em `resultado["debug"]`)
# ============================================================================
_MOTIVOS_TEXTO = {
    M_VALIDADO: "a validação ficou verde",
    M_BUDGET_TENTATIVAS: "o limite de tentativas da sessão foi atingido",
    M_BUDGET_TEMPO: "o tempo máximo da sessão foi atingido",
    M_BUDGET_ARQUIVOS: "o limite de arquivos alterados na sessão foi atingido",
    M_HIPOTESE_REPETIDA: "a hipótese seria repetida",
    M_PATCH_REPETIDO: "a próxima alteração repetiria um patch/estado que já falhou",
    M_FALHA_REPETIDA: "a mesma falha se repetiu",
    M_EVIDENCIA_INSUFICIENTE: "não há evidência suficiente para uma hipótese (ex.: timeout ou "
                              "saída sem teste identificável)",
    M_SEM_VINCULO: "não encontrei vínculo verificável entre a falha e o arquivo alterado",
    M_ARQUIVO_ALTERADO: "o arquivo mudou fora da sessão",
    M_HIPOTESE_NAO_VERIFICAVEL: "a hipótese não pôde ser verificada contra o estado real",
    M_PROPOSTA_INVALIDA: "a proposta não corresponderia exatamente à hipótese",
    M_VALIDACAO_INDISPONIVEL: "não há validação conclusiva para avaliar a tentativa",
    M_EXECUCAO_NAO_CONCLUIDA: "a alteração da tentativa não foi aplicada",
    M_REJEITADO: "você rejeitou a tentativa",
    M_ENCERRADO: "a sessão foi encerrada",
    M_SUBSTITUIDA: "um novo pedido substituiu a sessão",
}


def texto_sessao(sessao: Optional[DebugSession]) -> str:
    if sessao is None:
        return ""
    n = len(sessao.tentativas)
    cab = "\n\nDEPURAÇÃO %s — tentativa %d de %d." % (sessao.sessao_id, n,
                                                       sessao.budget.max_tentativas)
    if sessao.status == HYPOTHESIS_READY and sessao.hipotese_pendente is not None:
        h = sessao.hipotese_pendente
        return (cab + "\nEvidência:\n- " + "\n- ".join(h.evidencias) +
                "\nHipótese (%s, confiança %s): %s\nLacuna: %s\n"
                "Próxima tentativa: trocar %r por %r em %s. NADA foi alterado nesta análise e "
                "NENHUMA aprovação foi aberta. Se quiser seguir, diga \"prepare a próxima "
                "tentativa\" — vou mostrar o diff e pedir uma NOVA aprovação."
                % (h.tipo, h.confianca, h.descricao, "; ".join(h.lacunas), h.de, h.para,
                   h.arquivo))
    if sessao.status == RESOLVED:
        return cab + " Sessão RESOLVIDA: %s." % _MOTIVOS_TEXTO.get(sessao.motivo, sessao.motivo)
    if sessao.status in (ESCALATED, STOPPED):
        rotulo = "ESCALADA para você" if sessao.status == ESCALATED else "ENCERRADA"
        return (cab + " Sessão %s: %s. Nenhuma nova alteração será proposta automaticamente."
                % (rotulo, _MOTIVOS_TEXTO.get(sessao.motivo, sessao.motivo)))
    return cab
