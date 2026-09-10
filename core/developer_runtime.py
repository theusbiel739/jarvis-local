"""Jarvis Developer — Fase 4.5 (Runtime Read-Only Integration).

Liga o pipeline chat/dashboard → runtime ao fluxo Developer SOMENTE LEITURA das Fases 0-4,
SEM criar segundo sistema de autorização e SEM conectar nenhuma capability mutável.

Para um pedido explicitamente read-only sobre um projeto AUTORIZADO ("investigue o projeto X",
"abra o projeto", "liste os arquivos reais", "onde está a integração com IA?", "proponha uma
melhoria sem editar"), encadeia:

    WorkspaceRegistry → snapshot → CodebaseIndex → InvestigationReport → ChangePlan

com proveniência real (project_id, caminho canônico, estado Git, linguagens, arquivos/evidências
reais, freshness, OBSERVADO/HIPÓTESE/LACUNA). NUNCA inventa arquivos: fail-closed quando o
projeto não está registrado/acessível.

Governança preservada:
  - `workspace.read` é BAIXO risco e não passa pelo Approval Gate genérico.
  - Editar/commit/push permanecem capabilities mutáveis gated (Fase 5 inexistente): declaradas,
    nunca executadas, aprovação nunca fabricada. write≠network/install/git/publish/secrets;
    git.commit≠git.push (matriz da Fase 0).
  - Detecção determinística: "proponha uma mudança" (plano) ≠ "aplique/edite/commit/push".

Composição pura das Fases 0-4 + `contract.Resposta`/`audit`. Sem I/O de rede, sem subprocess
de projeto (a inspeção Git read-only é da Fase 1). Autorização de projeto é EM MEMÓRIA/runtime.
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
from .developer_contract import GIT_COMMIT, GIT_PUSH, WRITE
from .investigation import investigar
from .planning import PLAN_NEEDS_INVESTIGATION, PLAN_READY, planejar
from .patch_proposal import PATCH_READY, SubstituirTexto, propor_patch
from .workspace import IGNORE_DIRS, WorkspaceError, WorkspaceRegistry, snapshot

DEVELOPER_MODULE = "developer"
CAPABILITY_READ = "workspace.read"

MAX_LISTAGEM = 200          # teto de arquivos numa listagem read-only
MAX_LIST_DEPTH = 4
MAX_ARQUIVOS_RESPOSTA = 12  # arquivos reais mostrados na resposta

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
    """Adaptador runtime→Developer. Detecta pedidos read-only, resolve projeto AUTORIZADO
    (em memória) e encadeia as Fases 1-4. Fail-closed e sem capability mutável conectada."""

    def __init__(self, audit: Optional[AuditTrail] = None) -> None:
        self.audit = audit if audit is not None else AuditTrail()
        self.registry = WorkspaceRegistry(audit=self.audit)
        self._nomes: dict = {}        # nome_lower -> project_id (autorização em memória)

    # -- autorização explícita (em memória/runtime) ---------------------------
    def autorizar(self, nome: str, caminho: str):
        """Registra um projeto no WorkspaceRegistry e mapeia seu nome → id (em memória).
        Fail-closed: caminho inexistente/inacessível levanta WorkspaceError (não inventa)."""
        ident = self.registry.registrar(nome, caminho)
        self.registry.abrir(ident.project_id)
        self._nomes[_norm(nome)] = ident.project_id
        return ident

    def projetos_autorizados(self) -> tuple:
        return tuple(sorted(self._nomes))

    def _resolver(self, norm_texto: str):
        for nome_l, pid in self._nomes.items():
            if re.search(r"\b" + re.escape(nome_l) + r"\b", norm_texto):
                return self.registry.obter(pid)
        return None

    # -- detecção determinística ----------------------------------------------
    def detectar(self, texto: str) -> DevIntent:
        norm = _norm(texto)
        nome_autorizado = any(re.search(r"\b" + re.escape(n) + r"\b", norm) for n in self._nomes)
        tem_cue = any(c in norm for c in _CUES_ESTRUTURAIS)
        tem_verbo = any(v in norm for v in _VERBOS_READONLY)
        # Developer só quando há sinal estrutural forte: nome autorizado, OU cue+verbo.
        is_dev = nome_autorizado or (tem_cue and tem_verbo)
        # capabilities mutáveis DIRIGIDAS (não negadas)
        caps_mut = []
        for termo, cap in _MUTACAO:
            m = re.search(r"\b" + re.escape(termo), norm)
            if m and not _negado(norm, m.start()):
                caps_mut.append(cap)
        # Read-only exige verbo read-only REAL; ou pedido Developer SEM mutação dirigida.
        # "edite o arquivo do projeto X" (só verbo mutável) NÃO é read-only → gated.
        readonly = tem_verbo or (is_dev and not caps_mut)
        quer_plano = any(t in norm for t in ("propon", "propor", "plano", "melhoria", "melhorar"))
        proj = None
        m = re.search(r"\b(?:projeto|repositorio|repo)\s+(?:local\s+)?([a-z0-9_\-]{2,})", norm)
        if m:
            proj = m.group(1)
        return DevIntent(is_dev, readonly, proj, tuple(dict.fromkeys(caps_mut)), quer_plano)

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
        msg = ("Workspace autorizado (somente leitura, não persistente): %s → %s. "
               "Agora você pode pedir para investigar/listar/propor patch nesse projeto."
               % (ident.nome, ident.caminho))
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
    def atender(self, solicitacao: Solicitacao, texto: str) -> Resposta:
        di = self.detectar(texto)
        # Mutação DIRIGIDA sem intenção read-only → capability mutável gated (Fase 5 inexistente).
        if di.capabilities_mutaveis and not di.readonly:
            return self._resp_mutacao(solicitacao, di)
        ident = self._resolver(_norm(texto))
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
            avisos.append("Pedido inclui capability mutável (%s): NÃO executada; exige aprovação "
                          "humana e execução (Fase 5) não conectada. commit≠push; write≠network/"
                          "install/publish/secrets." % ", ".join(di.capabilities_mutaveis))
        if not arquivos_reais:
            avisos.append("Nenhum arquivo real encontrado no boundary autorizado.")
        resultado["avisos"] = avisos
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
        msg = ("Essa operação é MUTÁVEL (%s) e exige aprovação humana + execução autorizada. "
               "A execução/aplicação (Fase 5) NÃO está conectada: nada foi executado, nenhum "
               "arquivo alterado, nenhum Git mutável. write≠network/install/publish/secrets; "
               "git.commit≠git.push." % caps)
        return Resposta(id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
                        lacunas=["capability_mutavel_gated"],
                        proxima_acao_sugerida={"acao": "requer_aprovacao_e_fase5",
                                               "necessidade_aprovacao": True},
                        resultado={"tipo": "developer_mutacao_gated", "mensagem": msg,
                                   "capabilities_futuras": list(di.capabilities_mutaveis)})
