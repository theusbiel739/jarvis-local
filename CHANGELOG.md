# Changelog — Jarvis Local

Registro das mudanças relevantes do Core. Datas no formato AAAA-MM-DD.

## Sprint 9.3.2 — Integridade temporal da síntese Web

Status: **implementada em 2026-08-05, aguardando homologação**. Corrige um bloqueador
factual na **síntese** gerada pela IA local: o Ollama transformava um fato passado
("o Python 3.14 foi lançado em 7 de outubro de 2025") numa previsão futura ("previsto
para lançamento…"), contradizendo a fonte, o tempo verbal e a data atual. Só a síntese
de pesquisa é afetada — WebSearcher, memória de estudo, schema v3, painel e contratos
permanecem idênticos; nenhuma funcionalidade nova.

### Corrigido

- **Prompt do ResearchSpecialist** reforçado (`build_research_prompt`): preserve datas
  e o tempo verbal das fontes; não transforme fato passado em previsão; distinga
  'lançado', 'anunciado', 'previsto' e 'planejado'; nunca trate como futuro algo cuja
  data já passou; use só afirmações sustentadas pelos trechos.
- **Validação temporal determinística** (sem IA, em `core/specialists.py`):
  `validar_integridade_temporal(resposta, referencias, hoje)` detecta (1) previsão/
  futuro apontando para uma data **já passada** e (2) fonte no **passado** ("foi
  lançado") contra resposta no **futuro** ("será lançado"/"previsto") sobre a mesma
  data/versão. Extrai datas em PT ("7 de outubro de 2025", "outubro de 2025"),
  ISO e numéricas. Se houver inconsistência, a síntese da IA é **descartada**.
- **Fallback ancorado** (`_fallback_temporal`): lista título, domínio, URL e trecho de
  cada fonte, **preservando o sentido temporal** de cada uma (verbatim), sem inventar
  conclusões, e **sinaliza quando as fontes divergem** entre si (umas "lançado", outras
  "previsto"). Contrato preservado (`tipo=pesquisa_web`, `referencias`, `fontes`, status
  `parcial`); síntese **válida** é preservada intacta (status `sucesso`).

### Testes

- +9 testes (`TestSprint932TemporalResearch`): lançamento passado não vira previsão;
  previsão futura permanece previsão; data não é alterada (síntese válida); "foi
  lançado" não vira "será lançado"; data passada com verbo futuro reprova; síntese
  inválida cai no fallback; síntese válida é preservada; fontes divergentes sinalizadas;
  contrato do ResearchSpecialist compatível. Suíte total: **527 testes verdes**.

## Sprint 9.3.1 — Hotfix da pesquisa Web real

Status: **implementada em 2026-08-05, aguardando homologação**. Corrige APENAS a
busca web real (`core/web_search.py`); nada mais é tocado (memória de estudo, schema
v3, painel, Conversation Memory/Interpreter, StudySpecialist, Approval Gate, pipeline
de candidatura e contratos anteriores permanecem idênticos).

### Corrigido

- **Causa-raiz:** o `WebSearcher` fazia **GET** em `html.duckduckgo.com/html/` com um
  User-Agent não usual e parseava só a classe `result__a`/`result__snippet`. O
  DuckDuckGo passou a exigir **POST + User-Agent de navegador** (o GET antigo volta
  vazio), então a extração falhava silenciosamente e `buscar()` devolvia `[]`.
- **Correção:** `buscar()` agora faz **POST** com User-Agent de navegador e tenta dois
  endpoints públicos e estáveis em ordem — `html.duckduckgo.com/html/` e, como
  fallback, `lite.duckduckgo.com/lite/`. O parser reconhece as classes de ambos
  (`result__a`/`result__snippet` e `result-link`/`result-snippet`) e, se o layout
  mudar, cai num **fallback genérico** que extrai qualquer link orgânico
  (redirecionado via `/l/?uddg=`) — sem depender de uma única classe CSS. Inclui
  timeout explícito, tratamento de `HTTPError`/`URLError`/timeout, limite de
  resultados, **deduplicação** por URL, descarte de links internos do DDG e extração
  de título/URL/trecho. Bloqueio/desafio ou falha de rede viram **`WebSearchError`
  com diagnóstico** — nunca uma lista vazia silenciosa. Só stdlib. Contrato
  (`buscar`, `Fonte`, `WebSearchError`) preservado — o `ResearchSpecialist`/`JobHunter`
  não mudam.

### Testes

- +14 testes (`TestSprint931WebSearch`): parser do formato HTML atual, classes
  alternativas (lite), fallback genérico, descarte de links internos, título/URL/trecho,
  deduplicação, limite, vazio legítimo, HTTP 403, timeout, bloqueio → erro estruturado,
  fallback entre endpoints, POST + UA de navegador, contrato do ResearchSpecialist. A
  busca real depende de rede (validada no Mac, fora da suíte unitária). Suíte total:
  **518 testes verdes**.

## Sprint 9.3 — Estudos + Pesquisa Web

Status: **implementada em 2026-08-05, aguardando homologação**. Transforma o Jarvis
num assistente diário de estudos: memória de estudo por conversa, criação e
**acompanhamento** de planos de estudo (progresso por etapa, durável), e pesquisa web
combinada com o contexto da conversa. Somente alterações **aditivas**; `JarvisCore`,
Approval Gate, CandidateFacts, MatchAnalysis e ApplicationPipeline **inalterados**.
Sem RAG, sem embeddings, sem banco vetorial, sem endpoints REST de escrita.

### Adicionado

- **Persistência (esquema v3, aditivo):** tabela `study_plans` (`plan_id`,
  `conversation_id` com FK, `tema`, `cadencia`, `origem`, `status`, `etapas_json`
  com a flag `concluida` por etapa, timestamps) + índice. Migração automática
  **v2→v3**: bases existentes recebem a tabela via `CREATE TABLE IF NOT EXISTS` e a
  versão é elevada — nada destrutivo. CRUD: `criar_plano_estudo` (um plano **ativo**
  por conversa; cria novo arquivando o anterior), `buscar_plano_ativo`, `buscar_plano`,
  `listar_planos`, `atualizar_progresso_plano` (recalcula o status: todas concluídas →
  `concluido`; reabrir → `ativo`), `atualizar_status_plano`.
- **`core/study_memory.py` (novo):** memória de estudo por conversa,
  **determinística** (sem IA). Detecta ações de acompanhamento por linguagem natural
  ("concluí a etapa 2", "qual é meu progresso?", "o que falta estudar?", "arquivar o
  plano") com poucos conjuntos de sinais ortogonais — não há `if` por frase. Persiste
  o plano gerado pelo `StudySpecialist` (reusa o ativo de **mesmo tema** para preservar
  o progresso; tema diferente cria um novo). Ancora continuações ("continue", "e
  depois?") no **tema do plano ativo** (foco estável) e enriquece consultas de pesquisa
  com o tema.
- **Runtime (aditivo):** no `POST /process`, turnos de acompanhamento de um plano ativo
  são resolvidos **sem passar pelo Core**; turnos que geram um `plano_estudos` têm o
  plano persistido e o progresso anexado à resposta; pesquisa num contexto de estudo é
  combinada com o tema. Endpoints **só-leitura**: `GET /study/plans?conversation_id=`
  e `GET /study/plans/{plan_id}`.
- **Dashboard (aditivo):** painel **só-leitura** do plano ativo dentro da conversa —
  tema, status, progresso percentual, etapas concluídas/total, lista de etapas com
  indicador visual, próxima etapa recomendada. Aparece só quando há plano, atualiza
  após mensagens que criam/alteram o plano, reaparece após reinício e orienta o uso por
  linguagem natural (sem botão de edição nesta Sprint). Abas Conversas/Histórico/
  Biblioteca/Aprovações e o fluxo de candidatura intactos.

### Preservado

- Contratos HTTP existentes idênticos (o campo `conversation_id` segue opcional; sem
  ele, comportamento legado). Approval Gate e a resolução `sim/não` intocados. A
  memória conversacional (9.2) e o interpreter continuam compatíveis. Pesquisa web
  usa o `WebSearcher` (DuckDuckGo) já existente; sem IA local, responde de forma
  **ancorada nas fontes** (sem alucinar).

### Testes

- +33 testes (`TestSprint93Persistence`, `TestSprint93StudyMemory`,
  `TestSprint93Runtime`, `TestSprint93Dashboard`): schema v3, migração v2→v3, CRUD e
  progresso, etapa inválida, conclusão total, isolamento por conversa, persistência
  após reinício, detecção de acompanhamento, reuso por tema, próxima etapa, pesquisa
  ancorada em fontes, endpoints GET, painel do Dashboard e atualização após mensagem.
  Suíte total: **504 testes verdes** (sem regressões).

## Sprint 9.2 — Memória Conversacional Inteligente

Status: **implementada em 2026-08-05, aguardando homologação**. Primeira camada de
*memória conversacional inteligente*. A 9.1/9.1.1 já preservava o histórico e o
antepunha (contexto), mas o Runtime apenas **empilhava** as mensagens — preservava
sem **interpretar**. A 9.2 acrescenta uma camada determinística (sem LLM) que
transforma referências implícitas do turno atual numa solicitação **explícita**
antes do Core escolher a intenção. Somente alterações **aditivas**; o `JarvisCore`
continua exatamente igual (recebe uma solicitação melhor contextualizada).

### Adicionado

- **`core/conversation_memory.py` (novo):** `ConversationMemory` +
  `ConversationInterpreter`, o embrião extensível da memória. A "inteligência" está
  em poucos conjuntos de sinais ortogonais (anáforas, operações, interrogativos,
  genéricos de contexto, modificadores, verbos-âncora, intenção forte) — **não** em
  dezenas de `if` por frase. Adicionar um gatilho = acrescentar uma palavra a um
  conjunto.
- **Foco da conversa:** a `ConversationMemory` reconstrói o assunto corrente a
  partir da última **âncora** (o pedido próprio mais recente, sem o verbo de comando)
  + os **refinamentos** posteriores (só a parte nova de cada continuação, deduplicada),
  usando **apenas** o histórico persistido.
- **Reconstrução da intenção:** `ConversationInterpreter.interpretar()` decide se o
  turno é continuação (referência ao foco) ou pedido novo; se for continuação,
  reescreve para o formato explícito (2 templates: pergunta → "Sobre <assunto>, …?";
  imperativo → "<Operação> <assunto>."). Ex.: "continue" → "Continue um plano de
  estudos de Python para 30 minutos por dia."; "quais assuntos devo estudar
  primeiro?" → "Sobre um plano de estudos de Python…, quais assuntos devo estudar
  primeiro?".

### Alterado

- **`core/runtime.py`:** no `POST /process`, quando há `conversation_id`, sem
  aprovação pendente e com histórico, o texto passa pela `ConversationMemory` +
  `ConversationInterpreter` antes do `JarvisCore.processar()`. A **mensagem original**
  continua sendo a persistida — só o processamento recebe o texto reconstruído.
  Substitui o antigo bloco de "contexto empilhado" da 9.1.1 (helpers da 9.1.1
  preservados).

### Preservado

- Approval Gate, pipeline de candidatura, Uploads, Biblioteca, Histórico e Dashboard
  intactos. Comandos de intenção forte (candidatura, envio, documento/URL) e a
  resolução `sim/não` **nunca** são reconstruídos. Contratos HTTP inalterados. Sem
  RAG, embeddings ou banco vetorial.

### Testes

- +14 testes (`TestSprint92Interpreter`, `TestSprint92Runtime`): criação de foco,
  reconstrução da intenção, referências curtas e longas, múltiplas conversas
  independentes, persistência após reinício, Approval Gate dentro da conversa,
  todos os exemplos de aceite. Suíte total: **470 testes verdes** (sem regressões).

## Sprint 9.1.1 — Correção da memória conversacional

Status: **implementada em 2026-08-02, aguardando homologação**. Corrige os 3
bloqueadores da homologação da 9.1, sem novas funcionalidades nem mudança de
arquitetura das sprints anteriores.

### Corrigido

- **FK ausente (Bloqueador 1):** `messages.conversation_id` passou a ter
  `FOREIGN KEY` real para `conversations(conversation_id)` (coluna `NOT NULL`).
  Bancos existentes são migrados automaticamente na inicialização (reconstrução da
  tabela preservando as linhas), mantendo `CREATE TABLE IF NOT EXISTS`.
- **Mensagem virando cópia da execution (Bloqueador 2):** a tabela `messages`
  deixou de guardar `resultado_json` (que armazenava a candidatura/currículo/match
  inteiros). Agora guarda **apenas** o histórico textual: `role`, `texto` exibido
  (resumo curto), `request_id`, `status`, `criado_em`, `conversation_id`. Os
  detalhes de cada turno continuam reconstruíveis pela execution
  (`request_id → GET /executions/{request_id}`); o painel completo segue vindo da
  execution persistida (Biblioteca).
- **Persistência sem memória (Bloqueador 3):** o Runtime passou a usar
  automaticamente uma **memória curta** — quando a mensagem pertence a uma conversa
  e não há aprovação pendente, monta um contexto com as últimas mensagens (limite
  configurável por `JARVIS_CONTEXT_MESSAGES`, padrão 10, ordem cronológica,
  alternando usuário/Jarvis) e o antepõe à mensagem atual antes de
  `JarvisCore.processar()`. Assim "agora adapte", "continue", "explique melhor" e
  "faça menor" passam a ser entendidos. Sem RAG, sem embeddings, sem banco vetorial.
  A mensagem original é a persistida; só o processamento recebe o contexto. Approval
  Gate e pipeline de candidatura preservados (a resolução `sim/não` não recebe
  contexto).

### Testes

- +15 testes (FK, migração, mensagens enxutas, reabertura, painel pela execution,
  continuações, limite/ordem do contexto, Approval Gate, reinício preserva memória).
  Suíte total: **456 testes verdes**.

## Sprint 9.1 — Chat Contínuo + Memória Conversacional

Status: **implementada em 2026-08-02, aguardando homologação**. Início da Fase 2
(Jarvis Assistente Diário). Somente alterações **aditivas**; toda a Sprint 8
(candidatura, Biblioteca, Uploads, Approval Gate, Fila, Histórico) segue igual.

### Adicionado

- Conceito de **conversa**: cada mensagem passa a pertencer a uma conversa
  persistida, reaberta depois — o Dashboard vira um chat contínuo (estilo ChatGPT).
- Persistência (SQLite, esquema v2, aditivo): tabelas `conversations`
  (`conversation_id`, `titulo`, `origem`, `status`, `criado_em`, `atualizado_em`) e
  `messages` (`id`, `conversation_id`, `role`, `texto`, `request_id`, `status`,
  `resultado_json`, `criado_em`). Nenhuma tabela existente foi alterada/removida.
- Runtime — endpoints **aditivos**: `GET /conversations` (lista), `POST
  /conversations` (cria e devolve a conversa), `GET /conversations/{id}` (conversa
  completa com todas as mensagens). O `POST /process` aceita um campo **opcional**
  `conversation_id`; quando presente, persiste o turno (mensagem do usuário +
  resposta do Jarvis) e nomeia a conversa pela primeira mensagem. Sem
  `conversation_id`, o comportamento é idêntico ao anterior.
- Dashboard — aba **Conversas** (padrão) com botão **+ Nova conversa**, lista das
  conversas (mais recente no topo, conversa ativa destacada) e reabertura que mostra
  **todas** as mensagens anteriores, com rolagem automática e título automático a
  partir da primeira mensagem. As abas Histórico, Biblioteca e Aprovações continuam.
- 15 testes (criar/abrir/vazia/persistência/reinício/ordem/múltiplas/isolamento,
  Approval Gate na conversa, compatibilidade da Sprint 8, marcadores). Suíte total:
  **441 testes verdes**.

### Compatibilidade

- Contratos HTTP preservados; nenhum endpoint removido. `conversation_id` é opcional
  no `/process`. As conversas sobrevivem a reinício do Runtime e do Dashboard.

## Hotfix 8.1.2 — Reabertura da candidatura reconstrói o painel completo

Status: **implementado em 2026-08-02, aguardando homologação final da Sprint 8**.
Somente o Dashboard foi alterado.

### Corrigido

- Ao reabrir uma candidatura pela Biblioteca (ou pelo Histórico) após reiniciar os
  serviços, o Dashboard mostrava apenas um resumo ("Rascunho de candidatura
  gerado…"), embora o JSON persistido contivesse todo o conteúdo. Agora
  `abrirExecucao` detecta uma candidatura persistida (`resultado.tipo ==
  "candidatura_assistida"`) e **reconstrói o painel completo a partir do JSON** —
  currículo adaptado (com os níveis originais preservados), mensagem, perguntas,
  recomendações, compatibilidade, tecnologias, fontes, validação factual, avisos e
  revisão humana. A reconstrução usa exclusivamente os dados persistidos: **não**
  chama `POST /process`, **não** chama o Ollama, **não** recalcula o match nem
  reexecuta o pipeline, e **não** altera o JSON gravado.

### Testes

- +7 testes (persistência do pacote, reinício, reabertura, igualdade painel
  original × reaberto, níveis visíveis após reinício, marcadores do renderizador).
  Suíte total: **426 testes verdes**.

## Hotfix 8.1.1 — Preservação de níveis e sincronização de aprovação

Status: **implementado em 2026-08-02, aguardando nova homologação da Sprint 8**.

Correção de dois bugs comprovados em QA, sem novas funcionalidades, arquitetura
ou endpoints.

### Corrigido

- **Níveis oficiais desaparecendo (Bug 1):** o texto original do nível ("Conhecimento
  inicial", "Uso frequente", "Em evolução", ...) era descartado ao ser normalizado
  para `declarado`, e a saída só mostrava o nome da competência. Adicionado o campo
  aditivo `Competencia.nivel_original`, preservado da fonte ao painel; a apresentação
  prioriza `nivel_original` (senão o nível canônico, senão só o nome) e **nunca**
  converte a expressão da fonte. Se um nível explícito da fonte sumir da saída, a
  validação gera violação dura (`nivel_omitido_ou_alterado`) e `validacao.ok = false`.
- **Card e fila fora de sincronia (Bug 2):** decidir pela fila lateral deixava o card
  principal com botões ativos (e vice-versa), permitindo um 2º envio. Introduzido um
  estado central no cliente (`aprovState` por `solicitacao_id`): ao decidir por
  qualquer componente, todos os que representam a mesma aprovação são travados
  imediatamente (atributo `disabled` real, antes da resposta HTTP), o 2º clique/duplo
  clique não reenvia, e um erro de rede reverte para um estado coerente sem envios
  múltiplos. Nenhuma mudança no Core, no Approval Gate ou no SQLite.

### Testes

- +25 testes (13 de níveis, 12 de sincronização). Suíte total: **419 testes verdes**.

## Sprint 8.1 — Correção e Estabilização do Dashboard Operacional

Status: **implementada em 2026-08-02, aguardando nova homologação da Sprint 8**.

Correção dos bloqueadores comprovados na homologação da Sprint 8. Sem novas
funcionalidades, sem nova arquitetura, sem endpoints novos.

### Corrigido

- **Integridade factual (B1) e validação falso-positiva (B2):** a reescrita da IA
  passa a exigir *grounding* — nenhum termo/atividade sem raiz na fonte
  (`atividade_sem_evidencia`); barra transformar conhecimento/estudo em experiência
  (`conhecimento_como_experiencia`, `experiencia_inventada`); a competência e o
  nível oficiais não podem ser omitidos nem alterados (`competencia_omitida`,
  `nivel_omitido_ou_alterado`). Qualquer violação dura mantém `validacao.ok = false`;
  o pacote só é entregue após o *fallback* determinístico, revalidado sobre o
  conteúdo exibido. Os *fallbacks* aplicados entram nas observações do pacote.
- **Fontes e validação na interface (B3):** o painel de candidatura passou a
  mostrar Fontes utilizadas, Validação factual (✅ Aprovada ou ⚠ corrigido por
  *fallback*), Avisos e a necessidade de revisão/aprovação humana.
- **Cargo "[Parte 1]" (B4):** marcadores de paginação (`[Parte N]`/`[Página N]`)
  nunca viram cargo nem requisito; sem título determinável, usa-se "esta
  oportunidade"; o cargo nunca é inventado.
- **Perguntas pressupondo tecnologia ausente (B5):** prompt reforçado + filtro
  determinístico que descarta perguntas que pressupõem projeto/experiência numa
  tecnologia ausente e as substitui por perguntas seguras (aprendizado/transição).
- **Aprovações duplicadas na fila (B6):** a fila lista uma aprovação por
  `solicitacao_id`; execuções auxiliares "sim"/"não" permanecem no histórico, mas
  não duplicam a contagem. Nenhum histórico é reescrito ou removido.
- **Botões de aprovação (B7):** após a decisão os botões recebem o atributo
  `disabled` real e há trava no fluxo (clique repetido/duplo não reenvia); reabrir
  uma aprovação resolvida não recria botões ativos.
- **Privacidade nos testes (B8):** removidos e-mail, telefone e nome reais das
  *fixtures*; apenas dados sintéticos.
- **Configuração:** contrato único `JARVIS_UPLOADS_DIR` (plural), com
  compatibilidade ao antigo `JARVIS_UPLOAD_DIR` (singular). Precedência:
  `--uploads` > `JARVIS_UPLOADS_DIR` > `JARVIS_UPLOAD_DIR` > padrão.

### Testes

- +26 testes (factual, cargo, perguntas, painel/botões, fila, config, privacidade).
  Suíte total: **394 testes verdes**.

## Sprint 8 — Dashboard Operacional Completo

Status: **implementada em 2026-08-02, aguardando homologação**.

Evolução incremental do Dashboard (7.x): permite conduzir quase todo o fluxo de
candidatura sem terminal. O Dashboard continua sendo apenas *proxy* e apresentação
— toda a decisão permanece no Runtime/Core; nenhuma API nova no Runtime.

### Adicionado

- **Upload de documentos** (F1): rotas locais do Dashboard `POST /upload` (grava o
  arquivo em `data/uploads/<slot>/`, aceita PDF/DOCX/TXT/MD, ≤15 MB, nome saneado
  contra *path traversal*) e `GET /uploads`. O binário é gravado **em disco, nunca
  no SQLite**; o pipeline lê pelo **caminho** (via `DocumentReader` existente) — o
  arquivo nunca trafega no `/process`. Permite substituir o currículo/vaga.
- **Análise visual** (F2) e **Gerar candidatura** (F3): consomem o pipeline
  existente via `POST /process`. A análise mostra compatibilidade (%), tecnologias
  encontradas/ausentes, pontos fortes/fracos e recomendações; "Ver candidatura
  gerada" revela currículo adaptado, mensagem e perguntas do mesmo pacote. O
  Approval Gate é respeitado integralmente.
- **Biblioteca** (F4): aba lateral com Currículos e Vagas (de `GET /uploads`) e
  Candidaturas (de `GET /executions`, filtrando o novo campo `tipo`). Abrir,
  revisar e reutilizar; sem edição nem exclusão.
- **Fila de Aprovações** (F5): aba lateral com pendentes/aprovadas/recusadas,
  refletindo o estado real do SQLite (`approval_status`); abrir/aprovar/recusar
  pelo mesmo `POST /process`.
- 15 testes (`TestSprint8Dashboard`). Suíte total: **368 testes verdes**.

### Alterado

- `core/runtime.py`: o resumo de `GET /executions` passou a incluir o campo `tipo`
  (tipo do resultado, ex.: `candidatura_assistida`), usado pela Biblioteca.
  Mudança **aditiva** — nenhum campo removido/renomeado; contrato preservado.

### Limitações

- A geração de **texto** da candidatura (currículo adaptado, mensagem, perguntas)
  depende do Ollama local — é o passo de homologação manual, como nas sprints de
  candidatura anteriores. O restante (upload, leitura, análise determinística,
  persistência e fila) funciona sem IA.
- A Biblioteca de currículos/vagas é baseada no diretório de uploads (sistema de
  arquivos), não no SQLite (decisão de privacidade: binários fora do banco).
- A Fila resolve a aprovação **ativa** do Core (há uma pendência ativa por vez).

## Sprint 7.2 — Histórico de Conversas (MVP)

Status: **implementada em 2026-08-02, aguardando homologação**.

### Adicionado

- Barra lateral de histórico no dashboard (layout de duas colunas): lista as
  execuções persistidas (via `GET /executions`) com texto da solicitação, hora e
  indicador de status (🟢/🟠/🔴). Clicar abre a execução (via
  `GET /executions/{request_id}`) na conversa; a lista se atualiza a cada nova
  mensagem, sem recarregar a página.
- Indicador **🟠 Aprovação pendente** nos itens; ao abrir, o card
  Aprovar/Recusar continua funcionando pelo mesmo `POST /process`.
- `core/dashboard.py` passou a fazer *proxy* de `GET /executions` e
  `GET /executions/{request_id}` para o Runtime (nenhuma API nova).
- 8 testes de histórico (lista, lista vazia, abrir execução, atualização,
  aprovação pendente na lista, execução inexistente, Runtime offline). Suíte
  total: 347 testes verdes.

### Alterado

- `core/runtime.py`: o resumo de `GET /executions` passou a incluir o campo
  `texto` (truncado), necessário para a sidebar. Mudança aditiva — nenhum campo
  removido ou renomeado; contrato preservado.

## Sprint 7.1 — Dashboard Web (MVP)

Status: **implementada em 2026-08-02, aguardando homologação**.

### Adicionado

- `core/dashboard.py` — interface web mínima (tela única, HTML/CSS/JS puro, tema
  escuro) servida em `127.0.0.1:3000`. Faz *proxy* de `GET /health` e
  `POST /process` para o Runtime, então o navegador usa uma única origem (sem
  CORS) e consome exclusivamente o Runtime. Não altera Runtime nem Core; não fala
  com o JarvisCore diretamente.
- Cabeçalho com status do Runtime (Online/Offline), versão e persistência;
  conversa com rolagem automática; entrada com Enter (envia) / Shift+Enter
  (quebra linha); `origem: "dashboard"`.
- Approval Gate na UI: card **⚠ Aprovação necessária** com **Aprovar**/**Recusar**
  que enviam `sim`/`não` pelo mesmo `POST /process`.
- 7 testes de dashboard (interface carrega, runtime online/offline, envio e
  resposta, Approval Gate, aprovar, recusar). Suíte total: 339 testes verdes.

### Como usar

```bash
python3 -m core.runtime &        # Runtime em 127.0.0.1:8765
python3 -m core.dashboard        # Dashboard em 127.0.0.1:3000  → abrir no navegador
```

### Compatibilidade

- Contrato do Runtime e do Core preservados; nenhum endpoint novo no Runtime.

## Sprint 6.3 — Persistência operacional local (SQLite)

Status: **implementada em 2026-08-02, aguardando homologação**.

### Adicionado

- `core/persistence.py` — camada isolada `PersistenceStore` sobre `sqlite3`
  (biblioteca padrão, sem ORM). Só ela conhece SQL; Core, Runtime, Approval Gate,
  Working Memory, Operational History e especialistas não dependem de SQLite.
- Persistência automática no Runtime a cada `POST /process`: execução
  (request/response), eventos do Operational History e estado da aprovação —
  gravados em uma única transação (all-or-nothing).
- Restauração após reinício: ao subir, o Runtime restaura a aprovação pendente
  mais recente para o Approval Gate (via APIs públicas), permitindo que a próxima
  mensagem `sim`/`não` resolva a pendência.
- Endpoints de consulta locais (`127.0.0.1`): `GET /executions`,
  `GET /executions/{request_id}`, `GET /history`.
- Caminho do banco `data/jarvis_operational.db`, sobrescritível por
  `JARVIS_DB_PATH` ou `--db`. `.gitignore` atualizado para `*.db`, `*.sqlite3`,
  auxiliares WAL/SHM e o diretório `data/`.
- 29 testes (store, runtime, reinício, concorrência de leitura, corrupção,
  atomicidade, `.gitignore`). Suíte total: 332 testes verdes.

### Esquema

- `executions(request_id PK, solicitacao_id, origem, texto, metadados_json,
  status, solicitacao_json, resposta_json, criado_em, atualizado_em)`;
- `operational_events(id PK, request_id, solicitacao_id, modulo, evento, detalhe,
  criado_em)`;
- `approvals(solicitacao_id PK, request_id, status, solicitacao_json, motivos_json,
  decisao, criado_em, atualizado_em)`; `schema_info(versao)` = 1.

### Não persistido (por decisão de privacidade)

- Documentos/PDFs/DOCX, CandidateFacts completos, prompts do Ollama, credenciais,
  segredos, tokens, binários e cache de modelos.

### Compatibilidade

- Contratos públicos, CLI, Runtime HTTP, workflow n8n e regras da Sprint 5
  preservados. Falha de banco retorna `persistencia_falhou` sem gravação parcial.

## Sprints 6.1 e 6.2 — Runtime local e cliente n8n

Status: **concluídas e homologadas em 2026-08-02**.

### Adicionado

- `core/runtime.py` — serviço HTTP local em biblioteca padrão, com bind padrão em
  `127.0.0.1:8765`, `GET /health` e `POST /process`.
- Envelope de integração com `request_id`, contratos originais de solicitação e
  resposta, versão do Runtime, origem e duração.
- Validação de JSON, limite de corpo, erros estruturados e serialização do Core
  para preservar o estado da sessão e do Approval Gate.
- `03_N8N/jarvis_process.workflow.json` — cliente n8n com o fluxo mínimo Manual
  Trigger → Set → HTTP Request.
- `03_N8N/smoke_test.py` e testes automatizados do Runtime, contrato n8n, erros e
  Approval Gate.

### Homologação local

- n8n Community Edition `2.32.5`, executado nativamente no Mac e restrito a
  `127.0.0.1:5678`.
- Fluxo comprovado: n8n → `POST /process` → Runtime `6.1` → `JarvisCore` → resposta
  JSON ao n8n.
- Pedido de plano de estudos: HTTP 200, `status=sucesso`, `request_id`,
  `solicitacao`, `resposta` e `runtime.origem=n8n` presentes.
- Pedido sensível: HTTP 200 e `status=pendente_aprovacao`; o n8n não aprovou nem
  executou automaticamente.
- Nenhum túnel público, autenticação externa, serviço pago ou infraestrutura em
  nuvem foi adicionado.

## Sprint 5.3 — Redesenho do Pipeline de Candidatura Assistida (fact-driven)

Status: **concluída e homologada em 2026-08-02**, incluindo as estabilizações
5.3.1, 5.3.2 e 5.3.3.

Substitui o pipeline da Sprint 5.2 (uma única geração longa) por um pipeline
orientado a fatos: o Jarvis é responsável pelos FATOS, a IA apenas redige, e toda
saída passa por validação determinística antes de ser entregue.

### Adicionado
- `core/candidate_facts.py` — inventário factual **imutável** (`CandidateFacts` e
  subtipos), extração determinística (Markdown/rótulos), extração IA-constrita e
  verificada como fallback, normalização de níveis/datas e whitelist de
  tecnologias.
- `core/job_requirements.py` — `JobRequirements` e `Requisito`; extração
  determinística separando **obrigatórios / desejáveis / diferenciais**.
- `core/match_analysis.py` — `MatchAnalysis`, `Aderencia` e **`Gap` estruturado**
  (substitui o antigo `[LACUNA: ...]` em texto); comparação determinística com
  tecnologias comprovadas/ausentes e requisitos sem evidência.
- `core/factual_validation.py` — `ValidationReport`, `Violacao` e validadores
  determinísticos: nível alterado, tecnologia inventada, data alterada,
  experiência omitida, link removido, certificação/projeto omitidos, requisito
  como experiência, seção ausente e truncamento.
- `core/resume_builder.py` — `AdaptedResume`; montagem determinística a partir do
  inventário + reescrita curta por bloco (validada, com fallback ao texto-fonte).
- `core/application_pipeline.py` — orquestrador das 14 etapas + `ApplicationPackage`,
  com limites por etapa, teto de chamadas de IA e retry-uma-vez-menor.

### Alterado
- `core/assisted_application.py` — virou **camada fina**: faz entrada/saída
  (ler currículo, resolver a vaga, reunir fontes) e delega o processamento ao
  `ApplicationPipeline`. Mantém `tipo == "candidatura_assistida"` no contrato de
  saída.
- `core/prompts.py` — removido o prompt monolítico `build_application_prompt` e os
  marcadores `=== SEÇÃO ===`; adicionados prompts **curtos e específicos**
  (extração, resumo, bullets, mensagem, perguntas).
- `core/jarvis_core.py` — fiação do novo pipeline; `num_predict` deixa de ser 2048
  fixo (agora é definido por etapa) e o timeout não depende mais de 600s.
- `core/cli.py` — renderização legível do pacote estruturado de candidatura.
- `core/README.md` — documentação do pipeline orientado a fatos.
- `core/tests/test_core.py` — testes das novas estruturas (CandidateFacts,
  JobRequirements, MatchAnalysis, Gap, ValidationReport, validação factual e
  estrutural) e testes de integração do pipeline; substituídos os testes 5.2 que
  fixavam o desenho de geração única.

### Removido
- Geração única com pacote inteiro em uma só chamada ao Ollama.
- Parser de seções por marcadores `=== ... ===`.
- `[LACUNA: ...]` como texto livre (agora é `Gap` estruturado).

### Proteção factual (garantia estrutural)
Os fatos vêm do inventário congelado; a IA nunca consegue injetar um fato. No pior
caso o texto redigido é descartado e mantém-se a fonte. Se a validação
factual/estrutural falhar, o pacote inteiro é rejeitado — nunca há candidatura
parcialmente válida.

### Estabilizações

- **5.3.1:** score de aderência corrigido para requisitos simples e
  multitecnologia; bloqueio de cargo, experiência e empresa inventados; fallback
  determinístico preserva a entrega quando uma redação da IA é reprovada.
- **5.3.2:** normalização determinística do texto de currículos PDF; parser de
  vagas longas ignora introdução, cultura, benefícios e processo seletivo na
  pontuação, preservando requisitos e responsabilidades reais.
- **5.3.3:** fallback factual validado campo a campo; métricas e resultados
  inventados bloqueados; requisitos multitecnologia geram gaps independentes e
  coerentes; truncamento de currículo/vaga é informado ou bloqueado quando
  remove seção essencial.

### Homologação final

- Suíte completa: **281 testes, OK** com
  `python3 -m unittest discover -s core/tests -p 'test_*.py'`.
- `RESUME_MASTER.md` + vaga do Magalu: pacote entregue, lacunas de React e
  Next.js, nenhuma experiência ou nível inventado, validação factual **OK** e
  `status=sucesso`.
- `Curriculo_Matheus_Silva.pdf` + vaga do Magalu: leitura PDF concluída sem
  `inventario_vazio`, lacunas de React, Next.js e REST, nenhuma experiência,
  cargo ou métrica inventados, validação factual **OK** e `status=sucesso`.

### Backlog

- Melhorar a qualidade das perguntas de entrevista quando os requisitos já
  foram fornecidos, evitando pedir novamente essas informações. Não corrigido
  nesta Sprint por não afetar integridade factual nem conclusão do pacote.
