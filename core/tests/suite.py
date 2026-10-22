"""Runner de testes — separação explícita OFFLINE x LIVE (Pré-Sprint 12, dívida P2-1).

NÃO altera nenhum teste nem código de produção. Apenas ORGANIZA a execução da suíte
oficial `core/tests/test_core.py`, classificando as classes por dependência:

  unit        - offline/determinístico puro (sem servidor HTTP nem subprocesso);
  integracao  - offline/determinístico que sobe servidor HTTP local ou subprocesso real
                (categoria "integração LOCAL determinística": mais lento, mas SEM internet);
  offline/all - unit + integracao = SUÍTE OFFLINE COMPLETA (default; roda sem internet);
  live        - testes que exigem integração EXTERNA real (rede/serviço). Uma classe entra
                aqui marcando o atributo de classe `live_externo = True`. Só executam quando
                a variável de ambiente JARVIS_LIVE_TESTS=1 estiver definida.

Evidência (medição em 2026-09-01): TODAS as dependências externas (WebSearcher/OllamaClient)
já são stubadas/mockadas nos testes. Hoje NENHUMA classe é `live_externo`, logo o bucket
`live` está vazio POR EVIDÊNCIA — a suíte inteira é offline e determinística (0 falhas).

A lista INTEGRACAO_LOCAL foi derivada de forma ESTRUTURAL (sinais no código do teste:
serve_forever/HTTPConnection/ThreadingHTTPServer/processar_requisicao/DiagnosticoSpawn/
spawn). `all` sempre DESCOBRE todas as classes em tempo de execução, então a completude da
suíte offline nunca depende desta lista — ela só afeta a divisão unit x integracao.

Uso:
  python3 -m core.tests.suite              # offline completa (default)
  python3 -m core.tests.suite unit         # só unit (feedback rápido)
  python3 -m core.tests.suite integracao   # só integração local (HTTP/subprocesso)
  python3 -m core.tests.suite offline      # == all (explícito)
  python3 -m core.tests.suite live         # live externo (requer JARVIS_LIVE_TESTS=1)

Somente biblioteca padrão. Não instala nada, não toca rede, não altera produção.
"""
from __future__ import annotations

import atexit
import inspect
import os
import shutil
import sys
import tempfile
import time
import unittest

from core.tests import test_core as _T

# Classes que sobem servidor HTTP local ou subprocesso real (integração LOCAL determinística).
# Derivadas por sinais estruturais no arquivo de teste (não por nome/heurística de tempo).
INTEGRACAO_LOCAL = frozenset({
    "TestConversationMode", "TestFollowupRoteamentoPipelineReal", "TestPosSprint11Lifecycle",
    "TestSprint11Dashboard", "TestSprint11QAFixes", "TestSprint4RuntimeMemoryAPI",
    "TestSprint533Truncamento", "TestSprint61Runtime", "TestSprint62N8NIntegracao",
    "TestSprint63GraphHTTP", "TestSprint63PersistenceStore", "TestSprint6VizGrafo",
    "TestSprint71Dashboard", "TestSprint72AprovacaoStatus", "TestSprint72Historico",
    "TestSprint811SyncDados", "TestSprint812Reabertura", "TestSprint81Fila",
    "TestSprint862ReferenceResolver", "TestSprint86Fechamento", "TestSprint8Dashboard",
    "TestSprint911Memoria", "TestSprint91Conversas", "TestSprint92Runtime",
    "TestSprint93Dashboard", "TestSprint93Runtime", "TestSprint94Especialistas",
    "TestSprint94Runtime", "TestSprint95RuntimeManager", "TestSprint965Diagnostico",
    "TestSprint9IntegracaoViva",
    # Context Foundation A — exercita o hook vivo de processar_requisicao (sem rede externa).
    "TestContextFoundationRuntimePhaseA",
    # Contextual Intelligence B — integração do shadow após a rota legada.
    "TestSemanticShadowRuntimePhaseB",
    # Contextual Intelligence D.3 — Hybrid Shadow ao vivo no processar_requisicao/HTTP local.
    "TestLiveHybridShadowPhaseD3",
    # Hardening pós-D.3 — fluxo real com persistência local (foco atendido).
    "TestContextContinuityHardening",
    # Continuação de estudo (blocker DEC-040) — inclui fluxo real com persistência local.
    "TestStudyContinuation",
    # Blocker nº 2 DEC-040 — fluxo real com persistência local (follow-up nunca vira assunto).
    "TestFollowUpNeverBecomesTopic",
    # Sprint 1.1 Brain Gateway — /diagnostics real via servidor HTTP local (sem rede externa).
    "TestBrainGatewaySprint11",
    # Sprint 1.2 Brain privacy — /diagnostics real via servidor HTTP local (sem rede externa).
    "TestBrainPrivacySprint12",
    # Sprint 1.3 Budget/Ledger — SQLite real (concorrência) + /diagnostics via HTTP local.
    "TestBrainBudgetSprint13",
    # Sprint 1.4 providers simulados — SQLite real + /diagnostics via HTTP local (sem rede externa).
    "TestBrainProviderSprint14",
    # Sprint 1.5.1 Claude por assinatura — CLI FALSO (nunca o real) + /diagnostics via HTTP local.
    "TestClaudeSubscriptionProviderSprint151",
    # Sprint 1.5.3 Runtime canary — executável FALSO + servidor HTTP local (nunca Claude real).
    "TestClaudeRuntimeCanarySprint153",
    # Sprint 1.5.4 Study com opt-in "@claude" — CLI FALSO + /process e /diagnostics via HTTP local.
    "TestStudyClaudeOptInSprint154",
    # Sprint 2.0 Morning Briefing — subprocesso real (import isolado) + SQLite real (evento).
    "TestMorningBriefingSprint20",
    # Sprint 2.1 Morning Briefing no Runtime — servidor HTTP local, dashboard e subprocesso.
    "TestMorningBriefingRuntimeSprint21",
    # Sprint 2.2 pendências locais — SQLite real + servidor HTTP local (sem rede externa).
    "TestMorningBriefingLocalSourcesSprint22",
    # Sprint 2.2.1 clima — HTTP FALSO (nunca o Open-Meteo real) + servidor HTTP local.
    "TestMorningBriefingWeatherSprint221",
    # Sprint 2.2.2 notícias — XML FALSO (nunca o feed real) + servidor HTTP local.
    "TestMorningBriefingNewsSprint222",
    # Sprint 2.3A agenda — token e HTTP FALSOS + servidor HTTP local (nunca Google real).
    "TestMorningBriefingCalendarSprint23A",
    # Sprint 2.3A OAuth — navegador/HTTP/Keychain FALSOS + retorno simulado em 127.0.0.1.
    "TestGoogleOAuthSprint23A",
    # Sprint 2.3B Gmail metadados — token e HTTP FALSOS + SQLite real (nunca Gmail real).
    "TestMorningBriefingGmailSprint23B",
    # Sprint 2.3B OAuth separado — navegador/HTTP/`security` FALSOS + retorno em 127.0.0.1.
    "TestGoogleOAuthSeparacaoSprint23B",
    # G0.1A configuração local — tempdirs + Runtime local em 127.0.0.1 (/diagnostics).
    "TestConfigLocalG01A",
    # G0.3A lifecycle — processos sintéticos reais em portas livres + `ps`/sinais reais.
    "TestRuntimeManagerProcessosReaisG03A",
    # Fase 1 Developer — estados Git reais + prova de não-mutação (subprocesso git local).
    "TestDeveloperWorkspacePhase1Git",
    # Fase 2 Developer — prova de não-mutação/não-execução com repo Git real.
    "TestDeveloperCodebasePhase2Git",
    # Fase 3 Developer — prova de não-mutação da investigação com repo Git real.
    "TestDeveloperInvestigationPhase3Git",
    # Fase 4 Developer — prova de não-mutação do planning com repo Git real.
    "TestDeveloperPlanningPhase4Git",
    # Fase 5 Developer — prova de não-mutação do patch proposal com repo Git real.
    "TestDeveloperPatchProposalPhase5Git",
    # Fase 5.1 Developer — autorização de workspace pelo runtime HTTP real.
    "TestDeveloperWorkspaceAuthPhase51",
    # Fase 5.1 (chat) — autorizacao de workspace pelo /process real.
    "TestDeveloperChatAuthPhase51",
    # Fase 3.1 — Terminal Seguro READ-ONLY: spawna subprocessos reais (ls/cat/find/python).
    "TestDeveloperTerminalPhase31",
    # Fase 3.2 — Mutação controlada: escrita real em workspace sintético + git snapshot read-only.
    "TestDeveloperMutationPhase32",
    # Fase 3.2 (correção) — sincronização do ledger de aprovações via HTTP + persistência real.
    "TestDeveloperMutationLedgerPhase32",
    # Fase 4.2 — validação/teste pós-patch: roda o runner de teste declarado (subprocesso real)
    # e exercita o ledger via HTTP + restart.
    "TestDeveloperPostPatchValidationPhase42",
    # Developer 9 — Debug Loop v0: subprocesso real de teste + HTTP/restart (fail-closed).
    "TestDeveloperDebugLoopPhase9",
    # Hardening do Terminal read-only: fluxo real com `find`/`git status` (subprocesso git real).
    "TestDeveloperTerminalHardeningReadOnly",
    # Terminal: resultado/negação visíveis na mensagem (git status/head/find reais).
    "TestDeveloperTerminalMensagemVisivel",
    # M1A.2 (DEC-068/DEC-074) — borda do Runtime no servidor HTTP real em 127.0.0.1:0 (+ proxy
    # do Dashboard e sockets crus de keep-alive), banco temporário, sem rede externa.
    "TestRuntimeBoundaryM1A2",
    # M1A.2 (DEC-068, Bind) — bind real em 127.0.0.1:0 + subprocesso `-m core.runtime` recusado.
    "TestRuntimeBindM1A2",
    # M1A.3 (DEC-068/DEC-074) — borda do Dashboard: Runtime + Dashboard reais em 127.0.0.1:0,
    # Runtime FALSO que grava o que o proxy manda, sockets crus de keep-alive; sem rede.
    "TestDashboardBoundaryM1A3",
    # M1A.3 (DEC-068, Bind) — bind real em 127.0.0.1:0 + subprocesso `-m core.dashboard`.
    "TestDashboardBindM1A3",
    # M1A.3 (DEC-068) — destino do proxy Dashboard → Runtime: bind real + subprocesso recusado.
    "TestDashboardRuntimeUrlM1A3",
    # M1A.4 (DEC-068/DEC-074) — raiz compartilhada com Runtime/Dashboard reais em 127.0.0.1:0,
    # `/upload` + Candidatura + ingestão ponta a ponta, e o estado do parser XML seguro lido
    # num subprocesso do Python de build (+ escuta local provando que DTD externo não é buscado).
    "TestRaizesServidoresM1A4",
    "TestUploadDashboardM1A4",
    "TestParserSeguroProcessoM1A4",
    # M1A.4 (P1) — o contrato do `/upload` + upload → Estudos/Candidatura com Runtime e Dashboard
    # reais na raiz do layout do app (`…/Application Support/…`, com espaço).
    "TestCaminhosComEspacoE2EM1A4",
    # M1B.1 (DEC-069) — o JS real da página roda num subprocesso `node` (DOM mínimo, envelopes
    # do Core real); sem servidor, sem rede. Sem node, a classe é pulada com o motivo.
    "TestTruthfulnessJSM1B1",
    # M1B.2 (DEC-069) — idem para o seletor de modo, a abertura de conversa e o texto do chat.
    "TestTruthfulnessJSM1B2",
    # M1B.3 (DEC-069) — idem para o card do briefing e as telas de Operações; o setup sobe o
    # Runtime real em 127.0.0.1:0 (banco temporário) para ler /status, /agents, /skills e /memory.
    "TestTruthfulnessJSM1B3",
    # M1B.4 (DEC-069) — ponta a ponta: o JS real da página num node falando por HTTP com
    # Dashboard → Runtime → Core reais em 127.0.0.1:0 (banco e workspace temporários).
    "TestTruthfulnessE2EM1B4",
    # DEC-075 (M1B.4) — Candidatura em contexto isolado: Dashboard → Runtime → Core reais em
    # 127.0.0.1:0 (banco temporário, IA local falsa, Research/busca web instrumentados) e o
    # clique real da página num node. Sem node, só a classe do clique é pulada.
    "TestCandidaturaIsoladaDEC075",
    "TestCandidaturaIsoladaJSDEC075",
    # M1B.4 (DEC-069) — causa honesta do erro: a bolha REAL da página num node (envelopes de
    # especialistas reais) e o chat ponta a ponta com a rede de pesquisa bloqueada (Dashboard →
    # Runtime → Core reais em 127.0.0.1:0). Sem node, só as partes em node são puladas.
    "TestCausaDoErroM1B4",
    "TestCausaDoErroE2EM1B4",
    # M1C.1 (DEC-067) — attachments no Runtime real em 127.0.0.1:0 (banco e raiz de anexos
    # temporários): reconciliação no start e DELETE /conversations/{id} por HTTP; vínculo banco
    # × raiz de anexos com o Runtime real (porta 0, cwd e pastas temporários).
    "TestAnexoRuntimeM1C1",
    "TestVinculoBancoRaizM1C1",
    # M1C.2 (DEC-076) — rotas de anexos com Runtime e Dashboard reais em 127.0.0.1:0 (banco e
    # raiz temporários; um Runtime falso local só no teste de streaming do proxy).
    "TestAnexoHttpM1C2", "TestAnexoHttpErrosM1C2", "TestAnexoCotasM1C2",
    "TestAnexoConcorrenciaM1C2", "TestAnexoStreamingM1C2", "TestAnexoDeleteUploadingM1C2",
    # M1C.3 (DEC-077) — `/process` com anexos na pilha real (Dashboard → Runtime → Core em
    # 127.0.0.1:0), IA local falsa e espiões de cloud, web, Developer e rede externa.
    "TestAnexoProcessFluxoM1C3", "TestAnexoProcessValidacaoM1C3",
    "TestAnexoProcessPendenciaM1C3", "TestAnexoProcessCloudM1C3",
    "TestAnexoProcessRetencaoM1C3",
    # DEC-078 — conversa protegida (schema v12): marca, execução reduzida em turnos posteriores,
    # corrida, cloud/web/Developer bloqueados, memória e aprovações, na mesma pilha real.
    "TestConversaProtegidaMarcaDEC078", "TestConversaProtegidaPersistenciaDEC078",
    "TestConversaProtegidaLocalDEC078", "TestConversaProtegidaMemoriaDEC078",
    # DEC-078 (concorrência) — um turno por vez (`jarvis_lock`) com threads reais; e um Runtime
    # por banco com processos reais (`python -m core.runtime`, porta 0, banco temporário).
    "TestSerializacaoDoTurnoDEC078", "TestUmRuntimePorBancoDEC078",
    "TestUmRuntimePorBancoProcessosDEC078", "TestFechamentoDoRuntimeDEC078",
    # M1C.4 (DEC-079) — `privacy_state` e o fluxo da página pela pilha real (Dashboard → Runtime →
    # Core); a página inteira no node é alimentada pelos corpos que essa pilha devolve.
    "TestConversaPublicaM1C4", "TestPaginaAnexosJSM1C4", "TestAnexosNavegadorM1C4",
    # M1C.5 — o ambiente do passo de testes do `app/build.py`, provado com um subprocesso real.
    "TestBuildAmbienteDeTestesM1C5",
    # M1D.1 (DEC-081) — a proveniência gravada por cada caminho real: núcleo do Runtime
    # (`processar_requisicao`, banco temporário) e a pilha real Dashboard → Runtime → Core.
    "TestProvenienciaCaminhosM1D1", "TestProvenienciaRuntimeM1D1",
    # M1D.4 — `@openai` e o domínio ativo pelo núcleo do Runtime (banco temporário) e pela pilha
    # real (flag, diagnóstico, anexos), sempre com OpenAI falso.
    "TestDominioAtivoM1D4", "TestOpenAIRuntimeM1D4", "TestOpenAIRuntimeRealM1D4",
    # M1D.5 — Multi-Brain na página: corpos da pilha real (Dashboard → Runtime → Core, OpenAI e
    # Claude falsos, web bloqueada) e a página inteira num node alimentada por eles.
    "TestMultiBrainRealM1D5", "TestMultiBrainPaginaJSM1D5", "TestEscolhaOpenAIPaginaJSM1D5",
    # M1D.5 (emendas) — contrato `openai` do `/process` pelo núcleo do Runtime (banco temporário).
    "TestEscolhaOpenAIContratoM1D5",
    # M1D.5 (último gate de UX) — a página inteira no node, com os corpos da pilha real.
    "TestUXFinalPaginaJSM1D5",
    # M2.2 (DEC-083) — Dashboard v2: rotas e cabeçalhos no servidor HTTP real em 127.0.0.1:0
    # (Runtime falso só com `/health`) e o JS real do v2 num node com relógio e DOM falsos.
    "TestDashboardV2RotasM22", "TestDashboardV2JSM22",
    # M2.5 — Hoje sobre a pilha real (Runtime com banco temporário → Dashboard) e os corpos reais
    # no JS real do v2 num node.
    "TestHojeContratoRealM25",
})

LIVE_ENV = "JARVIS_LIVE_TESTS"

# Buckets que PROMETEM execução offline/determinística (o `live` fica de fora).
_BUCKETS_OFFLINE = frozenset({"unit", "integracao", "offline", "all"})

# Endereço local SEM serviço: recusa de conexão IMEDIATA (a porta 1 é privilegiada e
# nunca hospeda um serviço de usuário). Torna os buckets offline genuinamente herméticos.
_OLLAMA_OFFLINE = "http://127.0.0.1:1"
_PROXY_OFFLINE = "http://127.0.0.1:1"   # proxy inexistente: chamada externa falha na hora

# Espaço temporário da execução de testes (M1C.5): variável → nome dentro da raiz única.
PREFIXO_TEMPORARIO = "jarvis-suite-"
PASTAS_TEMPORARIAS = (("JARVIS_APP_DATA_DIR", "app-data"),
                      ("JARVIS_UPLOADS_DIR", "uploads"),
                      ("JARVIS_ATTACHMENTS_DIR", "attachments"))
ARQUIVOS_TEMPORARIOS = (("JARVIS_DB_PATH", "jarvis.db"),
                        ("JARVIS_PROJECT_CATALOG", "project_catalog.json"))


def _forcar_offline(bucket: str) -> None:
    """Aplica (não mascara) o contrato offline: sem servidor Ollama EXTERNO.

    Evidência (medição 2026-09-01, Mac com Ollama ATIVO em :11434, modelo qwen2.5:7b):
    sem isto, `criar_servidor()` monta um `OllamaClient` REAL; cada POST /process que
    roteia para um especialista vira uma geração LLM de ~10s. Testes que ENCADEIAM duas
    chamadas passam de 20s (timeout do cliente HTTP dos próprios testes) e viram
    `socket.timeout` — 5 ERROR intermitentes. NÃO é bug do Runtime: chamar o Ollama real
    é o comportamento correto de PRODUÇÃO. É falta de hermeticidade da suíte: o caminho
    offline só existe quando o Ollama está ausente.

    Apontando o Ollama para uma porta que RECUSA na hora, cada especialista assume seu
    FALLBACK determinístico — exatamente o caminho que estes testes afirmam (todos passam,
    e ~2x mais rápido). NÃO infla timeout, NÃO adiciona retry, NÃO altera produção. Só o
    bucket `live` (JARVIS_LIVE_TESTS=1) é preservado para integração externa real.
    """
    if bucket in _BUCKETS_OFFLINE:
        aplicar_offline(os.environ)


def aplicar_offline(env) -> None:
    """O contrato offline, aplicado sobre `env` — `os.environ` (esta suíte) ou a cópia do
    ambiente que vai para um subprocesso de testes. FONTE ÚNICA: o passo de testes do
    `app/build.py` chama exatamente isto, sem repetir nenhum valor (M1C.5). O que o contrato
    não cita fica como estava em `env`."""
    env["OLLAMA_HOST"] = _OLLAMA_OFFLINE
    # Sprint 1.5.3: a suíte nunca liga o Claude real, mesmo com a flag exportada no shell.
    for nome in ("JARVIS_BRAIN_CLAUDE_SUBSCRIPTION", "JARVIS_BRAIN_CLAUDE_MODEL",
                 "JARVIS_BRAIN_CLAUDE_DAILY_LIMIT", "JARVIS_BRAIN_CLAUDE_CLI",
                 # Sprint 2.2: o limite do briefing vem do código, não do shell.
                 "JARVIS_BRIEFING_MAX_ITEMS",
                 # Sprint 2.2.1: a suíte nunca consulta clima real.
                 "JARVIS_BRIEFING_WEATHER_LAT", "JARVIS_BRIEFING_WEATHER_LON",
                 # Sprint 2.2.2: a suíte nunca consulta o feed real de notícias.
                 "JARVIS_BRIEFING_NEWS",
                 # Sprint 2.3A: a suíte nunca usa o cliente OAuth real do usuário.
                 "JARVIS_GOOGLE_OAUTH_CLIENT_FILE",
                 # Sprint 2.3B: idem para o cliente OAuth do Gmail.
                 "JARVIS_GOOGLE_GMAIL_OAUTH_CLIENT_FILE"):
        env.pop(nome, None)
    # M1D.2 (DEC-080): a suíte nunca liga o OpenAI pelo Codex CLI nem herda caminho de CLI,
    # perfil, modelo ou limite do shell — toda variável do prefixo sai, conhecida ou não.
    for nome in [k for k in env if k.startswith("JARVIS_BRAIN_OPENAI_")]:
        env.pop(nome, None)
    # G0.1A (DEC-060): a suíte nunca lê o `config.json` real do usuário.
    env["JARVIS_CONFIG_FILE"] = "off"
    # DEC-082 (082.2): nem o `brain_openai.json` real — `JARVIS_CONFIG_FILE=off` não o desliga,
    # então o desligamento dele é explícito (e o prefixo `JARVIS_BRAIN_OPENAI_*` já saiu acima).
    env["JARVIS_OPENAI_CONFIG_FILE"] = "off"
    # Product Slice 01: um Runtime de verdade subido pela suíte (`servir`) nunca lê o Lembretes.
    env["JARVIS_CAPTURAS"] = "off"
    # M1C.5: todo estado local dos testes mora em UM espaço temporário por aplicação do
    # contrato, removido quando o processo que o criou termina. O que o shell do operador
    # exporta para estes recursos nunca chega aos testes — pode apontar para estado real.
    raiz = tempfile.mkdtemp(prefix=PREFIXO_TEMPORARIO)
    atexit.register(shutil.rmtree, raiz, True)
    # Pastas, 0700 como a raiz. M1A.4 (DEC-068): a suíte nunca usa a pasta de uploads real do
    # usuário — Runtime e Dashboard sem raiz explícita caem na temporária (o Dashboard a aperta
    # e limpa `.part` no start), como o RuntimeManager faria com a raiz de verdade. M1C.1
    # (DEC-067): idem para a raiz de anexos — a reconciliação do start do Runtime nunca alcança
    # `data/attachments` do repositório nem a do app. M1C.5: idem para a pasta de dados do app
    # (estado e logs do app, `config.json`, registry de skills).
    for nome, pasta in PASTAS_TEMPORARIAS:
        env[nome] = os.path.join(raiz, pasta)
        os.mkdir(env[nome], 0o700)
    env.pop("JARVIS_UPLOAD_DIR", None)
    # Arquivos: só o caminho — quem usa cria. M1C.5: sem isto, o banco e o catálogo de projetos
    # seriam os do operador (variável exportada) ou os de `data/` do repositório (padrão). O
    # banco deixa de ser o padrão, então a raiz de anexos explícita acima é obrigatória (M1C.1).
    for nome, arquivo in ARQUIVOS_TEMPORARIOS:
        env[nome] = os.path.join(raiz, arquivo)
    # O registry e as skills externas têm atalhos próprios que vencem a pasta de dados do app:
    # sem eles, os dois caem em `app-data/` acima.
    for nome in ("JARVIS_SKILLS_REGISTRY", "JARVIS_SKILLS_DIR"):
        env.pop(nome, None)
    # Sprint 2.2.1: trava de rede — HTTP(S) via urllib para fora da máquina vai a um proxy
    # que recusa na hora; localhost (Runtime, Dashboard, Ollama de teste) passa direto.
    for nome in ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"):
        env[nome] = _PROXY_OFFLINE
    env["no_proxy"] = env["NO_PROXY"] = "127.0.0.1,localhost,::1"


def _todas_classes():
    return [o for _, o in inspect.getmembers(_T, inspect.isclass)
            if issubclass(o, unittest.TestCase) and o.__module__ == _T.__name__
            and o.__name__.startswith("Test")]


def _eh_live(cls) -> bool:
    return bool(getattr(cls, "live_externo", False))


def selecionar(bucket: str):
    classes = _todas_classes()
    live = [c for c in classes if _eh_live(c)]
    nao_live = [c for c in classes if not _eh_live(c)]
    integ = [c for c in nao_live if c.__name__ in INTEGRACAO_LOCAL]
    unit = [c for c in nao_live if c.__name__ not in INTEGRACAO_LOCAL]
    return {
        "unit": unit,
        "integracao": integ,
        "offline": nao_live,
        "all": nao_live,
        "live": live,
    }.get(bucket)


def main(argv):
    bucket = (argv[1] if len(argv) > 1 else "offline").lower()
    sel = selecionar(bucket)
    if sel is None:
        print(f"bucket desconhecido: {bucket!r} (use unit|integracao|offline|all|live)")
        return 2
    if bucket == "live" and os.environ.get(LIVE_ENV) != "1":
        print(f"bucket 'live' requer {LIVE_ENV}=1 (integração externa real). Pulando.")
        return 0
    if not sel:
        print(f"bucket {bucket!r}: nenhuma classe (por evidência, não há testes live hoje).")
        return 0
    _forcar_offline(bucket)
    loader = unittest.TestLoader()
    suite = unittest.TestSuite(loader.loadTestsFromTestCase(c) for c in sel)
    print(f"[suite:{bucket}] {len(sel)} classes, {suite.countTestCases()} testes")
    t0 = time.perf_counter()
    res = unittest.TextTestRunner(verbosity=1).run(suite)
    print(f"[suite:{bucket}] duração {time.perf_counter()-t0:.1f}s")
    return 0 if res.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
