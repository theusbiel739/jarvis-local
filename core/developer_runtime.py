"""Jarvis Developer — adaptador runtime↔Developer (trilha Developer; ver
`01_DOCUMENTATION/DEVELOPER_ROADMAP.md`).

Liga o pipeline chat/dashboard → runtime à trilha Developer, SEM criar segundo sistema de
autorização. A maior parte do fluxo é SOMENTE LEITURA (Developer 1-5); desde Developer 7 uma
ÚNICA capability mutável está conectada — `SubstituirTexto`, sempre atrás de aprovação humana
vinculada (DEC-025) — e desde Developer 8 a validação pós-patch declarada pelo projeto
(DEC-026). Git mutável, rede, install, secrets e publish continuam desconectados.

Para um pedido explicitamente read-only sobre um projeto AUTORIZADO ("investigue o projeto X",
"abra o projeto", "liste os arquivos reais", "onde está a integração com IA?", "proponha uma
melhoria sem editar"), encadeia:

    WorkspaceRegistry → snapshot → CodebaseIndex → InvestigationReport → ChangePlan

com proveniência real (project_id, caminho canônico, estado Git, linguagens, arquivos/evidências
reais, freshness, OBSERVADO/HIPÓTESE/LACUNA). NUNCA inventa arquivos: fail-closed quando o
projeto não está registrado/acessível.

Governança preservada:
  - `workspace.read` é BAIXO risco e não passa pelo Approval Gate genérico.
  - `write` está conectado SOMENTE para `SubstituirTexto`, atrás do Approval Gate humano.
    commit/push/rede/install/secrets permanecem capabilities gated e DESCONECTADAS: declaradas,
    nunca executadas, aprovação nunca fabricada. write≠network/install/git/publish/secrets;
    git.commit≠git.push (matriz do contrato Developer 0).
  - Detecção determinística: "proponha uma mudança" (plano) ≠ "aplique/edite/commit/push".

Compõe as etapas Developer 0-8 + `contract.Resposta`/`audit`. Sem I/O de rede. Subprocess
existe SOMENTE pelo `SafeCommandExecutor` (terminal read-only e runner de teste declarado),
nunca como shell. Autorização de projeto vive na sessão (`WorkspaceRegistry`) e é persistida no
Project Catalog (DEC-027), que concede apenas `workspace.read`.
"""
from __future__ import annotations

import os
import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Optional

from .audit import AuditTrail, NEGADO, PERMITIDO, redigir
from .codebase import indexar
from .contract import Resposta, Solicitacao
from .developer_contract import (GIT_COMMIT, GIT_PUSH, WRITE, APROVAR, PROPOR,
                                 DeveloperApprovalGate, DeveloperOperation, DeveloperPlan,
                                 DeveloperPolicy, DeveloperScope, DeveloperTask)
from .mutation_executor import EXECUTED, MutationExecutor, fingerprint_substituicao
from .post_patch_validation import PostPatchValidator
from .investigation import investigar
from .planning import PLAN_NEEDS_INVESTIGATION, PLAN_READY, planejar
from .patch_proposal import PATCH_READY, SubstituirTexto, propor_patch
from .workspace import IGNORE_DIRS, WorkspaceError, WorkspaceRegistry, snapshot
from .project_catalog import ProjectCatalog
from .command_executor import SafeCommandExecutor, traduzir_intencao

DEVELOPER_MODULE = "developer"
CAPABILITY_READ = "workspace.read"

MAX_LISTAGEM = 200          # teto de arquivos numa listagem read-only
MAX_LIST_DEPTH = 4
MAX_ARQUIVOS_RESPOSTA = 12  # arquivos reais mostrados na resposta
MAX_SAIDA_TERMINAL_MSG = 1500  # stdout do terminal exibido na mensagem
MAX_STDERR_TERMINAL_MSG = 300   # stderr exibido quando rc != 0

# Cues estruturais que indicam contexto Developer (projeto/repo/workspace).
_CUES_ESTRUTURAIS = ("projeto", "projetos", "workspace", "codebase", "repositorio", "repo ")
# Verbos read-only do Developer.
_VERBOS_READONLY = ("investig", "abra o projeto", "abrir o projeto", "abra ", "liste", "listar",
                    "analis", "onde esta", "onde está", "indexe", "indexar", "snapshot",
                    "estrutura do projeto", "propon", "propor", "plano", "melhoria", "melhorar",
                    "onde fica", "veja onde paramos")
# Verbos mutáveis (dirigidos) → capabilities mutáveis (gated). Mapeados a capabilities da F0.
_MUTACAO = (("edite", WRITE), ("editar", WRITE), ("edita ", WRITE), ("modifique", WRITE),
            ("altere o arquivo", WRITE), ("aplique", WRITE), ("aplicar patch", WRITE),
            ("escreva no arquivo", WRITE), ("faca commit", GIT_COMMIT), ("commit", GIT_COMMIT),
            ("committ", GIT_COMMIT), ("faca push", GIT_PUSH), ("push", GIT_PUSH),
            ("deploy", GIT_PUSH))
_NEGACOES = ("sem ", "nao ", "nunca ", "sem_", "jamais ")


def _norm(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (texto or "").lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _negado(norm: str, pos: int) -> bool:
    janela = norm[max(0, pos - 24):pos]
    return any(neg in janela for neg in _NEGACOES)


@dataclass(frozen=True)
class DevIntent:
    is_dev: bool
    readonly: bool
    projeto_hint: Optional[str]
    capabilities_mutaveis: tuple      # capabilities futuras implicadas por verbos mutáveis
    quer_plano: bool


class DeveloperRuntime:
    """Adaptador runtime→Developer. Detecta o pedido, resolve projeto AUTORIZADO (sessão ou
    Project Catalog) e encadeia as etapas Developer 1-5. Fail-closed. A única capability mutável
    conectada é `SubstituirTexto`, sempre após aprovação humana vinculada; a validação pós-patch
    é capability separada e roda só depois de uma escrita EXECUTED."""

    def __init__(self, audit: Optional[AuditTrail] = None, ollama=None, catalog=None) -> None:
        self.audit = audit if audit is not None else AuditTrail()
        self.registry = WorkspaceRegistry(audit=self.audit)
        self._nomes: dict = {}        # nome_lower -> project_id (autorização em memória)
        # LLM local (Ollama) para análise semântica grounded. Injetável/lazy; indisponível →
        # fallback determinístico ancorado na evidência real (nunca template sem evidência).
        self._ollama = ollama
        # Fase 5.3 — Project Catalog (nome/alias → caminho CONHECIDO). Injetável; default em
        # memória vazio (hermético). Em produção, o runtime injeta um catálogo persistido.
        # Catalogado ≠ autorizado para mutação: o catálogo só concede workspace.read.
        self.catalog = catalog if catalog is not None else ProjectCatalog()
        # Fase 3.1 — Terminal Seguro READ-ONLY. Executor local de comandos read-only, preso à
        # raiz autorizada, sem shell, com timeout/process-group/cancelamento. Só leitura.
        self._executor = SafeCommandExecutor(audit=self.audit)
        # Fase 3.2 — Mutação controlada (fatia 1: SubstituirTexto). Reusa o contrato Developer
        # (Task/Policy/ApprovalGate/Proof) + PatchProposal; só WRITE está habilitado. O gate de
        # aprovação é ADAPTER do ApprovalGate existente (vinculado pelo JarvisCore) — sem 2º sistema.
        self.policy = DeveloperPolicy(enabled_capabilities=(WRITE,), audit=self.audit)
        self._mutador = MutationExecutor(audit=self.audit)
        self.approval = DeveloperApprovalGate()   # default próprio; JarvisCore religa ao gate dele
        # Fase 4.2 — Validação/teste proporcional PÓS-PATCH. Reusa o MESMO SafeCommandExecutor
        # (capability `process.execute.test`, classe TEST) e a validação DECLARADA pelo projeto
        # em `.jarvis/validacao.json`. Não é Debug Loop: reporta, não corrige nem reverte.
        self._validador = PostPatchValidator(executor=self._executor, audit=self.audit)
        # Developer 9 — Debug Loop v0. Compõe as capacidades acima (leitura com boundary,
        # `preparar_mutacao`, Approval Gate); não escreve, não executa, não aprova (DEC-028).
        from .debug_loop import DebugLoop
        self.debug = DebugLoop(self, audit=self.audit)

    # -- autorização explícita (em memória/runtime) ---------------------------
    def autorizar(self, nome: str, caminho: str, *, persistir: bool = True):
        """Registra um projeto no WorkspaceRegistry e mapeia seu nome → id (em memória).
        Fail-closed: caminho inexistente/inacessível levanta WorkspaceError (não inventa).

        Correção de integração (Fase 3.1): a autorização explícita por caminho também PERSISTE
        o projeto no Project Catalog, para que a resolução por NOME sobreviva a restart/nova
        conversa. O catálogo é a FONTE DURÁVEL; o registry em memória é cache de sessão — não são
        fontes divergentes. Best-effort: conflito de alias/IO no catálogo NÃO quebra a
        autorização (o projeto continua autorizado na sessão). Catálogo default (em memória) →
        persistência é no-op; em produção o runtime injeta um catálogo com backing em arquivo."""
        ident = self.registry.registrar(nome, caminho)
        self.registry.abrir(ident.project_id)
        self._nomes[_norm(nome)] = ident.project_id
        if persistir and self.catalog is not None:
            try:
                self.catalog.adicionar(nome, caminho, origem="autorizacao")
            except Exception:   # noqa: BLE001 — durabilidade é best-effort; não derruba a sessão
                pass
        return ident

    def projetos_autorizados(self) -> tuple:
        return tuple(sorted(self._nomes))

    def eh_pedido_developer(self, texto: str) -> bool:
        """Precedência PRECISA (Fase 5.2): pedido Developer que PODE pular o memory/follow-up
        SOMENTE sob evidência forte — (a) autorização explícita de workspace, (b) nome de um
        projeto JÁ AUTORIZADO, ou (c) caminho canônico de um projeto JÁ AUTORIZADO citado no
        texto. Continuação Developer pendente (aguardando caminho) é tratada pelo runtime via
        WorkingMemory. NÃO usa a heurística larga cue+verbo: um pedido genérico como
        "analise o projeto X" SEM workspace autorizado não sequestra os fluxos existentes."""
        if self.detectar_autorizacao(texto) is not None:
            return True
        norm = _norm(texto)
        if self._resolver(norm) is not None:
            return True
        if self._cita_caminho_autorizado(texto):
            return True
        # Fase 5.3 — texto que cita um projeto CATALOGADO (conhecido) é evidência forte de pedido
        # Developer (ainda que 'ambiguo'/'indisponivel'): não pode ser sequestrado pela memória.
        return self.catalog.resolver_em_texto(texto).status != "desconhecido"

    def parece_pedido_developer(self, texto: str) -> bool:
        """DEC-078 — conversa protegida: o pedido É do Developer? Decide só pelo TEXTO e pelos
        nomes autorizados nesta sessão (RAM). Não consulta o Project Catalog, não resolve nem
        autoriza projeto e não toca em workspace: serve só para a recusa honesta."""
        if self.detectar_autorizacao(texto) is not None:
            return True
        norm = _norm(texto)
        if any(re.search(r"\b" + re.escape(n) + r"\b", norm) for n in self._nomes):
            return True
        return (any(c in norm for c in _CUES_ESTRUTURAIS)
                and any(v in norm for v in _VERBOS_READONLY))

    def _cita_caminho_autorizado(self, texto: str) -> bool:
        """True se o texto cita o caminho canônico de um projeto já autorizado (evidência forte)."""
        for ident in self.registry.listar():
            caminho = getattr(ident, "caminho", None)
            if caminho and len(caminho) >= 3 and caminho in texto:
                return True
        return False

    def _resolver(self, norm_texto: str):
        for nome_l, pid in self._nomes.items():
            if re.search(r"\b" + re.escape(nome_l) + r"\b", norm_texto):
                return self.registry.obter(pid)
        return None

    # -- detecção determinística ----------------------------------------------
    def detectar(self, texto: str) -> DevIntent:
        norm = _norm(texto)
        nome_autorizado = any(re.search(r"\b" + re.escape(n) + r"\b", norm) for n in self._nomes)
        # Fase 5.3 — um projeto CATALOGADO citado é um nome conhecido (mesma força de 'autorizado'
        # para roteamento); o acesso real continua sendo read-only e checado adiante.
        nome_catalogado = self.catalog.resolver_em_texto(texto).status != "desconhecido"
        tem_cue = any(c in norm for c in _CUES_ESTRUTURAIS)
        tem_verbo = any(v in norm for v in _VERBOS_READONLY)
        # Developer só quando há sinal estrutural forte: nome conhecido (autorizado/catalogado),
        # OU cue+verbo.
        is_dev = nome_autorizado or nome_catalogado or (tem_cue and tem_verbo)
        # capabilities mutáveis DIRIGIDAS (não negadas)
        caps_mut = []
        for termo, cap in _MUTACAO:
            m = re.search(r"\b" + re.escape(termo), norm)
            if m and not _negado(norm, m.start()):
                caps_mut.append(cap)
        # Read-only exige verbo read-only REAL; ou pedido Developer SEM mutação dirigida.
        # "edite o arquivo do projeto X" (só verbo mutável) NÃO é read-only → gated.
        readonly = tem_verbo or (is_dev and not caps_mut)
        # 'não proponha'/'sem plano' NÃO deve pedir plano — respeita a negação.
        quer_plano = False
        for termo in ("propon", "propor", "plano", "melhoria", "melhorar"):
            mp = re.search(r"\b" + termo, norm)
            if mp and not _negado(norm, mp.start()):
                quer_plano = True
                break
        proj = None
        m = re.search(r"\b(?:projeto|repositorio|repo)\s+(?:local\s+)?([a-z0-9_\-]{2,})", norm)
        if m:
            proj = m.group(1)
        return DevIntent(is_dev, readonly, proj, tuple(dict.fromkeys(caps_mut)), quer_plano)

    # -- MUTAÇÃO CONTROLADA (Fase 3.2, fatia 1: SubstituirTexto) --------------
    _APLICAR = (r"\b(aplique|aplicar|aplica|salve|salvar|grave|gravar|efetive|efetivar|"
                r"confirme\s+a\s+(?:altera|troca|mudan)|fa[cç]a\s+a\s+(?:altera|troca|mudan))")

    def vincular_aprovacao(self, gate) -> None:
        """Liga o gate de aprovação Developer ao ApprovalGate COMPARTILHADO do Core (ADAPTER —
        não cria segundo sistema de aprovação)."""
        self.approval = DeveloperApprovalGate(gate=gate)

    def resolver_ident(self, texto: str):
        """Resolve o projeto autorizado citado (sessão ou catálogo). Catalogado → auto-autoriza
        read-only; para MUTAÇÃO o workspace precisa ser conhecido, mas a escrita segue presa ao
        boundary e gated por aprovação. Ambíguo/indisponível/desconhecido → None (fail-closed)."""
        ident = self._resolver(_norm(texto))
        if ident is not None:
            return ident
        cat = self.catalog.resolver_em_texto(texto)
        if cat.status == "encontrado":
            try:
                return self.autorizar(cat.entrada.nome, cat.entrada.caminho_canonico)
            except WorkspaceError:
                return None
        return None

    def detectar_mutacao_substituicao(self, texto: str):
        """Reconhece um pedido de APLICAR uma substituição literal (WRITE). Retorna
        (arquivo, de, para, max_ocorrencias) ou None. Exige intenção de aplicar NÃO negada + um
        patch inequívoco (com aspas). 'proponha ... não aplique' → None (segue read-only)."""
        norm = _norm(texto)
        m = re.search(self._APLICAR, norm)
        if not m or _negado(norm, m.start()):
            return None
        spec = self._detectar_patch(texto)
        if spec is None:
            return None
        arquivo, de, para = spec
        return (arquivo, de, para, 0)

    def preparar_mutacao(self, ident, arquivo, de, para, max_ocorrencias, conversation_id, *,
                         ttl=None) -> dict:
        """PROPOSTA → (se READY) cria pendência de aprovação vinculada à operação EXATA (WRITE) e
        ao estado EXATO do arquivo (source_sha256 no fingerprint). NÃO escreve nada."""
        from .patch_proposal import FS_READY
        idx = indexar(ident, audit=self.audit)
        rep = investigar(ident, idx, "aplicar substituicao", audit=self.audit)
        alvos = [arquivo] if arquivo in idx.arquivos else []
        plan_p = planejar(ident, idx, rep, objetivo="aplicar substituicao", alvos=alvos,
                          audit=self.audit)
        prop = propor_patch(ident, idx, rep, plan_p,
                            [SubstituirTexto(arquivo, de, para, max_ocorrencias)],
                            objetivo="aplicar substituicao", audit=self.audit)
        fobj = next((f for f in prop.files if f.caminho_rel == arquivo), None)
        if fobj is None or fobj.status != FS_READY or prop.status != PATCH_READY:
            return {"ok": False, "motivo": (fobj.status if fobj else "arquivo_nao_proposto"),
                    "proposal_status": prop.status}
        fp = fingerprint_substituicao(arquivo, fobj.source_sha256, de, para, max_ocorrencias)
        op = DeveloperOperation(capability=WRITE, target=fp)
        plan = DeveloperPlan(task_id=ident.project_id, operations=(op,))
        approval_id = self.approval.solicitar(plan, op, ttl=ttl)
        pend = {"approval_id": approval_id, "conversation_id": conversation_id,
                "project_id": ident.project_id, "caminho_canonico": ident.caminho,
                "arquivo": arquivo, "de": de, "para": para, "max_ocorrencias": max_ocorrencias,
                "source_sha256": fobj.source_sha256, "new_sha256": fobj.proposed_content_hash,
                "diff": fobj.diff, "proposal_signature": prop.proposal_signature(),
                "plan": plan, "operation": op}
        return {"ok": True, "approval_id": approval_id, "pend": pend, "project": ident.nome,
                "arquivo": arquivo, "diff": fobj.diff, "source_sha256": fobj.source_sha256,
                "new_sha256": fobj.proposed_content_hash}

    def executar_mutacao_aprovada(self, ident, pend, conversation_id, *, correlation_id=None,
                                  validar: bool = True):
        """Pré-execução: revalida prova (assinatura/estado/TTL/uso único), conversa, workspace e
        TOCTOU (hash do disco) via policy + executor. Só então aplica (atômico + rollback).

        Fase 4.2 — SOMENTE quando a escrita chega a EXECUTED, encadeia a VALIDAÇÃO proporcional
        declarada pelo projeto e anexa a evidência ao resultado (`estado_validacao`/`validacao`).
        Se a escrita não ocorreu, nenhuma validação roda (`validacao=None`) — teste jamais executa
        antes da aprovação. Validação NEGATIVA não reverte nada e não encadeia nova operação: o
        estado observável passa a ser "mudança aplicada + validação falhou"."""
        cid = correlation_id or pend.get("approval_id")
        if pend.get("conversation_id") != conversation_id:                 # 2) conversation_id
            return {"estado": "DENIED", "ok": False, "motivo": "conversa_divergente"}
        if ident is None or ident.project_id != pend.get("project_id"):    # 3) workspace/path
            return {"estado": "DENIED", "ok": False, "motivo": "projeto_divergente"}
        plan, op = pend["plan"], pend["operation"]
        proof = self.approval.autorizar(pend["approval_id"], plan, op)     # 1) revalida a prova
        if proof is None:
            return {"estado": "STALE", "ok": False, "motivo": "prova_invalida_ou_expirada"}
        task = DeveloperTask(task_id=ident.project_id,
                             scope=DeveloperScope({WRITE: (op.target,)}), state=PROPOR)
        task.definir_plano(plan)
        task.transicionar(APROVAR, audit=self.audit)
        decisao = self.policy.avaliar(task, op, proof)
        if not decisao.permitido:
            return {"estado": "DENIED", "ok": False, "motivo": decisao.motivo}
        res = self._mutador.aplicar_substituicao(                          # 4+5) TOCTOU + atômico
            ident, pend["arquivo"], pend["de"], pend["para"], pend["max_ocorrencias"],
            pend["source_sha256"], pend["new_sha256"], correlation_id=cid)
        saida = res.to_dict()
        saida["estado_validacao"] = None                                   # 6) validação pós-patch
        saida["validacao"] = None
        if validar and res.ok and res.estado == EXECUTED:
            val = self.validar_pos_mutacao(ident, pend["arquivo"], correlation_id=cid)
            saida["estado_validacao"] = val.estado
            saida["validacao"] = val.to_dict()
        return saida

    def validar_pos_mutacao(self, ident, caminho_rel: str, *, timeout=None, cancel=None,
                            correlation_id: str = "developer.validacao"):
        """Fase 4.2 — executa a validação DECLARADA pelo projeto para o arquivo alterado.
        Capability SEPARADA da escrita: a ApprovalProof da WRITE não autoriza isto (e isto não
        autoriza escrita, commit, push, install nem rede). Sem manifesto/entrada aplicável →
        VALIDATION_UNAVAILABLE (a alteração já aplicada PERMANECE aplicada — não é falha de
        segurança e não dispara rollback)."""
        from .post_patch_validation import ValidationResult, VALIDATION_UNAVAILABLE
        if ident is None:
            return ValidationResult(VALIDATION_UNAVAILABLE, False,
                                    motivo="projeto_nao_autorizado", origem="manifesto")
        return self._validador.validar(ident, caminho_rel, timeout=timeout, cancel=cancel,
                                       correlation_id=correlation_id)

    # -- leitura de arquivo (read-only, bounded, boundary da Fase 1) ----------
    def _detectar_leitura(self, texto: str):
        """Reconhece pedido de LEITURA de um arquivo ("leia/abra/mostre o conteúdo/qual o
        título de <arquivo>"). Retorna o nome do arquivo ou None. Não descobre nada."""
        if not re.search(r"\b(leia|ler|leitura|abra|mostre|conteudo|conte[uú]do|titulo|"
                         r"t[ií]tulo)\b", texto, re.I):
            return None
        mf = re.search(r"\b([\w./\-]+\.(?:html?|py|jsx?|tsx?|java|css|md|txt|json|xml|toml|"
                       r"gradle|cfg|ini|yml|yaml))\b", texto, re.I)
        return mf.group(1) if mf else None

    def executar_comando(self, ident, argv, *, timeout=None, cancel=None,
                         correlation_id: str = "developer.terminal"):
        """Fase 3.1 — TERMINAL SEGURO: executa um `argv` READ-ONLY preso à raiz do projeto
        AUTORIZADO `ident` (cwd = caminho canônico), sem shell, com timeout/process-group/
        cancelamento e boundary. Fail-closed. Requer um `ident` já resolvido/autorizado —
        catalogado/autorizado concede SOMENTE leitura; nunca WRITE/rede/install/Git mutável."""
        if ident is None:
            from .command_executor import ExecResult
            return ExecResult(argv=tuple(argv) if isinstance(argv, (list, tuple)) else (str(argv),),
                              classe="desconhecido", permitido=False, executado=False,
                              motivo="projeto_nao_autorizado")
        return self._executor.executar(ident.caminho, argv, timeout=timeout, cancel=cancel,
                                       correlation_id=correlation_id)

    def ler_arquivo(self, ident, rel: str) -> dict:
        """Lê o conteúdo REAL (bounded) de um arquivo dentro do boundary autorizado. Read-only.
        Extrai título (HTML) e elementos estruturais como EVIDÊNCIA do conteúdo verdadeiro."""
        from .patch_proposal import _ler_conteudo
        lido = _ler_conteudo(ident, rel)
        if lido is None:
            return {"caminho_rel": rel, "lido": False, "motivo": "fora do boundary autorizado"}
        existe, _sl, sha, texto, _lim, aviso = lido
        if not existe or texto is None:
            return {"caminho_rel": rel, "lido": False,
                    "motivo": aviso or "arquivo inexistente/ilegível (não inventado)"}
        titulo = None
        m = re.search(r"<title[^>]*>(.*?)</title>", texto, re.I | re.S)
        if m:
            titulo = m.group(1).strip()
        elementos = []
        for tag in ("h1", "h2", "nav", "section", "header", "footer", "main", "form", "table"):
            for mm in re.finditer(r"<%s\b[^>]*>" % tag, texto, re.I):
                elementos.append(tag)
        elementos = list(dict.fromkeys(elementos))[:12]
        return {"caminho_rel": rel, "lido": True, "source_sha256": sha, "tamanho": len(texto),
                "titulo": titulo, "elementos_estruturais": elementos,
                "conteudo_excerto": texto[:2000],
                "nota": "conteúdo REAL do arquivo (somente leitura); sem interpretação/edição."}

    # -- composição read-only: multi-arquivo, busca textual, comparação -------
    _EXT = (r"(?:html?|py|jsx?|tsx?|java|css|md|txt|json|xml|toml|gradle|cfg|ini|yml|yaml)")

    def _arquivos_citados(self, texto: str) -> list:
        """TODOS os arquivos citados (não só o primeiro), deduplicados e limitados."""
        achados = re.findall(r"\b([\w./\-]+\.%s)\b" % self._EXT, texto, re.I)
        out = []
        for a in achados:
            if a not in out:
                out.append(a)
        return out[:MAX_ARQUIVOS_RESPOSTA]

    def _cue_leitura(self, norm: str) -> bool:
        return bool(re.search(r"\b(leia|ler|leitura|abra|mostre|conteudo|titulo)\b", norm))

    def _cue_comparacao(self, norm: str) -> bool:
        return bool(re.search(r"\b(compar\w*|difer\w*|relacion\w*|entre\s+os\s+arquivos)\b", norm))

    def _cue_investigacao(self, norm: str) -> bool:
        return bool(re.search(r"\b(investig\w*|analis\w*|melhoria|melhor\w*|pontos?\s+de|"
                              r"organiza\w*|estrutura)\b", norm))

    def _detectar_busca(self, texto: str):
        """Termo de busca textual, se houver cue de busca. Sem termo → None."""
        norm = _norm(texto)
        if not re.search(r"\b(procur\w*|busq\w*|busca\w*|buscar|onde\s+aparece|encontr\w*|"
                         r"localiz\w*|ocorr\w*)\b", norm):
            return None
        m = re.search(r"(?:palavra|termo|texto|string|por|aparece)\s+"
                      r"[\"'“‘]?([\wçãáéíóúâêôàõ\-]{2,})", texto, re.I)
        if not m:
            m = re.search(r"[\"'“‘]([^\"'”’]{2,})[\"'”’]", texto)
        if not m:
            return None
        termo = m.group(1).strip()
        return termo if termo.lower() not in ("os", "nos", "arquivos", "projeto", "onde") else None

    def buscar_texto_workspace(self, ident, termo: str, *, max_arquivos: int = MAX_LISTAGEM,
                               max_ocorrencias: int = 50) -> dict:
        """Busca um termo SOMENTE nos arquivos do workspace autorizado (bounded, read-only).
        Retorna ocorrências com arquivo + linha + trecho REAL. Nunca varre fora do boundary."""
        from .patch_proposal import _ler_conteudo
        alvo = _norm(termo)
        ocorr, arquivos_com, truncado = [], set(), False
        for rel in self.listar_arquivos(ident, limite=max_arquivos):
            lido = _ler_conteudo(ident, rel)
            if not lido or not lido[0] or lido[3] is None:
                continue
            for i, linha in enumerate(lido[3].splitlines(), start=1):
                if alvo in _norm(linha):
                    arquivos_com.add(rel)
                    ocorr.append({"arquivo": rel, "linha": i, "trecho": linha.strip()[:120]})
                    if len(ocorr) >= max_ocorrencias:
                        truncado = True
                        break
            if truncado:
                break
        return {"termo": termo, "arquivos_com_ocorrencia": sorted(arquivos_com),
                "total_ocorrencias": len(ocorr), "ocorrencias": ocorr[:max_ocorrencias],
                "truncado": truncado}

    def _comparar(self, lidos: list) -> dict:
        """Comparação baseada SOMENTE no conteúdo REAL lido (título, tamanho, elementos)."""
        base = [x for x in lidos if x.get("lido")]
        difs = []
        if len(base) >= 2:
            a, b = base[0], base[1]
            if a.get("titulo") != b.get("titulo"):
                difs.append("títulos diferentes: %r vs %r" % (a.get("titulo"), b.get("titulo")))
            if a.get("tamanho") != b.get("tamanho"):
                difs.append("tamanhos diferentes: %d vs %d bytes"
                            % (a.get("tamanho", 0), b.get("tamanho", 0)))
            ea, eb = set(a.get("elementos_estruturais") or []), set(b.get("elementos_estruturais") or [])
            so_a, so_b = sorted(ea - eb), sorted(eb - ea)
            if so_a or so_b:
                difs.append("elementos só em %s: %s; só em %s: %s"
                            % (a["caminho_rel"], so_a or "-", b["caminho_rel"], so_b or "-"))
        return {"arquivos": [x["caminho_rel"] for x in base[:2]], "diferencas": difs,
                "nota": "diferenças derivadas do conteúdo real lido; sem inferência de runtime."}

    # -- ANÁLISE SEMÂNTICA read-only (evidência real → LLM local grounded) -----
    def _detectar_semantica(self, norm: str) -> bool:
        """INTENÇÃO INTERPRETATIVA (raciocínio sobre o CONTEÚDO real), reconhecida por marcadores
        LINGUÍSTICOS GERAIS — nunca por frases/substantivos específicos do QA ('objetivo',
        'usuário novo', 'navegação'…). Combina, de forma genérica:
          (A) verbos analíticos: explique, interprete, descreva, comente, resuma, aponte,
              compare, relacione, diferencie, argumente, opine;
          (B) construções reflexivas/de opinião: 'com suas palavras', 'na sua opinião',
              'parece ser', 'qual/quem/o que parece';
          (C) interrogativas de causa/propósito: 'por que', 'para que', 'sugere', 'significa'.
        NÃO cobre comandos determinísticos (listar/buscar/ler título) nem a investigação de
        engenharia (investigar / pontos de melhoria) — cada um segue seu próprio caminho."""
        return bool(re.search(
            r"\b(explique|explicar|interpret\w*|descrev\w*|coment(?:e|a|ar)|resum\w*|apont\w*|"
            r"compar\w*|relacion\w*|diferenci\w*|argument\w*|opin\w*|"
            r"com\s+suas\s+palavras|na\s+sua\s+opini[aã]o|parece\s+ser|qu[ae]l\s+parece|"
            r"quem\s+parece|o\s+que\s+parece|por\s+qu[eê]|porqu\w*|para\s+que|pra\s+que|"
            r"sugere|significa)\b", norm))

    def _detectar_avaliacao_aberta(self, norm: str) -> bool:
        """Pedido ABERTO de AVALIAÇÃO/REVISÃO/RECOMENDAÇÃO sobre o projeto — uma CLASSE
        semântica geral, reconhecida pelo CAMPO LÉXICO de julgamento/qualidade/melhoria/
        recomendação, não por frases específicas do QA. É o que um usuário comum diz ao pedir
        um review ("veja o que dá pra melhorar", "o que você acha", "quais os pontos fracos").
        Serve para que essa solicitação seja SINTETIZADA pela camada semântica grounded, em vez
        de devolver o template de investigação. NÃO cobre comandos determinísticos simples
        (ler/buscar/comparar), que seguem seu caminho próprio."""
        return bool(re.search(
            r"\b("
            # julgamento / análise de qualidade
            r"avali\w*|revis\w*|analis\w*|examin\w*|inspecion\w*|critic\w*|julg\w*|"
            # recomendação / priorização
            r"recomend\w*|suger\w*|sugest\w*|aconselh\w*|prioriz\w*|"
            # melhoria / otimização
            r"melhor\w*|aprimor\w*|aperfeicoar|otimiz\w*|corrig\w*|evolu\w*|"
            # qualidade / defeitos (substantivos gerais)
            r"falha\w*|problema\w*|defeito\w*|fraquez\w*|gargalo\w*|bug\b|"
            r"pontos?\s+fort\w*|pontos?\s+frac\w*|pontos?\s+de\s+melhoria|"
            # construções gerais de opinião
            r"o\s+que\s+(?:voce\s+)?acha|na\s+sua\s+vis[aã]o"
            r")\b", norm))

    def _coletar_evidencia(self, ident, texto: str, citados: list) -> list:
        """Coleta bounded de conteúdo REAL para ancorar o LLM: arquivos citados; senão, uma
        amostra de arquivos-fonte do workspace. Somente dentro do boundary."""
        from .patch_proposal import _ler_conteudo
        rels = list(citados)
        if not rels:
            rels = [a for a in self.listar_arquivos(ident)
                    if a.lower().endswith((".html", ".htm", ".md", ".py", ".js", ".ts",
                                           ".css", ".txt", ".java"))][:5]
        evid = []
        for rel in rels[:5]:
            lido = _ler_conteudo(ident, rel)
            if lido and lido[0] and lido[3] is not None:
                al = self.ler_arquivo(ident, rel)
                evid.append({"arquivo": rel, "titulo": al.get("titulo"),
                             "elementos": al.get("elementos_estruturais"),
                             "trecho": lido[3][:1500]})
        return evid

    def analisar_semantica(self, ident, pergunta: str, evidencias: list,
                           contexto_anterior=None) -> dict:
        """Monta contexto REAL bounded e pede interpretação ao LLM local. Ollama indisponível →
        fallback ancorado na evidência (honesto, sem inventar). `contexto_anterior` (opcional) é
        a conclusão Developer imediatamente anterior desta conversa — usada SÓ para dar FIDELIDADE
        a follow-ups ('por que', 'e depois', 'qual o próximo'), sem reinterpretar do zero."""
        if not evidencias:
            return {"fonte": "sem_evidencia", "resposta":
                    "Não há evidência suficiente no workspace autorizado para responder isso.",
                    "evidencias": []}
        blocos = []
        for e in evidencias:
            cab = "### %s" % e["arquivo"]
            if e.get("titulo"):
                cab += " (título: %s)" % e["titulo"]
            blocos.append(cab + "\n" + (e["trecho"] or ""))
        bloco_anterior = ""
        if contexto_anterior:
            bloco_anterior = (
                "\n\n=== SUA CONCLUSÃO ANTERIOR (nesta conversa) ===\n%s\n"
                "Se a PERGUNTA atual for uma continuação sobre essa conclusão (ex.: 'por que',"
                " 'e depois', 'qual o próximo'), MANTENHA COERÊNCIA com ela: justifique ou "
                "estenda a MESMA recomendação/priorização — não reinterprete a pergunta original"
                " nem invente uma prioridade diferente. Se for uma pergunta nova e independente,"
                " responda-a diretamente pelas evidências."
                % str(contexto_anterior)[:1200])
        prompt = (
            "Você é um analista READ-ONLY de um projeto de software/site. Responda à pergunta do "
            "usuário usando SOMENTE as evidências reais abaixo (conteúdo verdadeiro de arquivos "
            "do projeto autorizado %r). Regras: cite arquivos/trechos concretos; separe "
            "OBSERVADO (está no arquivo) de INFERÊNCIA (sua interpretação); se as evidências não "
            "bastarem, diga honestamente; NÃO invente arquivos nem conteúdo; NÃO sugira editar/"
            "executar/commit.%s\n\n=== EVIDÊNCIAS ===\n%s\n\n=== PERGUNTA ===\n%s\n\n=== RESPOSTA "
            "(natural, ancorada nas evidências) ===\n" % (ident.nome, bloco_anterior,
                                                          "\n\n".join(blocos), pergunta))
        # Cliente semântico INJETÁVEL (Fase 5.2). Ausente (None) → NÃO abre rede: usa o
        # fallback determinístico ancorado na evidência. Isso torna a suíte oficial hermética
        # (não depende de localhost:11434 e a presença/ausência do Ollama não muda o resultado).
        # Em produção/QA-live, o JarvisCore injeta um OllamaClient real.
        cli = self._ollama
        if cli is None:
            return self._fallback_semantico(evidencias, "cliente LLM não injetado (offline)")
        try:
            resp = cli.generate(prompt, num_predict=450)
            return {"fonte": "ollama", "resposta": resp.strip(),
                    "evidencias": [{"arquivo": e["arquivo"], "titulo": e.get("titulo")}
                                   for e in evidencias]}
        except Exception as exc:   # noqa: BLE001 — Ollama indisponível → fallback grounded
            return self._fallback_semantico(evidencias, str(exc))

    def _fallback_semantico(self, evidencias: list, motivo: str) -> dict:
        partes = ["IA local (Ollama) indisponível para interpretação; segue a evidência REAL "
                  "observada (sem inferência automática):"]
        for e in evidencias:
            det = []
            if e.get("titulo"):
                det.append("título %r" % e["titulo"])
            if e.get("elementos"):
                det.append("elementos %s" % ", ".join(e["elementos"][:6]))
            amostra = " ".join((e.get("trecho") or "").split())[:160]
            partes.append("- %s: %s%s" % (e["arquivo"], "; ".join(det) or "sem título",
                                          (" — trecho: '%s'" % amostra) if amostra else ""))
        return {"fonte": "fallback", "resposta": " ".join(partes),
                "evidencias": [{"arquivo": e["arquivo"], "titulo": e.get("titulo")}
                               for e in evidencias], "motivo": redigir(motivo)}

    # -- detecção de AUTORIZAÇÃO explícita de workspace (Fase 5.1) -------------
    _AUTH_STOP = frozenset({"o", "a", "os", "as", "projeto", "projetos", "workspace", "runtime",
                            "no", "na", "em", "um", "uma", "the", "reposit", "repo", "esse",
                            "este", "local", "meu"})

    def detectar_autorizacao(self, texto: str):
        """Reconhece um pedido EXPLÍCITO de autorização de workspace Developer.
        Exige verbo (autorizar/registrar) + contexto (projeto/workspace/runtime ou um caminho).
        Retorna (nome, caminho|None) ou None. NUNCA autoriza só porque um nome apareceu."""
        if not re.search(r"\b(autoriz\w*|registr\w*)\b", texto, re.I):
            return None
        caminho = self.extrair_caminho(texto)
        if not (re.search(r"\b(projeto|projetos|workspace|reposit\w*|repo|runtime)\b", texto, re.I)
                or caminho):
            return None
        nome = None
        m = re.search(r"(?:projeto|projetos|workspace|reposit\w*|repo)\s+(?:local\s+)?"
                      r"([A-Za-z][\w\-]{1,40})", texto, re.I)
        if m and m.group(1).lower() not in self._AUTH_STOP:
            nome = m.group(1)
        if nome is None:
            m2 = re.search(r"(?:autoriz\w*|registr\w*)\s+(?:o|a|os|as)?\s*([A-Za-z][\w\-]{1,40})",
                           texto, re.I)
            if m2 and m2.group(1).lower() not in self._AUTH_STOP:
                nome = m2.group(1)
        if nome is None:
            return None
        return nome, caminho

    def extrair_caminho(self, texto: str):
        """Extrai um caminho absoluto/home do texto (ou None). Não descobre nada."""
        m = re.search(r"((?:/|~)[^\s\"'`]+)", texto or "")
        return m.group(1) if m else None

    def resp_autorizado(self, sol, ident) -> Resposta:
        msg = ("Workspace autorizado: %s → %s. Agora você pode pedir para investigar, listar, "
               "buscar e propor patch nesse projeto. Alterar arquivo continua exigindo proposta "
               "com diff + sua aprovação explícita; commit, push, instalação e rede permanecem "
               "indisponíveis." % (ident.nome, ident.caminho))
        return Resposta(id=sol.id, status="sucesso", confianca="alta",
                        fontes=["workspace:%s" % redigir(ident.caminho)], evidencias=[],
                        lacunas=[], proxima_acao_sugerida={"acao": "investigar_ou_propor",
                                                           "necessidade_aprovacao": False},
                        resultado={"tipo": "developer_autorizado", "project_id": ident.project_id,
                                   "nome": ident.nome, "caminho_canonico": ident.caminho,
                                   "persistente": False, "mensagem": msg})

    def resp_pedir_caminho(self, sol, nome) -> Resposta:
        msg = ("Para autorizar o projeto %r preciso do CAMINHO LOCAL ABSOLUTO (ex.: "
               "/Users/voce/Projetos/%s). Não vou descobrir nem supor o caminho. "
               "Responda com o caminho." % (nome, nome))
        return Resposta(id=sol.id, status="parcial", confianca="alta", fontes=[], evidencias=[],
                        lacunas=["caminho_ausente"],
                        proxima_acao_sugerida={"acao": "informar_caminho",
                                               "necessidade_aprovacao": False},
                        resultado={"tipo": "developer_autorizacao_pendente", "nome": nome,
                                   "mensagem": msg})

    def resp_falha_autorizacao(self, sol, nome, motivo) -> Resposta:
        return Resposta(id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
                        lacunas=["autorizacao_falhou"],
                        proxima_acao_sugerida={"acao": "corrigir_caminho",
                                               "necessidade_aprovacao": False},
                        resultado={"tipo": "developer_fail_closed",
                                   "mensagem": "Não autorizei %r: %s. Sem invenção de estrutura."
                                   % (nome, redigir(motivo))})

    # -- parser determinístico de patch ---------------------------------------
    def _detectar_patch(self, texto: str):
        """Extrai (arquivo, de, para) de um pedido de PROPOSTA de troca literal.
        Exige aspas para determinismo: trocar/substituir "X" por "Y" ... <arquivo.ext>.
        Retorna None se não for um pedido de patch inequívoco."""
        # 1) forma com aspas (preferida, mais robusta)
        m = re.search(r"(?:trocar|troque|troca|substituir|substitua)\s+"
                      r"[\"'“‘](.+?)[\"'”’]\s+por\s+"
                      r"[\"'“‘](.+?)[\"'”’]", texto, re.I | re.S)
        de = para = None
        if m:
            de, para = m.group(1), m.group(2)
        else:
            # 2) fallback sem aspas: "o texto <X> ... trocar/substituir por <Y>"
            m2 = re.search(
                r"texto\s+(.+?)\s+e?\s*(?:proponha\s+)?(?:trocar|troque|substituir|substitua)"
                r"\s+por\s+(.+?)(?:[.\n]|\s+apenas\b|\s+n[aã]o\b|$)", texto, re.I | re.S)
            if m2:
                de, para = m2.group(1).strip(), m2.group(2).strip()
        if not de:
            return None
        mf = re.search(r"\b([\w./\-]+\.(?:html?|py|jsx?|tsx?|java|css|md|txt|json))\b", texto, re.I)
        if not mf:
            return None
        # Rede de segurança: se o alvo não existir literalmente no arquivo real, propor_patch
        # devolve NEEDS_MORE (sem inventar); este parser nunca aplica nada.
        return mf.group(1), de, para

    # -- listagem read-only contida -------------------------------------------
    def listar_arquivos(self, ident, limite: int = MAX_ARQUIVOS_RESPOSTA) -> list:
        pol = ident.politica()
        out = []
        pilha = [(ident.caminho, 0)]
        while pilha and len(out) < MAX_LISTAGEM:
            atual, prof = pilha.pop()
            try:
                entradas = sorted(os.scandir(atual), key=lambda e: e.name)
            except OSError:
                continue
            for e in entradas:
                try:
                    if e.is_symlink():
                        continue
                    if e.is_dir():
                        if e.name not in ident.ignore_dirs and prof < MAX_LIST_DEPTH:
                            pilha.append((e.path, prof + 1))
                        continue
                    if not e.is_file():
                        continue
                    if e.name.startswith("."):       # ignora dotfiles-ruído (.DS_Store, etc.)
                        continue
                except OSError:
                    continue
                rel = os.path.relpath(e.path, ident.caminho)
                if pol.resolver_leitura(rel) is not None:
                    out.append(rel)
        # Profundidade primeiro: arquivos de topo (index.html, README…) antes de assets/*.
        return sorted(out, key=lambda r: (r.count(os.sep), r))[:limite]

    # -- ponto de entrada do runtime ------------------------------------------
    def atender(self, solicitacao: Solicitacao, texto: str, contexto_anterior=None) -> Resposta:
        di = self.detectar(texto)
        # Mutação DIRIGIDA sem intenção read-only e que NÃO é uma SubstituirTexto reconhecida
        # (essa é tratada antes, pelo JarvisCore) → capability mutável gated/desconectada.
        if di.capabilities_mutaveis and not di.readonly:
            return self._resp_mutacao(solicitacao, di)
        ident = self._resolver(_norm(texto))
        if ident is None:
            # Fase 5.3 — PROJECT CATALOG: se a sessão ainda não autorizou, mas o texto cita um
            # projeto CATALOGADO (conhecido), resolve nome/alias → caminho e AUTO-AUTORIZA para
            # workspace.read APENAS (nunca mutação). Ambíguo → pergunta; indisponível/desconhecido
            # → fail-closed, SEM procurar no filesystem.
            cat = self.catalog.resolver_em_texto(texto)
            if cat.status == "ambiguo":
                return self._resp_catalogo_ambiguo(solicitacao, cat.candidatos)
            if cat.status == "indisponivel":
                return self._resp_catalogo_indisponivel(solicitacao, cat.entrada)
            if cat.status == "encontrado":
                try:
                    ident = self.autorizar(cat.entrada.nome, cat.entrada.caminho_canonico)
                except WorkspaceError:
                    return self._resp_catalogo_indisponivel(solicitacao, cat.entrada)
        if ident is None:
            return self._resp_nao_autorizado(solicitacao, di)
        snap = snapshot(ident, audit=self.audit)
        if not snap.acessivel:
            return self._resp_inacessivel(solicitacao, ident)
        idx = indexar(ident, audit=self.audit)
        rep = investigar(ident, idx, texto, audit=self.audit)
        arquivos_reais = self.listar_arquivos(ident)
        exts = {}
        for a in arquivos_reais:
            e = os.path.splitext(a)[1].lower() or "(sem ext)"
            exts[e] = exts.get(e, 0) + 1
        resultado = {
            "tipo": "developer_readonly",
            "project_id": ident.project_id,
            "caminho_canonico": ident.caminho,
            "git": snap.git.to_dict() if snap.git else None,
            "linguagens_marcadores": {s.tecnologia: list(s.evidencias) for s in snap.stack},
            "extensoes_observadas": dict(sorted(exts.items(), key=lambda kv: -kv[1])),
            "arquivos_reais": arquivos_reais,
            "freshness": rep.freshness,
            "instrucoes_locais": [i.caminho_rel for i in snap.instrucoes][:8],
            "observado": [f.afirmacao for f in rep.findings][:10],
            "hipoteses": [{"hipotese": h.hipotese, "confianca": h.confianca,
                           "o_que_falta": h.o_que_falta} for h in rep.hipoteses],
            "lacunas": [g.descricao for g in rep.lacunas],
        }
        # COMPOSIÇÃO read-only — roda TODAS as capacidades que o pedido sinaliza.
        norm = _norm(texto)
        # A) LEITURA multi-arquivo: lê TODOS os arquivos citados (não só o primeiro).
        citados = self._arquivos_citados(texto)
        if citados and (self._cue_leitura(norm) or self._cue_comparacao(norm)):
            lidos = [self.ler_arquivo(ident, rel) for rel in citados]
            resultado["arquivos_lidos"] = lidos
            resultado["arquivo_lido"] = lidos[0]              # compat com resposta antiga
            # C) COMPARAÇÃO baseada no conteúdo REAL lido (quando pedida e ≥2 arquivos).
            if self._cue_comparacao(norm) and len([x for x in lidos if x.get("lido")]) >= 2:
                resultado["comparacao"] = self._comparar(lidos)
        # B) BUSCA textual read-only dentro do workspace autorizado.
        termo_busca = self._detectar_busca(texto)
        if termo_busca:
            resultado["busca"] = self.buscar_texto_workspace(ident, termo_busca)
        # B') TERMINAL SEGURO (Fase 3.1): traduz uma intenção NATURAL de leitura para um argv
        # read-only FIXO (nunca texto livre ao shell) e executa preso à raiz autorizada. Aditivo:
        # não substitui os caminhos determinísticos; só anexa `execucao` quando há intenção clara.
        argv = traduzir_intencao(texto)
        if argv is not None:
            resultado["execucao"] = self.executar_comando(
                ident, argv, correlation_id=solicitacao.id).to_dict()
        # D) ANÁLISE SEMÂNTICA (interpretação OU avaliação/revisão aberta): coleta evidência real
        # → LLM local grounded. Cobre pedidos naturais de review sem exigir prompts artificiais.
        if self._detectar_semantica(norm) or self._detectar_avaliacao_aberta(norm):
            evid = self._coletar_evidencia(ident, texto, citados)
            resultado["analise_semantica"] = self.analisar_semantica(
                ident, texto, evid, contexto_anterior=contexto_anterior)

        # PATCH PROPOSAL (Fase 5): troca literal determinística sobre arquivo REAL.
        patch_spec = self._detectar_patch(texto)
        if patch_spec is not None:
            arquivo, de, para = patch_spec
            alvos = [arquivo] if arquivo in idx.arquivos else []
            plan_p = planejar(ident, idx, rep, objetivo=texto, alvos=alvos, audit=self.audit)
            prop = propor_patch(ident, idx, rep, plan_p, [SubstituirTexto(arquivo, de, para)],
                                objetivo=texto, audit=self.audit)
            resultado["patch_proposal"] = {
                "proposal_signature": prop.proposal_signature(), "status": prop.status,
                "freshness": prop.freshness, "confidence": prop.confidence,
                "capabilities_futuras": list(prop.capabilities_required),
                "files": [{"caminho_rel": f.caminho_rel, "operation": f.operation,
                           "status": f.status, "source_sha256": f.source_sha256,
                           "diff": f.diff, "warnings": list(f.warnings)} for f in prop.files],
                "nota": "PROPOSTA — NÃO APLICADA; execução/aprovação indisponíveis nesta fase.",
                "render": prop.render(),
            }
            resultado["avisos"] = resultado.get("avisos", []) + (
                ["'aplicar' solicitado NÃO executado: Fase 5 só propõe (read-only)."]
                if di.capabilities_mutaveis else [])

        plano = None
        if di.quer_plano:
            plano = planejar(ident, idx, rep, objetivo=texto, audit=self.audit)
            resultado["plano"] = {
                "status": plano.status, "freshness": plano.freshness,
                "confianca": plano.confianca,
                "operacoes": [{"tipo": o.tipo, "target": o.target,
                               "capability_futura": o.capability_futura, "risco": o.risco,
                               "classificacao": o.classificacao} for o in plano.operacoes],
                "capabilities_futuras": list(plano.capabilities_futuras),
                "assinatura": plano.assinatura(),
                "nota": "PROPOSTA — não aplicada, não executada, não aprovada; "
                        "nenhuma capability mutável concedida.",
            }
        avisos = []
        if di.capabilities_mutaveis:
            avisos.append("Pedido inclui capability mutável (%s): NÃO executada. A única escrita "
                          "conectada é a substituição literal de texto, que exige proposta + "
                          "aprovação humana explícita. commit≠push; write≠network/install/"
                          "publish/secrets." % ", ".join(di.capabilities_mutaveis))
        if not arquivos_reais:
            avisos.append("Nenhum arquivo real encontrado no boundary autorizado.")
        resultado["avisos"] = avisos
        # MENSAGEM humana (o dashboard renderiza `resultado.mensagem`; sem ela a resposta fica
        # "não legível"). Resume a evidência REAL: arquivo lido/título, arquivos, plano/patch.
        # Se houve ANÁLISE SEMÂNTICA, a resposta grounded do LLM é a mensagem principal.
        sem = resultado.get("analise_semantica")
        if sem and sem.get("resposta"):
            resultado["mensagem"] = sem["resposta"]
            resultado["provenance"] = {"fonte": "developer_runtime + %s" % sem["fonte"],
                                       "capability": CAPABILITY_READ, "indexado_em": idx.indexado_em}
            fontes = ["workspace:%s" % redigir(ident.caminho)] + [
                "arquivo:%s" % e["arquivo"] for e in sem.get("evidencias", [])]
            self.audit.registrar(correlation_id=ident.project_id, task_id=ident.project_id,
                                 actor="developer_runtime", intent="developer.runtime.semantica",
                                 capability=CAPABILITY_READ, risk="baixo", decision=PERMITIDO,
                                 status="sucesso", error=None)
            return Resposta(id=solicitacao.id, status="sucesso", confianca=rep.confianca_geral,
                            fontes=fontes, evidencias=fontes[:MAX_ARQUIVOS_RESPOSTA],
                            lacunas=[g.descricao for g in rep.lacunas][:3],
                            proxima_acao_sugerida={"acao": "aprofundar", "necessidade_aprovacao": False},
                            resultado=resultado)
        partes = ["Projeto %s (somente leitura)." % ident.nome]
        produziu = False
        # leituras (multi-arquivo)
        lidos = resultado.get("arquivos_lidos") or ([resultado["arquivo_lido"]]
                                                    if resultado.get("arquivo_lido") else [])
        for al in lidos:
            produziu = True
            if al.get("lido"):
                det = []
                if al.get("titulo"):
                    det.append("título %r" % al["titulo"])
                if al.get("elementos_estruturais"):
                    det.append("elementos %s" % ", ".join(al["elementos_estruturais"][:6]))
                partes.append("Li %s (%s)." % (al["caminho_rel"], "; ".join(det) or "sem título"))
            else:
                partes.append("Não consegui ler %s: %s (nada inventado)."
                              % (al.get("caminho_rel"), al.get("motivo")))
        # comparação
        comp = resultado.get("comparacao")
        if comp:
            produziu = True
            partes.append("Comparação %s: %s." % (" vs ".join(comp["arquivos"]),
                          "; ".join(comp["diferencas"]) or "sem diferenças no conteúdo lido"))
        # busca textual
        bu = resultado.get("busca")
        if bu is not None:
            produziu = True
            if bu["total_ocorrencias"]:
                amostra = "; ".join("%s:%d '%s'" % (o["arquivo"], o["linha"], o["trecho"][:50])
                                    for o in bu["ocorrencias"][:4])
                partes.append("Busca por %r: %d ocorrência(s) em %s. Trechos: %s."
                              % (bu["termo"], bu["total_ocorrencias"],
                                 ", ".join(bu["arquivos_com_ocorrencia"]), amostra))
            else:
                partes.append("Busca por %r: nenhuma ocorrência real nos arquivos do workspace."
                              % bu["termo"])
        # investigação (só quando pedida) — evidência real, honesta se insuficiente
        if self._cue_investigacao(norm):
            produziu = True
            obs = resultado.get("observado") or []
            hip = resultado.get("hipoteses") or []
            if obs:
                partes.append("OBSERVADO: %s." % "; ".join(obs[:3]))
            else:
                partes.append("OBSERVADO: sem evidência de código indexável (título/estrutura "
                              "vêm da leitura); não confirmo padrões sem evidência.")
            if hip:
                partes.append("HIPÓTESE: %s." % "; ".join(h["hipotese"][:120] for h in hip[:2]))
            if resultado.get("lacunas"):
                partes.append("LACUNA: %s" % resultado["lacunas"][0])
        # plano / patch
        pl_res = resultado.get("plano")
        if pl_res:
            produziu = True
            if pl_res["operacoes"]:
                partes.append("Plano (PROPOSTA, não aplicada): %s, %d operação(ões)."
                              % (pl_res["status"], len(pl_res["operacoes"])))
            else:
                partes.append("Plano: %s — sem mudança concreta sustentada por evidência "
                              "suficiente (não invento)." % pl_res["status"])
        pp_res = resultado.get("patch_proposal")
        if pp_res:
            produziu = True
            partes.append("Proposta de patch: %s (%d arquivo(s)); NÃO aplicada."
                          % (pp_res["status"], len(pp_res["files"])))
        # terminal read-only: apresenta a saída REAL ou a NEGAÇÃO do boundary — nunca silencia o
        # resultado nem cai no inventário genérico quando houve decisão do terminal.
        ex = resultado.get("execucao")
        if ex is not None:
            produziu = True
            cmd = " ".join(ex.get("argv") or [])
            if not ex.get("permitido"):
                partes.append("Terminal: `%s` NEGADO pela política somente-leitura (%s). "
                              "Nada foi executado." % (redigir(cmd), ex.get("motivo")))
            else:
                saida = redigir((ex.get("stdout") or "").strip())[:MAX_SAIDA_TERMINAL_MSG]
                partes.append("Terminal `%s` → exit %s%s:\n%s" % (
                    redigir(cmd), ex.get("rc"),
                    " (saída truncada)" if (ex.get("truncado_stdout") or len(
                        (ex.get("stdout") or "").strip()) > MAX_SAIDA_TERMINAL_MSG) else "",
                    saida or "(sem saída)"))
                if ex.get("rc") not in (0, None) and (ex.get("stderr") or "").strip():
                    partes.append("stderr: %s" % redigir(
                        ex["stderr"].strip())[:MAX_STDERR_TERMINAL_MSG])
        if not produziu:
            partes.append("Arquivos reais (%d): %s." % (len(arquivos_reais),
                          ", ".join(arquivos_reais[:6])))
        resultado["mensagem"] = " ".join(partes)
        resultado["provenance"] = {"fonte": "developer_runtime (Fases 1-4 read-only)",
                                   "capability": CAPABILITY_READ,
                                   "indexado_em": idx.indexado_em}

        fontes = ["workspace:%s" % redigir(ident.caminho)]
        if snap.git and snap.git.is_repo:
            fontes.append("git:%s@%s" % (snap.git.branch or "detached", (snap.git.head or "")[:12]))
        fontes += ["arquivo:%s" % a for a in arquivos_reais[:MAX_ARQUIVOS_RESPOSTA]]
        status = "sucesso" if (di.quer_plano is False or plano.status != PLAN_NEEDS_INVESTIGATION
                               ) else "parcial"
        proxima = {"acao": "revisar proposta" if plano else "aprofundar investigacao",
                   "necessidade_aprovacao": False}
        self.audit.registrar(correlation_id=ident.project_id, task_id=ident.project_id,
                             actor="developer_runtime", intent="developer.runtime.readonly",
                             capability=CAPABILITY_READ, risk="baixo", decision=PERMITIDO,
                             status="sucesso", error=None)
        return Resposta(id=solicitacao.id, status=status, confianca=rep.confianca_geral,
                        fontes=fontes, evidencias=fontes[:MAX_ARQUIVOS_RESPOSTA],
                        lacunas=[g.descricao for g in rep.lacunas][:5],
                        proxima_acao_sugerida=proxima, resultado=resultado)

    # -- respostas fail-closed / gated ----------------------------------------
    def _resp_nao_autorizado(self, sol, di) -> Resposta:
        alvo = di.projeto_hint or "(não identificado)"
        self.audit.registrar(correlation_id=sol.id, task_id=None, actor="developer_runtime",
                             intent="developer.runtime.denied", capability=CAPABILITY_READ,
                             risk="baixo", decision=NEGADO, status="erro",
                             error="projeto_nao_autorizado")
        msg = ("Não consegui acessar o projeto %r: ele não está registrado/autorizado no "
               "Workspace Registry do runtime. Não vou inventar estrutura nem gerar uma "
               "proposta hipotética. Autorize o projeto explicitamente (nome → caminho) e "
               "tente de novo." % alvo)
        return Resposta(id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
                        lacunas=["projeto_nao_autorizado"],
                        proxima_acao_sugerida={"acao": "autorizar_projeto",
                                               "necessidade_aprovacao": False},
                        resultado={"tipo": "developer_fail_closed", "mensagem": msg,
                                   "projetos_autorizados": list(self.projetos_autorizados())})

    def _resp_catalogo_ambiguo(self, sol, candidatos) -> Resposta:
        """Fase 5.3 — o nome citado resolve para MAIS DE UM projeto catalogado: pergunta qual,
        nunca escolhe silenciosamente. Read-only, sem gate, sem acessar nada."""
        nomes = ", ".join(candidatos)
        self.audit.registrar(correlation_id=sol.id, task_id=None, actor="developer_runtime",
                             intent="developer.catalog.ambiguo", capability=CAPABILITY_READ,
                             risk="baixo", decision=NEGADO, status="parcial",
                             error="catalogo_ambiguo")
        msg = ("Há mais de um projeto conhecido com esse nome/alias: %s. Qual deles? "
               "(não vou escolher por você)." % nomes)
        return Resposta(id=sol.id, status="parcial", confianca="alta", fontes=[], evidencias=[],
                        lacunas=["catalogo_ambiguo"],
                        proxima_acao_sugerida={"acao": "desambiguar_projeto",
                                               "necessidade_aprovacao": False},
                        resultado={"tipo": "developer_catalogo_ambiguo", "mensagem": msg,
                                   "candidatos": list(candidatos)})

    def _resp_catalogo_indisponivel(self, sol, entrada) -> Resposta:
        """Fase 5.3 — o projeto está no catálogo, mas o caminho não existe/está inacessível AGORA.
        Fail-closed: não procura no filesystem, não inventa."""
        nome = getattr(entrada, "nome", "(desconhecido)")
        self.audit.registrar(correlation_id=sol.id, task_id=None, actor="developer_runtime",
                             intent="developer.catalog.indisponivel", capability=CAPABILITY_READ,
                             risk="baixo", decision=NEGADO, status="erro",
                             error="catalogo_indisponivel")
        msg = ("O projeto %r está no catálogo, mas o caminho configurado não existe/está "
               "inacessível agora. Não vou procurar no seu computador. Verifique o caminho "
               "cadastrado e tente de novo." % nome)
        return Resposta(id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
                        lacunas=["catalogo_indisponivel"],
                        proxima_acao_sugerida={"acao": "verificar_caminho_catalogo",
                                               "necessidade_aprovacao": False},
                        resultado={"tipo": "developer_fail_closed", "mensagem": msg,
                                   "projeto": nome})

    def _resp_inacessivel(self, sol, ident) -> Resposta:
        return Resposta(id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
                        lacunas=["projeto_inacessivel"],
                        proxima_acao_sugerida={"acao": "verificar_caminho",
                                               "necessidade_aprovacao": False},
                        resultado={"tipo": "developer_fail_closed",
                                   "mensagem": "Projeto %s registrado mas inacessível agora; "
                                   "sem estrutura inventada." % ident.project_id})

    def _resp_mutacao(self, sol, di) -> Resposta:
        caps = ", ".join(di.capabilities_mutaveis)
        self.audit.registrar(correlation_id=sol.id, task_id=None, actor="developer_runtime",
                             intent="developer.runtime.mutacao_gated", capability=caps,
                             risk="alto", decision=NEGADO, status="erro",
                             error="capability_mutavel_nao_conectada")
        msg = ("Essa operação é MUTÁVEL (%s) e NÃO está entre as capabilities conectadas: nada "
               "foi executado, nenhum arquivo alterado, nenhum Git mutável. A única escrita "
               "conectada hoje é a substituição literal de texto num arquivo — peça no formato "
               "troque \"X\" por \"Y\" no <arquivo> e aplique, que eu mostro o diff e peço sua "
               "aprovação antes de escrever. write≠network/install/publish/secrets; "
               "git.commit≠git.push." % caps)
        return Resposta(id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
                        lacunas=["capability_mutavel_gated"],
                        proxima_acao_sugerida={"acao": "requer_aprovacao_e_fase5",
                                               "necessidade_aprovacao": True},
                        resultado={"tipo": "developer_mutacao_gated", "mensagem": msg,
                                   "capabilities_futuras": list(di.capabilities_mutaveis)})
