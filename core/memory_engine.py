"""Memory Engine (Sprint 9.4) — unificação das memórias.

Camada SUPERIOR e ÚNICA interface pública de memória. NÃO substitui nem reescreve
nada: coordena o que já existe. Toda a inteligência das sprints anteriores continua
idêntica — o MemoryEngine apenas orquestra.

    Runtime → MemoryEngine → JarvisCore

Internamente:
    MemoryEngine
    ├── ConversationMemory      (9.2 — foco/reconstrução de referências)   [inalterado]
    ├── ConversationInterpreter (9.2 — referência implícita → explícita)    [inalterado]
    ├── StudyMemory             (9.3 — plano, progresso, continuação)       [inalterado]
    ├── UserProfileMemory       (9.4 — perfil estruturado persistente)
    ├── ProjectMemory           (9.4 — projetos acompanhados)
    └── PreferenceMemory        (9.4 — preferências explícitas)

Responsabilidades: carregar contexto, recuperar foco, recuperar/atualizar plano
ativo, atualizar perfil, recuperar preferências, enriquecer consultas e
CENTRALIZAR o acesso à Persistence — nenhum especialista fala com o SQLite direto.

Somente biblioteca padrão. Determinístico, sem IA.
"""
from __future__ import annotations

import os

from .conversation_memory import (
    ConversationMemory, ConversationInterpreter, eh_continuacao,
)
from .study_memory import (
    StudyMemory, detectar_acao_estudo, enriquecer_consulta,
    _render_progresso, _plano_publico,
)
from .attachment_contract import LACUNA_OPERACAO_NAO_SUPORTADA, TEXTO_PLANO_PROTEGIDA
from .candidate_facts import _sem_acento
from .contract import Resposta, Solicitacao
from .persistence import PersistenceError
from .roteamento_conversa import sem_marcador_cerebro, transformacao

# Gatilhos de PESQUISA (substring, texto normalizado) — herdado do runtime 9.3.
_GATILHOS_PESQUISA = ("pesquis", "novidade", "o que ha de novo", "estado da arte",
                      "fontes sobre", "referencias sobre")


def _limite_contexto() -> int:
    """Nº máximo de mensagens de contexto (env JARVIS_CONTEXT_MESSAGES, padrão 10)."""
    try:
        n = int(os.environ.get("JARVIS_CONTEXT_MESSAGES", "10"))
        return n if n > 0 else 10
    except (TypeError, ValueError):
        return 10


def _anexar_plano_estudo(study_mem, inter, origem) -> None:
    """Quando o Core gera um `plano_estudos`, persiste-o (novo) ou reusa o ativo de
    mesmo tema, e ANEXA (aditivo) o estado durável à resposta. Herdado da 9.3, sem
    mudança de comportamento."""
    res = inter.resposta.resultado or {}
    if res.get("tipo") != "plano_estudos" or inter.resposta.status not in ("sucesso", "parcial"):
        return
    plano = study_mem.registrar_plano(res, origem)
    if not plano:
        return
    res["plan_id"] = plano.get("plan_id")
    res["plano_status"] = plano.get("status")
    res["etapas"] = plano.get("etapas", res.get("plano"))
    res["total_etapas"] = plano.get("total_etapas")
    res["etapas_concluidas"] = plano.get("etapas_concluidas")
    res["progresso"] = _render_progresso(plano)


# ---------------------------------------------------------------------------
# Memórias estruturadas (9.4) — envelopam a Persistence com acessores tipados.
# ---------------------------------------------------------------------------
def _escrita_de_plano_bloqueada():
    """DEC-078 — conversa protegida: o plano de estudos não é atualizado; a resposta diz isso."""
    from .jarvis_core import Interacao
    sol = Solicitacao(intencao="acompanhamento_estudo", contexto_autorizado={}, modulo="study",
                      restricoes=[], nivel_risco="baixo", necessidade_aprovacao=False)
    return Interacao(sol, Resposta(
        id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
        lacunas=[LACUNA_OPERACAO_NAO_SUPORTADA],
        resultado={"tipo": "anexos_operacao_nao_suportada", "depende_ia": False,
                   "mensagem": TEXTO_PLANO_PROTEGIDA},
        proxima_acao_sugerida={"acao": "usar_outra_conversa", "necessidade_aprovacao": False}))


class UserProfileMemory:
    """Perfil persistente do usuário local (sem IA, só dados estruturados)."""

    def __init__(self, store) -> None:
        self.store = store

    def obter(self) -> dict:
        return self.store.perfil_obter()

    def definir(self, **campos) -> dict:
        return self.store.perfil_definir(**campos)

    def registrar_tema(self, tema: str) -> None:
        if tema and tema.strip():
            self.store.perfil_definir(ultimo_tema=tema.strip())

    def registrar_pesquisa(self, consulta: str) -> None:
        if consulta and consulta.strip():
            self.store.perfil_definir(ultima_pesquisa=consulta.strip())


class ProjectMemory:
    """Memória simples de projetos acompanhados (sem IA)."""

    def __init__(self, store) -> None:
        self.store = store

    def listar(self) -> list:
        return self.store.projetos_listar()

    def obter(self, nome: str) -> dict:
        return self.store.projeto_obter(nome)

    def upsert(self, nome: str, **campos) -> dict:
        return self.store.projeto_upsert(nome, **campos)


class PreferenceMemory:
    """Preferências explícitas do usuário. Só registra o que o usuário informa —
    nunca inventa preferências."""

    def __init__(self, store) -> None:
        self.store = store

    def listar(self) -> dict:
        return self.store.preferencias_listar()

    def obter(self, chave: str, padrao=None):
        return self.store.preferencia_obter(chave, padrao)

    def definir(self, chave: str, valor) -> dict:
        return self.store.preferencia_definir(chave, valor)


# ---------------------------------------------------------------------------
# MemoryEngine — orquestrador (única interface pública de memória).
# ---------------------------------------------------------------------------
class MemoryEngine:
    """Coordena todas as memórias. O Runtime fala SÓ com esta classe; os
    especialistas recebem-na de forma OPCIONAL (nenhum depende dela para funcionar)."""

    def __init__(self, store, limite: int = None) -> None:
        self.store = store
        self._limite = limite or _limite_contexto()
        self.profile = UserProfileMemory(store)
        self.projects = ProjectMemory(store)
        self.preferences = PreferenceMemory(store)

    # -- memória conversacional (9.2) ------------------------------------
    def conversation_memory(self, conversation_id: str):
        """Reconstrói a ConversationMemory a partir do histórico persistido (ou None)."""
        conv = self.store.buscar_conversa(conversation_id)
        if conv and conv.get("mensagens"):
            # M1D.4 — o marcador de cérebro (`@openai`/`@claude`) é escolha da mensagem, não
            # assunto: fora do foco, para nunca reaparecer no meio de um pedido reconstruído.
            mensagens = [dict(m, texto=sem_marcador_cerebro(m.get("texto")))
                         if m.get("role") == "user" else m for m in conv["mensagens"]]
            return ConversationMemory(mensagens, limite=self._limite)
        return None

    def foco(self, conversation_id: str):
        memoria = self.conversation_memory(conversation_id)
        return memoria.foco() if memoria else None

    # -- memória de estudo (9.3) -----------------------------------------
    def study_memory(self, conversation_id: str) -> StudyMemory:
        return StudyMemory(self.store, conversation_id)

    def plano_ativo(self, conversation_id: str):
        return StudyMemory(self.store, conversation_id).plano_ativo()

    # -- reuso de resultados (Sprint 8.6.2) ------------------------------
    def _resolver_referencia(self, conversation_id: str, texto: str):
        """Reference Resolver (8.6.2): resolve referências ao conjunto ativo de vagas
        a partir do Artifact recuperado das `executions`. Devolve uma `Interacao`
        (short-circuit, sem Core e sem busca) ou None (não é referência). Best-effort:
        falha de persistência/reconstrução nunca derruba o turno."""
        from .reference_resolver import (
            tem_sinal_de_referencia, artifact_ativo_de_conversa, resolver_referencia,
        )
        from .candidate_facts import detectar_tecnologias
        if not conversation_id or not tem_sinal_de_referencia(texto):
            return None
        try:
            conv = self.store.buscar_conversa(conversation_id)
            artifact = artifact_ativo_de_conversa(conv, self.store.buscar_execucao)
            perfil = self.profile.obter()
        except PersistenceError:
            return None
        # Perfil determinístico p/ comparação: tecnologias do stack já persistido (sem LLM).
        perfil_tec = detectar_tecnologias(perfil.get("stack_principal") or "")
        return resolver_referencia(texto, artifact, perfil_tec)

    # -- orquestração do turno (mesma lógica do runtime 9.2 + 9.3) -------
    def preparar(self, conversation_id: str, texto: str, somente_leitura: bool = False):
        """Devolve (inter_ou_None, texto_para_core). Replica EXATAMENTE o fluxo atual:
        reconstrução conversacional (9.2) + memória de estudo (9.3: turno de
        acompanhamento resolvido direto; pesquisa enriquecida com o tema; continuação
        ancorada no tema). Best-effort — falha de persistência não derruba o turno.

        Sprint 8.6.2 — REUSO DE RESULTADOS: antes de tudo, se o turno referencia o
        conjunto ativo de vagas ("os links", "a primeira", "1 de cada site"...), o
        Reference Resolver responde a partir do Artifact recuperado das `executions`,
        SEM Core e SEM nova busca (short-circuit). Só intercepta referências reais;
        qualquer outro turno segue o fluxo 9.2/9.3 inalterado.

        DEC-078 — `somente_leitura` (conversa protegida): tudo acima continua LENDO o que é da
        própria conversa, mas nada é gravado. Concluir, reabrir ou arquivar etapa de um plano
        recebe a recusa explícita; consultar o progresso segue respondendo."""
        texto_para_core = texto
        # 8.6.2 — reuso determinístico do conjunto ativo (fail-closed; nenhuma busca).
        inter_reuso = self._resolver_referencia(conversation_id, texto)
        if inter_reuso is not None:
            return inter_reuso, texto_para_core

        # 9.2 — referência implícita → solicitação explícita. M1D.4: TRANSFORMAÇÃO de formato da
        # resposta anterior ("agora transforme isso em 3 tópicos", "resume isso", "me faça 5
        # perguntas") não é reescrita — ela opera sobre a RESPOSTA anterior, que o Study recebe
        # como contexto; anexar a pergunta anterior trocaria a ação pedida.
        try:
            memoria = (self.conversation_memory(conversation_id)
                       if transformacao(texto) not in ("resumo", "questionario") else None)
            if memoria:
                explicito, _recon = ConversationInterpreter().interpretar(texto, memoria)
                texto_para_core = explicito
        except PersistenceError:
            pass

        # 9.3 — memória de estudo.
        inter = None
        try:
            sm = StudyMemory(self.store, conversation_id)
            plano_ativo = sm.plano_ativo()
        except PersistenceError:
            sm, plano_ativo = None, None
        if plano_ativo:
            acao = detectar_acao_estudo(texto)
            norm = _sem_acento(texto)
            if acao.get("acao") and somente_leitura and acao["acao"] != "progresso":
                inter = _escrita_de_plano_bloqueada()
            elif acao.get("acao"):
                try:
                    inter = sm.responder(acao, texto)
                except PersistenceError:
                    inter = None
            elif any(g in norm for g in _GATILHOS_PESQUISA):
                texto_para_core = enriquecer_consulta(texto, plano_ativo)
            elif eh_continuacao(texto):
                texto_para_core = sm.texto_continuacao(texto)
        return inter, texto_para_core

    def registrar_apos_core(self, conversation_id: str, inter, origem: str) -> None:
        """Pós-Core: persiste/reusa o plano gerado (anexando o progresso à resposta) e
        grava sinais seguros no perfil (último tema estudado, última pesquisa). Só
        atualiza quando há um sinal concreto — nunca inventa. Best-effort."""
        try:
            sm = StudyMemory(self.store, conversation_id)
            _anexar_plano_estudo(sm, inter, origem)
        except PersistenceError:
            pass
        res = (getattr(inter, "resposta", None) and inter.resposta.resultado) or {}
        try:
            if res.get("tipo") == "plano_estudos" and res.get("tema"):
                self.profile.registrar_tema(res.get("tema"))
            elif res.get("tipo") == "pesquisa_web" and res.get("consulta"):
                self.profile.registrar_pesquisa(res.get("consulta"))
        except PersistenceError:
            pass

    # -- pesquisa: registrar a última consulta (usado pelo ResearchSpecialist) --
    def registrar_pesquisa(self, consulta: str) -> None:
        try:
            self.profile.registrar_pesquisa(consulta)
        except PersistenceError:
            pass

    # -- propostas de memória (Sprint 4) ---------------------------------
    def proposals(self, mkb=None, auditoria=None, actor: str = "usuario_local"):
        """Expõe a fila de PROPOSTAS de memória (Sprint 4) pelo mesmo ponto único de acesso.
        Não cria orquestrador paralelo — reusa o `store` e os controles da Sprint 3."""
        from .memory_proposals import ProposalQueue
        return ProposalQueue(self.store, mkb=mkb, auditoria=auditoria, actor=actor)

    # -- visão agregada (GET /memory) ------------------------------------
    def snapshot(self, conversation_id: str = None) -> dict:
        """Agrega as 5 memórias num único retorno (preparação para futuras Sprints)."""
        conversation, study = {}, {}
        if conversation_id:
            try:
                foco = self.foco(conversation_id)
                if foco and foco.assunto:
                    conversation = {"assunto": foco.assunto, "ancora": foco.ancora,
                                    "refinamentos": list(foco.refinamentos)}
            except PersistenceError:
                pass
            try:
                plano = StudyMemory(self.store, conversation_id).plano_ativo()
                if plano:
                    study = _plano_publico(plano)
            except PersistenceError:
                pass
        return {
            "conversation": conversation,
            "study": study,
            "profile": self.profile.obter(),
            "projects": self.projects.listar(),
            "preferences": self.preferences.listar(),
        }
