# Jarvis Core — como rodar

Implementação do Core do Jarvis Local (Fases 2–5). Reaproveita Python stdlib
sempre que possível.

## Requisitos

- **Python 3.10+** (testado em 3.11).
- **pypdf** — dependência oficial do projeto (arquivo `requirements.txt` na raiz),
  necessária para ler arquivos `.pdf` (Study PDF e Candidatura Assistida com
  currículo em PDF). Instale as dependências do projeto:

  ```bash
  pip install -r requirements.txt
  ```

  Sem `pypdf`, os recursos de PDF degradam com erro estruturado
  (`leitor_pdf_indisponivel`) e os testes de PDF são **pulados** (skipped),
  não falham. DOCX, TXT e MD não precisam de `pypdf`.

- **defusedxml 0.7.1** — dependência de **segurança** (`requirements-security.txt`
  na raiz), instalada à parte e com hash conferido. É o único parser XML de
  DOCX/XLSX (M1A.4, DEC-068/DEC-074): sem ela, DOCX e XLSX falham fechado
  (`leitor_xml_seguro_indisponivel`) — não há fallback para `xml.etree` — e os
  testes positivos de DOCX/XLSX são **pulados** com o motivo.

  ```bash
  pip install --require-hashes -r requirements-security.txt
  ```

- **Ollama** local — necessário para os recursos que usam IA (explicação,
  resumo, questionário, análise de carreira, candidatura assistida).
  Baixe um modelo, por exemplo:

  ```bash
  ollama pull qwen3:8b     # ou llama3, etc.
  ```

## Configuração do Ollama (variáveis de ambiente, opcionais)

- `OLLAMA_MODEL` — modelo usado (padrão: `llama3`).
- `OLLAMA_HOST` — padrão `http://localhost:11434`.
- `OLLAMA_TIMEOUT` — segundos (padrão `120`).
- `OLLAMA_THINK` — `1` para manter o modo de raciocínio ligado. Por padrão o
  raciocínio ("thinking") fica **desligado**, o que evita timeouts em modelos
  como o `qwen3:8b`.

## Candidatura assistida — pipeline orientado a fatos (Sprint 5.3)

A candidatura assistida foi redesenhada: em vez de **uma** geração longa, roda um
**pipeline de 14 etapas** onde o Jarvis é responsável pelos FATOS e a IA só redige
texto curto.

- O currículo é lido e um **inventário factual imutável** (`CandidateFacts`) é
  extraído — determinístico para Markdown/rótulos; IA-constrita e verificada só
  para PDF/DOCX sem estrutura.
- Requisitos da vaga, comparação, aderências e **lacunas estruturadas** (`Gap`)
  são **determinísticos** (sem IA).
- A IA faz apenas chamadas curtas (resumo, bullets por experiência, mensagem,
  perguntas), cada uma com limite de tokens próprio; o **currículo inteiro nunca
  é reenviado** após a extração.
- Toda saída passa por **validação factual e estrutural determinística**. Se a IA
  inventar tecnologia, elevar nível ou alterar data, o texto é **descartado** e
  volta ao texto-fonte; se uma etapa obrigatória falhar, o pacote inteiro é
  rejeitado (`candidatura_assistida_erro`) — nunca há candidatura parcial.
- O pacote é sempre um **rascunho para revisão humana**; nada é enviado.

Os limites por etapa (tokens, nº de reescritas por IA, retries) ficam em
`core/application_pipeline.py` (`Limites`). O `num_predict` é definido **por
etapa** pelo pipeline (não há mais 2048 fixo) e o timeout herda `OLLAMA_TIMEOUT`.

## Persistência operacional (Sprint 6.3)

`core/persistence.py` (`PersistenceStore`) é a **única** camada que conhece
`sqlite3` — Core, Runtime, Approval Gate, Working Memory e especialistas não
dependem de SQLite. O Runtime grava automaticamente execuções, eventos e
aprovações a cada `POST /process` (transação all-or-nothing) e, ao reiniciar,
restaura a aprovação pendente mais recente. Banco em `data/jarvis_operational.db`
por padrão, sobrescrito por `JARVIS_DB_PATH` ou `--db`. Não persiste documentos,
CandidateFacts completos, prompts nem credenciais. Consulta local:
`GET /executions`, `GET /executions/{request_id}`, `GET /history`.

## Chat contínuo (Sprint 9.1)

Esquema v2 (aditivo): tabelas `conversations` e `messages`. O Runtime expõe
`GET /conversations`, `POST /conversations` e `GET /conversations/{id}`; o
`POST /process` aceita um `conversation_id` opcional e, quando presente, persiste o
turno (mensagem do usuário + resposta do Jarvis), nomeando a conversa pela primeira
mensagem. Sem `conversation_id`, o `/process` mantém o comportamento anterior. O
Dashboard usa esses endpoints para uma barra lateral de conversas estilo ChatGPT.

## Memória conversacional inteligente (Sprint 9.2)

`core/conversation_memory.py`: camada determinística (sem IA) que reconstrói
referências implícitas do turno ("continue", "explique melhor", "quais assuntos…?")
numa solicitação explícita, usando o foco da conversa persistida, antes do Core. O
`JarvisCore` não muda; só recebe um texto melhor contextualizado.

## Estudos + Pesquisa Web (Sprint 9.3)

Esquema v3 (aditivo): tabela `study_plans` (plano de estudo ligado à conversa, com
etapas e a flag `concluida`; migração automática v2→v3). `core/study_memory.py` é a
memória de estudo por conversa, determinística: cria/acompanha planos, resolve turnos
de acompanhamento por linguagem natural ("concluí a etapa 2", "qual é meu progresso?",
"o que falta estudar?", "arquivar o plano") **sem passar pelo Core**, ancora
continuações no tema do plano ativo e enriquece a pesquisa com o tema. O Runtime
persiste o plano gerado pelo `StudySpecialist`, anexa o progresso à resposta e expõe
os endpoints **só-leitura** `GET /study/plans?conversation_id=` e
`GET /study/plans/{plan_id}`. A pesquisa web usa o `WebSearcher` existente; sem Ollama,
responde ancorada nas fontes. O Dashboard mostra um painel só-leitura do plano ativo
dentro da conversa (o acompanhamento é por linguagem natural, sem botão de edição).

Continuação de estudo (DEC-041): um follow-up sem ação ("continua", "fale mais sobre o
assunto") que hoje cairia em "Não identifiquei o tipo de estudo" continua a MESMA atividade
já atendida (resumo, explicação ou questionário), usando como histórico o conteúdo desse
turno da Working Memory. Recusa (mantém a clarificação) sem atividade válida, com troca
explícita de assunto, assunto novo escrito, ação explícita diferente ou último domínio
atendido fora de Study.

## Memory Engine (Sprint 9.4)

`core/memory_engine.py` é a **única interface pública de memória**. Não substitui nada:
coordena `ConversationMemory` (9.2) e `StudyMemory` (9.3) — ambas inalteradas — e
acrescenta memórias estruturadas persistentes (sem IA): `UserProfileMemory`,
`ProjectMemory`, `PreferenceMemory`. O `MemoryEngine` centraliza o acesso à Persistence
(nenhum especialista fala com o SQLite direto). O Runtime passou a falar **só** com o
engine (`preparar`/`registrar_apos_core`), com comportamento idêntico ao das 9.2/9.3, e
expõe `GET /memory?conversation_id=` (só-leitura) devolvendo `{conversation, study,
profile, projects, preferences}`. Esquema v4 (aditivo): tabelas `user_profile`,
`projects`, `preferences`. Os especialistas recebem o engine de forma **opcional**
(`memory=None` por padrão); o `ResearchSpecialist` registra a última pesquisa quando o
engine está presente. O `JarvisCore` continua agnóstico à persistência.

## Context Foundation (Contextual Intelligence v1 — Fase A)

`core/context_contract.py` define o `ContextSnapshot` imutável e separa explicitamente
`short_term_context`, `long_term_memory` e `operational_state`. `core/context_builder.py`
coleta, de forma determinística e somente leitura, contexto já existente com proveniência,
budgets e redação. No Runtime ele opera apenas em **shadow mode**: registra metadados bounded
em RAM, falha aberto e não entrega o snapshot ao router nem aos especialistas. Esta fundação
não usa LLM, não resolve referências e não altera decisões. O foco do snapshot vem do último turno
atendido: um follow-up que o legado marcou como `intencao_nao_reconhecida` não apaga o assunto,
salvo sinal explícito de troca de assunto (DEC-039). Frases de follow-up ("continua", "fale mais sobre o
assunto", "continua no Atlas") nunca viram assunto, e uma troca explícita apaga o assunto
anterior (DEC-042).

## Semantic Interpreter (Contextual Intelligence v1 — Fase B)

`core/semantic_interpreter.py` usa o Ollama local configurado para produzir um
`StructuredIntent` estritamente parseado a partir do snapshot bounded. A execução fica numa
fila assíncrona limitada (`core/context_shadow.py`) e registra somente metadados em RAM para
comparar a sugestão semântica com a rota legada já concluída. O router legado continua
autoritativo: confidence não é calibrada, referências são apenas candidatas e nenhum resultado
semântico chega a especialistas, Approval Gate, Developer ou executores. Avaliação/calibração
pertencem à Fase C descrita abaixo; isso não concede autoridade ao resultado semântico.

## Evaluation & Calibration (Contextual Intelligence v1 — Fase C)

`core/semantic_evaluation.py` avalia o `StructuredIntent` contra ground truth humano
independente do router legado. O dataset sintético pt-BR é dividido em calibration e holdout,
cobre contexto multi-turn, referências, abstention, topic switch e isolamento, e não contém
dados privados reais. O relatório permanece offline/observacional e mede acurácia por campo,
falhas de parsing, referências inventadas, confident-wrong, calibração, comparação com o legado
e latência. A Fase C não altera rota, resposta, permissões ou execução; o benchmark Ollama real
é opcional e separado dos testes herméticos.

## Fast Context Resolver (experimento pós-Fase C — laboratório, sem autoridade)

`core/fast_context_resolver.py` é um protótipo isolado que resolve, sem LLM e usando só o
`ContextSnapshot`, casos conversacionais simples (continuidade, ordinais, "o anterior"/"o outro",
nome explícito, demonstrativo com tipo compatível) e responde `RESOLVED`, `ABSTAIN` ou `DEFER`.
Na dúvida, adia: `ele/ela`, `isso` e `pasta` nunca viram alvo, e um alvo escrito pelo usuário
nunca é ignorado pela regra genérica de continuidade. "Fale mais sobre o assunto/isso" é tratado como
continuação do assunto atual, nunca como alvo novo (DEC-039). `core/fast_context_evaluation.py` mede o
resolver contra o Golden Dataset. O resolver não tem autoridade (DEC-035): o router nunca o
importa, e desde a D.3 o Runtime só o executa em shadow, sem efeito na rota (DEC-038).

## Hybrid Shadow Contract (Fase D.1 — observação, sem autoridade)

`core/hybrid_shadow.py` registra, para o mesmo request, a rota já decidida pelo router legado,
o resultado do Fast Context Resolver (injetado) e o `ShadowDecision` do Semantic Interpreter:
desfecho de cada candidato (`resolved`/`abstain`/`defer`/`failed`/`timeout`/`unavailable`),
latência, código de motivo, alvo, continuação e concordância quando comparável. Serve para medir
casos reais como "e o segundo?" e "agora outra coisa". Guarda só IDs, enums e tempos; exceções
viram observação. Nunca muda decisão (DEC-036); desde a D.3 é usado só pelo hook shadow do
Runtime (DEC-038).

## Hybrid Shadow ao vivo (Fase D.3 — observação, Legacy continua autoridade)

`core/runtime.py::_hybrid_shadow_passivo` roda, depois da decisão legada, o Fast Context
Resolver sobre o `ContextSnapshot` do request e grava uma `HybridShadowObservation` em RAM
bounded. O Semantic nunca é chamado aqui (só é reusado se já houver resultado). Falha é
fail-open e a rota/resposta não mudam. Para QA: `GET /diagnostics` → `hybrid_shadow` (últimas
20 observações, só IDs/enums/tempos). Detalhes em DEC-038.

## Hybrid Evaluator (Fase D.2 — offline, sem autoridade)

`core/hybrid_evaluation.py` julga Legacy, Fast Context Resolver e Semantic Interpreter contra
o `expected` humano (Golden + `hybrid_supplement_dataset.json`), por família de uso, sem
nenhum deles como verdade. `DEFER` não conta como erro e abstenção correta conta como acerto.
Execução manual: `python3 -m core.hybrid_evaluation` (sem LLM) ou com
`--semantic-model qwen2.5:7b [--semantic-timeout 60]` (Ollama local). Imprime só enums,
códigos e tempos. Resultados e limitações estão em DEC-037.

## Brain Gateway (Sprint 1.1 — local, cloud inexistente)

`core/brain_gateway.py` põe uma camada entre especialista e modelo:
`BrainClient.generate(prompt, num_predict, format_json)` → `BrainGateway.think(BrainRequest)` →
provider local (`OllamaClient`, payload inalterado) → `BrainResult` (provider, status, motivo,
latência, custo 0, erro seguro). Só o Study está ligado; os demais seguem no `OllamaClient`
direto. Não existe provider cloud, e o Gateway não tem autoridade (não chama tool, não aprova,
não executa). Para QA: `GET /diagnostics` → `brain`. Contrato:
[BRAIN_GATEWAY_CONTRACT.md](../01_DOCUMENTATION/BRAIN_GATEWAY_CONTRACT.md) (DEC-044, DEC-045).

Barreira de dados (Sprint 1.2, DEC-046): `core/brain_privacy.py::assess` classifica cada pedido
em `public`/`personal`/`restricted` e diz se ele seria `cloud_eligible`, com o payload
minimizado/redigido que poderia sair. Prompt opaco (o caso do Study hoje), origem desconhecida ou
falha = `restricted`. Não escolhe provider; a rota segue `local`. O diagnostics mostra só
classificação, tipos de achado e contagens.

Orçamento (Sprint 1.3, DEC-047): `core/brain_budget.py::CostBudget` reserva o pior custo de uma
futura chamada cloud de forma atômica no ledger `brain_cost_ledger` (SQLite, schema v10, só
metadados financeiros em micro-USD) e nega por limite por chamada, tarefa, dia, mês, provider,
preço desconhecido ou falha do ledger. Limites padrão 0: gastar é impossível. O local nunca
passa por aqui. Para QA: `GET /diagnostics` → `brain_budget`.

Providers simulados (Sprint 1.4, DEC-048): `core/brain_provider.py` define o contrato de
provider (`CloudPayload` → `ProviderResponse`), um `SimulatedProvider` determinístico e um
`CircuitBreaker`. Só com provider injetado explicitamente (`BrainGateway(cloud_provider=...)`)
o Gateway tenta cloud: reserva, chama, reconcilia o custo (conhecido, zero certo ou incerto) e
cai no local se falhar. O runtime nunca injeta provider. Para QA:
`GET /diagnostics` → `brain_cloud` e campos `cloud_*` em `brain`.

Claude pela assinatura (Sprint 1.5.1, DEC-049): `core/brain_provider_claude.py` executa o
`claude` oficial em `-p` (sem ferramentas, sem sessão salva, ambiente sanitizado, só login
`claude.ai`) como provider `billing_mode="subscription"`: sem Budget/Ledger, uma tentativa,
fallback local. Só existe por injeção explícita; produção e Study continuam locais.

Uso cotidiano (Sprint 1.5.4, DEC-051): com o Runtime configurado (`JARVIS_BRAIN_CLAUDE_SUBSCRIPTION=1`,
`JARVIS_BRAIN_CLAUDE_MODEL=sonnet`), comece a mensagem de estudo com `@claude` para pedir Claude
naquela pergunta. Só perguntas públicas independentes vão; o resto (pessoal, documento, MKB,
continuação, cota esgotada) responde no local e diz por quê no fim da resposta.

## Morning Briefing (Sprint 2.0 — contrato, fontes falsas)

`core/briefing_contract.py` define o briefing read-only: seções canônicas (`agenda`,
`emails_relevantes`, `clima`, `noticias`, `tarefas_pendencias`, `mkb`), cada uma com estado
`ok`/`empty`/`unavailable`/`error`, origem, horário da consulta, validade declarada pela fonte e
itens. `core/briefing_engine.py` consulta as fontes (uma por seção, com prazo), isola falhas por
seção e gera o `BriefingResult`, um texto determinístico (`render_text`, sem modelo) e um
diagnóstico sem conteúdo (`to_diagnostics()`). Uma fonte só expõe `section`, `origin` e
`fetch(query)`; membros com nome de escrita ou envio são recusados. Nesta etapa não há fonte real,
scheduler, endpoint, persistência nem modelo (DEC-052). Execução manual com fontes falsas:

```python
from core.briefing_contract import BriefingItem
from core.briefing_engine import BriefingEngine, FakeBriefingSource, render_text
fontes = [FakeBriefingSource("agenda", items=(BriefingItem("Reunião"),)),
          FakeBriefingSource("clima", "error")]
print(render_text(BriefingEngine(fontes).run()))
```

No Runtime (Sprint 2.1, DEC-053): `core/briefing_runtime.py` mantém uma instância por servidor,
sem fontes em produção (as seis seções saem "Fonte não configurada") e recusando fonte falsa. Peça
o briefing pelo botão "☀️ Gerar briefing" do dashboard ou por `POST /briefing/run` (sem
parâmetros; uma execução por vez, a segunda recebe `409 already_running`). Cada execução grava só
o resumo operacional (`briefing_run` em `operational_events`); `GET /diagnostics` → `briefing`
mostra a última execução, sem conteúdo.

Primeira fonte real (Sprint 2.2, DEC-054): `core/briefing_sources.py` preenche "Tarefas e
pendências" com aprovações pendentes, propostas de memória aguardando revisão e a próxima etapa
dos planos de estudo ativos, só por leituras que o store já tem. MKB, agenda, e-mails, clima e
notícias continuam "Fonte não configurada". Limite por seção: `JARVIS_BRIEFING_MAX_ITEMS`
(1–20, padrão 10).

Clima (Sprint 2.2.1, DEC-055): `core/briefing_weather.py` consulta o Open-Meteo (sem chave, uso
pessoal) só quando a localização está configurada:

```bash
export JARVIS_BRIEFING_WEATHER_LAT=-23.55   # graus decimais; enviadas com 2 casas
export JARVIS_BRIEFING_WEATHER_LON=-46.63
```

Sem as duas variáveis, "Clima" fica "Fonte não configurada" e nada sai da máquina. O diagnostics
mostra só o estado, o erro seguro, a validade dos dados e a latência — nunca a localização.

Notícias (Sprint 2.2.2, DEC-056): `core/briefing_news.py` lê o RSS oficial "Últimas notícias" da
Agência Brasil só com `export JARVIS_BRIEFING_NEWS=1`. Mostra até 5 itens recentes com título,
data/hora, categoria (se houver), "Agência Brasil" e link para a publicação original; nunca o
corpo da matéria. Sem a variável, "Notícias" fica "Fonte não configurada" e nada sai da máquina.

Agenda (Sprint 2.3A, DEC-057): `core/briefing_calendar.py` lê só a agenda principal do Google
Calendar (scope `calendar.events.owned.readonly`, apenas título, início, fim e "dia inteiro") e
`core/keychain_store.py` guarda o refresh token no Keychain sem passá-lo em argv;
`core/google_oauth.py` faz a conexão (loopback 127.0.0.1, PKCE S256, `state`). Configuração e
comandos (a primeira conexão real depende de autorização humana):

```bash
export JARVIS_GOOGLE_OAUTH_CLIENT_FILE=/caminho/absoluto/fora/do/repo/client_secret.json
python3 -m core.google_oauth status
python3 -m core.google_oauth conectar      # abre o navegador; refresh token → Keychain
python3 -m core.google_oauth desconectar   # revoga no Google e apaga do Keychain
```

Sem a variável, a agenda fica "Fonte não configurada"; com o cliente e sem conexão, aparece
"Autorização necessária".

E-mails (Sprint 2.3B, DEC-058): `core/briefing_gmail.py` lê só metadados do Gmail (scope
`gmail.metadata`: From, Subject, Date e labels; nunca corpo, anexo ou snippet), até 5 conversas
recentes da caixa de entrada. O Gmail é uma integração OAuth SEPARADA da agenda: projeto Google,
cliente "Desktop app", JSON, variável e item do Keychain (`jarvis-local.google-gmail`) próprios;
o mesmo JSON ou `client_id` da agenda é recusado (`oauth_client_shared`). Conectar ou desconectar
o Gmail não toca o token da agenda (e vice-versa). Conexão real e canário validados na Sprint
2.3B. Comandos:

```bash
export JARVIS_GOOGLE_GMAIL_OAUTH_CLIENT_FILE=/caminho/absoluto/fora/do/repo/client_secret.json
python3 -m core.google_oauth --gmail status
python3 -m core.google_oauth --gmail conectar      # só gmail.metadata; refresh token → Keychain
python3 -m core.google_oauth --gmail desconectar   # revoga e apaga só o item do Gmail
```

Sem `--gmail` (ou com `--calendar`), os comandos continuam sendo os da agenda. Sem a variável,
"E-mails relevantes" fica "Fonte não configurada"; com o cliente e sem conexão, "Autorização
necessária".

Configuração local (G0.1A, DEC-060): o Runtime e a CLI do OAuth leem, além do ambiente, um
arquivo privado e **não secreto** em `~/Library/Application Support/Jarvis/config.json` (0600).
Assim o Jarvis aberto pelo Jarvis.app, pelo Finder ou pelo LaunchAgent recebe a mesma
configuração que o Terminal, sem `export`. Só 6 chaves são aceitas
(`JARVIS_GOOGLE_OAUTH_CLIENT_FILE`, `JARVIS_GOOGLE_GMAIL_OAUTH_CLIENT_FILE`,
`JARVIS_BRIEFING_WEATHER_LAT`, `JARVIS_BRIEFING_WEATHER_LON`, `JARVIS_BRIEFING_NEWS`,
`JARVIS_BRIEFING_MAX_ITEMS`); chave desconhecida, nome ou valor com cara de segredo, valor
inválido, permissão aberta ou symlink recusam o arquivo inteiro. Variável exportada (mesmo
vazia) vence o arquivo. Tokens nunca vão para lá: continuam no Keychain (refresh) e em memória
(access). A CLI nunca imprime valores; a mudança vale depois de "Reiniciar Jarvis":

```bash
python3 -m core.config_local status
python3 -m core.config_local set JARVIS_BRIEFING_NEWS 1
python3 -m core.config_local unset JARVIS_BRIEFING_NEWS
python3 -m core.config_local importar-env   # copia só as 6 chaves do shell atual (tudo ou nada)
python3 -m core.config_local remove         # apaga o config.json; o Keychain fica intacto
```

`JARVIS_CONFIG_FILE=/outro/config.json` usa outro arquivo e `JARVIS_CONFIG_FILE=off` desliga a
leitura (a suíte de testes usa `off`). O `/diagnostics` mostra só o estado do arquivo e os nomes
das chaves aplicadas, nunca valores, caminhos ou coordenadas. Local estável recomendado para os
JSON dos clientes OAuth (fora do repositório e do bundle): `~/Library/Application
Support/Jarvis/oauth/`, com a pasta em 0700 e os arquivos em 0600.

## Runtime Manager / inicialização com um clique (Sprint 9.5)

`core/runtime_manager.py` sobe e derruba o Runtime e o Dashboard como um aplicativo,
sem dois terminais. Início/encerramento:

```bash
python3 start_jarvis.py                 # abre a janela (Tkinter)
python3 -m core.runtime_manager         # idem
python3 -m core.runtime_manager --ui-debug         # abre a janela em modo diagnóstico:
                                        # bordas visíveis por frame + árvore de widgets no
                                        # terminal; NÃO inicia Runtime/Dashboard (9.5.3)
python3 -m core.runtime_manager --headless start   # sem janela (scripts)
python3 -m core.runtime_manager --headless stop
python3 -m core.runtime_manager --headless restart
python3 -m core.runtime_manager --headless status
```

Estados: 🔴 Offline → (clique) 🟡 Inicializando → 🟢 Online → (clique) 🟡 Encerrando →
🔴 Offline; 🔴 Erro quando algo obrigatório falha ("Tentar novamente"). Health:
Runtime/Dashboard/SQLite são obrigatórios; Ollama e n8n são opcionais (o Jarvis sobe
sem eles). Segurança de processos (G0.3, DEC-062): cada diretório de estado é um
**domínio de lifecycle** — Terminal em `<repo>/data/runtime_manager` (absoluto, não depende
do diretório atual) e Jarvis.app em `~/Library/Application Support/Jarvis/runtime_manager`.
O `manager.json` registra a posse de cada serviço iniciado (PID, porta, módulo, executável,
argv e hora de início do processo) e um manager NOVO do mesmo domínio o recupera: `stop`
funciona mesmo depois que o processo que iniciou terminou, e o app recupera a posse depois de
um crash. Antes de sinalizar, a identidade inteira precisa conferir (PID reutilizado ou comando
parecido, como `core.runtime_manager`, nunca é sinalizado); TERM primeiro, espera limitada e
KILL só do mesmo PID depois de reconferir a identidade. Nunca usa `pkill` nem mata processo
externo; porta ocupada por outro processo → erro claro; **um Jarvis saudável sem registro no
próprio domínio é `foreign_instance`** (não é assumido, nem encerrado, nem reiniciado — o
Terminal não controla o Jarvis.app). `stop` é idempotente (`already_stopped`); `restart` só
diz `restarted` com PIDs novos. Saída da CLI: 0 (ok/já parado), 3 (`foreign_instance`), 1
(erro). Variáveis: reaproveita `JARVIS_DB_PATH`, `JARVIS_UPLOADS_DIR`,
`OLLAMA_MODEL`, `OLLAMA_TIMEOUT`, `JARVIS_RUNTIME_URL`; adiciona (opcionais)
`JARVIS_DASHBOARD_URL`, `JARVIS_RUNTIME_PORT`, `JARVIS_DASHBOARD_PORT`,
`JARVIS_AUTO_OPEN_BROWSER`. O registro e o lock do Terminal ficam em
`<repo>/data/runtime_manager/` (gitignored). A janela **Tkinter** deixou de ser a interface
oficial na Sprint 9.6 — permanece só como ferramenta de desenvolvimento/diagnóstico
(`--ui-debug`). **O RuntimeManager headless não muda.**

## Jarvis.app / launcher de menu bar no macOS (Sprint 9.6)

`app/` é a interface oficial: um app de **menu bar** (rumps) que só *controla* o
RuntimeManager headless — **nenhuma lógica de orquestração é movida ou duplicada**. O
`AppController` (`app/launcher.py`) delega tudo à API pública 9.5 (`porta_status`,
`iniciar`, `encerrar`, `abrir_dashboard`, `health`, `status_texto`). Fluxo do
duplo-clique: se o Jarvis já está ativo, **não** sobe outro (só abre o Dashboard e avisa
"Jarvis já está em execução"); senão, inicia, espera o health e o Dashboard abre.

- **Menu bar (9.7):** Abrir Dashboard · Reiniciar Jarvis · Parar Jarvis · Status ·
  **Iniciar com o Mac** (toggle com ✓) · Sair.
- **Shutdown seguro:** Sair/Parar chamam `RuntimeManager.encerrar()` — a mesma prova de
  posse da 9.5 (só encerra o que o manager subiu; nunca processo externo).
- **Subprocessos (9.6.6):** `[sys.executable, "-m", "core.runtime"/"core.dashboard"]` com o
  Python real do bundle + `PYTHONPATH` (`preparar_pythonpath`); saída capturada por
  `DiagnosticoSpawn` (9.6.5).
- **Dados FORA do bundle (9.6.6):** `~/Library/Application Support/Jarvis` — SQLite
  (`JARVIS_DB_PATH`), PID/lock (`dir_estado`) e `app_logs/` (`jarvis_app.log` +
  `servico_<runtime|dashboard>.log`). Override por `JARVIS_APP_DATA_DIR`.
- **Iniciar com o Mac (9.7):** `app/launch_agent.py` grava/remove o plist em
  `~/Library/LaunchAgents/com.jarvislocal.app.plist` **e** carrega/descarrega no `launchd`
  (`launchctl bootstrap`/`bootout`, com fallback `load`/`unload`) — efeito imediato. O
  menu reflete o estado real (`instalado()`).
- **Ícone provisório trocável:** `app/resources/jarvis.svg`/`.png`/`.icns`; ou
  `JARVIS_APP_ICON`.

Build reproduzível (9.7) — um comando faz testes → limpa → build → valida:

```bash
python3 -m pip install rumps py2app
python3 app/build.py all                 # test + clean + build + validate
python3 app/build.py install             # dist/Jarvis.app → /Applications (ditto)
# avulso: python3 app/build.py test|clean|build|validate|install
# dev, sem empacotar:  python3 -m app.jarvis_app   (requer rumps)
```

`app/validar_bundle.py` confere os essenciais do `.app` (Contents/MacOS/python,
Info.plist+LSUIElement, `core`, `_sqlite3*.so`, `libsqlite3*.dylib`) — inclusive dentro do
`site-packages.zip`. Se faltar o `.icns`, gere de um PNG 1024×1024 no Mac:
`sips -z 512 512 app/resources/jarvis.png --out Jarvis.iconset/icon_512x512.png &&
iconutil -c icns Jarvis.iconset -o app/resources/jarvis.icns`.

**Limitação:** `rumps`/`pyobjc`/`py2app` são macOS-only — o `.app` é construído/rodado
**no Mac**. Os testes cobrem a *camada* do app (lógica, menu, LaunchAgent+launchctl, build,
validação do bundle, logs) com fakes; o build e o QA visual são **manuais no macOS**. O
Core continua stdlib-only (a dependência vive só em `app/`).

## Jarvis Developer / Autonomous Workspace

Trilha especializada para trabalhar sobre repositórios autorizados. **Developer Agent v1
(Developer 0–9): concluído e congelado** — expansão exige novo gate humano. Roadmap, limites,
gate final e backlog em [`01_DOCUMENTATION/DEVELOPER_ROADMAP.md`](../01_DOCUMENTATION/DEVELOPER_ROADMAP.md);
decisões DEC-014 a DEC-031 em `00_CONTEXT/DECISIONS.md`.

Módulos:

- `core/developer_contract.py` — ciclo, capabilities, `DeveloperPolicy`, `DeveloperApprovalGate`.
- `core/workspace.py` · `core/codebase.py` · `core/investigation.py` · `core/planning.py` ·
  `core/patch_proposal.py` — workspace, índice estrutural, investigação, plano e diff real.
  Nenhum deles escreve, executa ou importa código do projeto.
- `core/project_catalog.py` — lista **explícita** de projetos conhecidos (nome/alias → caminho),
  persistida em `data/project_catalog.json` (env `JARVIS_PROJECT_CATALOG`). Não é scanner de
  disco; arquivo corrompido → fail-closed, preservado, escrita recusada. Catalogado concede
  **somente** leitura.
- `core/code_policy.py` — `PathPolicy` (contenção real: `realpath` + `commonpath`),
  classificador de comandos (`READ_ONLY`/`TEST`/`WRITE_SANDBOX`/`DESTRUCTIVE`/`NETWORK`/
  `INSTALL`/`VCS_PUBLISH`/`DEPLOY`/`UNKNOWN`) e **`validar_somente_leitura`**: política estrita
  que valida o argv completo contra allowlist por programa/subcomando/opção (desconhecido →
  negado; opções de escrita ou execução secundária negadas; caminhos em valores de opção
  contidos). É o boundary de somente-leitura (DEC-030) — nenhum argv, inclusive vindo de LLM, o
  contorna.
- `core/command_executor.py` — Terminal Seguro. `SafeCommandExecutor.executar` roda `argv`
  **read-only** aprovado pela política estrita (`shell=False`, `cwd` na raiz autorizada,
  process-group, timeout 10 s/teto 60 s, stdout 64 KiB e stderr 16 KiB bounded). Git roda sem
  locks opcionais/fsmonitor e, em `diff`/`log`/`show`, com `--no-ext-diff --no-textconv`.
  `executar_validacao` roda o runner de **teste** declarado pelo projeto, com a mesma mecânica e
  capability de auditoria própria. O `GitReader` (`core/workspace.py`) aplica a mesma política.
- `core/mutation_executor.py` — única escrita conectada: `SubstituirTexto`. Aprovação humana
  vinculada, TOCTOU por `source_sha256`, escrita atômica (`mkstemp` + `os.replace`), permissões
  preservadas e rollback em falha da própria escrita.
- `core/post_patch_validation.py` — validação pós-patch. Lê `.jarvis/validacao.json` dentro do
  workspace e roda **somente** o `argv` declarado, após uma escrita `EXECUTED`. Estados:
  `VALIDATED`, `VALIDATION_FAILED`, `VALIDATION_UNAVAILABLE`, `VALIDATION_DENIED`. Teste que
  falha é **reportado**: sem rollback automático e sem correção automática.
- `core/debug_loop.py` — Debug Loop v0 (Developer 9). Após `VALIDATION_FAILED`, analisa a
  evidência (somente leitura) e formula uma hipótese grounded; a próxima tentativa só é proposta
  a pedido ("prepare a próxima tentativa") e só é aplicada com **nova** aprovação. Orçamento de
  3 tentativas / 30 min / 3 arquivos; repetição de hipótese, patch ou falha → `ESCALATED`. Não
  escreve, não executa, não aprova. Após reinício nada é retomado e aprovações Developer
  pendentes são expiradas.
- `core/developer_runtime.py` — adaptador chat/dashboard → Developer. A mensagem exibe o
  resultado real do terminal (argv, exit code, stdout/stderr redigidos e limitados) ou a
  negação explícita da policy.

Manifesto de validação (exemplo, dentro do projeto autorizado):

```json
{"versao": 1,
 "validacoes": [{"alvos": ["calculadora.py"],
                 "argv": ["python", "-m", "unittest", "-v", "test_calculadora"]}]}
```

## Rodar os testes

Da raiz do repositório (`Jarvis/`):

```bash
python3 -m unittest discover -s core/tests -p 'test_*.py' -v
```

## Usar pela linha de comando

```bash
python3 -m core.cli "Explique o que é SQL"
OLLAMA_MODEL=qwen3:8b python3 -m core.cli "resuma o pdf /caminho/arquivo.pdf para estudar"
```
