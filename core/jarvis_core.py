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

from dataclasses import dataclass
from typing import Optional

from .contract import Solicitacao, Resposta
from .audit import (AuditTrail, PERMITIDO, NEGADO, PENDENTE_APROVACAO, APROVADO, RECUSADO)
from . import policy
from .intent import IntentClassifier, RuleBasedIntentClassifier
from .modules import ModuleRegistry, ModuleInfo
from .risk import RiskAssessor, KeywordRiskAssessor
from .memory import ContextProvider, MemoryStub, MKBContextProvider
from .approval import ApprovalGate, ApprovalParser, RegistroAprovacao
from .specialists import (
    Specialist, StudySpecialist, ResearchSpecialist, CareerSpecialist, JobHunterSpecialist,
)
from .ollama import OllamaClient
from .web_search import WebSearcher
from .document_reader import DocumentReader
from .assisted_application import AssistedApplication
from .working_memory import WorkingMemory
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


@dataclass
class Interacao:
    """Par Solicitação/Resposta de um turno, para exibição e teste."""

    solicitacao: Solicitacao
    resposta: Resposta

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
        self.actor = actor
        # Especialistas conectados por interface. Só o Study está ligado, com o
        # Ollama injetado e acesso à working memory (que ainda não usa).
        self.especialistas: dict = (
            especialistas if especialistas is not None
            else self._especialistas_padrao()
        )

    def _especialistas_padrao(self) -> dict:
        searcher = WebSearcher()  # compartilhado entre research e job_hunter
        research = ResearchSpecialist(OllamaClient(), searcher=searcher, working=self.working)
        career = CareerSpecialist(OllamaClient(), working=self.working, research=research)
        # Candidatura assistida (Sprint 5.3): pipeline orientado a fatos, chamadas
        # curtas por etapa. O num_predict é definido POR ETAPA pelo pipeline (sem
        # 2048 fixo); o timeout herda OLLAMA_TIMEOUT sem depender de 600s.
        assistente = AssistedApplication(
            OllamaClient(timeout=120.0), DocumentReader(), research, self.working)
        return {
            "study": StudySpecialist(OllamaClient(), working=self.working),
            "research": research,
            "career": career,
            "job_hunter": JobHunterSpecialist(searcher=searcher, working=self.working,
                                              research=research, assistente=assistente),
        }

    # -- entrada principal ------------------------------------------------
    def processar(self, texto_usuario: str) -> Interacao:
        try:
            inter = self._processar_interno(texto_usuario)
        except Exception as e:
            # Falha inesperada: registra o erro e devolve resposta segura.
            self.history.registrar(CORE_ERRO, None, "core", f"erro interno: {e}")
            inter = self._interacao_erro_core(e)
        # Atualiza a memória de trabalho automaticamente a cada turno.
        self.working.registrar_turno(inter)
        return inter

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

    def _processar_interno(self, texto_usuario: str) -> Interacao:
        # Turno de decisão: se há pendência na working memory, o texto é sim/não.
        if self.working.tem_pendencia():
            return self._resolver_aprovacao(texto_usuario)

        if not texto_usuario or not texto_usuario.strip():
            return self._interacao_entrada_vazia()

        intent = self.classificador.classificar(texto_usuario)
        risco = self.risco.avaliar(texto_usuario, intent.modulo)

        # Core assume a responsabilidade quando não há especialista (modulo="core").
        modulo = intent.modulo or "core"
        # Consulta a MKB só quando a intenção é de um especialista (quando permite).
        if intent.categoria == "especialista":
            contexto = self.memoria.contexto_para(intent.intencao, intent.modulo, texto_usuario)
        else:
            contexto = {}
        restricoes = self._montar_restricoes(intent.modulo, risco.necessidade_aprovacao)

        solicitacao = Solicitacao(
            intencao=intent.intencao,
            contexto_autorizado=contexto,
            modulo=modulo,
            restricoes=restricoes,
            nivel_risco=risco.nivel_risco,
            necessidade_aprovacao=risco.necessidade_aprovacao,
        )

        # Human Approval Gate: ação sensível exige confirmação ANTES de qualquer
        # roteamento ou execução. Registra a pendência na working memory.
        if solicitacao.necessidade_aprovacao:
            reg = self.aprovacao.criar_pendencia(solicitacao, risco.motivos)
            self.working.definir_pendente(solicitacao)
            self.history.registrar(APROVACAO_CRIADA, solicitacao.id, solicitacao.modulo,
                                   f"aprovacao solicitada (risco {solicitacao.nivel_risco})")
            self._auditar(solicitacao, PENDENTE_APROVACAO, "pendente_aprovacao")
            return Interacao(solicitacao, self._resposta_pendente(solicitacao, reg))

        if intent.categoria == "geral":
            resposta = self._resposta_geral(solicitacao)
            decisao = PERMITIDO
        elif intent.categoria == "desconhecida":
            resposta = self._resposta_desconhecida(solicitacao)
            decisao = NEGADO           # capability não reconhecida → nunca executa
        else:  # especialista
            especialista = self.especialistas.get(intent.modulo)
            if especialista is not None:
                # Despacha pela interface Specialist. O especialista analisa o
                # pedido e devolve uma Resposta compatível com o CORE_CONTRACT.
                # ISOLAMENTO (Sprint 8.4): a captura envolve SOMENTE a chamada ao
                # especialista — erros de Core/Approval/persistence/routing NÃO são
                # mascarados aqui (seguem para o handler global de `processar`).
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
            else:
                # Nenhum especialista conectado a este módulo ainda.
                resposta = self._resposta_indisponivel(solicitacao, self.registro.get(intent.modulo))
                decisao = NEGADO       # módulo/capability indisponível

        self._auditar(solicitacao, decisao, resposta.status)
        return Interacao(solicitacao, resposta)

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
        if res.get("tipo") not in ("explicacao", "resumo", "questionario"):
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

        sol = reg.solicitacao
        modulo = sol.modulo
        if aprovado:
            self.history.registrar(APROVACAO_CONCEDIDA, sol_id, modulo, "aprovacao concedida")
            # FAIL-CLOSED: uma ação de risco só é liberada se a auditoria for registrada.
            audit_ok = self._auditar(sol, APROVADO, "parcial")
            if not policy.pode_executar(sol.nivel_risco, aprovado=True, auditoria_ok=audit_ok):
                return Interacao(sol, self._resposta_auditoria_indisponivel(reg))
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
            id=sol.id,
            status="sucesso",
            confianca="alta",
            fontes=[],
            lacunas=[],
            resultado={
                "mensagem": "Jarvis Core ativo (Fase 2). Ainda não há especialistas "
                            "integrados; posso rotear seu pedido e mostrar como ele "
                            "seria tratado.",
                "capacidades_previstas": capacidades,
            },
            proxima_acao_sugerida={
                "acao": "descrever_tarefa",
                "sugestao": "Diga o que precisa: estudo, pesquisa, vaga/currículo, "
                            "carreira, documento/PDF ou organização de tarefas.",
                "necessidade_aprovacao": False,
            },
        )

    def _resposta_desconhecida(self, sol: Solicitacao) -> Resposta:
        return Resposta(
            id=sol.id,
            status="erro",
            confianca="baixa",
            fontes=[],
            lacunas=[
                "intencao_nao_reconhecida",
                "nao foi possivel mapear o pedido a um especialista conhecido",
            ],
            proxima_acao_sugerida={
                "acao": "reformular_pedido",
                "sugestao": "Reescreva mencionando o domínio: estudo, pesquisa, "
                            "vaga/currículo, carreira, documento ou organização.",
                "necessidade_aprovacao": False,
            },
        )

    def _resposta_falha_especialista(self, sol: Solicitacao, erro: Exception) -> Resposta:
        """Fallback SEGURO quando o especialista escolhido LEVANTA exceção (Sprint 8.4).
        Estruturado e determinístico, SEM traceback/path/repr da exceção; não executa ação
        externa, não escolhe outro especialista automaticamente e não aprova nada. Identifica
        de forma segura o domínio que falhou. O tipo do erro fica só no history (interno)."""
        return Resposta(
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
        motivos = ", ".join(reg.motivos) if reg.motivos else "ação sensível"
        return Resposta(
            id=sol.id,
            status="pendente_aprovacao",
            confianca="alta",
            fontes=[],
            lacunas=["aguardando_aprovacao_humana"],
            resultado=None,
            proxima_acao_sugerida={
                "acao": "confirmar_aprovacao",
                "aprovacao_id": sol.id,
                "pergunta": f"Esta é uma ação de risco {sol.nivel_risco} ({motivos}). "
                            f"Você aprova? Responda 'sim' ou 'não'.",
                "necessidade_aprovacao": True,
            },
        )

    def _resposta_reperguntar(self, reg: RegistroAprovacao) -> Resposta:
        return Resposta(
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
        # Aprovação registrada, mas nenhuma execução externa está conectada
        # nesta fase (sem n8n, sem especialistas). Por isso o resultado é PARCIAL.
        return Resposta(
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
                "observacao": "Aprovação registrada. Nenhuma execução externa está "
                              "conectada nesta fase (sem n8n/especialistas).",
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
        return Resposta(
            id=reg.solicitacao_id,
            status="erro",
            confianca="alta",
            fontes=[],
            evidencias=[],
            lacunas=["aprovacao_recusada", "fluxo_encerrado_sem_acao"],
            resultado=None,
            proxima_acao_sugerida={
                "acao": "nenhuma",
                "observacao": "Fluxo encerrado com segurança; nenhuma ação foi executada.",
                "necessidade_aprovacao": False,
            },
        )

    def _resposta_auditoria_indisponivel(self, reg: RegistroAprovacao) -> Resposta:
        # FAIL-CLOSED: aprovada, mas a auditoria não pôde ser registrada → ação NÃO liberada.
        return Resposta(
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
