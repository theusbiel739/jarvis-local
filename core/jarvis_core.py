"""Jarvis Core — orquestração mínima da Fase 2.

Fluxo (ARCHITECTURE.md — "Fluxo de uma solicitação"):
1. recebe o texto do usuário (via Chat Gateway / CLI);
2. identifica intenção e risco;
3. recupera contexto mínimo (Memory — stub na Fase 2);
4. constrói a Solicitação conforme o CORE_CONTRACT;
5. roteia ao especialista adequado;
6. como nenhum especialista está implementado, devolve uma Resposta
   estruturada informando indisponibilidade — sem executar nada.

O Core não executa ações externas nem inventa fatos. Dependências são
injetáveis (classificador, registro, risco, memória) para manter baixo
acoplamento e permitir evolução por fases.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import re
import unicodedata
from typing import Optional

from .contract import Solicitacao, Resposta
from .audit import (AuditTrail, PERMITIDO, NEGADO, PENDENTE_APROVACAO, APROVADO, RECUSADO,
                    redigir)
from . import policy
from .intent import IntentClassifier, RuleBasedIntentClassifier
from .modules import ModuleRegistry, ModuleInfo
from .risk import RiskAssessor, KeywordRiskAssessor
from .memory import ContextProvider, MemoryStub, MKBContextProvider
from .approval import ApprovalGate, ApprovalParser, RegistroAprovacao
from .specialists import (
    Specialist, StudySpecialist, ResearchSpecialist, CareerSpecialist, JobHunterSpecialist,
    resposta_web_bloqueada,
)
from .attachment_contract import (
    LACUNA_OPERACAO_NAO_SUPORTADA, LACUNA_WEB_BLOQUEADA, RESTRICAO_CONVERSA_PROTEGIDA,
    TEXTO_APROVACAO_PROTEGIDA, TEXTO_DEVELOPER_PROTEGIDA, TEXTO_WEB_PROTEGIDA,
)
from .brain_gateway import BrainGateway
from .ollama import OllamaClient
from .web_search import WebSearcher
from .document_reader import DocumentReader
from .assisted_application import AssistedApplication
from .working_memory import WorkingMemory
from .debug_loop import HYPOTHESIS_READY, detectar_comando_debug, texto_sessao
from .roteamento_conversa import (DOMINIOS, RESTRICAO_HERDADO, RESTRICAO_TRANSFORMACAO,
                                  dominio_herdado, eh_followup_contextual, mudanca_explicita,
                                  transformacao)
from .proveniencia import (FONTE_DEVELOPER, FONTE_MKB, FONTE_PERFIL, FONTE_WEB,
                           FONTE_ARQUIVO_LOCAL, derivada, sistema)
from .post_patch_validation import (VALIDATED, VALIDATION_DENIED, VALIDATION_FAILED,
                                    VALIDATION_UNAVAILABLE)
from .operational_history import (
    OperationalHistory, APROVACAO_CRIADA, APROVACAO_CONCEDIDA, APROVACAO_RECUSADA,
    OLLAMA_CHAMADA, OLLAMA_ERRO, PDF_LIDO, PDF_ERRO,
    DOCUMENTO_LIDO, DOCUMENTO_ERRO,
    PESQUISA_WEB_INICIADA, PESQUISA_WEB_CONCLUIDA, PESQUISA_WEB_ERRO,
    CARREIRA_ANALISADA, CURRICULO_ANALISADO, ENTREVISTA_GERADA,
    VAGAS_PESQUISADAS, VAGAS_ENCONTRADAS, VAGAS_NAO_ENCONTRADAS,
    CANDIDATURA_ASSISTIDA_INICIADA, CANDIDATURA_ASSISTIDA_CONCLUIDA,
    CANDIDATURA_ASSISTIDA_ERRO, CORE_ERRO,
)


# DEC-078 — módulos cuja capacidade É a web: indisponíveis na conversa protegida.
_MODULOS_WEB = ("research", "job_hunter")

# DEC-081 — módulos cuja capacidade É uma fonte proibida: qualquer resposta que eles produzam (e
# que não tenha sido declarada como fluxo do sistema) usa essa fonte. Estrutural: diz respeito a
# QUAL código executou, nunca ao texto da resposta.
_FONTES_DO_MODULO = {
    "research": (FONTE_WEB,),
    "job_hunter": (FONTE_WEB,),
    "career": (FONTE_PERFIL, FONTE_MKB, FONTE_ARQUIVO_LOCAL),
    "developer": (FONTE_DEVELOPER,),
}


def _atualizar_dominio_ativo(working, inter) -> None:
    """M1D.4 — o turno de um especialista de domínio vira o domínio ativo da conversa (só RAM).
    Turno de transformação da resposta anterior não troca o domínio."""
    sol = getattr(inter, "solicitacao", None)
    if getattr(sol, "modulo", None) in DOMINIOS and \
            RESTRICAO_TRANSFORMACAO not in (getattr(sol, "restricoes", None) or ()):
        working.dominio_ativo = sol.modulo


def _declarar_linhagem_do_modulo(inter) -> None:
    """Completa a linhagem que ninguém declarou quando o módulo executado é, ele mesmo, uma
    fonte proibida. O que já foi declarado (fluxo do sistema, Study) não é tocado; o resto fica
    sem linhagem e vira proveniência `NULL`."""
    resp = getattr(inter, "resposta", None)
    if resp is None or getattr(resp, "linhagem", None) is not None:
        return
    fontes = _FONTES_DO_MODULO.get(getattr(getattr(inter, "solicitacao", None), "modulo", None))
    if fontes:
        resp.linhagem = derivada(*fontes)


@dataclass
class Interacao:
    """Par Solicitação/Resposta de um turno, para exibição e teste."""

    solicitacao: Solicitacao
    resposta: Resposta
    # DEC-081 — proveniência decidida pelo Runtime para a mensagem deste turno. Fica no objeto
    # guardado pela WorkingMemory para que um turno seguinte que use esta resposta como contexto
    # herde a linhagem dela. Interna: fora de `to_dict`.
    proveniencia: Optional[str] = field(default=None, repr=False, compare=False)

    def to_dict(self) -> dict:
        return {
            "solicitacao": self.solicitacao.to_dict(),
            "resposta": self.resposta.to_dict(),
        }


class JarvisCore:
    def __init__(
        self,
        classificador: Optional[IntentClassifier] = None,
        registro: Optional[ModuleRegistry] = None,
        risco: Optional[RiskAssessor] = None,
        memoria: Optional[ContextProvider] = None,
        aprovacao: Optional[ApprovalGate] = None,
        parser_aprovacao: Optional[ApprovalParser] = None,
        especialistas: Optional[dict] = None,
        working: Optional[WorkingMemory] = None,
        history: Optional[OperationalHistory] = None,
        auditoria: Optional[AuditTrail] = None,
        developer=None,
        semantic_shadow=None,
        actor: str = "usuario_local",
    ) -> None:
        self.classificador = classificador or RuleBasedIntentClassifier()
        self.registro = registro or ModuleRegistry()
        self.risco = risco or KeywordRiskAssessor()
        # Provedor de contexto: por padrão consulta a MKB (somente leitura).
        self.memoria = memoria or MKBContextProvider()
        self.aprovacao = aprovacao or ApprovalGate()
        self.parser_aprovacao = parser_aprovacao or ApprovalParser()
        # Memória de trabalho (RAM): estado vivo da conversa e da pendência.
        self.working = working or WorkingMemory()
        # Histórico operacional (RAM): apenas eventos importantes.
        self.history = history or OperationalHistory()
        # Trilha de auditoria transversal (Sprint 3): ator/intenção/capability/risco/decisão/
        # resultado por correlation_id (=Solicitacao.id). NÃO substitui o history.
        # `is not None` (não `or`): AuditTrail tem __len__, logo uma trilha VAZIA injetada é
        # falsy e `or` a descartaria — honramos a instância injetada.
        self.auditoria = auditoria if auditoria is not None else AuditTrail()
        # Fase 4.5 — Developer read-only runtime. Adaptador determinístico que liga o chat ao
        # fluxo Workspace→Codebase→Investigation→Planning (Fases 1-4), SEM capability mutável.
        from .developer_runtime import DeveloperRuntime
        # Cliente semântico (Ollama) INJETADO em produção → análise semântica grounded real.
        # Indisponível em runtime → o DeveloperRuntime cai no fallback determinístico (nunca
        # inventa). Nos testes, injeta-se um fake/None para manter a suíte hermética.
        self.developer = developer if developer is not None else DeveloperRuntime(
            audit=self.auditoria, ollama=OllamaClient())
        # Fase 3.2 — liga o gate de aprovação Developer ao ApprovalGate COMPARTILHADO do Core
        # (ADAPTER; não cria segundo sistema de aprovação). Best-effort.
        try:
            self.developer.vincular_aprovacao(self.aprovacao)
        except Exception:   # noqa: BLE001
            pass
        self.actor = actor
        # Sprint 1.1 (DEC-044): Brain Gateway local. Criado só com os especialistas padrão;
        # especialistas injetados (testes) mantêm os próprios clientes.
        self.brain = None
        # Especialistas conectados por interface. Só o Study está ligado, com o
        # Ollama injetado e acesso à working memory (que ainda não usa).
        self.especialistas: dict = (
            especialistas if especialistas is not None
            else self._especialistas_padrao()
        )
        # ISOLAMENTO POR CONVERSA (QA pós-Conversation Modes): o estado TRANSITÓRIO
        # (clarificação, anáfora, aprovação, turnos) é uma WorkingMemory por conversation_id.
        # O runtime chama `ativar_conversa(conv_id)` antes de cada turno; a memória
        # persistente/MKB continua global (na persistência), como deve ser.
        self._workings = {"__sem_conversa__": self.working}
        self._conversa_ativa = "__sem_conversa__"   # Fase 3.2: conversa corrente (isolamento)
        self._sessao_estudo = None
        self._max_conversas_ram = 200
        # Contextual Intelligence v1 / Fase A: shadow state passivo. O builder apenas lê
        # estado já existente; o observer guarda metadados bounded, nunca contexto bruto.
        from .context_builder import ContextBuilder, ContextObserver
        self.context_builder = ContextBuilder()
        self.context_observer = ContextObserver()
        # Fase B: componente opcional e estritamente shadow. O servidor local injeta a
        # implementação padrão; testes podem injetar fake ou None sem mudar o Core.
        self.semantic_shadow = semantic_shadow
        self.semantic_observer = getattr(semantic_shadow, "observer", None)

    def configurar_sessao_estudo(self, *, candidatos, atual, iniciar, abrir_hoje,
                                  relogio=None) -> None:
        """Liga apenas o slice fixo de 25 min; sem executor, argv ou capability genérica."""
        self._sessao_estudo = {
            "candidatos": candidatos, "atual": atual, "iniciar": iniciar,
            "abrir_hoje": abrir_hoje,
            "relogio": relogio or (lambda: datetime.now(timezone.utc)),
        }

    @staticmethod
    def _pedido_sessao_estudo(texto: str) -> bool:
        normal = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
        normal = re.sub(r"[^a-z0-9 ]+", " ", normal.lower())
        normal = " ".join(normal.split())
        if normal.startswith("jarvis "):
            normal = normal[7:]
        return normal in {"vou estudar agora", "quero estudar agora", "vamos estudar",
                          "iniciar sessao de estudo"}

    @staticmethod
    def _identidade_tarefa(tarefa) -> dict:
        campos = ("titulo", "relacao", "contexto", "data", "hora", "ligacao")
        return {campo: tarefa.get(campo) for campo in campos} if isinstance(tarefa, dict) else {}

    def _resposta_sessao(self, sol, tipo, mensagem, *, status="erro", lacunas=None,
                         extra=None) -> Resposta:
        resultado = {"tipo": tipo, "mensagem": mensagem}
        if extra:
            resultado.update(extra)
        return Resposta(
            linhagem=sistema(), id=sol.id, status=status, confianca="alta", fontes=[],
            evidencias=[], lacunas=list(lacunas or []), resultado=resultado,
            proxima_acao_sugerida={"acao": "nenhuma", "necessidade_aprovacao": False})

    def _preparar_sessao_estudo(self) -> Interacao:
        sol_base = Solicitacao("iniciar_sessao_estudo", {}, "study", ["duracao_fixa_25_minutos"],
                               "baixo", False)
        if self._sessao_estudo is None:
            return Interacao(sol_base, self._resposta_sessao(
                sol_base, "sessao_estudo_indisponivel", "A sessão de estudo está indisponível.",
                lacunas=["sessao_estudo_nao_conectada"]))
        atual = self._sessao_estudo["atual"]()
        if atual and atual.get("status") == "ativa":
            return Interacao(sol_base, self._resposta_sessao(
                sol_base, "sessao_estudo_ja_ativa", "Já existe uma sessão de estudo em andamento.",
                status="parcial", extra={"sessao": atual}))
        candidatos = self._sessao_estudo["candidatos"]()
        if not candidatos:
            return Interacao(sol_base, self._resposta_sessao(
                sol_base, "sessao_estudo_sem_prioridade",
                "Não há prioridade de estudo confirmada e não vencida para hoje."))
        if len(candidatos) != 1:
            opcoes = [self._identidade_tarefa(t) for t in candidatos]
            return Interacao(sol_base, self._resposta_sessao(
                sol_base, "sessao_estudo_multiplas_prioridades",
                "Há mais de uma prioridade de estudo. Nenhuma foi escolhida automaticamente.",
                status="parcial", extra={"opcoes": opcoes}))
        agora = self._sessao_estudo["relogio"]()
        tarefa = self._identidade_tarefa(candidatos[0])
        contexto = {"tarefa": tarefa,
                    "aprovacao_expira_em": (agora + timedelta(minutes=5)).isoformat()}
        sol = Solicitacao("iniciar_sessao_estudo", contexto, "study",
                          ["duracao_fixa_25_minutos", "revalidar_antes_de_iniciar"],
                          "medio", True)
        reg = self.aprovacao.criar_pendencia(sol, ["inicia_sessao_interna_e_abre_dashboard"])
        self.working.definir_pendente(sol)
        self.history.registrar(APROVACAO_CRIADA, sol.id, sol.modulo,
                               "aprovação solicitada para sessão de estudo")
        self._auditar(sol, PENDENTE_APROVACAO, "pendente_aprovacao")
        resposta = Resposta(
            linhagem=sistema(), id=sol.id, status="pendente_aprovacao", confianca="alta",
            fontes=[], evidencias=[], lacunas=["aguardando_aprovacao_humana"], resultado=None,
            proxima_acao_sugerida={
                "acao": "confirmar_aprovacao", "aprovacao_id": sol.id,
                "pergunta": (f"Sua prioridade confirmada é {tarefa.get('titulo')}"
                             + (f", {tarefa.get('ligacao').lower()}" if tarefa.get("ligacao") else "")
                             + ". Preparar uma sessão de foco de 25 minutos? (sim/não)"),
                "necessidade_aprovacao": True})
        return Interacao(sol, resposta)

    def _executar_sessao_estudo(self, reg) -> Interacao:
        sol = reg.solicitacao
        cfg = self._sessao_estudo
        if cfg is None:
            return Interacao(sol, self._resposta_sessao(
                sol, "sessao_estudo_indisponivel", "A sessão de estudo está indisponível."))
        agora = cfg["relogio"]()
        try:
            expira = datetime.fromisoformat(sol.contexto_autorizado["aprovacao_expira_em"])
        except (KeyError, TypeError, ValueError):
            expira = agora
        if agora >= expira:
            return Interacao(sol, self._resposta_sessao(
                sol, "sessao_estudo_aprovacao_expirada",
                "A aprovação expirou. Nenhuma sessão foi iniciada."))
        esperado = self._identidade_tarefa(sol.contexto_autorizado.get("tarefa"))
        atuais = [self._identidade_tarefa(t) for t in cfg["candidatos"]()]
        if len(atuais) != 1 or atuais[0] != esperado:
            return Interacao(sol, self._resposta_sessao(
                sol, "sessao_estudo_contexto_alterado",
                "A prioridade mudou depois da aprovação. Nenhuma sessão foi iniciada."))
        ativa = cfg["atual"]()
        if ativa and ativa.get("status") == "ativa":
            return Interacao(sol, self._resposta_sessao(
                sol, "sessao_estudo_ja_ativa", "Já existe uma sessão de estudo em andamento.",
                status="parcial", extra={"sessao": ativa}))
        sessao = cfg["iniciar"](esperado, sol.id)
        try:
            abriu = cfg["abrir_hoje"]() is not False
        except Exception:  # noqa: BLE001 — sessão existe; relata a falha parcial da abertura
            abriu = False
        if not abriu:
            return Interacao(sol, self._resposta_sessao(
                sol, "sessao_estudo_iniciada_dashboard_falhou",
                "Sessão iniciada, mas o Dashboard Hoje não pôde ser aberto.", status="parcial",
                lacunas=["dashboard_hoje_nao_abriu"], extra={"sessao": sessao}))
        return Interacao(sol, self._resposta_sessao(
            sol, "sessao_estudo_iniciada", "Sessão de estudo de 25 minutos iniciada.",
            status="sucesso", extra={"sessao": sessao, "dashboard": "#/hoje"}))

    def usar_working(self, wm) -> None:
        """Aponta o Core E todos os especialistas (inclusive research/assistente aninhados)
        para a WorkingMemory `wm`. Troca atômica do estado transitório da conversa ativa."""
        self.working = wm
        vistos = set()

        def _apontar(obj):
            if obj is None or id(obj) in vistos:
                return
            vistos.add(id(obj))
            if hasattr(obj, "working"):
                obj.working = wm
            for attr in ("research", "assistente"):
                _apontar(getattr(obj, attr, None))
        for sp in self.especialistas.values():
            _apontar(sp)

    def ativar_conversa(self, conversation_id) -> None:
        """Seleciona (criando se preciso) a WorkingMemory da conversa e a ativa. Sem
        conversation_id → memória de trabalho padrão (compat com chamadas diretas)."""
        chave = conversation_id or "__sem_conversa__"
        self._conversa_ativa = chave          # Fase 3.2: id da conversa corrente (isolamento)
        wm = self._workings.get(chave)
        if wm is None:
            if len(self._workings) >= self._max_conversas_ram:      # cap de RAM (LRU simples)
                for k in list(self._workings):
                    if k != "__sem_conversa__":
                        self._workings.pop(k); break
            wm = WorkingMemory()
            self._workings[chave] = wm
        self.usar_working(wm)

    def esquecer_conversa(self, conversation_id) -> None:
        """Descarta o estado transitório de uma conversa (ex.: ao excluí-la). Não afeta
        outras conversas nem a memória persistente."""
        if conversation_id and conversation_id in self._workings:
            self._workings.pop(conversation_id, None)

    def _ultima_conclusao_developer(self):
        """Conclusão Developer imediatamente anterior desta conversa (para fidelidade de
        follow-up). Lê os turnos da WorkingMemory ativa; devolve a última `mensagem` de uma
        resposta cujo módulo foi 'developer' (ou None). Read-only, best-effort."""
        try:
            for it in reversed(self.working.turnos):
                sol = getattr(it, "solicitacao", None)
                resp = getattr(it, "resposta", None)
                if sol is not None and getattr(sol, "modulo", None) == "developer" and resp:
                    msg = (getattr(resp, "resultado", None) or {}).get("mensagem")
                    if msg:
                        return msg
        except Exception:   # noqa: BLE001 — contexto conversacional é best-effort
            return None
        return None

    def _autorizar_developer(self, nome: str, caminho) -> "Interacao":
        """Fase 5.1 — conduz a autorização explícita de workspace pelo chat, na MESMA instância.
        Com caminho → autoriza (fail-closed via WorkspaceRegistry); sem caminho → pede o caminho
        (nunca descobre/supõe). Read-only: nenhuma capability WRITE, nenhuma execução."""
        from .workspace import WorkspaceError
        sol = Solicitacao(intencao="developer.authorize", contexto_autorizado={},
                          modulo="developer", restricoes=["autorizacao_explicita"],
                          nivel_risco="baixo", necessidade_aprovacao=False)
        if not caminho:
            # Fase 5.3 — sem caminho no texto: tenta o PROJECT CATALOG (nome/alias → caminho
            # conhecido). Encontrado → autoriza read-only sem pedir caminho; ambíguo → pergunta;
            # desconhecido/indisponível → pede o caminho (fail-closed, sem descoberta de disco).
            cat = self.developer.catalog.resolver(nome)
            if cat.status == "encontrado":
                caminho = cat.entrada.caminho_canonico
            elif cat.status == "ambiguo":
                resp = self.developer._resp_catalogo_ambiguo(sol, cat.candidatos)
                self._auditar(sol, NEGADO, resp.status)
                return Interacao(sol, resp)
            else:
                self.working.definir_autorizacao_pendente(nome)
                resp = self.developer.resp_pedir_caminho(sol, nome)
                self._auditar(sol, PERMITIDO, resp.status)
                return Interacao(sol, resp)
        try:
            ident = self.autorizar_projeto_developer(nome, caminho)
        except WorkspaceError as exc:
            resp = self.developer.resp_falha_autorizacao(sol, nome, str(exc))
            self._auditar(sol, NEGADO, resp.status)
            return Interacao(sol, resp)
        resp = self.developer.resp_autorizado(sol, ident)
        self._auditar(sol, PERMITIDO, resp.status)
        return Interacao(sol, resp)

    def _preparar_mutacao_developer(self, texto_usuario: str, mut) -> "Interacao":
        """Fase 3.2 — monta PROPOSTA e abre WAITING_APPROVAL para UMA SubstituirTexto. Mostra
        projeto/arquivo/diff e deixa claro que NADA foi alterado. Não escreve."""
        arquivo, de, para, maxocc = mut
        sol = Solicitacao(intencao="developer.mutacao", contexto_autorizado={}, modulo="developer",
                          restricoes=["mutacao_gated", "aprovacao_vinculada"], nivel_risco="alto",
                          necessidade_aprovacao=False)
        ident = self.developer.resolver_ident(texto_usuario)
        if ident is None:
            resp = self.developer._resp_nao_autorizado(sol, self.developer.detectar(texto_usuario))
            self._auditar(sol, NEGADO, resp.status)
            return Interacao(sol, resp)
        prep = self.developer.preparar_mutacao(
            ident, arquivo, de, para, maxocc, self._conversa_ativa)
        if not prep.get("ok"):
            msg = ("Não posso propor essa alteração com segurança (%s). Nada foi alterado. "
                   "Revise o arquivo/trecho e proponha novamente." % prep.get("motivo"))
            resp = Resposta(id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
                            lacunas=[prep.get("motivo", "proposta_invalida")],
                            proxima_acao_sugerida={"acao": "revisar_proposta",
                                                   "necessidade_aprovacao": False},
                            resultado={"tipo": "developer_mutacao_nao_proposta", "mensagem": msg})
            self._auditar(sol, NEGADO, "erro")
            return Interacao(sol, resp)
        # IDENTIDADE CANÔNICA ÚNICA (correção Fase 3.2): a Solicitação SURFACED/PERSISTIDA do
        # turno É a própria solicitação de aprovação do DeveloperApprovalGate (id `approval-…`).
        # Assim `inter.solicitacao.id`, `working.solicitacao_pendente`, o ledger persistido
        # (via _bookkeeping_aprovacao) e a resolução por `sim` referenciam o MESMO id — sem
        # wrapper `req-…` órfão e sem mapeamento paralelo req↔approval.
        return self._abrir_waiting_mutacao(prep, ident, arquivo, de, para)

    def _abrir_waiting_mutacao(self, prep, ident, arquivo, de, para, *, preambulo="",
                               debug=None) -> "Interacao":
        """Abre WAITING_APPROVAL para uma proposta já preparada (humana ou do Debug Loop). A
        Solicitação do turno É a aprovação `approval-…` (identidade canônica). Não escreve."""
        pend = prep["pend"]
        sol_ap = self.aprovacao.registro(prep["approval_id"]).solicitacao
        self.working.definir_pendente(sol_ap)
        self.working.definir_mutacao_pendente(pend)
        msg = (preambulo + "PROPOSTA DE ALTERAÇÃO (nada foi alterado ainda).\n"
               "Projeto: %s\nArquivo: %s\nTrocar: %r → %r\n\nDiff:\n%s\n\n"
               "Aprova a aplicação desta alteração EXATA? Responda 'sim' ou 'não'."
               % (prep["project"], arquivo, de, para, prep["diff"]))
        resultado = {"tipo": "developer_mutacao_waiting_approval",
                     "estado": "WAITING_APPROVAL", "projeto": prep["project"],
                     "arquivo": arquivo, "diff": prep["diff"],
                     "source_sha256": prep["source_sha256"],
                     "new_sha256": prep["new_sha256"],
                     "approval_id": prep["approval_id"],
                     "alteracao_aplicada": False, "mensagem": msg}
        if debug is not None:
            resultado["debug"] = debug
        resp = Resposta(id=sol_ap.id, status="pendente_aprovacao", confianca="alta",
                        fontes=["workspace:%s" % redigir(ident.caminho)], evidencias=[],
                        lacunas=[], proxima_acao_sugerida={"acao": "aprovar_mutacao",
                                                           "necessidade_aprovacao": True},
                        resultado=resultado)
        self._auditar(sol_ap, PENDENTE_APROVACAO, "pendente_aprovacao")
        return Interacao(sol_ap, resp)

    def _resolver_mutacao_developer(self, reg, pend, aprovado) -> "Interacao":
        """Fase 3.2 — resolve a aprovação de uma mutação. 'não' → recusa (zero escrita). 'sim' →
        revalida prova/conversa/workspace/TOCTOU e executa (atômico + rollback). Uso único."""
        sol = reg.solicitacao
        self.working.limpar_mutacao_pendente()       # uso único: some após decidir
        if not aprovado:
            self.history.registrar(APROVACAO_RECUSADA, sol.id, "developer", "mutacao recusada")
            self._auditar(sol, RECUSADO, "erro")
            msg = "Alteração recusada. Nada foi alterado."
            resultado = {"tipo": "developer_mutacao_rejeitada", "estado": "REJECTED",
                         "alteracao_aplicada": False, "mensagem": msg}
            sessao = self.developer.debug.registrar_rejeicao(self.working, pend)
            if sessao is not None:                   # Developer 9: rejeição encerra a sessão
                self._registrar_debug(sol, sessao)
                resultado["debug"] = sessao.snapshot()
                resultado["mensagem"] = msg + texto_sessao(sessao)
            return Interacao(sol, Resposta(id=sol.id, status="erro", confianca="alta", fontes=[],
                             evidencias=[], lacunas=[], proxima_acao_sugerida={"acao": "nenhuma",
                             "necessidade_aprovacao": False},
                             resultado=resultado))
        try:
            ident = self.developer.registry.obter(pend["project_id"])
        except Exception:   # noqa: BLE001 — projeto não mais registrado → fail-closed
            ident = None
        res = self.developer.executar_mutacao_aprovada(ident, pend, self._conversa_ativa,
                                                       correlation_id=sol.id)
        ok = bool(res.get("ok"))
        self.history.registrar(APROVACAO_CONCEDIDA, sol.id, "developer",
                               "mutacao %s" % res.get("estado"))
        self._auditar(sol, APROVADO if ok else NEGADO, "sucesso" if ok else "erro")
        if ok:
            msg = ("Alteração APLICADA em %s (%s). Backup/rollback disponível se necessário.%s"
                   % (pend["arquivo"], res.get("new_sha256", "")[:12],
                      self._texto_validacao(res)))
        else:
            msg = ("Alteração NÃO aplicada (%s: %s). O arquivo permanece íntegro%s."
                   % (res.get("estado"), res.get("motivo", ""),
                      " (rollback efetuado)" if res.get("rolled_back") else ""))
        res["tipo"] = "developer_mutacao_resultado"
        res["alteracao_aplicada"] = ok
        # Developer 8 — validação NEGATIVA não vira erro da escrita (que de fato ocorreu) nem
        # rollback: fica explícita como próxima ação HUMANA.
        acao = ("revisar_validacao_falha"
                if res.get("estado_validacao") == VALIDATION_FAILED else "nenhuma")
        # Developer 9 — Debug Loop v0: registra a tentativa e, após falha, ANALISA (read-only).
        # Nunca abre aprovação nem escreve neste turno: a próxima tentativa só é proposta por
        # pedido humano explícito e exige NOVA aprovação (DEC-028).
        sessao = self.developer.debug.apos_execucao(self.working, ident, pend, res,
                                                    self._conversa_ativa)
        if sessao is not None:
            self._registrar_debug(sol, sessao)
            res["debug"] = sessao.snapshot()
            msg += texto_sessao(sessao)
            if sessao.status == HYPOTHESIS_READY:
                acao = "preparar_proxima_tentativa"
        res["mensagem"] = msg
        return Interacao(sol, Resposta(id=sol.id, status="sucesso" if ok else "erro",
                         confianca="alta", fontes=[], evidencias=[], lacunas=[],
                         proxima_acao_sugerida={"acao": acao, "necessidade_aprovacao": False},
                         resultado=res))

    def _registrar_debug(self, sol, sessao) -> None:
        """Trilha persistente da sessão (vira `operational_events` via runtime)."""
        self.history.registrar("debug_%s" % sessao.status.lower(), sol.id, "developer",
                               "%s tentativa=%d motivo=%s" % (sessao.sessao_id,
                                                              len(sessao.tentativas),
                                                              sessao.motivo or "-"))

    def _comando_debug(self, comando: str) -> "Interacao":
        """Developer 9 — 'prepare a próxima tentativa' / 'pare a depuração'. Sem sessão ativa
        (ex.: após reinício) → fail-closed explícito, nada alterado, nada aprovado."""
        sol = Solicitacao(intencao="developer.debug", contexto_autorizado={}, modulo="developer",
                          restricoes=["debug_loop", "nova_aprovacao_obrigatoria"],
                          nivel_risco="baixo", necessidade_aprovacao=False)
        sessao = self.working.debug_sessao

        def _resp(status, tipo, msg, acao="nenhuma"):
            resultado = {"tipo": tipo, "mensagem": msg, "alteracao_aplicada": False,
                         "debug": sessao.snapshot() if sessao is not None else None}
            return Interacao(sol, Resposta(id=sol.id, status=status, confianca="alta", fontes=[],
                             evidencias=[], lacunas=[], proxima_acao_sugerida={
                                 "acao": acao, "necessidade_aprovacao": False},
                             resultado=resultado))

        if sessao is None or sessao.terminal:
            self._auditar(sol, NEGADO, "erro")
            return _resp("erro", "developer_debug_sem_sessao",
                         "Não há sessão de depuração ativa nesta conversa (ela pode ter sido "
                         "encerrada ou perdida num reinício). Nada foi alterado e nenhuma "
                         "aprovação foi aberta. Para recomeçar, peça a alteração novamente.")
        if comando == "encerrar":
            self.developer.debug.encerrar(sessao)
            self._registrar_debug(sol, sessao)
            self._auditar(sol, PERMITIDO, "sucesso")
            return _resp("sucesso", "developer_debug_encerrado",
                         "Depuração encerrada. Nada foi alterado." + texto_sessao(sessao))
        if sessao.status != HYPOTHESIS_READY:
            self._auditar(sol, NEGADO, "erro")
            return _resp("erro", "developer_debug_nao_pronto",
                         "A sessão %s não tem uma próxima tentativa pronta (estado %s). Nada foi "
                         "alterado." % (sessao.sessao_id, sessao.status))
        try:
            ident = self.developer.registry.obter(sessao.project_id)
        except Exception:   # noqa: BLE001 — projeto não mais registrado → fail-closed
            ident = None
        hip = sessao.hipotese_pendente
        prep, sessao = self.developer.debug.preparar_proxima(sessao, ident, self._conversa_ativa)
        self._registrar_debug(sol, sessao)
        if prep is None:
            self._auditar(sol, NEGADO, "erro")
            return _resp("erro", "developer_debug_escalado",
                         "Não preparei a próxima tentativa. Nada foi alterado." +
                         texto_sessao(sessao), acao="revisar_validacao_falha")
        n = len(sessao.tentativas)
        preambulo = ("DEPURAÇÃO %s — TENTATIVA %d de %d (hipótese %s).\n%s\nEvidência:\n- %s\n"
                     "Esta é uma NOVA alteração: a aprovação da tentativa anterior NÃO vale "
                     "para ela.\n\n" % (sessao.sessao_id, n, sessao.budget.max_tentativas,
                                         hip.hipotese_id, hip.descricao,
                                         "\n- ".join(hip.evidencias)))
        return self._abrir_waiting_mutacao(prep, ident, hip.arquivo, hip.de, hip.para,
                                           preambulo=preambulo, debug=sessao.snapshot())

    @staticmethod
    def _texto_validacao(res) -> str:
        """Fase 4.2 — frase factual sobre a validação pós-patch (argv, exit code, duração).
        Nunca promete correção automática: a decisão seguinte é humana."""
        estado = res.get("estado_validacao")
        val = res.get("validacao") or {}
        if estado is None:
            return ""
        if estado == VALIDATION_UNAVAILABLE:
            return (" VALIDAÇÃO: indisponível (%s) — nenhum teste seguro declarado para este "
                    "arquivo; nada foi executado e a alteração PERMANECE aplicada."
                    % val.get("motivo", ""))
        if estado == VALIDATION_DENIED:
            return (" VALIDAÇÃO: NEGADA pela política (%s) — nada foi executado; a alteração "
                    "PERMANECE aplicada." % val.get("motivo", ""))
        argv = " ".join(val.get("argv") or [])
        if estado == VALIDATED:
            return (" VALIDAÇÃO: OK (`%s` → exit 0, %dms)."
                    % (argv, val.get("duracao_ms", 0)))
        return (" VALIDAÇÃO: FALHOU (`%s` → exit %s, %dms). A alteração NÃO foi revertida e "
                "NENHUMA correção automática foi feita — revise o resultado."
                % (argv, val.get("rc"), val.get("duracao_ms", 0)))

    def autorizar_projeto_developer(self, nome: str, caminho: str):
        """Fase 4.5 — autoriza (em memória/runtime) um projeto para o fluxo Developer
        read-only. Fail-closed: caminho inexistente/inacessível levanta WorkspaceError."""
        return self.developer.autorizar(nome, caminho)

    def _especialistas_padrao(self) -> dict:
        searcher = WebSearcher()  # compartilhado entre research e job_hunter
        research = ResearchSpecialist(OllamaClient(), searcher=searcher, working=self.working)
        career = CareerSpecialist(OllamaClient(), working=self.working, research=research)
        # Candidatura assistida (Sprint 5.3): pipeline orientado a fatos, chamadas
        # curtas por etapa. O num_predict é definido POR ETAPA pelo pipeline (sem
        # 2048 fixo); o timeout herda OLLAMA_TIMEOUT sem depender de 600s.
        assistente = AssistedApplication(
            OllamaClient(timeout=120.0), DocumentReader(), research, self.working)
        # Sprint 1.1: o Study chama a IA via Brain Gateway (provider local = mesmo OllamaClient,
        # payload inalterado). Os demais seguem no OllamaClient direto (migração incremental).
        self.brain = BrainGateway(OllamaClient())
        return {
            "study": StudySpecialist(self.brain.client("study"), working=self.working),
            "research": research,
            "career": career,
            "job_hunter": JobHunterSpecialist(searcher=searcher, working=self.working,
                                              research=research, assistente=assistente),
        }

    # -- entrada principal ------------------------------------------------
    def processar(self, texto_usuario: str, mode: str = "automatic",
                  protegida: bool = False) -> Interacao:
        """`protegida` (DEC-078): turno de uma conversa com histórico derivado de anexos. Tudo
        local: sem Developer, sem aprovação nova, sem Claude/cloud e sem web."""
        try:
            if protegida:
                with self._turno_somente_local():
                    inter = self._processar_interno(texto_usuario, mode, True)
            else:
                inter = self._processar_interno(texto_usuario, mode)
        except Exception as e:
            # Falha inesperada: registra o erro e devolve resposta segura.
            self.history.registrar(CORE_ERRO, None, "core", f"erro interno: {e}")
            inter = self._interacao_erro_core(e)
        _declarar_linhagem_do_modulo(inter)
        _atualizar_dominio_ativo(self.working, inter)
        # Atualiza a memória de trabalho automaticamente a cada turno.
        self.working.registrar_turno(inter)
        return inter

    def processar_candidatura(self, texto_usuario: str) -> Interacao:
        """DEC-075 — análise da aba Candidatura num contexto DESCARTÁVEL, exclusivo deste pedido.

        Uma WorkingMemory nova (nunca a de uma conversa nem a `__sem_conversa__`) fica ativa só
        durante a chamada e é descartada no fim: nenhuma pendência (aprovação, clarificação,
        autorização) é lida ou deixada, e o turno não entra em conversa alguma. O pedido vai
        SEMPRE ao pipeline real de candidatura assistida do JobHunter — sem modo de conversa,
        classificador geral, Developer nem avaliação de risco sobre o texto: currículo e vaga
        são dados, não comando (a análise só lê documentos locais e devolve um rascunho)."""
        from .intent import _INTENCAO_LABEL
        anterior, conversa_anterior = self.working, self._conversa_ativa
        self.usar_working(WorkingMemory())
        self._conversa_ativa = None          # sem conversa: nada se vincula a este turno
        try:
            modulo = "job_hunter"
            intencao = _INTENCAO_LABEL[modulo]
            sol = Solicitacao(
                intencao=intencao,
                contexto_autorizado=self.memoria.contexto_para(intencao, modulo, texto_usuario),
                modulo=modulo, restricoes=self._montar_restricoes(modulo, False),
                nivel_risco="baixo", necessidade_aprovacao=False)
            assistente = getattr(self.especialistas.get(modulo), "assistente", None)
            if assistente is None:
                resposta = self._resposta_indisponivel(sol, self.registro.get(modulo))
                decisao = NEGADO
            else:
                try:
                    resposta = assistente.preparar(sol, texto_usuario)
                except Exception as exc:   # noqa: BLE001 — falha do pipeline não derruba o Core
                    self.history.registrar(
                        CORE_ERRO, sol.id, modulo,
                        f"falha do especialista {modulo}: {type(exc).__name__}")
                    resposta = self._resposta_falha_especialista(sol, exc)
                    decisao = NEGADO
                else:
                    self._registrar_eventos_estudo(sol, resposta)
                    decisao = PERMITIDO
            self._auditar(sol, decisao, resposta.status)
            return Interacao(sol, resposta)
        except Exception as e:   # noqa: BLE001 — como em `processar`: resposta segura
            self.history.registrar(CORE_ERRO, None, "core", f"erro interno: {e}")
            return self._interacao_erro_core(e)
        finally:
            self.usar_working(anterior)          # o contexto descartável some aqui
            self._conversa_ativa = conversa_anterior

    def processar_com_anexos(self, texto_usuario: str, anexos: list) -> Interacao:
        """M1C.3 (DEC-077) — pedido com anexos da Conversa, já validados, lidos e extraídos pelo
        Runtime. Vai SEMPRE ao fluxo local de documentos do Study, qualquer que seja o modo
        (Automático, Estudos ou Documentos): sem classificador, avaliação de risco, Approval
        Gate, Developer, Research, MKB ou cloud — o conteúdo do arquivo é dado, nunca comando.

        Os eventos deste fluxo não levam nome de arquivo nem conteúdo: nada de
        `pdf_lido`/`documento_lido`. O turno entra na WorkingMemory DESTA conversa (DEC-078),
        para o acompanhamento ("explique melhor a parte 2") não exigir o reenvio do anexo: ela
        é só RAM, isolada por conversa e descartada com ela, e a conversa já está marcada —
        todo turno seguinte que a lê é local, sem cloud, web nem escrita fora da conversa."""
        with self._turno_somente_local():
            inter = self._processar_anexos(texto_usuario, anexos)
        self.working.registrar_turno(inter)
        return inter

    def _processar_anexos(self, texto_usuario: str, anexos: list) -> Interacao:
        from .intent import _INTENCAO_LABEL
        modulo = "study"
        try:
            sol = Solicitacao(
                intencao=_INTENCAO_LABEL[modulo], contexto_autorizado={}, modulo=modulo,
                restricoes=self._montar_restricoes(modulo, False), nivel_risco="baixo",
                necessidade_aprovacao=False)
            atender = getattr(self.especialistas.get(modulo), "atender_anexos", None)
            if atender is None:
                resposta, decisao = self._resposta_anexos_sem_fluxo(sol), NEGADO
            else:
                try:
                    resposta = atender(sol, texto_usuario, anexos)
                except Exception as exc:   # noqa: BLE001 — falha do especialista não derruba o Core
                    self.history.registrar(
                        CORE_ERRO, sol.id, modulo,
                        f"falha do especialista {modulo}: {type(exc).__name__}")
                    resposta, decisao = self._resposta_falha_especialista(sol, exc), NEGADO
                else:
                    res = resposta.resultado or {}
                    if resposta.status == "sucesso" and res.get("depende_ia"):
                        self.history.registrar(OLLAMA_CHAMADA, sol.id, modulo,
                                               f"ollama gerou {res.get('tipo')}")
                    elif "ia_local_indisponivel" in resposta.lacunas:
                        self.history.registrar(OLLAMA_ERRO, sol.id, modulo, "erro do ollama")
                    decisao = PERMITIDO
            self._auditar(sol, decisao, resposta.status)
            return Interacao(sol, resposta)
        except Exception as e:   # noqa: BLE001 — como em `processar`, sem o texto da exceção
            self.history.registrar(CORE_ERRO, None, "core",
                                   f"erro interno: {type(e).__name__}")
            return self._interacao_erro_core(e)

    # -- conversa protegida (DEC-078) ---------------------------------------
    @contextmanager
    def _turno_somente_local(self):
        """Durante o turno de uma conversa protegida (ou de um pedido com anexos) nada sai da
        máquina: todo buscador web dos especialistas fica bloqueado e o Brain Gateway trata
        `allow_cloud` como bloqueado. É a segunda barreira — o roteamento já não chama web nem
        Claude nesses turnos."""
        alvos = [(b, "bloqueado") for b in self._buscadores()]
        if self.brain is not None:
            alvos.append((self.brain, "somente_local"))
        antes = [getattr(obj, attr, False) for obj, attr in alvos]
        try:
            for obj, attr in alvos:
                setattr(obj, attr, True)
            yield
        finally:
            for (obj, attr), valor in zip(alvos, antes):
                setattr(obj, attr, valor)

    def _buscadores(self) -> list:
        """Os buscadores web alcançáveis pelos especialistas (inclusive research/assistente
        aninhados), sem repetição."""
        vistos, achados = set(), []

        def _ver(obj):
            if obj is None or id(obj) in vistos:
                return
            vistos.add(id(obj))
            buscador = getattr(obj, "searcher", None)
            if buscador is not None and all(buscador is not b for b in achados):
                achados.append(buscador)
            for attr in ("research", "assistente"):
                _ver(getattr(obj, attr, None))
        for sp in self.especialistas.values():
            _ver(sp)
        return achados

    def _bloqueios_web(self) -> int:
        return sum(getattr(b, "bloqueios", 0) for b in self._buscadores())

    def _operacao_indisponivel(self, modulo: str, intencao: str, mensagem: str) -> Interacao:
        """Operação que a conversa protegida não oferece (Developer, aprovação nova): resposta
        local honesta, sem especialista, sem aprovação e sem escrita fora da conversa."""
        sol = Solicitacao(intencao=intencao, contexto_autorizado={}, modulo=modulo,
                          restricoes=[RESTRICAO_CONVERSA_PROTEGIDA], nivel_risco="baixo",
                          necessidade_aprovacao=False)
        resp = Resposta(
            linhagem=sistema(),
            id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
            lacunas=[LACUNA_OPERACAO_NAO_SUPORTADA],
            resultado={"tipo": "anexos_operacao_nao_suportada", "depende_ia": False,
                       "mensagem": mensagem},
            proxima_acao_sugerida={"acao": "usar_outra_conversa", "necessidade_aprovacao": False})
        self._auditar(sol, NEGADO, "erro")
        return Interacao(sol, resp)

    def _developer_indisponivel(self) -> Interacao:
        return self._operacao_indisponivel("developer", "developer.indisponivel",
                                           TEXTO_DEVELOPER_PROTEGIDA)

    def _web_indisponivel(self) -> Interacao:
        sol = Solicitacao("pesquisa e sintese", {}, "research", [RESTRICAO_CONVERSA_PROTEGIDA],
                          "baixo", False)
        self._auditar(sol, NEGADO, "erro")
        return Interacao(sol, resposta_web_bloqueada(sol))

    def _resposta_anexos_sem_fluxo(self, sol: Solicitacao) -> Resposta:
        """Não há fluxo local de documentos ligado: capability não suportada, dita às claras."""
        from .attachment_contract import LACUNA_OPERACAO_NAO_SUPORTADA
        return Resposta(
            linhagem=sistema(),
            id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
            lacunas=[LACUNA_OPERACAO_NAO_SUPORTADA],
            resultado={"tipo": "anexos_operacao_nao_suportada",
                       "mensagem": "Ainda não consigo usar anexos neste pedido nesta versão. "
                                   "Nenhum conteúdo dos anexos foi usado."},
            proxima_acao_sugerida={"acao": "reformular_pedido", "necessidade_aprovacao": False})

    def _auditar(self, sol: Solicitacao, decision: str, status: str,
                 error: Optional[str] = None) -> bool:
        """Registra um AuditEvent (correlation_id = Solicitacao.id). Devolve False se a
        auditoria falhar — usado no fail-closed de ações arriscadas."""
        try:
            self.auditoria.registrar(
                correlation_id=sol.id, actor=self.actor, intent=sol.intencao,
                capability=sol.modulo, risk=sol.nivel_risco, decision=decision,
                status=status, error=error)
            return True
        except Exception:   # noqa: BLE001 — auditoria indisponível não pode explodir o turno
            return False

    def _processar_interno(self, texto_usuario: str, mode: str = "automatic",
                           protegida: bool = False) -> Interacao:
        # Turno de decisão: se há pendência na working memory, o texto é sim/não. Vale também
        # na conversa protegida: a aprovação que já estava pendente é resolvida normalmente.
        if self.working.tem_pendencia():
            return self._resolver_aprovacao(texto_usuario)

        # CLARIFICAÇÃO PENDENTE (referência ambígua numa pesquisa): a mensagem é a ESCOLHA.
        # Resolve e CONTINUA a pergunta original automaticamente — nunca cai no DomainRouter.
        if self.working.tem_clarificacao() and texto_usuario and texto_usuario.strip():
            if protegida:                     # continuar seria pesquisar na web: não continua
                self.working.limpar_clarificacao()
                return self._web_indisponivel()
            return self._resolver_clarificacao(texto_usuario)

        # FASE 5.1 — autorização Developer aguardando o CAMINHO: a mensagem deve ser o path.
        if self.working.tem_autorizacao_pendente() and texto_usuario and texto_usuario.strip():
            if protegida:                     # autorizar gravaria o catálogo: não autoriza
                self.working.limpar_autorizacao_pendente()
                return self._developer_indisponivel()
            nome = self.working.autorizacao_pendente
            caminho = self.developer.extrair_caminho(texto_usuario)
            self.working.limpar_autorizacao_pendente()      # não trava a conversa
            if caminho:
                return self._autorizar_developer(nome, caminho)
            # sem caminho → não descobre; segue o processamento normal desta mensagem

        if not texto_usuario or not texto_usuario.strip():
            return self._interacao_entrada_vazia()

        # Slice final — cue fechado e determinístico; nenhuma frase genérica de estudo entra aqui.
        if self._pedido_sessao_estudo(texto_usuario):
            return self._preparar_sessao_estudo()

        # DEVELOPER 9 — comando EXPLÍCITO de depuração nesta conversa. Cue específico
        # ("prepare a próxima tentativa" / "pare a depuração"); nunca por palavra genérica.
        # Só intercepta se ESTA conversa tem sessão de depuração, ou em modo automático — numa
        # conversa de estudos, "prepare a próxima tentativa" continua sendo do domínio dela.
        comando = detectar_comando_debug(texto_usuario)
        if comando is not None and (self.working.debug_sessao is not None
                                    or (mode or "automatic") == "automatic"):
            if protegida:
                return self._developer_indisponivel()
            return self._comando_debug(comando)

        intent = self.classificador.classificar(texto_usuario)

        # CONVERSATION MODE: o DOMÍNIO da conversa tem PRECEDÊNCIA sobre palavras ambíguas
        # da mensagem. Em modo≠automatic, o módulo é TRAVADO (research/study/career/
        # documents→study); 'general' → conversa livre; 'automatic' → classificador atual.
        # Não é bypass: o intent segue classificado (label/MKB), só o domínio é fixado.
        from .conversation_mode import (normalizar as _norm_modo, modulo_do_modo,
                                         capabilities_do_modo)
        from .intent import _INTENCAO_LABEL
        modo = _norm_modo(mode)
        mod_travado = modulo_do_modo(modo)
        marca_followup = None
        if mod_travado and mod_travado in self.especialistas:
            # O modo trava o DOMÍNIO, mas admite CAPABILITIES internas: se a intenção da
            # mensagem casar uma capability permitida do modo (ex.: career + buscar vagas →
            # job_hunter), usa-a; senão, o especialista PRIMÁRIO do domínio.
            caps = capabilities_do_modo(modo)
            escolhido = (intent.modulo if intent.modulo in caps
                         and intent.modulo in self.especialistas else mod_travado)
            categoria_ef, modulo, intencao_ef = "especialista", escolhido, \
                _INTENCAO_LABEL.get(escolhido, escolhido)
        elif modo == "general":
            categoria_ef, modulo, intencao_ef = "geral", "core", "conversa_geral"
        else:  # automatic
            # DEC-078 — conversa protegida: o Developer fica indisponível por completo. O pedido
            # é reconhecido só pelo texto (sem catálogo, workspace, tarefa ou aprovação).
            if protegida and self.developer.parece_pedido_developer(texto_usuario):
                return self._developer_indisponivel()
            # FASE 5.1 — AUTORIZAÇÃO explícita de workspace ("autorize o projeto X em /path").
            # Precede o risco genérico (senão "gerar/criar" viraria 'produz artefato' → gate).
            auth = None if protegida else self.developer.detectar_autorizacao(texto_usuario)
            if auth is not None:
                nome, caminho = auth
                return self._autorizar_developer(nome, caminho)
            # FASE 4.5 — Developer read-only tem PRECEDÊNCIA sobre o risco genérico QUANDO há
            # sinal estrutural forte (nome de projeto autorizado, ou cue projeto/workspace/
            # codebase + verbo read-only). `workspace.read` é BAIXO risco e não passa pelo
            # Approval Gate. Capabilities mutáveis continuam gated dentro do adaptador.
            di = None if protegida else self.developer.detectar(texto_usuario)
            if di is not None and di.is_dev:
                # FASE 3.2 — pedido de APLICAR uma substituição (WRITE): em vez de gated-morto,
                # monta PROPOSTA e cria pendência de aprovação vinculada à operação/estado exatos
                # (WAITING_APPROVAL). Nada é escrito aqui; a execução só ocorre após "sim".
                mut = self.developer.detectar_mutacao_substituicao(texto_usuario)
                if mut is not None:
                    return self._preparar_mutacao_developer(texto_usuario, mut)
                # read-only → baixo risco (sem gate); mutação dirigida → adaptador responde
                # gated/não-conectada (Fase 5). Nunca fabrica aprovação nem executa.
                sol_dev = Solicitacao(
                    intencao="developer.readonly" if di.readonly else "developer.mutacao_gated",
                    contexto_autorizado={}, modulo="developer",
                    restricoes=["somente_leitura"] if di.readonly else ["capability_mutavel_gated"],
                    nivel_risco="baixo" if di.readonly else "alto", necessidade_aprovacao=False)
                # FIDELIDADE DE FOLLOW-UP (Fase 5.2): passa a conclusão Developer imediatamente
                # anterior desta conversa, para que 'por quê'/'e depois' estendam a MESMA
                # recomendação em vez de reinterpretar do zero. Read-only; só contexto conversacional.
                resposta = self.developer.atender(
                    sol_dev, texto_usuario,
                    contexto_anterior=self._ultima_conclusao_developer())
                decisao = PERMITIDO if resposta.status in ("sucesso", "parcial") else NEGADO
                self._auditar(sol_dev, decisao, resposta.status)
                return Interacao(sol_dev, resposta)
            categoria_ef = intent.categoria
            modulo = intent.modulo or "core"
            intencao_ef = intent.intencao
            # M1D.4 — Conversational Routing v2: follow-up contextual inequívoco herda o domínio
            # ativo (ou transforma a resposta anterior) em vez de ser reclassificado por uma
            # palavra-chave solta. Mudança explícita de domínio segue o classificador.
            followup = self._followup_contextual(texto_usuario, intent)
            if followup is not None:
                modulo, marca_followup = followup
                categoria_ef, intencao_ef = "especialista", _INTENCAO_LABEL.get(modulo, modulo)
            elif self._followup_web_sem_contexto(texto_usuario, intent):
                # Follow-up sem contexto nesta conversa ("resume isso") que só casaria a web por
                # UMA palavra solta: a ambiguidade é real — clarifica, nunca busca na web.
                categoria_ef, modulo, intencao_ef = ("desconhecida", "core",
                                                     "intencao_nao_reconhecida")
        risco = self.risco.avaliar(texto_usuario, modulo)

        # Consulta a MKB só quando a intenção é de um especialista (quando permite). Transformar a
        # resposta anterior (M1D.4) não puxa a MKB: o contexto é só o que acabou de ser dito.
        if categoria_ef == "especialista" and marca_followup != RESTRICAO_TRANSFORMACAO:
            contexto = self.memoria.contexto_para(intencao_ef, modulo, texto_usuario)
        else:
            contexto = {}
        restricoes = self._montar_restricoes(modulo, risco.necessidade_aprovacao)
        if protegida:
            restricoes.append(RESTRICAO_CONVERSA_PROTEGIDA)
        if marca_followup:
            restricoes.append(marca_followup)

        solicitacao = Solicitacao(
            intencao=intencao_ef,
            contexto_autorizado=contexto,
            modulo=modulo,
            restricoes=restricoes,
            nivel_risco=risco.nivel_risco,
            necessidade_aprovacao=risco.necessidade_aprovacao,
        )

        # Human Approval Gate: ação sensível exige confirmação ANTES de qualquer
        # roteamento ou execução. Registra a pendência na working memory.
        if solicitacao.necessidade_aprovacao:
            if protegida:                     # DEC-078: nenhuma aprovação nova nesta conversa
                return self._operacao_indisponivel(modulo, intencao_ef, TEXTO_APROVACAO_PROTEGIDA)
            reg = self.aprovacao.criar_pendencia(solicitacao, risco.motivos)
            self.working.definir_pendente(solicitacao)
            self.history.registrar(APROVACAO_CRIADA, solicitacao.id, solicitacao.modulo,
                                   f"aprovacao solicitada (risco {solicitacao.nivel_risco})")
            self._auditar(solicitacao, PENDENTE_APROVACAO, "pendente_aprovacao")
            return Interacao(solicitacao, self._resposta_pendente(solicitacao, reg))

        if categoria_ef == "geral":
            resposta = self._resposta_geral(solicitacao)
            decisao = PERMITIDO
        elif categoria_ef == "desconhecida":
            # Follow-up de PESQUISA sem verbo explícito ("quando ele nasceu?", "e o criador?"):
            # se o último turno foi research e a mensagem tem referência anafórica, continua a
            # pesquisa (o ResearchSpecialist resolve o antecedente). Evita o DomainRouter.
            if self._eh_followup_pesquisa(texto_usuario):
                if protegida:
                    return self._web_indisponivel()
                sol_r = Solicitacao("pesquisa e sintese", {}, "research", [], "baixo", False)
                esp = self.especialistas.get("research")
                try:
                    resposta = esp.atender(sol_r, texto_usuario)
                except Exception as exc:   # noqa: BLE001
                    resposta = self._resposta_falha_especialista(sol_r, exc)
                self._auditar(sol_r, PERMITIDO, resposta.status)
                return Interacao(sol_r, resposta)
            resposta = self._resposta_desconhecida(solicitacao)
            if self._ultima_foi_openai():
                # M1D.4 — o turno anterior foi do OpenAI: a autorização não continua sozinha.
                resposta.proxima_acao_sugerida["sugestao"] += (
                    " Para continuar com o OpenAI, comece a mensagem com @openai.")
            decisao = NEGADO           # capability não reconhecida → nunca executa
        else:  # especialista
            especialista = self.especialistas.get(modulo)
            if protegida and modulo in _MODULOS_WEB:
                # DEC-078 — a capacidade é web: o especialista nem é chamado.
                resposta = resposta_web_bloqueada(
                    solicitacao, "vagas" if modulo == "job_hunter" else "pesquisa_web")
                decisao = NEGADO
            elif especialista is not None:
                # Despacha pela interface Specialist. O especialista analisa o
                # pedido e devolve uma Resposta compatível com o CORE_CONTRACT.
                # ISOLAMENTO (Sprint 8.4): a captura envolve SOMENTE a chamada ao
                # especialista — erros de Core/Approval/persistence/routing NÃO são
                # mascarados aqui (seguem para o handler global de `processar`).
                web_antes = self._bloqueios_web()
                try:
                    resposta = especialista.atender(solicitacao, texto_usuario)
                except Exception as exc:   # noqa: BLE001 — falha do especialista não derruba o Core
                    self.history.registrar(
                        CORE_ERRO, solicitacao.id, solicitacao.modulo,
                        f"falha do especialista {solicitacao.modulo}: {type(exc).__name__}")
                    resposta = self._resposta_falha_especialista(solicitacao, exc)
                    decisao = NEGADO       # fallback seguro; nada externo foi executado
                else:
                    self._registrar_eventos_estudo(solicitacao, resposta)
                    decisao = PERMITIDO
                if protegida and self._bloqueios_web() > web_antes:
                    # Um especialista local tentou a web por dentro (ex.: link de vaga): nada
                    # saiu, e a resposta diz que a web não foi usada.
                    if LACUNA_WEB_BLOQUEADA not in resposta.lacunas:
                        resposta.lacunas.append(LACUNA_WEB_BLOQUEADA)
                    resposta.proxima_acao_sugerida["aviso_anexos"] = TEXTO_WEB_PROTEGIDA
            else:
                # Nenhum especialista conectado a este módulo ainda.
                resposta = self._resposta_indisponivel(solicitacao, self.registro.get(modulo))
                decisao = NEGADO       # módulo/capability indisponível

        self._auditar(solicitacao, decisao, resposta.status)
        return Interacao(solicitacao, resposta)

    def _followup_contextual(self, texto: str, intent):
        """M1D.4 — (módulo, marca) para um follow-up contextual inequívoco no Automático, ou None.
        Transformação ("faça uma lista", "resume isso", "me faça 5 perguntas", "explica melhor")
        vai ao Study sobre a resposta anterior desta conversa, sem trocar o domínio; os demais
        follow-ups ("e o outro?") herdam o domínio ativo. Sem resposta anterior ou sem domínio
        ativo, não há herança — a ambiguidade é real."""
        dominio = self.working.dominio_ativo
        if transformacao(texto) is not None:
            if (not mudanca_explicita(texto, intent, dominio)
                    and self._resposta_anterior_transformavel() and "study" in self.especialistas):
                return "study", RESTRICAO_TRANSFORMACAO
            return None
        herdado = dominio_herdado(texto, intent, dominio)
        if herdado and herdado in self.especialistas:
            return herdado, RESTRICAO_HERDADO
        return None

    def _followup_web_sem_contexto(self, texto: str, intent) -> bool:
        return (eh_followup_contextual(texto) and getattr(intent, "categoria", None) == "especialista"
                and intent.modulo in _MODULOS_WEB and len(intent.termos or ()) <= 1
                and not mudanca_explicita(texto, intent, self.working.dominio_ativo))

    def _resposta_anterior_transformavel(self) -> bool:
        turnos = self.working.turnos
        if not turnos:
            return False
        resp = turnos[-1].resposta
        conteudo = (resp.resultado or {}).get("conteudo")
        return resp.status in ("sucesso", "parcial") and isinstance(conteudo, str) and \
            bool(conteudo.strip())

    def _ultima_foi_openai(self) -> bool:
        turnos = self.working.turnos
        cerebro = ((turnos[-1].resposta.resultado or {}).get("cerebro") or {}) if turnos else {}
        return isinstance(cerebro, dict) and cerebro.get("usado") == "openai"

    def _eh_followup_pesquisa(self, texto: str) -> bool:
        """True se o último turno foi uma PESQUISA e a mensagem atual é um follow-up
        anafórico ("quando ele nasceu?", "o criador…", "dessa cidade…"). Determinístico."""
        ult = self.working.ultima_solicitacao
        if not ult or getattr(ult, "modulo", "") != "research":
            return False
        from .conversation_memory import _detectar_referencia
        return _detectar_referencia(texto or "") is not None

    def _resolver_clarificacao(self, texto_usuario: str) -> "Interacao":
        """A conversa tinha uma referência AMBÍGUA aguardando escolha. Interpreta a
        mensagem como a resposta, resolve a entidade e RE-EXECUTA a pergunta original
        (pesquisa) com o antecedente escolhido. Escolha inválida → re-pergunta (fail-closed)."""
        from .conversation_memory import casar_opcao, resolver_referencia_pesquisa
        clar = self.working.clarificacao or {}
        opcoes = list(clar.get("opcoes") or [])
        consulta = clar.get("consulta") or ""
        escolhido = casar_opcao(texto_usuario, opcoes)
        sol = Solicitacao("pesquisa e sintese", {}, "research", [], "baixo", False)
        if not escolhido:
            lista = " ou ".join(opcoes)
            resp = Resposta(
                id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
                lacunas=["clarificacao_nao_resolvida"],
                resultado={"tipo": "pesquisa_web",
                           "mensagem": f"Ainda não consegui identificar. Você pode responder "
                                       f"exatamente com uma das opções: {lista}?"},
                proxima_acao_sugerida={"acao": "esclarecer", "necessidade_aprovacao": False})
            return Interacao(sol, resp)      # mantém a clarificação pendente
        self.working.limpar_clarificacao()
        st, resolvida, _ = resolver_referencia_pesquisa(consulta, ants_resposta=[escolhido])
        if st != "resolvido":
            resolvida = (consulta + " " + escolhido).strip()
        esp = self.especialistas.get("research")
        if esp is None:
            return Interacao(sol, self._resposta_indisponivel(sol, self.registro.get("research")))
        try:
            resp = esp.atender(sol, resolvida)
        except Exception as exc:   # noqa: BLE001
            resp = self._resposta_falha_especialista(sol, exc)
        return Interacao(sol, resp)

    def _registrar_eventos_estudo(self, sol: Solicitacao, resposta: Resposta) -> None:
        # Detecta, a partir da Resposta do especialista, uso de PDF e do Ollama.
        res = resposta.resultado or {}
        doc = res.get("documento") or {}
        # Eventos de documento. PDF mantém eventos dedicados (compat 4.1);
        # docx/txt/md usam os eventos genéricos documento_lido/documento_erro.
        if res.get("pdf_utilizada"):
            arquivo = (res.get("pdf") or {}).get("arquivo", "")
            self.history.registrar(PDF_LIDO, sol.id, sol.modulo, f"pdf lido: {arquivo}")
        elif res.get("documento_utilizado"):
            self.history.registrar(DOCUMENTO_LIDO, sol.id, sol.modulo,
                                   f"documento lido: {doc.get('arquivo','')} ({doc.get('tipo','')})")
        if "pdf_invalido" in resposta.lacunas:
            self.history.registrar(PDF_ERRO, sol.id, sol.modulo, "falha ao ler pdf")
        elif "documento_invalido" in resposta.lacunas:
            self.history.registrar(DOCUMENTO_ERRO, sol.id, sol.modulo, "falha ao ler documento")
        # Eventos de carreira.
        if res.get("tipo") == "carreira" and resposta.status in ("sucesso", "parcial"):
            acao = res.get("acao")
            if acao == "entrevista":
                self.history.registrar(ENTREVISTA_GERADA, sol.id, sol.modulo, "entrevista gerada")
            elif acao == "curriculo":
                self.history.registrar(CURRICULO_ANALISADO, sol.id, sol.modulo, "curriculo analisado")
            else:
                self.history.registrar(CARREIRA_ANALISADA, sol.id, sol.modulo, "carreira analisada")
            return

        # Eventos de candidatura assistida.
        if res.get("tipo") == "candidatura_assistida":
            self.history.registrar(CANDIDATURA_ASSISTIDA_INICIADA, sol.id, sol.modulo, "candidatura iniciada")
            if resposta.status in ("sucesso", "parcial"):
                self.history.registrar(CANDIDATURA_ASSISTIDA_CONCLUIDA, sol.id, sol.modulo, "pacote gerado")
            else:
                self.history.registrar(CANDIDATURA_ASSISTIDA_ERRO, sol.id, sol.modulo,
                                       "; ".join(resposta.lacunas))
            return

        # Eventos de busca de vagas.
        if res.get("tipo") == "vagas":
            self.history.registrar(VAGAS_PESQUISADAS, sol.id, sol.modulo, "vagas pesquisadas")
            if resposta.status in ("sucesso", "parcial") and res.get("quantidade", 0) > 0:
                self.history.registrar(VAGAS_ENCONTRADAS, sol.id, sol.modulo,
                                       f"{res.get('quantidade')} vagas")
            else:
                self.history.registrar(VAGAS_NAO_ENCONTRADAS, sol.id, sol.modulo, "nenhuma vaga")
            return

        # Eventos de pesquisa web.
        if res.get("tipo") == "pesquisa_web":
            self.history.registrar(PESQUISA_WEB_INICIADA, sol.id, sol.modulo, "pesquisa iniciada")
            if resposta.status in ("sucesso", "parcial"):
                self.history.registrar(PESQUISA_WEB_CONCLUIDA, sol.id, sol.modulo,
                                       f"{len(res.get('referencias', []))} fontes")
            else:
                self.history.registrar(PESQUISA_WEB_ERRO, sol.id, sol.modulo,
                                       "; ".join(resposta.lacunas))
            return

        # Eventos de Ollama (tarefas de estudo).
        if res.get("tipo") not in ("explicacao", "resumo", "questionario", "resposta_academica"):
            return
        if resposta.status == "sucesso":
            self.history.registrar(OLLAMA_CHAMADA, sol.id, sol.modulo,
                                   f"ollama gerou {res.get('tipo')}")
        elif "ia_local_indisponivel" in resposta.lacunas:
            self.history.registrar(OLLAMA_ERRO, sol.id, sol.modulo,
                                   res.get("motivo", "erro do ollama"))
        # ia_local_nao_conectada => nenhuma chamada foi feita, nenhum evento.

    # -- resolução da aprovação humana -----------------------------------
    def _resolver_aprovacao(self, texto_usuario: str) -> Interacao:
        sol_id = self.working.solicitacao_pendente.id
        reg = self.aprovacao.registro(sol_id)
        decisao = self.parser_aprovacao.interpretar(texto_usuario or "")

        # Ambíguo ou vazio: NUNCA vira aprovação. Mantém a pendência e repergunta.
        if decisao == "ambiguo":
            return Interacao(reg.solicitacao, self._resposta_reperguntar(reg))

        aprovado = decisao == "sim"
        reg = self.aprovacao.registrar_decisao(sol_id, aprovado)
        self.working.limpar_pendente()  # pendência resolvida; não é reutilizável

        # FASE 3.2 — a pendência é uma MUTAÇÃO Developer desta conversa? Executa (com revalidação
        # de prova + conversa + workspace + TOCTOU) ou recusa. Uso único: a pendência é limpa.
        pend = self.working.mutacao_pendente
        if pend is not None and pend.get("approval_id") == sol_id:
            return self._resolver_mutacao_developer(reg, pend, aprovado)

        sol = reg.solicitacao
        modulo = sol.modulo
        if aprovado:
            self.history.registrar(APROVACAO_CONCEDIDA, sol_id, modulo, "aprovacao concedida")
            # FAIL-CLOSED: uma ação de risco só é liberada se a auditoria for registrada.
            audit_ok = self._auditar(sol, APROVADO, "parcial")
            if not policy.pode_executar(sol.nivel_risco, aprovado=True, auditoria_ok=audit_ok):
                return Interacao(sol, self._resposta_auditoria_indisponivel(reg))
            if sol.intencao == "iniciar_sessao_estudo":
                return self._executar_sessao_estudo(reg)
            return Interacao(sol, self._resposta_aprovada(reg))
        self.history.registrar(APROVACAO_RECUSADA, sol_id, modulo, "aprovacao recusada")
        self._auditar(sol, RECUSADO, "erro")
        return Interacao(sol, self._resposta_recusada(reg))

    # -- construção de restrições ----------------------------------------
    def _montar_restricoes(self, modulo: Optional[str], aprovacao: bool) -> list:
        restricoes = list(self.registro.restricoes_padrao(modulo)) if modulo else []
        if aprovacao:
            restricoes.append("nao_executar_sem_aprovacao")
        return restricoes

    # -- respostas estruturadas ------------------------------------------
    def _resposta_geral(self, sol: Solicitacao) -> Resposta:
        capacidades = [
            "study", "research", "job_hunter", "career",
            "document", "personal_organization",
        ]
        return Resposta(
            linhagem=sistema(),
            id=sol.id,
            status="sucesso",
            confianca="alta",
            fontes=[],
            lacunas=[],
            # DEC-069 (exceção A): conversa livre não existe nesta versão; a sugestão só cita
            # domínios com especialista conectado (documento e organização não estão).
            resultado={
                "mensagem": "Conversa livre ainda não está disponível. Use Automático, "
                            "Estudos, Pesquisa ou Vagas & Carreira.",
                "capacidades_previstas": capacidades,
            },
            proxima_acao_sugerida={
                "acao": "descrever_tarefa",
                "sugestao": "Diga o que precisa: estudo, pesquisa, vaga/currículo ou carreira.",
                "necessidade_aprovacao": False,
            },
        )

    def _resposta_desconhecida(self, sol: Solicitacao) -> Resposta:
        return Resposta(
            linhagem=sistema(),
            id=sol.id,
            status="erro",
            confianca="baixa",
            fontes=[],
            lacunas=[
                "intencao_nao_reconhecida",
                "nao foi possivel mapear o pedido a um especialista conhecido",
            ],
            # DEC-069 (exceção A): só domínios com especialista conectado — "documento" e
            # "organização" levariam a módulos que não existem nesta versão.
            proxima_acao_sugerida={
                "acao": "reformular_pedido",
                "sugestao": "Reescreva mencionando o domínio: estudo, pesquisa, "
                            "vaga/currículo ou carreira.",
                "necessidade_aprovacao": False,
            },
        )

    def _resposta_falha_especialista(self, sol: Solicitacao, erro: Exception) -> Resposta:
        """Fallback SEGURO quando o especialista escolhido LEVANTA exceção (Sprint 8.4).
        Estruturado e determinístico, SEM traceback/path/repr da exceção; não executa ação
        externa, não escolhe outro especialista automaticamente e não aprova nada. Identifica
        de forma segura o domínio que falhou. O tipo do erro fica só no history (interno)."""
        return Resposta(
            linhagem=sistema(),
            id=sol.id,
            status="erro",
            confianca="baixa",
            fontes=[],
            evidencias=[],
            lacunas=[f"especialista_falhou:{sol.modulo}", "nenhuma_acao_externa_executada"],
            resultado={
                "mensagem": (f"O especialista '{sol.modulo}' não conseguiu concluir o pedido. "
                             "Nenhuma ação externa foi executada."),
                "dominio": sol.modulo,
            },
            proxima_acao_sugerida={"acao": "tentar_novamente", "necessidade_aprovacao": False},
        )

    def _resposta_indisponivel(self, sol: Solicitacao, info: Optional[ModuleInfo]) -> Resposta:
        nome = info.nome if info else sol.modulo
        descricao = info.descricao if info else sol.modulo
        lacunas = [
            f"especialista_indisponivel:{nome}",
            f"o modulo {descricao} ainda nao foi implementado neste repositorio",
        ]
        if info and info.observacao:
            lacunas.append(info.observacao)
        return Resposta(
            linhagem=sistema(),
            id=sol.id,
            status="erro",
            confianca="alta",
            fontes=[],
            lacunas=lacunas,
            resultado=None,
            evidencias=[],
            proxima_acao_sugerida={
                "acao": "aguardar_implementacao_do_modulo",
                "modulo": nome,
                "fase_prevista": info.fase_prevista if info else "a definir",
                "necessidade_aprovacao": False,
            },
        )

    # -- respostas do Human Approval Gate --------------------------------
    def _resposta_pendente(self, sol: Solicitacao, reg: RegistroAprovacao) -> Resposta:
        # DEC-069 (exceção A): o gate pede uma DECISÃO; nenhuma ação externa é executada pelo
        # Jarvis nesta versão. Os motivos do risco continuam no registro da aprovação (`reg`).
        return Resposta(
            linhagem=sistema(),
            id=sol.id,
            status="pendente_aprovacao",
            confianca="alta",
            fontes=[],
            lacunas=["aguardando_aprovacao_humana"],
            resultado=None,
            proxima_acao_sugerida={
                "acao": "confirmar_aprovacao",
                "aprovacao_id": sol.id,
                "pergunta": "Esta ação não é executada pelo Jarvis nesta versão. Aprovar "
                            "apenas registra sua decisão. Você aprova? (sim/não)",
                "necessidade_aprovacao": True,
            },
        )

    def _resposta_reperguntar(self, reg: RegistroAprovacao) -> Resposta:
        return Resposta(
            linhagem=sistema(),
            id=reg.solicitacao_id,
            status="pendente_aprovacao",
            confianca="alta",
            fontes=[],
            lacunas=["resposta_ambigua", "nao_reconhecida_como_sim_ou_nao"],
            resultado=None,
            proxima_acao_sugerida={
                "acao": "confirmar_aprovacao",
                "aprovacao_id": reg.solicitacao_id,
                "pergunta": "Não entendi. Você aprova esta ação? Responda 'sim' ou 'não'.",
                "necessidade_aprovacao": True,
            },
        )

    def _resposta_aprovada(self, reg: RegistroAprovacao) -> Resposta:
        # Aprovação = decisão registrada, nunca execução (DEC-069): o Jarvis não executa
        # ações externas nesta versão. Por isso o resultado é PARCIAL.
        return Resposta(
            linhagem=sistema(),
            id=reg.solicitacao_id,
            status="parcial",
            confianca="alta",
            fontes=[],
            evidencias=[],
            lacunas=["execucao_externa_nao_conectada"],
            resultado={
                "aprovacao": "aprovada",
                "aprovacao_id": reg.solicitacao_id,
                "execucao": "nao_conectada",
                "observacao": "Decisão registrada. Nada foi executado: o Jarvis não "
                              "executa ações externas nesta versão.",
            },
            proxima_acao_sugerida={
                "acao": "nenhuma",
                "necessidade_aprovacao": False,
            },
        )

    def _resposta_recusada(self, reg: RegistroAprovacao) -> Resposta:
        # Recusa explícita: encerra com falha segura, sem nenhuma ação.
        # O status semântico autoritativo é o do RegistroAprovacao ("recusada");
        # no contrato, o desfecho seguro sem resultado é representado como "erro".
        # Texto canônico da DEC-069 (M1B.1): o mesmo do card, do chat e do histórico.
        return Resposta(
            linhagem=sistema(),
            id=reg.solicitacao_id,
            status="erro",
            confianca="alta",
            fontes=[],
            evidencias=[],
            lacunas=["aprovacao_recusada", "fluxo_encerrado_sem_acao"],
            resultado=None,
            proxima_acao_sugerida={
                "acao": "nenhuma",
                "observacao": "⛔ Recusa registrada.\nNada foi executado.",
                "necessidade_aprovacao": False,
            },
        )

    def _resposta_auditoria_indisponivel(self, reg: RegistroAprovacao) -> Resposta:
        # FAIL-CLOSED: aprovada, mas a auditoria não pôde ser registrada → ação NÃO liberada.
        return Resposta(
            linhagem=sistema(),
            id=reg.solicitacao_id,
            status="erro",
            confianca="alta",
            fontes=[],
            evidencias=[],
            lacunas=["auditoria_indisponivel", "acao_arriscada_nao_liberada"],
            resultado=None,
            proxima_acao_sugerida={
                "acao": "tentar_novamente",
                "observacao": "Ação de risco não liberada: a trilha de auditoria está "
                              "indisponível. Nada foi executado.",
                "necessidade_aprovacao": True,
            },
        )

    def _interacao_erro_core(self, erro: Exception) -> Interacao:
        # Falha inesperada tratada com segurança (PRINCIPLES 12).
        sol = Solicitacao(
            intencao="erro_interno",
            contexto_autorizado={},
            modulo="core",
            restricoes=[],
            nivel_risco="baixo",
            necessidade_aprovacao=False,
        )
        resp = Resposta(
            linhagem=sistema(),
            id=sol.id,
            status="erro",
            confianca="alta",
            fontes=[],
            lacunas=["erro_interno_core", f"{type(erro).__name__}"],
            proxima_acao_sugerida={
                "acao": "tentar_novamente",
                "necessidade_aprovacao": False,
            },
        )
        # a falha carrega o correlation_id (=sol.id) na auditoria, para correlacionar depois
        self._auditar(sol, NEGADO, "erro", error=type(erro).__name__)
        return Interacao(sol, resp)

    def _interacao_entrada_vazia(self) -> Interacao:
        sol = Solicitacao(
            intencao="entrada_vazia",
            contexto_autorizado={},
            modulo="core",
            restricoes=[],
            nivel_risco="baixo",
            necessidade_aprovacao=False,
        )
        resp = Resposta(
            linhagem=sistema(),
            id=sol.id,
            status="erro",
            confianca="alta",
            fontes=[],
            lacunas=["entrada_vazia", "nenhum texto foi recebido"],
            proxima_acao_sugerida={
                "acao": "enviar_pedido",
                "sugestao": "Escreva o que você precisa.",
                "necessidade_aprovacao": False,
            },
        )
        return Interacao(sol, resp)
