"""Testes do Jarvis Core (Fase 2). Valida contrato, roteamento, risco e intenção.

Rodar da raiz do repositório:
    python3 -m unittest discover -s core/tests -p 'test_*.py' -v
"""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.contract import Solicitacao, Resposta
from core.intent import RuleBasedIntentClassifier
from core.risk import KeywordRiskAssessor
from core.jarvis_core import JarvisCore
from core.approval import ApprovalGate, ApprovalParser, PENDENTE, APROVADA, RECUSADA
from core.specialists import StudySpecialist
from core.ollama import OllamaClient, OllamaError
from core.prompts import build_explanation_prompt, build_summary_prompt, build_quiz_prompt
from core.working_memory import WorkingMemory
from core.operational_history import (
    OperationalHistory, APROVACAO_CRIADA, APROVACAO_CONCEDIDA, APROVACAO_RECUSADA,
    OLLAMA_CHAMADA, OLLAMA_ERRO, CORE_ERRO,
)
from core.mkb_access import MKBAccess
from core.memory import MKBContextProvider, MemoryStub


class _FakeOllama:
    """Cliente Ollama de teste. Retorna texto fixo ou levanta erro; conta chamadas."""

    def __init__(self, resposta="conteudo gerado", erro=None):
        self.resposta = resposta
        self.erro = erro
        self.chamadas = 0
        self.ultimo_prompt = None

    def generate(self, prompt):
        self.chamadas += 1
        self.ultimo_prompt = prompt
        if self.erro:
            raise self.erro
        return self.resposta


class TestContrato(unittest.TestCase):
    def test_solicitacao_valida_e_ordem_dos_campos(self):
        s = Solicitacao("intent", {}, "study", [], "baixo", False)
        self.assertEqual(
            list(s.to_dict().keys()),
            ["id", "intencao", "contexto_autorizado", "modulo",
             "restricoes", "nivel_risco", "necessidade_aprovacao"],
        )

    def test_solicitacao_rejeita_nivel_risco_invalido(self):
        with self.assertRaises(ValueError):
            Solicitacao("i", {}, "study", [], "critico", False)

    def test_solicitacao_exige_modulo(self):
        with self.assertRaises(ValueError):
            Solicitacao("i", {}, "", [], "baixo", False)

    def test_resposta_exige_resultado_quando_sucesso(self):
        with self.assertRaises(ValueError):
            Resposta(id="x", status="sucesso", confianca="alta",
                     fontes=[], lacunas=[], proxima_acao_sugerida={})

    def test_resposta_ordem_dos_campos(self):
        r = Resposta(id="x", status="erro", confianca="alta", fontes=[],
                     lacunas=["a"], proxima_acao_sugerida={})
        self.assertEqual(
            list(r.to_dict().keys()),
            ["id", "status", "resultado", "confianca", "fontes",
             "evidencias", "lacunas", "proxima_acao_sugerida"],
        )


class TestIntent(unittest.TestCase):
    def setUp(self):
        self.clf = RuleBasedIntentClassifier()

    def test_saudacao_vira_conversa_geral(self):
        r = self.clf.classificar("Oi")
        self.assertEqual(r.categoria, "geral")
        self.assertEqual(r.modulo, "core")

    def test_vaga_roteia_job_hunter(self):
        r = self.clf.classificar("quero preparar meu currículo para uma vaga")
        self.assertEqual(r.categoria, "especialista")
        self.assertEqual(r.modulo, "job_hunter")

    def test_estudo_roteia_study(self):
        r = self.clf.classificar("me ajuda a montar um plano de estudo")
        self.assertEqual(r.modulo, "study")

    def test_pedido_sem_dominio_vira_desconhecida(self):
        r = self.clf.classificar("asdfghjkl zxcvbnm")
        self.assertEqual(r.categoria, "desconhecida")
        self.assertIsNone(r.modulo)


class TestRoteamentoEducacional(unittest.TestCase):
    """Sprint 2.4.1: pedidos educacionais chegam ao study; PDF/pesquisa preservados."""

    def setUp(self):
        self.clf = RuleBasedIntentClassifier()

    def _modulo(self, texto):
        return self.clf.classificar(texto).modulo

    def test_explicacao_vai_para_study(self):
        self.assertEqual(self._modulo("Explique o que é SQL"), "study")

    def test_questionario_vai_para_study(self):
        self.assertEqual(self._modulo("Crie um questionário sobre Python"), "study")

    def test_resumo_para_estudo_vai_para_study(self):
        self.assertEqual(self._modulo("Resuma este conteúdo para eu estudar"), "study")

    def test_pdf_continua_document(self):
        self.assertEqual(self._modulo("Resuma este PDF"), "document")

    def test_pesquisa_web_continua_research(self):
        self.assertEqual(
            self._modulo("Pesquise notícias sobre inteligência artificial"), "research"
        )


class TestRisco(unittest.TestCase):
    def setUp(self):
        self.risk = KeywordRiskAssessor()

    def test_enviar_e_alto_risco_com_aprovacao(self):
        r = self.risk.avaliar("pode enviar minha candidatura?", "job_hunter")
        self.assertEqual(r.nivel_risco, "alto")
        self.assertTrue(r.necessidade_aprovacao)
        self.assertTrue(r.motivos)

    def test_pedido_neutro_e_baixo_risco(self):
        r = self.risk.avaliar("me explique recursão", "study")
        self.assertEqual(r.nivel_risco, "baixo")
        self.assertFalse(r.necessidade_aprovacao)


class TestCoreFluxo(unittest.TestCase):
    def setUp(self):
        self.core = JarvisCore()

    def test_conversa_geral_retorna_sucesso(self):
        inter = self.core.processar("olá")
        self.assertEqual(inter.resposta.status, "sucesso")
        self.assertIsNotNone(inter.resposta.resultado)
        self.assertEqual(inter.solicitacao.id, inter.resposta.id)

    def test_especialista_indisponivel_estruturado(self):
        # Descoberta de vaga (baixo risco) continua no job_hunter (não implementado).
        inter = self.core.processar("quero encontrar vagas de emprego")
        self.assertEqual(inter.solicitacao.modulo, "job_hunter")
        self.assertEqual(inter.resposta.status, "erro")
        self.assertTrue(
            any(l.startswith("especialista_indisponivel") for l in inter.resposta.lacunas)
        )
        self.assertEqual(
            inter.resposta.proxima_acao_sugerida["acao"],
            "aguardar_implementacao_do_modulo",
        )

    def test_job_hunter_herda_restricoes_padrao(self):
        inter = self.core.processar("quero achar uma vaga")
        self.assertIn("nao_enviar_candidatura", inter.solicitacao.restricoes)

    def test_acao_sensivel_exige_aprovacao_na_solicitacao(self):
        inter = self.core.processar("enviar a candidatura para a vaga")
        self.assertTrue(inter.solicitacao.necessidade_aprovacao)
        self.assertEqual(inter.solicitacao.nivel_risco, "alto")
        self.assertIn("nao_executar_sem_aprovacao", inter.solicitacao.restricoes)

    def test_pedido_desconhecido_estruturado(self):
        inter = self.core.processar("qwerty zxcvb")
        self.assertEqual(inter.resposta.status, "erro")
        self.assertIn("intencao_nao_reconhecida", inter.resposta.lacunas)

    def test_entrada_vazia_estruturada(self):
        inter = self.core.processar("   ")
        self.assertEqual(inter.resposta.status, "erro")
        self.assertIn("entrada_vazia", inter.resposta.lacunas)

    def test_id_unico_por_interacao(self):
        a = self.core.processar("oi")
        b = self.core.processar("oi")
        self.assertNotEqual(a.solicitacao.id, b.solicitacao.id)


class TestApprovalParser(unittest.TestCase):
    def setUp(self):
        self.p = ApprovalParser()

    def test_sim_explicito(self):
        self.assertEqual(self.p.interpretar("sim"), "sim")
        self.assertEqual(self.p.interpretar("Aprovo, pode"), "sim")

    def test_nao_explicito(self):
        self.assertEqual(self.p.interpretar("não"), "nao")
        self.assertEqual(self.p.interpretar("recuso"), "nao")

    def test_incerteza_e_vazio_sao_ambiguos(self):
        for t in ("talvez", "não sei", "acho que sim", "", "qualquer coisa"):
            self.assertEqual(self.p.interpretar(t), "ambiguo", t)

    def test_contradicao_e_ambigua(self):
        self.assertEqual(self.p.interpretar("sim não"), "ambiguo")


class TestApprovalGate(unittest.TestCase):
    def _sol(self):
        return Solicitacao("enviar", {}, "core", [], "alto", True)

    def test_criar_pendencia_e_status(self):
        gate = ApprovalGate()
        sol = self._sol()
        reg = gate.criar_pendencia(sol, ["envia conteudo a terceiros"])
        self.assertEqual(reg.status, PENDENTE)
        self.assertEqual(gate.status(sol.id), PENDENTE)

    def test_aprovar_marca_aprovada_vinculada_ao_id(self):
        gate = ApprovalGate()
        sol = self._sol()
        gate.criar_pendencia(sol)
        gate.registrar_decisao(sol.id, True)
        self.assertEqual(gate.status(sol.id), APROVADA)
        self.assertTrue(gate.esta_aprovada(sol.id))

    def test_nao_reutilizavel_apos_decidida(self):
        gate = ApprovalGate()
        sol = self._sol()
        gate.criar_pendencia(sol)
        gate.registrar_decisao(sol.id, True)
        with self.assertRaises(ValueError):
            gate.registrar_decisao(sol.id, True)   # tentativa de reutilização/redecisão

    def test_decisao_sem_pendencia_falha(self):
        gate = ApprovalGate()
        with self.assertRaises(KeyError):
            gate.registrar_decisao("req-inexistente", True)

    def test_aprovacao_nao_vaza_para_outra_solicitacao(self):
        gate = ApprovalGate()
        a, b = self._sol(), self._sol()
        gate.criar_pendencia(a)
        gate.registrar_decisao(a.id, True)
        gate.criar_pendencia(b)
        self.assertTrue(gate.esta_aprovada(a.id))
        self.assertFalse(gate.esta_aprovada(b.id))   # b continua pendente


class TestCoreAprovacao(unittest.TestCase):
    def setUp(self):
        self.core = JarvisCore()

    def test_pedido_alto_risco_abre_pendencia(self):
        inter = self.core.processar("enviar minha candidatura para a vaga")
        self.assertTrue(inter.solicitacao.necessidade_aprovacao)
        self.assertEqual(inter.resposta.status, "pendente_aprovacao")
        self.assertEqual(self.core.aprovacao.status(inter.solicitacao.id), PENDENTE)

    def test_fluxo_aprovado_registra_sem_execucao(self):
        pend = self.core.processar("enviar minha candidatura para a vaga")
        sol_id = pend.solicitacao.id
        dec = self.core.processar("sim")
        self.assertEqual(dec.resposta.status, "parcial")
        self.assertEqual(dec.resposta.id, sol_id)             # vinculada ao id
        self.assertEqual(dec.resposta.resultado["execucao"], "nao_conectada")
        self.assertEqual(self.core.aprovacao.status(sol_id), APROVADA)

    def test_fluxo_recusado_bloqueia(self):
        pend = self.core.processar("enviar minha candidatura para a vaga")
        sol_id = pend.solicitacao.id
        dec = self.core.processar("não")
        self.assertEqual(dec.resposta.status, "erro")
        self.assertIn("aprovacao_recusada", dec.resposta.lacunas)
        self.assertEqual(self.core.aprovacao.status(sol_id), RECUSADA)

    def test_ambiguo_reprompt_sem_aprovar(self):
        pend = self.core.processar("enviar minha candidatura para a vaga")
        sol_id = pend.solicitacao.id
        amb = self.core.processar("talvez")
        self.assertEqual(amb.resposta.status, "pendente_aprovacao")
        self.assertEqual(self.core.aprovacao.status(sol_id), PENDENTE)  # ainda não decidida
        # depois de aprovar, resolve normalmente
        dec = self.core.processar("sim")
        self.assertEqual(self.core.aprovacao.status(sol_id), APROVADA)

    def test_vazio_durante_pendencia_nao_aprova(self):
        self.core.processar("enviar minha candidatura para a vaga")
        amb = self.core.processar("   ")
        self.assertEqual(amb.resposta.status, "pendente_aprovacao")

    def test_baixo_risco_nao_abre_pendencia(self):
        inter = self.core.processar("me explique recursão")
        self.assertFalse(inter.solicitacao.necessidade_aprovacao)
        self.assertNotEqual(inter.resposta.status, "pendente_aprovacao")

    def test_ids_distintos_entre_aprovacoes_sequenciais(self):
        a = self.core.processar("enviar candidatura")
        self.core.processar("sim")
        b = self.core.processar("publicar meu portfolio")
        self.assertNotEqual(a.solicitacao.id, b.solicitacao.id)
        self.assertEqual(b.resposta.status, "pendente_aprovacao")


class TestEspecialistas(unittest.TestCase):
    def setUp(self):
        self.core = JarvisCore()

    def test_core_despacha_plano_para_study_pela_interface(self):
        # Atualizado na Sprint 2.4: o Study deixou de ser stub e atende o plano.
        inter = self.core.processar("me ajuda a montar um plano de estudos de python")
        self.assertEqual(inter.solicitacao.modulo, "study")
        self.assertEqual(inter.resposta.id, inter.solicitacao.id)
        self.assertEqual(inter.resposta.status, "sucesso")
        self.assertEqual(inter.resposta.resultado["tipo"], "plano_estudos")

    def test_especialista_sem_stub_continua_indisponivel(self):
        # personal_organization ainda não está conectado ao Core.
        inter = self.core.processar("quero organizar minhas tarefas da semana")
        self.assertEqual(inter.solicitacao.modulo, "personal_organization")
        self.assertTrue(
            any(l.startswith("especialista_indisponivel") for l in inter.resposta.lacunas)
        )

    def test_interface_permite_injecao_de_especialista(self):
        class FakeSpec:
            def atender(self, solicitacao, texto_usuario=""):
                return Resposta(id=solicitacao.id, status="sucesso", confianca="alta",
                                fontes=[], lacunas=[], resultado={"ok": True},
                                proxima_acao_sugerida={})
        core = JarvisCore(especialistas={"study": FakeSpec()})
        inter = core.processar("plano de estudos")
        self.assertEqual(inter.resposta.status, "sucesso")
        self.assertEqual(inter.resposta.resultado, {"ok": True})


class TestStudySpecialist(unittest.TestCase):
    def setUp(self):
        from core.specialists import StudySpecialist
        self.spec = StudySpecialist()

    def _sol(self):
        return Solicitacao("apoio a estudos", {}, "study", [], "baixo", False)

    def test_plano_de_estudos_gera_plano_sem_ia(self):
        sol = self._sol()
        r = self.spec.atender(sol, "Monte um plano de estudos para Python")
        self.assertEqual(r.status, "sucesso")
        self.assertEqual(r.id, sol.id)
        self.assertEqual(r.resultado["tipo"], "plano_estudos")
        self.assertFalse(r.resultado["depende_ia"])
        self.assertEqual(r.resultado["tema"], "Python")
        self.assertTrue(len(r.resultado["plano"]) >= 1)

    def test_explicacao_informa_ia_nao_conectada(self):
        r = self.spec.atender(self._sol(), "Explique o que é SQL")
        self.assertEqual(r.status, "erro")
        self.assertEqual(r.resultado["tipo"], "explicacao")
        self.assertTrue(r.resultado["depende_ia"])
        self.assertIn("ia_local_nao_conectada", r.lacunas)

    def test_pdf_sem_caminho_e_sem_ollama(self):
        # Sprint 4.1: "Resuma este PDF" sem caminho e sem Ollama vira um resumo
        # que depende da IA (não há arquivo .pdf para ler).
        r = self.spec.atender(self._sol(), "Resuma este PDF")
        self.assertEqual(r.status, "erro")
        self.assertEqual(r.resultado["tipo"], "resumo")
        self.assertIn("ia_local_nao_conectada", r.lacunas)

    def test_resumo_sem_pdf_depende_de_ia(self):
        r = self.spec.atender(self._sol(), "Faça um resumo do capítulo 3")
        self.assertEqual(r.resultado["tipo"], "resumo")
        self.assertTrue(r.resultado["depende_ia"])

    def test_questionario_depende_de_ia(self):
        r = self.spec.atender(self._sol(), "Crie um questionário sobre álgebra")
        self.assertEqual(r.resultado["tipo"], "questionario")
        self.assertTrue(r.resultado["depende_ia"])

    def test_pedido_de_estudo_indefinido(self):
        r = self.spec.atender(self._sol(), "quero estudar")
        self.assertEqual(r.resultado["tipo"], "indefinido")
        self.assertIn("tipo_estudo_nao_identificado", r.lacunas)


class TestStudyOllama(unittest.TestCase):
    """StudySpecialist com Ollama (via mock — sem depender do Ollama real)."""

    def _sol(self):
        return Solicitacao("apoio a estudos", {}, "study", [], "baixo", False)

    def test_explicacao_usa_ollama(self):
        fake = _FakeOllama("SQL é uma linguagem de consulta.")
        r = StudySpecialist(fake).atender(self._sol(), "Explique o que é SQL")
        self.assertEqual(r.status, "sucesso")
        self.assertEqual(r.resultado["tipo"], "explicacao")
        self.assertEqual(r.resultado["conteudo"], "SQL é uma linguagem de consulta.")
        self.assertEqual(fake.chamadas, 1)

    def test_questionario_usa_ollama(self):
        fake = _FakeOllama("1) O que é uma lista?")
        r = StudySpecialist(fake).atender(self._sol(), "Crie um questionário sobre Python")
        self.assertEqual(r.status, "sucesso")
        self.assertEqual(r.resultado["tipo"], "questionario")
        self.assertEqual(fake.chamadas, 1)

    def test_resumo_usa_ollama(self):
        fake = _FakeOllama("Resumo do conteúdo.")
        r = StudySpecialist(fake).atender(self._sol(), "Resuma este conteúdo para eu estudar")
        self.assertEqual(r.status, "sucesso")
        self.assertEqual(r.resultado["tipo"], "resumo")
        self.assertEqual(fake.chamadas, 1)

    def test_plano_nao_usa_ollama(self):
        fake = _FakeOllama(erro=OllamaError("não deveria ser chamado"))
        r = StudySpecialist(fake).atender(self._sol(), "Monte um plano de estudos para Python")
        self.assertEqual(r.status, "sucesso")
        self.assertEqual(r.resultado["tipo"], "plano_estudos")
        self.assertEqual(fake.chamadas, 0)   # plano não chama a IA

    def test_ollama_desligado_retorna_erro_estruturado(self):
        fake = _FakeOllama(erro=OllamaError("Ollama indisponível"))
        r = StudySpecialist(fake).atender(self._sol(), "Explique o que é SQL")
        self.assertEqual(r.status, "erro")
        self.assertIn("ia_local_indisponivel", r.lacunas)
        self.assertIn("motivo", r.resultado)

    def test_sem_cliente_informa_nao_conectada(self):
        r = StudySpecialist().atender(self._sol(), "Explique o que é SQL")
        self.assertEqual(r.status, "erro")
        self.assertIn("ia_local_nao_conectada", r.lacunas)


class TestCoreOllama(unittest.TestCase):
    def test_core_despacha_explicacao_ao_ollama(self):
        fake = _FakeOllama("SQL é uma linguagem.")
        core = JarvisCore(especialistas={"study": StudySpecialist(fake)})
        inter = core.processar("Explique o que é SQL")
        self.assertEqual(inter.resposta.status, "sucesso")
        self.assertEqual(inter.resposta.resultado["conteudo"], "SQL é uma linguagem.")
        self.assertEqual(fake.chamadas, 1)

    def test_core_nao_quebra_com_ollama_desligado(self):
        fake = _FakeOllama(erro=OllamaError("connection refused"))
        core = JarvisCore(especialistas={"study": StudySpecialist(fake)})
        inter = core.processar("Crie um questionário sobre Python")
        self.assertEqual(inter.resposta.status, "erro")
        self.assertIn("ia_local_indisponivel", inter.resposta.lacunas)


class TestOllamaClient(unittest.TestCase):
    """Cliente Ollama com urlopen mockado — hermético, sem rede real."""

    def _resp(self, payload: bytes):
        class R:
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def read(s): return payload
        return R()

    def test_generate_sucesso(self):
        with mock.patch("core.ollama.urllib.request.urlopen",
                        return_value=self._resp(b'{"response":"ok"}')):
            self.assertEqual(OllamaClient().generate("x"), "ok")

    def test_generate_offline_vira_ollamaerror(self):
        import urllib.error
        with mock.patch("core.ollama.urllib.request.urlopen",
                        side_effect=urllib.error.URLError("connection refused")):
            with self.assertRaises(OllamaError):
                OllamaClient().generate("x")

    def test_generate_timeout_vira_ollamaerror(self):
        with mock.patch("core.ollama.urllib.request.urlopen",
                        side_effect=TimeoutError("timed out")):
            with self.assertRaises(OllamaError):
                OllamaClient().generate("x")

    def test_generate_json_invalido(self):
        with mock.patch("core.ollama.urllib.request.urlopen",
                        return_value=self._resp(b'nao e json')):
            with self.assertRaises(OllamaError):
                OllamaClient().generate("x")

    def test_generate_sem_campo_response(self):
        with mock.patch("core.ollama.urllib.request.urlopen",
                        return_value=self._resp(b'{"foo":1}')):
            with self.assertRaises(OllamaError):
                OllamaClient().generate("x")


class TestPromptBuilders(unittest.TestCase):
    """Garante que a extração não mudou as strings dos prompts."""

    def test_explanation(self):
        self.assertEqual(
            build_explanation_prompt("SQL"),
            "Explique de forma didática e objetiva, em português, o seguinte: SQL",
        )

    def test_summary(self):
        self.assertEqual(
            build_summary_prompt("cap 3"),
            "Resuma em português, de forma clara para estudo, o seguinte conteúdo: cap 3",
        )

    def test_quiz(self):
        self.assertEqual(
            build_quiz_prompt("Python"),
            "Crie um questionário de estudo em português, com perguntas e respostas, sobre: Python",
        )

    def test_specialist_envia_prompt_do_builder(self):
        fake = _FakeOllama("ok")
        sol = Solicitacao("apoio a estudos", {}, "study", [], "baixo", False)
        StudySpecialist(fake).atender(sol, "Explique o que é SQL")
        self.assertEqual(fake.ultimo_prompt, build_explanation_prompt("Explique o que é SQL"))


class TestWorkingMemory(unittest.TestCase):
    def _inter(self, i):
        from core.jarvis_core import Interacao
        sol = Solicitacao(f"intent-{i}", {}, "core", [], "baixo", False)
        resp = Resposta(id=sol.id, status="erro", confianca="alta", fontes=[],
                        lacunas=["x"], proxima_acao_sugerida={})
        return Interacao(sol, resp)

    def test_registrar_turno_atualiza_ultimos(self):
        wm = WorkingMemory()
        inter = self._inter(1)
        wm.registrar_turno(inter)
        self.assertIs(wm.ultima_solicitacao, inter.solicitacao)
        self.assertIs(wm.ultima_resposta, inter.resposta)
        self.assertEqual(len(wm.turnos), 1)

    def test_limita_aos_ultimos_5_turnos(self):
        wm = WorkingMemory()
        inters = [self._inter(i) for i in range(7)]
        for it in inters:
            wm.registrar_turno(it)
        self.assertEqual(len(wm.turnos), 5)
        # mantém os 5 mais recentes (turnos 2..6)
        self.assertIs(wm.turnos[0], inters[2])
        self.assertIs(wm.turnos[-1], inters[6])

    def test_pendencia_definir_e_limpar(self):
        wm = WorkingMemory()
        self.assertFalse(wm.tem_pendencia())
        sol = Solicitacao("i", {}, "core", [], "alto", True)
        wm.definir_pendente(sol)
        self.assertTrue(wm.tem_pendencia())
        self.assertIs(wm.solicitacao_pendente, sol)
        wm.limpar_pendente()
        self.assertFalse(wm.tem_pendencia())


class TestCoreWorkingMemory(unittest.TestCase):
    def setUp(self):
        self.core = JarvisCore()

    def test_core_atualiza_memoria_a_cada_turno(self):
        self.core.processar("oi")
        self.assertEqual(self.core.working.ultima_resposta.status, "sucesso")
        self.assertEqual(len(self.core.working.turnos), 1)

    def test_core_limita_a_5_turnos(self):
        for _ in range(7):
            self.core.processar("oi")
        self.assertEqual(len(self.core.working.turnos), 5)

    def test_pendencia_de_aprovacao_vive_na_working_memory(self):
        inter = self.core.processar("enviar minha candidatura para a vaga")
        self.assertTrue(self.core.working.tem_pendencia())
        self.assertEqual(self.core.working.solicitacao_pendente.id, inter.solicitacao.id)
        self.core.processar("sim")
        self.assertFalse(self.core.working.tem_pendencia())

    def test_study_recebe_referencia_da_working_memory(self):
        self.assertIs(self.core.especialistas["study"].working, self.core.working)


class TestOperationalHistory(unittest.TestCase):
    def test_registrar_gera_evento_com_campos(self):
        h = OperationalHistory(relogio=lambda: 123.0)
        ev = h.registrar(APROVACAO_CRIADA, "req-1", "job_hunter", "solicitada")
        self.assertEqual(ev.timestamp, 123.0)
        self.assertEqual(ev.tipo, APROVACAO_CRIADA)
        self.assertEqual(ev.solicitacao_id, "req-1")
        self.assertEqual(ev.modulo, "job_hunter")
        self.assertEqual(ev.descricao, "solicitada")
        self.assertEqual(len(h), 1)

    def test_eventos_preserva_ordem(self):
        h = OperationalHistory(relogio=lambda: 1.0)
        h.registrar(APROVACAO_CRIADA, "a")
        h.registrar(APROVACAO_CONCEDIDA, "a")
        self.assertEqual([e.tipo for e in h.eventos],
                         [APROVACAO_CRIADA, APROVACAO_CONCEDIDA])


class TestCoreOperationalHistory(unittest.TestCase):
    def _tipos(self, core):
        return [e.tipo for e in core.history.eventos]

    def test_aprovacao_criada_e_concedida(self):
        core = JarvisCore()
        core.processar("enviar minha candidatura para a vaga")
        core.processar("sim")
        self.assertIn(APROVACAO_CRIADA, self._tipos(core))
        self.assertIn(APROVACAO_CONCEDIDA, self._tipos(core))

    def test_aprovacao_recusada(self):
        core = JarvisCore()
        core.processar("publicar meu portfolio no linkedin")
        core.processar("nao")
        self.assertIn(APROVACAO_RECUSADA, self._tipos(core))

    def test_ollama_chamada_registrada(self):
        core = JarvisCore(especialistas={"study": StudySpecialist(_FakeOllama("ok"))})
        core.processar("Explique o que é SQL")
        self.assertIn(OLLAMA_CHAMADA, self._tipos(core))

    def test_ollama_erro_registrado(self):
        fake = _FakeOllama(erro=OllamaError("offline"))
        core = JarvisCore(especialistas={"study": StudySpecialist(fake)})
        core.processar("Explique o que é SQL")
        self.assertIn(OLLAMA_ERRO, self._tipos(core))

    def test_erro_do_core_registrado_e_resposta_segura(self):
        class BoomClassifier:
            def classificar(self, texto):
                raise RuntimeError("boom")
        core = JarvisCore(classificador=BoomClassifier())
        inter = core.processar("qualquer coisa")
        self.assertEqual(inter.resposta.status, "erro")
        self.assertIn("erro_interno_core", inter.resposta.lacunas)
        self.assertIn(CORE_ERRO, self._tipos(core))

    def test_history_separado_da_working_memory(self):
        core = JarvisCore()
        core.processar("oi")
        # WM cuida da conversa; history cuida de eventos (nenhum evento em conversa simples).
        self.assertEqual(len(core.working.turnos), 1)
        self.assertEqual(len(core.history), 0)


class TestMKBAccess(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _escrever(self, nome, conteudo):
        p = self.base / nome
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(conteudo, encoding="utf-8")

    def test_encontra_arquivo_md_relevante(self):
        self._escrever("python.md", "Python é uma linguagem de programação.")
        self._escrever("sql.md", "SQL serve para bancos de dados.")
        r = MKBAccess(str(self.base)).buscar("python")
        self.assertEqual(r.status, "sucesso")
        self.assertEqual(len(r.trechos), 1)
        self.assertEqual(r.trechos[0].arquivo, "python.md")
        self.assertEqual(r.trechos[0].termo, "python")
        self.assertIn("Python", r.trechos[0].trecho)

    def test_busca_case_insensitive(self):
        self._escrever("nota.md", "Estudos sobre RECURSÃO em algoritmos.")
        r = MKBAccess(str(self.base)).buscar("recursão")
        self.assertEqual(r.status, "sucesso")
        self.assertEqual(len(r.trechos), 1)

    def test_ignora_arquivos_nao_md(self):
        self._escrever("nota.txt", "python aparece aqui")
        self._escrever("real.md", "conteúdo sobre java")
        r = MKBAccess(str(self.base)).buscar("python")
        self.assertEqual(r.status, "sucesso")
        self.assertEqual(r.lacunas, ["nenhum_resultado"])  # .txt não é lido

    def test_nao_le_fora_da_base(self):
        # termo só existe num arquivo FORA da base
        fora = self.base.parent / "segredo_fora.md"
        fora.write_text("senha secreta", encoding="utf-8")
        try:
            self._escrever("dentro.md", "nada relevante aqui")
            r = MKBAccess(str(self.base)).buscar("senha")
            self.assertEqual(r.lacunas, ["nenhum_resultado"])
        finally:
            fora.unlink()

    def test_pasta_inexistente_erro_estruturado(self):
        r = MKBAccess(str(self.base / "nao_existe")).buscar("x")
        self.assertEqual(r.status, "erro")
        self.assertIn("mkb_inexistente", r.lacunas)

    def test_pasta_vazia_erro_estruturado(self):
        r = MKBAccess(str(self.base)).buscar("x")  # sem nenhum .md
        self.assertEqual(r.status, "erro")
        self.assertIn("mkb_vazia", r.lacunas)

    def test_limita_quantidade_de_resultados(self):
        for i in range(6):
            self._escrever(f"arq{i}.md", "assunto: python")
        r = MKBAccess(str(self.base)).buscar("python", max_resultados=2)
        self.assertEqual(len(r.trechos), 2)

    def test_ordena_por_relevancia(self):
        self._escrever("pouco.md", "python")
        self._escrever("muito.md", "python python python")
        r = MKBAccess(str(self.base)).buscar("python")
        self.assertEqual(r.trechos[0].arquivo, "muito.md")  # mais ocorrências primeiro


class TestMKBNoPromptStudy(unittest.TestCase):
    def _sol(self, contexto=None):
        return Solicitacao("apoio a estudos", contexto or {}, "study", [], "baixo", False)

    def test_contexto_mkb_entra_no_prompt(self):
        fake = _FakeOllama("ok")
        ctx = {"contexto_disponivel": [
            {"arquivo": "python.md", "termo": "python", "trecho": "Python é uma linguagem."}
        ]}
        r = StudySpecialist(fake).atender(self._sol(ctx), "Explique o que é Python")
        self.assertIn("Python é uma linguagem.", fake.ultimo_prompt)
        self.assertIn("MKB", fake.ultimo_prompt)
        self.assertTrue(r.resultado["mkb_utilizada"])
        self.assertIn("mkb:python.md", r.fontes)

    def test_sem_contexto_prompt_continua_valido(self):
        fake = _FakeOllama("ok")
        r = StudySpecialist(fake).atender(self._sol(), "Explique o que é SQL")
        # prompt idêntico ao builder sem contexto (comportamento preservado)
        self.assertEqual(fake.ultimo_prompt, build_explanation_prompt("Explique o que é SQL"))
        self.assertNotIn("MKB", fake.ultimo_prompt)
        self.assertFalse(r.resultado["mkb_utilizada"])

    def test_nenhum_trecho_inventado(self):
        # apenas o trecho fornecido aparece; nada é fabricado
        fake = _FakeOllama("ok")
        ctx = {"contexto_disponivel": [
            {"arquivo": "a.md", "termo": "recursao", "trecho": "Recursão é uma função que chama a si mesma."}
        ]}
        StudySpecialist(fake).atender(self._sol(ctx), "Resuma recursão")
        bloco = fake.ultimo_prompt.split("MKB")[1]
        self.assertIn("Recursão é uma função que chama a si mesma.", bloco)
        self.assertEqual(bloco.count("- ["), 1)  # exatamente um trecho


class _RecordingOllama:
    def __init__(self, resposta="RESP1"):
        self.resposta = resposta
        self.prompts = []

    def generate(self, prompt):
        self.prompts.append(prompt)
        return self.resposta


class TestHistoricoConversaStudy(unittest.TestCase):
    def _turno_study(self, wm, conteudo):
        from core.jarvis_core import Interacao
        sol = Solicitacao("apoio a estudos", {}, "study", [], "baixo", False)
        resp = Resposta(id=sol.id, status="sucesso", confianca="media", fontes=[],
                        lacunas=[], resultado={"tipo": "explicacao", "conteudo": conteudo},
                        proxima_acao_sugerida={})
        wm.registrar_turno(Interacao(sol, resp))

    def test_continuacao_recebe_contexto_anterior(self):
        wm = WorkingMemory()
        fake = _RecordingOllama("RESP1")
        spec = StudySpecialist(fake, working=wm)
        core = JarvisCore(working=wm, especialistas={"study": spec})
        core.processar("Explique o que é Python")   # turno 1
        core.processar("explique melhor")            # turno 2 (continuação)
        self.assertNotIn("Contexto recente", fake.prompts[0])   # turno 1 sem histórico
        self.assertIn("Contexto recente", fake.prompts[1])      # turno 2 com histórico
        self.assertIn("RESP1", fake.prompts[1])

    def test_sem_historico_comportamento_atual(self):
        fake = _FakeOllama("ok")
        r = StudySpecialist(fake).atender(
            Solicitacao("apoio a estudos", {}, "study", [], "baixo", False),
            "Explique o que é SQL")
        self.assertEqual(fake.ultimo_prompt, build_explanation_prompt("Explique o que é SQL"))
        self.assertFalse(r.resultado["historico_utilizado"])

    def test_pedido_atual_nao_duplicado(self):
        wm = WorkingMemory()
        self._turno_study(wm, "ANTERIOR")
        fake = _FakeOllama("ok")
        StudySpecialist(fake, working=wm).atender(
            Solicitacao("apoio a estudos", {}, "study", [], "baixo", False),
            "explique melhor")
        bloco = fake.ultimo_prompt.split("Contexto recente")[1]
        self.assertIn("ANTERIOR", bloco)
        self.assertEqual(bloco.count("- "), 1)  # só o turno anterior, não o atual

    def test_apenas_ultimos_5_turnos(self):
        wm = WorkingMemory()  # deque maxlen=5
        for i in range(7):
            self._turno_study(wm, f"conteudo{i}")
        fake = _FakeOllama("ok")
        StudySpecialist(fake, working=wm).atender(
            Solicitacao("apoio a estudos", {}, "study", [], "baixo", False),
            "resuma novamente")
        # os mais antigos (0 e 1) saíram da WM; usa no máximo os últimos (cap de 3)
        self.assertNotIn("conteudo0", fake.ultimo_prompt)
        self.assertNotIn("conteudo1", fake.ultimo_prompt)
        self.assertIn("conteudo6", fake.ultimo_prompt)

    def test_mkb_e_historico_juntos(self):
        wm = WorkingMemory()
        self._turno_study(wm, "ANTERIOR")
        ctx = {"contexto_disponivel": [
            {"arquivo": "python.md", "termo": "python", "trecho": "Python é uma linguagem."}
        ]}
        fake = _FakeOllama("ok")
        StudySpecialist(fake, working=wm).atender(
            Solicitacao("apoio a estudos", ctx, "study", [], "baixo", False),
            "explique melhor")
        self.assertIn("Contexto recente", fake.ultimo_prompt)
        self.assertIn("MKB", fake.ultimo_prompt)
        self.assertIn("ANTERIOR", fake.ultimo_prompt)
        self.assertIn("Python é uma linguagem.", fake.ultimo_prompt)


class TestMKBIntegracaoCore(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        (base / "python.md").write_text("Python é uma linguagem de programação.", encoding="utf-8")
        self.provider = MKBContextProvider(MKBAccess(str(base)))

    def tearDown(self):
        self._tmp.cleanup()

    def _core(self, provider):
        return JarvisCore(
            memoria=provider,
            especialistas={"study": StudySpecialist(_FakeOllama("ok"))},
        )

    def test_core_nao_usa_mais_o_stub_por_padrao(self):
        self.assertIsInstance(JarvisCore().memoria, MKBContextProvider)

    def test_solicitacao_recebe_trechos_da_mkb(self):
        core = self._core(self.provider)
        inter = core.processar("Explique o que é Python")
        ctx = inter.solicitacao.contexto_autorizado
        self.assertIn("contexto_disponivel", ctx)
        self.assertEqual(ctx["contexto_disponivel"][0]["arquivo"], "python.md")
        self.assertEqual(ctx["contexto_disponivel"][0]["termo"], "python")

    def test_sem_resultado_contexto_vazio(self):
        core = self._core(self.provider)
        inter = core.processar("Explique o que é Kubernetes")
        self.assertEqual(inter.solicitacao.contexto_autorizado, {})

    def test_mkb_ausente_nao_quebra(self):
        provider = MKBContextProvider(MKBAccess(str(Path(self._tmp.name) / "nao_existe")))
        core = self._core(provider)
        inter = core.processar("Explique o que é Python")
        self.assertEqual(inter.solicitacao.contexto_autorizado, {})
        self.assertEqual(inter.resposta.status, "sucesso")  # segue normal

    def test_conversa_geral_nao_consulta_mkb(self):
        core = self._core(self.provider)
        inter = core.processar("oi")
        self.assertEqual(inter.solicitacao.contexto_autorizado, {})

    def test_fim_a_fim_prompt_recebe_contexto_da_mkb(self):
        fake = _FakeOllama("ok")
        core = JarvisCore(memoria=self.provider,
                          especialistas={"study": StudySpecialist(fake)})
        inter = core.processar("Explique o que é Python")
        self.assertIn("Python é uma linguagem", fake.ultimo_prompt)
        self.assertTrue(inter.resposta.resultado["mkb_utilizada"])


if __name__ == "__main__":
    unittest.main()


# PDF de texto (2 páginas) gerado com reportlab e embutido em base64 — os testes
# dependem só do LEITOR (pypdf), não de um gerador. Página 1: "Python ... recursao";
# página 2: "SQL ... bancos de dados".
_FIXTURE_PDF_B64 = (
    "JVBERi0xLjMKJZOMi54gUmVwb3J0TGFiIEdlbmVyYXRlZCBQREYgZG9jdW1lbnQgKG9wZW5zb3Vy"
    "Y2UpCjEgMCBvYmoKPDwKL0YxIDIgMCBSCj4+CmVuZG9iagoyIDAgb2JqCjw8Ci9CYXNlRm9udCAv"
    "SGVsdmV0aWNhIC9FbmNvZGluZyAvV2luQW5zaUVuY29kaW5nIC9OYW1lIC9GMSAvU3VidHlwZSAv"
    "VHlwZTEgL1R5cGUgL0ZvbnQKPj4KZW5kb2JqCjMgMCBvYmoKPDwKL0NvbnRlbnRzIDggMCBSIC9N"
    "ZWRpYUJveCBbIDAgMCA2MTIgNzkyIF0gL1BhcmVudCA3IDAgUiAvUmVzb3VyY2VzIDw8Ci9Gb250"
    "IDEgMCBSIC9Qcm9jU2V0IFsgL1BERiAvVGV4dCAvSW1hZ2VCIC9JbWFnZUMgL0ltYWdlSSBdCj4+"
    "IC9Sb3RhdGUgMCAvVHJhbnMgPDwKCj4+IAogIC9UeXBlIC9QYWdlCj4+CmVuZG9iago0IDAgb2Jq"
    "Cjw8Ci9Db250ZW50cyA5IDAgUiAvTWVkaWFCb3ggWyAwIDAgNjEyIDc5MiBdIC9QYXJlbnQgNyAw"
    "IFIgL1Jlc291cmNlcyA8PAovRm9udCAxIDAgUiAvUHJvY1NldCBbIC9QREYgL1RleHQgL0ltYWdl"
    "QiAvSW1hZ2VDIC9JbWFnZUkgXQo+PiAvUm90YXRlIDAgL1RyYW5zIDw8Cgo+PiAKICAvVHlwZSAv"
    "UGFnZQo+PgplbmRvYmoKNSAwIG9iago8PAovUGFnZU1vZGUgL1VzZU5vbmUgL1BhZ2VzIDcgMCBS"
    "IC9UeXBlIC9DYXRhbG9nCj4+CmVuZG9iago2IDAgb2JqCjw8Ci9BdXRob3IgKGFub255bW91cykg"
    "L0NyZWF0aW9uRGF0ZSAoRDoyMDI2MDczMDA5MTQzOSswMCcwMCcpIC9DcmVhdG9yIChhbm9ueW1v"
    "dXMpIC9LZXl3b3JkcyAoKSAvTW9kRGF0ZSAoRDoyMDI2MDczMDA5MTQzOSswMCcwMCcpIC9Qcm9k"
    "dWNlciAoUmVwb3J0TGFiIFBERiBMaWJyYXJ5IC0gXChvcGVuc291cmNlXCkpIAogIC9TdWJqZWN0"
    "ICh1bnNwZWNpZmllZCkgL1RpdGxlICh1bnRpdGxlZCkgL1RyYXBwZWQgL0ZhbHNlCj4+CmVuZG9i"
    "ago3IDAgb2JqCjw8Ci9Db3VudCAyIC9LaWRzIFsgMyAwIFIgNCAwIFIgXSAvVHlwZSAvUGFnZXMK"
    "Pj4KZW5kb2JqCjggMCBvYmoKPDwKL0ZpbHRlciBbIC9BU0NJSTg1RGVjb2RlIC9GbGF0ZURlY29k"
    "ZSBdIC9MZW5ndGggMTMwCj4+CnN0cmVhbQpHYXBRaDBFPUYsMFVcSDNUXHBOWVReUUtrP3RjPklQ"
    "LDtXI1UxXjIzaWhQRU1fP0NXNEtJU2k8IVs3YCNPQl9zS0pBaCooXUw3SiU+X1YyOFVuVWhCSkJG"
    "JTZyJmZbNEtxZClYZFw+YT5IcCgyWE89WihzL1deUE8+UUBbJCljNn4+ZW5kc3RyZWFtCmVuZG9i"
    "ago5IDAgb2JqCjw8Ci9GaWx0ZXIgWyAvQVNDSUk4NURlY29kZSAvRmxhdGVEZWNvZGUgXSAvTGVu"
    "Z3RoIDEzNAo+PgpzdHJlYW0KR2FwQEUwYWBSZidMWzpEbk9nMmNeQmpPYj4/UycmMCteaGwiViRq"
    "cl9vPixXR2ZCLmhUbytzc1FQMkVWciE2MnEvKCwrQDNtX1hUR0JxYElOaWdabG9QOm82MTBEOXJK"
    "dEh1JTFfKUtXRiJLUmAqUys9N01AO1lwciZHdHMhVkg6MFoyfj5lbmRzdHJlYW0KZW5kb2JqCnhy"
    "ZWYKMCAxMAowMDAwMDAwMDAwIDY1NTM1IGYgCjAwMDAwMDAwNjEgMDAwMDAgbiAKMDAwMDAwMDA5"
    "MiAwMDAwMCBuIAowMDAwMDAwMTk5IDAwMDAwIG4gCjAwMDAwMDAzOTIgMDAwMDAgbiAKMDAwMDAw"
    "MDU4NSAwMDAwMCBuIAowMDAwMDAwNjUzIDAwMDAwIG4gCjAwMDAwMDA5MTQgMDAwMDAgbiAKMDAw"
    "MDAwMDk3OSAwMDAwMCBuIAowMDAwMDAxMTk5IDAwMDAwIG4gCnRyYWlsZXIKPDwKL0lEIApbPGEw"
    "OTFlZDI4YTYyZGViNGI5MmY4N2M1NzQ0NmQ2NDJkPjxhMDkxZWQyOGE2MmRlYjRiOTJmODdjNTc0"
    "NDZkNjQyZD5dCiUgUmVwb3J0TGFiIGdlbmVyYXRlZCBQREYgZG9jdW1lbnQgLS0gZGlnZXN0IChv"
    "cGVuc291cmNlKQoKL0luZm8gNiAwIFIKL1Jvb3QgNSAwIFIKL1NpemUgMTAKPj4Kc3RhcnR4cmVm"
    "CjE0MjMKJSVFT0YK"
)


def _escrever_pdf_fixture(destino):
    import base64
    with open(destino, "wb") as f:
        f.write(base64.b64decode(_FIXTURE_PDF_B64))


class TestPDFReader(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.pdf = str(Path(self._tmp.name) / "doc.pdf")
        _escrever_pdf_fixture(self.pdf)

    def tearDown(self):
        self._tmp.cleanup()

    def test_le_paginas_e_preserva_numeracao(self):
        from core.pdf_reader import PDFReader
        r = PDFReader().ler(self.pdf)
        self.assertEqual(r.status, "sucesso")
        self.assertEqual(r.total_paginas, 2)
        self.assertEqual(r.paginas[0].numero, 1)
        self.assertIn("Python", r.paginas[0].texto)
        self.assertIn("SQL", r.paginas[1].texto)

    def test_texto_paginado_tem_marcadores(self):
        from core.pdf_reader import PDFReader
        r = PDFReader().ler(self.pdf)
        texto, usadas, total, truncado = r.texto_paginado(max_chars=8000)
        self.assertIn("[Página 1]", texto)
        self.assertIn("[Página 2]", texto)
        self.assertEqual((usadas, total, truncado), (2, 2, False))

    def test_texto_paginado_respeita_limite(self):
        from core.pdf_reader import PDFReader
        r = PDFReader().ler(self.pdf)
        texto, usadas, total, truncado = r.texto_paginado(max_chars=40)
        self.assertLessEqual(len(texto), 41)
        self.assertTrue(truncado)

    def test_pdf_corrompido_resiliente(self):
        ruim = str(Path(self._tmp.name) / "ruim.pdf")
        with open(ruim, "wb") as f:
            f.write(b"isto nao e um pdf de verdade")
        from core.pdf_reader import PDFReader
        r = PDFReader().ler(ruim)
        self.assertEqual(r.status, "erro")

    def test_nao_pdf_e_inexistente(self):
        from core.pdf_reader import PDFReader
        outro = str(Path(self._tmp.name) / "nota.txt")
        Path(outro).write_text("x")
        self.assertEqual(PDFReader().ler(outro).lacunas, ["nao_e_pdf"])
        self.assertEqual(PDFReader().ler(str(Path(self._tmp.name) / "sumido.pdf")).lacunas,
                         ["pdf_inexistente"])


class TestStudyPDF(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.pdf = str(Path(self._tmp.name) / "doc.pdf")
        _escrever_pdf_fixture(self.pdf)

    def tearDown(self):
        self._tmp.cleanup()

    def _sol(self, contexto=None):
        return Solicitacao("apoio a estudos", contexto or {}, "study", [], "baixo", False)

    def test_resumo_de_pdf_envia_conteudo_ao_ollama(self):
        fake = _FakeOllama("resumo gerado")
        r = StudySpecialist(fake).atender(self._sol(), f"resuma o pdf {self.pdf} para estudar")
        self.assertEqual(r.status, "sucesso")
        self.assertTrue(r.resultado["pdf_utilizada"])
        self.assertIn("[Página 1]", fake.ultimo_prompt)
        self.assertIn("Python", fake.ultimo_prompt)
        self.assertIn(f"pdf:doc.pdf", r.fontes)

    def test_pdf_e_mkb_juntos(self):
        ctx = {"contexto_disponivel": [
            {"arquivo": "sql.md", "termo": "sql", "trecho": "SQL é uma linguagem de consulta."}
        ]}
        fake = _FakeOllama("ok")
        r = StudySpecialist(fake).atender(self._sol(ctx),
                                          f"explique o conteudo do pdf {self.pdf}")
        self.assertTrue(r.resultado["pdf_utilizada"])
        self.assertTrue(r.resultado["mkb_utilizada"])
        self.assertIn("MKB", fake.ultimo_prompt)
        self.assertIn("[Página 1]", fake.ultimo_prompt)
        self.assertIn("pdf:doc.pdf", r.fontes)
        self.assertIn("mkb:sql.md", r.fontes)

    def test_pdf_invalido_resiliente(self):
        ruim = str(Path(self._tmp.name) / "ruim.pdf")
        with open(ruim, "wb") as f:
            f.write(b"nao e pdf")
        fake = _FakeOllama("nao deveria chamar")
        r = StudySpecialist(fake).atender(self._sol(), f"resuma o pdf {ruim} para estudar")
        self.assertEqual(r.status, "erro")
        self.assertIn("pdf_invalido", r.lacunas)
        self.assertFalse(r.resultado["pdf_utilizada"])

    def test_plano_de_estudos_de_pdf_sem_ollama(self):
        fake = _FakeOllama(erro=OllamaError("nao deveria chamar"))
        r = StudySpecialist(fake).atender(self._sol(),
                                          f"monte um plano de estudos do pdf {self.pdf}")
        self.assertEqual(r.status, "sucesso")
        self.assertEqual(r.resultado["tipo"], "plano_estudos")
        self.assertTrue(r.resultado["pdf_utilizada"])
        self.assertEqual(fake.chamadas, 0)   # plano não usa Ollama

    def test_core_registra_pdf_lido_e_resiliente(self):
        fake = _FakeOllama("ok")
        core = JarvisCore(especialistas={"study": StudySpecialist(fake)})
        inter = core.processar(f"resuma o pdf {self.pdf} para estudar")
        tipos = [e.tipo for e in core.history.eventos]
        self.assertIn("pdf_lido", tipos)
        self.assertIn("ollama_chamada", tipos)
        # PDF corrompido não quebra o Core e registra pdf_erro
        ruim = str(Path(self._tmp.name) / "ruim.pdf")
        open(ruim, "wb").write(b"nao e pdf")
        inter2 = core.processar(f"resuma o pdf {ruim} para estudar")
        self.assertEqual(inter2.resposta.status, "erro")
        self.assertIn("pdf_erro", [e.tipo for e in core.history.eventos])


def _make_docx(path, paragrafos):
    """Cria um .docx mínimo válido com stdlib (sem python-docx)."""
    import zipfile
    ct = ('<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    rels = ('<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    body = "".join(f'<w:p><w:r><w:t>{p}</w:t></w:r></w:p>' for p in paragrafos)
    doc = ('<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f'<w:body>{body}</w:body></w:document>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)


class TestDocumentReader(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_le_docx_por_paragrafos(self):
        from core.document_reader import DocumentReader
        p = str(self.base / "a.docx")
        _make_docx(p, ["Primeiro paragrafo sobre Python.", "Segundo sobre recursao."])
        r = DocumentReader().ler(p)
        self.assertEqual((r.status, r.tipo), ("sucesso", "docx"))
        self.assertIn("Primeiro paragrafo", r.segmentos[0].texto)
        self.assertIn("Segundo sobre recursao", r.segmentos[0].texto)

    def test_le_txt_integral(self):
        from core.document_reader import DocumentReader
        p = str(self.base / "b.txt")
        Path(p).write_text("Conteudo integral.\nSegunda linha.", encoding="utf-8")
        r = DocumentReader().ler(p)
        self.assertEqual(r.tipo, "txt")
        self.assertIn("Segunda linha", r.segmentos[0].texto)

    def test_le_md_preservando_titulos(self):
        from core.document_reader import DocumentReader
        p = str(self.base / "c.md")
        Path(p).write_text("# Titulo\n\nParagrafo sobre SQL.", encoding="utf-8")
        r = DocumentReader().ler(p)
        self.assertEqual(r.tipo, "md")
        self.assertIn("# Titulo", r.segmentos[0].texto)

    def test_tipo_nao_suportado(self):
        from core.document_reader import DocumentReader
        p = str(self.base / "d.xlsx")
        Path(p).write_text("x", encoding="utf-8")
        self.assertEqual(DocumentReader().ler(p).lacunas, ["tipo_nao_suportado"])

    def test_docx_corrompido_resiliente(self):
        from core.document_reader import DocumentReader
        p = str(self.base / "bad.docx")
        Path(p).write_bytes(b"nao e um zip docx")
        r = DocumentReader().ler(p)
        self.assertEqual(r.status, "erro")
        self.assertIn("documento_invalido", r.lacunas)

    def test_pdf_ainda_funciona_pelo_document_reader(self):
        from core.document_reader import DocumentReader
        p = str(self.base / "e.pdf")
        _escrever_pdf_fixture(p)
        r = DocumentReader().ler(p)
        self.assertEqual((r.status, r.tipo), ("sucesso", "pdf"))
        self.assertEqual(r.total, 2)


class TestMultiDocStudy(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _sol(self, contexto=None):
        return Solicitacao("apoio a estudos", contexto or {}, "study", [], "baixo", False)

    def test_resumo_de_docx(self):
        p = str(self.base / "doc.docx")
        _make_docx(p, ["Python trata de programacao.", "Recursao chama a si mesma."])
        fake = _FakeOllama("resumo")
        r = StudySpecialist(fake).atender(self._sol(), f"resuma o docx {p} para estudar")
        self.assertEqual(r.status, "sucesso")
        self.assertTrue(r.resultado["documento_utilizado"])
        self.assertEqual(r.resultado["documento"]["tipo"], "docx")
        self.assertIn("[Parte 1]", fake.ultimo_prompt)
        self.assertIn("Recursao chama a si mesma", fake.ultimo_prompt)
        self.assertIn(f"docx:doc.docx", r.fontes)

    def test_explicacao_de_txt(self):
        p = str(self.base / "n.txt")
        Path(p).write_text("SQL serve para consultar bancos.", encoding="utf-8")
        fake = _FakeOllama("ok")
        r = StudySpecialist(fake).atender(self._sol(), f"explique o conteudo do txt {p}")
        self.assertTrue(r.resultado["documento_utilizado"])
        self.assertEqual(r.resultado["documento"]["tipo"], "txt")
        self.assertIn("txt:n.txt", r.fontes)

    def test_questionario_de_md_com_mkb(self):
        p = str(self.base / "m.md")
        Path(p).write_text("# Álgebra\n\nEquações do primeiro grau.", encoding="utf-8")
        ctx = {"contexto_disponivel": [
            {"arquivo": "notas.md", "termo": "algebra", "trecho": "Álgebra estuda estruturas."}]}
        fake = _FakeOllama("ok")
        r = StudySpecialist(fake).atender(self._sol(ctx), f"crie um questionário do md {p}")
        self.assertTrue(r.resultado["documento_utilizado"])
        self.assertTrue(r.resultado["mkb_utilizada"])
        self.assertIn("# Álgebra", fake.ultimo_prompt)
        self.assertIn("MKB", fake.ultimo_prompt)
        self.assertIn("md:m.md", r.fontes)
        self.assertIn("mkb:notas.md", r.fontes)

    def test_documento_invalido_resiliente(self):
        p = str(self.base / "bad.docx")
        Path(p).write_bytes(b"nao e zip")
        fake = _FakeOllama(erro=OllamaError("nao deveria chamar"))
        r = StudySpecialist(fake).atender(self._sol(), f"resuma o docx {p} para estudar")
        self.assertEqual(r.status, "erro")
        self.assertIn("documento_invalido", r.lacunas)
        self.assertEqual(fake.chamadas, 0)

    def test_plano_de_estudos_de_txt_sem_ollama(self):
        p = str(self.base / "n.txt")
        Path(p).write_text("Conteudo para estudar.", encoding="utf-8")
        fake = _FakeOllama(erro=OllamaError("nao deveria chamar"))
        r = StudySpecialist(fake).atender(self._sol(), f"monte um plano de estudos do txt {p}")
        self.assertEqual(r.resultado["tipo"], "plano_estudos")
        self.assertTrue(r.resultado["documento_utilizado"])
        self.assertEqual(r.resultado["documento"]["tipo"], "txt")
        self.assertEqual(fake.chamadas, 0)

    def test_core_registra_documento_lido_e_erro(self):
        core = JarvisCore(especialistas={"study": StudySpecialist(_FakeOllama("ok"))})
        ok = str(self.base / "doc.docx")
        _make_docx(ok, ["texto de estudo"])
        core.processar(f"resuma o docx {ok} para estudar")
        self.assertIn("documento_lido", [e.tipo for e in core.history.eventos])
        ruim = str(self.base / "bad.docx")
        Path(ruim).write_bytes(b"nao e zip")
        inter = core.processar(f"resuma o docx {ruim} para estudar")
        self.assertEqual(inter.resposta.status, "erro")
        self.assertIn("documento_erro", [e.tipo for e in core.history.eventos])


# HTML de exemplo do DuckDuckGo (2 resultados) — testa o PARSER sem acessar a rede.
_DDG_HTML = '''
<div class="result results_links web-result">
 <h2 class="result__title"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fpt.wikipedia.org%2Fwiki%2FPython&amp;rut=a1">Python (linguagem)</a></h2>
 <a class="result__snippet">Python é uma linguagem de programação de alto nível.</a>
</div>
<div class="result results_links">
 <h2 class="result__title"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fwww.python.org%2Fabout%2F&amp;rut=b2">Python.org — About</a></h2>
 <a class="result__snippet">The official home of the Python Programming Language.</a>
</div>
'''


class _FakeSearcher:
    def __init__(self, fontes=None, erro=None):
        self._fontes = fontes
        self._erro = erro
        self.consultas = []

    def buscar(self, consulta, max_resultados=5):
        self.consultas.append(consulta)
        if self._erro:
            raise self._erro
        return list(self._fontes or [])


def _duas_fontes():
    from core.web_search import Fonte
    return [
        Fonte("Python (linguagem)", "https://pt.wikipedia.org/wiki/Python", "pt.wikipedia.org",
              "Python é uma linguagem de alto nível."),
        Fonte("Python.org", "https://www.python.org/about/", "python.org",
              "The official home of the Python Programming Language."),
    ]


class TestWebSearcher(unittest.TestCase):
    def test_parser_extrai_titulo_url_dominio_trecho(self):
        from core.web_search import WebSearcher
        fs = WebSearcher._parse(_DDG_HTML)
        self.assertEqual(len(fs), 2)
        self.assertEqual(fs[0].dominio, "pt.wikipedia.org")
        self.assertEqual(fs[0].url, "https://pt.wikipedia.org/wiki/Python")
        self.assertIn("linguagem", fs[0].trecho)
        self.assertEqual(fs[1].dominio, "python.org")   # www removido

    def test_fetch_erro_de_rede_vira_websearcherror(self):
        import urllib.error
        from core.web_search import WebSearcher, WebSearchError
        with mock.patch("core.web_search.urllib.request.urlopen",
                        side_effect=urllib.error.URLError("sem rede")):
            with self.assertRaises(WebSearchError):
                WebSearcher()._fetch("python")


class TestResearchSpecialist(unittest.TestCase):
    def _sol(self, contexto=None):
        return Solicitacao("pesquisa e sintese", contexto or {}, "research", [], "baixo", False)

    def test_pesquisa_usa_multiplas_fontes_e_consolida(self):
        from core.specialists import ResearchSpecialist
        fake_ollama = _FakeOllama("Resumo consolidado.")
        searcher = _FakeSearcher(_duas_fontes())
        r = ResearchSpecialist(fake_ollama, searcher).atender(self._sol(), "pesquise sobre python")
        self.assertEqual(r.status, "sucesso")
        self.assertEqual(len(r.resultado["referencias"]), 2)
        self.assertIn("https://pt.wikipedia.org/wiki/Python", r.fontes)
        self.assertIn("https://www.python.org/about/", r.fontes)
        # o prompt cita os domínios das fontes
        self.assertIn("pt.wikipedia.org", fake_ollama.ultimo_prompt)
        self.assertIn("python.org", fake_ollama.ultimo_prompt)
        self.assertEqual(searcher.consultas, ["python"])   # prefixo removido

    def test_nao_inventa_fontes(self):
        from core.specialists import ResearchSpecialist
        fontes = _duas_fontes()
        r = ResearchSpecialist(_FakeOllama("ok"), _FakeSearcher(fontes)).atender(
            self._sol(), "o que há de novo sobre python")
        urls_ref = [x["url"] for x in r.resultado["referencias"]]
        self.assertEqual(urls_ref, [f.url for f in fontes])   # exatamente as encontradas

    def test_falha_de_rede_erro_estruturado(self):
        from core.specialists import ResearchSpecialist
        from core.web_search import WebSearchError
        searcher = _FakeSearcher(erro=WebSearchError("sem rede"))
        r = ResearchSpecialist(_FakeOllama("ok"), searcher).atender(self._sol(), "pesquise sobre x")
        self.assertEqual(r.status, "erro")
        self.assertIn("pesquisa_web_falhou", r.lacunas)

    def test_busca_vazia_avisa_fontes_insuficientes(self):
        from core.specialists import ResearchSpecialist
        r = ResearchSpecialist(_FakeOllama("ok"), _FakeSearcher([])).atender(
            self._sol(), "pesquise sobre xyznaoexiste")
        self.assertEqual(r.status, "erro")
        self.assertIn("fontes_insuficientes", r.lacunas)

    def test_ollama_indisponivel_retorna_referencias_parciais(self):
        from core.specialists import ResearchSpecialist
        searcher = _FakeSearcher(_duas_fontes())
        r = ResearchSpecialist(ollama=None, searcher=searcher).atender(self._sol(), "pesquise sobre python")
        self.assertEqual(r.status, "parcial")
        self.assertEqual(len(r.resultado["referencias"]), 2)

    def test_mkb_complementa_a_pesquisa(self):
        from core.specialists import ResearchSpecialist
        ctx = {"contexto_disponivel": [
            {"arquivo": "notas.md", "termo": "python", "trecho": "Notas pessoais sobre Python."}]}
        fake_ollama = _FakeOllama("ok")
        r = ResearchSpecialist(fake_ollama, _FakeSearcher(_duas_fontes())).atender(
            self._sol(ctx), "pesquise sobre python")
        self.assertTrue(r.resultado["mkb_utilizada"])
        self.assertIn("MKB", fake_ollama.ultimo_prompt)
        self.assertIn("mkb:notas.md", r.fontes)


class TestCoreResearch(unittest.TestCase):
    def _core(self, searcher, ollama=None):
        from core.specialists import ResearchSpecialist
        spec = ResearchSpecialist(ollama or _FakeOllama("consolidado"), searcher)
        return JarvisCore(especialistas={"research": spec})

    def test_core_roteia_e_registra_eventos(self):
        core = self._core(_FakeSearcher(_duas_fontes()))
        inter = core.processar("pesquise sobre inteligência artificial")
        self.assertEqual(inter.solicitacao.modulo, "research")
        self.assertEqual(inter.resposta.status, "sucesso")
        tipos = [e.tipo for e in core.history.eventos]
        self.assertIn("pesquisa_web_iniciada", tipos)
        self.assertIn("pesquisa_web_concluida", tipos)

    def test_core_registra_erro_de_pesquisa(self):
        from core.web_search import WebSearchError
        core = self._core(_FakeSearcher(erro=WebSearchError("sem rede")))
        inter = core.processar("pesquise sobre python")
        self.assertEqual(inter.resposta.status, "erro")
        self.assertIn("pesquisa_web_erro", [e.tipo for e in core.history.eventos])


class _FakeResearch:
    """ResearchSpecialist de teste: devolve conteúdo e referências fixos."""
    def __init__(self, conteudo="contexto web", refs=None, status="sucesso"):
        self.conteudo = conteudo
        self.refs = refs or [{"titulo": "Vaga", "url": "https://empresa.com/vaga",
                              "dominio": "empresa.com", "trecho": "descrição"}]
        self.status = status
        self.chamado = 0
    def atender(self, sol, texto_usuario=""):
        self.chamado += 1
        return Resposta(id=sol.id, status=self.status, confianca="media", fontes=[],
                        lacunas=[], resultado={"tipo": "pesquisa_web", "conteudo": self.conteudo,
                                               "referencias": self.refs},
                        proxima_acao_sugerida={})


class TestCareerSpecialist(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _sol(self, contexto=None):
        return Solicitacao("apoio de carreira", contexto or {}, "career", [], "baixo", False)

    def test_analisa_vaga_em_texto(self):
        from core.specialists import CareerSpecialist
        fake = _FakeOllama("Análise da vaga.")
        r = CareerSpecialist(fake).atender(self._sol(),
            "analise esta carreira e a vaga: desenvolvedor python pleno, requisitos django e sql")
        self.assertEqual(r.status, "sucesso")
        self.assertEqual(r.resultado["tipo"], "carreira")
        self.assertEqual(r.resultado["acao"], "carreira")
        self.assertIn("desenvolvedor python", fake.ultimo_prompt)

    def test_analisa_curriculo_em_documento(self):
        from core.specialists import CareerSpecialist
        cv = str(self.base / "cv.docx")
        _make_docx(cv, ["Experiência: 3 anos com Python.", "Formação: Ciência da Computação."])
        fake = _FakeOllama("Análise do currículo.")
        r = CareerSpecialist(fake).atender(self._sol(), f"analise meu curriculo {cv}")
        self.assertEqual(r.resultado["acao"], "curriculo")
        self.assertTrue(r.resultado["documento_utilizado"])
        self.assertIn("docx:cv.docx", r.fontes)
        self.assertIn("3 anos com Python", fake.ultimo_prompt)

    def test_gera_perguntas_de_entrevista(self):
        from core.specialists import CareerSpecialist
        fake = _FakeOllama("1) Fale sobre...")
        r = CareerSpecialist(fake).atender(self._sol(),
            "gere perguntas de entrevista para desenvolvedor backend")
        self.assertEqual(r.resultado["acao"], "entrevista")
        self.assertEqual(r.status, "sucesso")

    def test_usa_research_quando_ha_link(self):
        from core.specialists import CareerSpecialist
        fake = _FakeOllama("ok")
        research = _FakeResearch()
        r = CareerSpecialist(fake, research=research).atender(self._sol(),
            "analise a vaga deste link https://empresa.com/vaga para minha carreira")
        self.assertEqual(research.chamado, 1)
        self.assertTrue(r.resultado["pesquisa_utilizada"])
        self.assertIn("https://empresa.com/vaga", r.fontes)
        self.assertIn("Contexto de pesquisa web", fake.ultimo_prompt)

    def test_usa_mkb_e_historico(self):
        from core.specialists import CareerSpecialist
        ctx = {"contexto_disponivel": [
            {"arquivo": "perfil.md", "termo": "python", "trecho": "Sabe Python e SQL."}]}
        fake = _FakeOllama("ok")
        r = CareerSpecialist(fake).atender(self._sol(ctx), "analise minha carreira em python")
        self.assertTrue(r.resultado["mkb_utilizada"])
        self.assertIn("MKB", fake.ultimo_prompt)
        self.assertIn("mkb:perfil.md", r.fontes)

    def test_documento_invalido_resiliente(self):
        from core.specialists import CareerSpecialist
        ruim = str(self.base / "cv.docx")
        Path(ruim).write_bytes(b"nao e zip")
        fake = _FakeOllama(erro=OllamaError("nao deveria chamar"))
        r = CareerSpecialist(fake).atender(self._sol(), f"analise meu curriculo {ruim}")
        self.assertEqual(r.status, "erro")
        self.assertIn("documento_invalido", r.lacunas)
        self.assertEqual(fake.chamadas, 0)

    def test_sem_ollama_erro_estruturado(self):
        from core.specialists import CareerSpecialist
        r = CareerSpecialist(ollama=None).atender(self._sol(), "analise minha carreira")
        self.assertEqual(r.status, "erro")
        self.assertIn("ia_local_nao_conectada", r.lacunas)


class TestCoreCareer(unittest.TestCase):
    def _core(self):
        from core.specialists import CareerSpecialist
        return JarvisCore(especialistas={"career": CareerSpecialist(_FakeOllama("analise"))})

    def test_core_roteia_entrevista_e_registra(self):
        core = self._core()
        inter = core.processar("gere perguntas de entrevista para desenvolvedor python")
        self.assertEqual(inter.solicitacao.modulo, "career")
        self.assertEqual(inter.resposta.status, "sucesso")
        self.assertIn("entrevista_gerada", [e.tipo for e in core.history.eventos])

    def test_core_roteia_carreira_e_registra(self):
        core = self._core()
        inter = core.processar("analise as competências e a aderência do meu perfil de carreira")
        self.assertEqual(inter.solicitacao.modulo, "career")
        self.assertIn("carreira_analisada", [e.tipo for e in core.history.eventos])

    def test_study_continua_funcionando(self):
        from core.specialists import StudySpecialist, CareerSpecialist
        core = JarvisCore(especialistas={
            "study": StudySpecialist(_FakeOllama("plano")),
            "career": CareerSpecialist(_FakeOllama("x")),
        })
        inter = core.processar("monte um plano de estudos para python")
        self.assertEqual(inter.solicitacao.modulo, "study")
        self.assertEqual(inter.resposta.resultado["tipo"], "plano_estudos")


class TestRoteamentoCarreira(unittest.TestCase):
    """Correção 4.4: análise de vaga/currículo vai para career; descoberta fica no job_hunter."""

    def setUp(self):
        self.clf = RuleBasedIntentClassifier()

    def _modulo(self, texto):
        return self.clf.classificar(texto).modulo

    def test_analise_vaga_vai_para_career(self):
        self.assertEqual(self._modulo("analise esta vaga"), "career")

    def test_analise_curriculo_vai_para_career(self):
        self.assertEqual(self._modulo("analise meu currículo"), "career")

    def test_comparar_curriculo_x_vaga_vai_para_career(self):
        self.assertEqual(self._modulo("compare meu currículo com esta vaga"), "career")

    def test_aderencia_vai_para_career(self):
        self.assertEqual(self._modulo("qual é minha aderência à vaga?"), "career")

    def test_competencias_faltantes_vai_para_career(self):
        self.assertEqual(self._modulo("quais competências faltam para esta vaga?"), "career")

    def test_descoberta_de_vaga_fica_no_job_hunter(self):
        self.assertEqual(self._modulo("quero achar uma vaga"), "job_hunter")

    def test_candidatura_fica_no_job_hunter(self):
        self.assertEqual(self._modulo("quero me candidatar a uma vaga de emprego"), "job_hunter")

    def test_preparar_curriculo_para_vaga_fica_no_job_hunter(self):
        # Preservado: frase de preparação/candidatura (2 termos de job_hunter).
        self.assertEqual(self._modulo("quero preparar meu currículo para uma vaga"), "job_hunter")

    def test_comparacao_generica_continua_research(self):
        self.assertEqual(self._modulo("compare Postgres e MySQL"), "research")

    def test_analise_vaga_dispatch_para_career_pelo_core(self):
        from core.specialists import CareerSpecialist
        core = JarvisCore(especialistas={"career": CareerSpecialist(_FakeOllama("analise"))})
        inter = core.processar("analise esta vaga: desenvolvedor python")
        self.assertEqual(inter.solicitacao.modulo, "career")
        self.assertEqual(inter.resposta.status, "sucesso")
        self.assertEqual(inter.resposta.resultado["tipo"], "carreira")
