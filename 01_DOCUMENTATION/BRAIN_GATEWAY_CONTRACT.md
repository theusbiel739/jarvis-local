# Jarvis Local — Contrato do Brain Gateway (Sprint 1.0 — Contract Gate)

Status: Aceito (Sprint 1.0, DEC-044); subconjunto local implementado nas Sprints 1.1 (DEC-045) e
1.2 (DEC-046, barreira de dados) — ver "Estado implementado" no fim. Cloud: inexistente.
Versão do contrato: 0.1 (rascunho normativo)
Fonte de prioridade: Roadmap Jarvis Canônico 2026 — v2.0, Sprint 1 (Brain Gateway híbrido)

## Finalidade

Definir o menor contrato que, no futuro, permita ao Jarvis escolher por pedido entre o
**caminho local** (Ollama), **Claude** e **OpenAI** sem transferir autoridade operacional ao
modelo. Este documento não cria cliente cloud, chave, crédito, faturamento nem chamada HTTP
externa.

**Regra fundamental: INTELIGÊNCIA interpreta; GOVERNANÇA autoriza.** O Brain Gateway gera texto
ou estrutura. Ele não executa ferramenta, não concede permissão, não aprova mutação, não faz
commit, não envia mensagem, não compra e não publica. O que ele devolve é conteúdo para um
especialista, que continua sujeito ao `policy.py`, ao Approval Gate e à auditoria como hoje.

Compatibilidade com decisões existentes: o Gateway é uma melhoria **opcional e substituível**
(DEC-004 local primeiro, DEC-007 sem dependência paga obrigatória, princípio 13 privacidade por
padrão). Com cloud desligada, o Jarvis funciona exatamente como hoje. "Claude" aqui é a API de
modelo como provider opcional em tempo de execução; isso não altera a DEC-008 (Claude Code
continua sendo só ferramenta de desenvolvimento).

## 1. Arquitetura atual relevante (verificada em `f9d146e`)

| Peça | Onde | O que importa para o Gateway |
|---|---|---|
| Runtime | `core/runtime.py::processar_requisicao`, `criar_servidor` | Liga componentes opcionais por injeção (padrão da Fase B/D.3); `GET /diagnostics` redigido já existe. |
| Core/router | `core/jarvis_core.py` | Router legado é a única autoridade de rota; `_especialistas_padrao` injeta um `OllamaClient` por especialista. |
| Especialistas | `core/specialists.py`, `application_pipeline.py`, `candidate_facts.py` | Todo uso de LLM é `client.generate(prompt, num_predict=?, format_json=?) -> str`, com `OllamaError` como falha e resposta degradada já tratada. O prompt é uma **string opaca** que mistura pedido, trechos da MKB, histórico e documento (`core/prompts.py`). |
| Ollama | `core/ollama.py` | Cliente stdlib, timeout, fallback de `think` e de modelo ausente; config por env (`OLLAMA_*`). |
| Context Foundation | `core/context_contract.py`, `context_builder.py` | Snapshot imutável, bounded e redigido; congelado (DEC-043). O Gateway não o consome nesta versão. |
| Semantic Interpreter | `core/semantic_interpreter.py` | Já restringe host a `localhost` e redige `ApprovalProof` e caminhos (`_bounded_text`). Fica fora do Gateway. |
| Approval Gate / política | `core/approval.py`, `core/policy.py` | Permissão = capability × risco. O Gateway não os importa. |
| Auditoria | `core/audit.py` | `AuditTrail` por allowlist e `redigir()` (home, Bearer, api_key, token, senha). |
| Segredos | `core/secrets.py` | `SecretProvider` por env `JARVIS_SECRET_*`; nunca loga valor. App hoje é keyless. |
| Persistência | `core/persistence.py` | SQLite, `SCHEMA_VERSION = 9`. Não existe ledger de custo. |
| Feature flags | env vars (`OLLAMA_*`, `JARVIS_*`) | Não existe mecanismo genérico de flags; o padrão é env + injeção. |
| Developer v1 | `core/developer_runtime.py` | Usa `OllamaClient` direto; congelado (DEC-031), fora do Gateway. |

## 2. Menor desenho proposto

```mermaid
flowchart LR
    S["Especialista"] -->|BrainRequest| G["BrainGateway.think()"]
    G --> P["route() — função pura"]
    P -->|local| L["LocalProvider (OllamaClient)"]
    P -.->|futuro, flags| C["ClaudeProvider"]
    P -.->|futuro, flags| O["OpenAIProvider"]
    L --> R["BrainResult"]
    C -.-> R
    O -.-> R
    R --> S
    G --> B["BrainObserver (RAM) + AuditTrail"]
```

- **Um módulo de contrato** (tipos imutáveis e validação, sem I/O) e **um gateway** (roteamento,
  orçamento em RAM, circuit breaker, fallback). Não há registry genérico, plugin ou framework.
- O único provider real da primeira implementação é o **local**, que envolve o `OllamaClient`
  existente sem mudar payload.
- Cloud providers existem só como nomes no enum até um gate próprio.
- Adapter de compatibilidade: um objeto com `generate(prompt, num_predict=None,
  format_json=False) -> str` que monta um `BrainRequest` local e levanta `OllamaError` em falha.
  Assim os especialistas podem migrar sem mudar o próprio código de erro. Como o prompt é opaco,
  **pedidos pelo adapter são sempre local-only**.

## 3. Contratos

### 3.1 Enums

| Enum | Valores | Observação |
|---|---|---|
| `Provider` | `local`, `claude`, `openai` | `none` só aparece no resultado quando nada foi chamado. |
| `TaskClass` | `light`, `standard`, `heavy` | Ver seção 4. Descreve a exigência da tarefa, não o destino, para a política poder mudar sem renomear. |
| `Sensitivity` | `public`, `personal`, `restricted` | Ver seção 5 (permitido, redigir/minimizar, proibido para cloud). |
| `BrainStatus` | `success`, `failed`, `denied` | `denied` = nenhum provider elegível (ex.: local desligado e cloud bloqueada). |
| `OutputFormat` | `text`, `json` | `json` reusa o opt-in `format_json` do Ollama. |

### 3.2 `BrainContextItem` (imutável)

| Campo | Tipo | Regra |
|---|---|---|
| `kind` | `turn`, `mkb_excerpt`, `document_excerpt`, `web_snippet`, `artifact` | Fechado. |
| `source_id` | str | Proveniência opaca (`mkb:<arquivo>`, `web:<url>`, id de turno). |
| `text` | str | Já recortado e redigido; teto por item. |
| `sensitivity` | `Sensitivity` | Padrão por `kind` (seção 5); o chamador só pode **aumentar**. |

### 3.3 `BrainRequest` (imutável; só o pedido ao cérebro)

| Campo | Tipo | Obrigatório | Regra |
|---|---|---|---|
| `request_id` | str | sim | = `Solicitacao.id` (`req-…`); correlação com auditoria. |
| `conversation_id` | str \| None | não | Quando existir. |
| `task_id` | str \| None | não | Para o limite por tarefa (`audit.novo_task_id`). |
| `caller` | str | sim | Capability de origem (`study`, `research`, `career`…), para custo e auditoria. |
| `task` | str | sim | Instrução/pergunta, já bounded e redigida. |
| `context` | tuple[`BrainContextItem`] | não | Contexto minimizado, com teto de itens. |
| `task_class` | `TaskClass` | sim | Declarado de forma determinística pelo chamador (seção 4). |
| `sensitivity` | `Sensitivity` | sim | Efetiva = máximo entre a declarada, a dos itens e a detectada (padrões de segredo, proof ou caminho elevam para `restricted`). |
| `max_cost_usd` | Decimal | sim | Limite desta chamada (0 = cloud impossível). |
| `max_task_cost_usd` | Decimal \| None | não | Limite acumulado do `task_id`. |
| `deadline_s` | float | sim | Tempo total, incluindo retry e fallback. |
| `max_output_tokens` | int | sim | Reusa o papel do `num_predict`. |
| `output_format` | `OutputFormat` | sim | Padrão `text`. |
| `allowed_providers` | tuple[`Provider`] | sim | Padrão `("local",)`. |
| `allow_cloud` | bool | sim | Padrão `False`. Nunca é decidido por um modelo. |
| `cloud_justification` | código \| None | condicional | Obrigatório para `standard` usar cloud. Lista fechada: `local_failed`, `context_exceeds_local`, `user_requested_cloud`. |

**Proibido no `BrainRequest`:** `ApprovalProof`, `Solicitacao`/`RegistroAprovacao`, segredos e
tokens, definições de tool, callbacks, objetos operacionais (store, workspace, executores),
caminhos absolutos, arquivo integral da MKB e histórico completo. A construção valida tipos e
tetos. Conteúdo suspeito é redigido e **eleva a sensibilidade para `restricted`**; não derruba o
caminho local.

### 3.4 `BrainResult` (imutável; nunca carrega tool call)

| Campo | Tipo | Regra |
|---|---|---|
| `request_id` | str | Igual ao pedido. |
| `status` | `BrainStatus` | |
| `provider` | `Provider` \| `none` | Provider que produziu o conteúdo final. |
| `model` | str | Nome do modelo (sem segredo). |
| `text` | str \| None | Presente em `success` com `text`. |
| `data` | dict \| None | Presente em `success` com `json`; parser estrito e fail-closed. |
| `route_reason` | código | Ex.: `local_default`, `light_local_only`, `sensitivity_restricted`, `personal_not_opted_in`, `cloud_disabled`, `provider_disabled`, `secret_absent`, `breaker_open`, `budget_hard_stop`, `no_justification`, `cloud_heavy`. |
| `fallback_used` | bool | |
| `fallback_from` | `Provider` \| None | |
| `fallback_reason` | código \| None | `timeout`, `transient_error`, `breaker_open`, `invalid_output`. |
| `attempts` | int | Chamadas feitas, incluindo retry. |
| `latency_ms` | float | Total. |
| `tokens_in` / `tokens_out` | int \| None | Quando o provider informar. |
| `cost_estimated_usd` | Decimal | 0 para local. |
| `context_items_sent` / `context_items_dropped` | int | Evidência de minimização. |
| `error_code` | código \| None | `timeout`, `unavailable`, `invalid_output`, `budget_exceeded`, `denied`, `internal`. |
| `error_message` | str \| None | Curta e passada por `redigir()`; nunca traceback nem corpo do provider. |

Saída de provider que contenha pedido de tool/função, ultrapasse o teto de caracteres ou falhe no
parser vira `failed` com `invalid_output`, e o fallback pode ser tentado.

## 4. Policy de routing

**Classes de tarefa** (menor taxonomia útil). O chamador declara de forma determinística, a partir
de ações que o código já distingue (`tipo` do Study, `_NUM_PREDICT_TIPO`, tipo de pesquisa). Não
há LLM classificando a própria rota, e o Semantic continua fora do caminho crítico (DEC-043).

| Classe | Definição | Destino |
|---|---|---|
| (fora do Gateway) | Resolução determinística: "continua" como referência, regra, cálculo, aprovação, roteamento | Código legado; o Gateway nem é chamado. |
| `light` | Geração curta sobre contexto já dado | **Sempre local.** Cloud proibida em qualquer configuração. |
| `standard` | Geração normal de especialista | Local por padrão; cloud só com opt-in, justificativa fechada e demais gates. |
| `heavy` | Síntese de várias fontes, planejamento, raciocínio difícil | Candidato a cloud quando todos os gates passam; senão local com limitação declarada. |

**Exemplos reais**

| Pedido | Classe | Resultado da política |
|---|---|---|
| "continua" (após estudo de SQL) | resolução fora do Gateway; a geração seguinte é `light` | Local. A continuação é resolvida pelo Study (DEC-041) e o conteúdo é gerado pelo Ollama. |
| "quanto é 15% de 3.200?" / regra simples | fora do Gateway | Determinístico ou local; nunca cloud. |
| "resume isso em 5 linhas" com o trecho já no contexto | `light` | Local. |
| "explica JOINs com exemplos" | `standard` | Local; cloud só com `local_failed` e opt-in. |
| "compara estas 4 fontes sobre Docker Swarm × Kubernetes e recomenda" | `heavy` | Candidato a cloud se as fontes forem `public`, cloud ligada e orçamento disponível. |
| "monta um plano de estudo de 12 semanas cruzando meu perfil e vagas" | `heavy`, mas contém perfil (`personal`) e currículo (`restricted`) | Local, porque `restricted` bloqueia cloud. |

**Algoritmo** (função pura, determinística, primeira regra que casa; local é sempre o fallback
terminal):

1. Modo offline ou cloud desligada (flag master) → `local` (`cloud_disabled`).
2. `task_class = light` → `local` (`light_local_only`).
3. Sensibilidade efetiva `restricted` → `local` (`sensitivity_restricted`).
4. `personal` sem opt-in da categoria → `local` (`personal_not_opted_in`).
5. `allow_cloud = False` ou nenhum provider cloud em `allowed_providers` → `local`.
6. `standard` sem `cloud_justification` válida → `local` (`no_justification`).
7. Para cada provider cloud na ordem configurada: flag desligada, segredo ausente, breaker aberto
   ou modelo sem preço conhecido → próximo.
8. Custo de pior caso > menor saldo entre chamada, tarefa, dia, mês e provider → `local`
   (`budget_hard_stop`).
9. Senão → provider cloud (`cloud_heavy` ou a justificativa de `standard`).

Não existe fallback automático **local → cloud** nesta versão: uma falha local não manda dados para
fora sem justificativa registrada e opt-in do pedido.

## 5. Policy de dados

| Classe | Significado | Cloud |
|---|---|---|
| `public` | Permitido | Pode ser enviado, ainda bounded. |
| `personal` | Redigir/minimizar | Só se a categoria tiver opt-in explícito do usuário em configuração local **e** após minimização. Sem opt-in = local. |
| `restricted` | Proibido para cloud | Nunca sai. |

**Padrão por origem** (o chamador só pode elevar):

| Origem | Classe padrão |
|---|---|
| `web_snippet` de busca pública | `public` |
| Texto atual do usuário e turnos da conversa | `personal` |
| Trechos da MKB (`contexto_disponivel`) | `personal` |
| Currículo, fatos de candidato, documentos enviados, perfil, Career/Job Hunter | `restricted` |
| Evidência de código de projeto (Developer) | `restricted` (Developer v1 fora do Gateway) |
| Texto com padrão de segredo, token, `ApprovalProof` ou caminho pessoal | `restricted` |
| Origem desconhecida ou prompt opaco pelo adapter | `restricted` (logo, local) |

**Minimização obrigatória antes de qualquer envio:** `redigir()` de `audit.py` mais os padrões de
`ApprovalProof` e caminho já usados pelo Semantic (extraídos para uma única função compartilhada,
sem mudar o comportamento do Semantic). Caminho vira basename ou `[CAMINHO_LOCAL]`. No máximo os
últimos 4 turnos. Só os trechos recuperados da MKB, nunca o arquivo. Teto de caracteres por item e
total. Itens acima do permitido para o destino são **descartados** (contados em
`context_items_dropped`), não reescritos.

Nunca são enviados por padrão: segredos, tokens, `ApprovalProof`, caminhos pessoais
desnecessários, conteúdo integral da MKB e histórico completo.

## 6. Policy de custo

Orçamento piloto previsto no roadmap: cerca de US$ 10–20. **Esta sprint não ativa gasto.** O
padrão de todos os limites é **0**, o que torna cloud impossível.

| Limite | Onde vive | Proposta para o piloto (não ativada) |
|---|---|---|
| Por chamada | `BrainRequest.max_cost_usd` (teto global em config) | US$ 0,10 |
| Por tarefa | `max_task_cost_usd` + ledger por `task_id` | US$ 0,25 |
| Diário (fuso local) | config do Gateway + ledger | US$ 1,00 |
| Mensal | config do Gateway + ledger | US$ 15,00 |
| Por provider | sub-teto opcional por provider | dentro do mensal |
| Alertas | limiares 50% e 80% do diário e do mensal | observabilidade e auditoria; o Gateway não envia mensagem |
| Hard stop | sempre ligado; não existe modo "soft" | ao atingir o teto, cloud é negada até virar o período |

- **Reserva antes da chamada:** o custo de pior caso (tokens de entrada estimados com margem +
  `max_output_tokens`, vezes o preço do modelo) precisa caber no menor saldo. Depois da chamada, o
  custo real ou estimado é liquidado.
- **Preço desconhecido** de modelo → provider inelegível. A tabela de preços é local e versionada;
  não é buscada na rede.
- **Ledger** separado por provider e modelo, sem conteúdo (dia, mês, provider, modelo,
  `request_id`, `task_id`, tokens, custo). Precisa ser **durável** antes do primeiro gasto real,
  porque um ledger em RAM zera no restart. Ledger indisponível → cloud negada (fail-closed).
- **Prompt simples nunca vai para cloud:** `light` é bloqueado por regra, e `standard` exige
  justificativa registrada no resultado e na auditoria.

## 7. Fallback e offline

| Mecanismo | Regra |
|---|---|
| Cloud desligada | Estado padrão. Comportamento idêntico ao atual. |
| Modo offline | Flag `JARVIS_BRAIN_OFFLINE=1` → só local, sem tentar cloud. |
| Flags | `JARVIS_BRAIN_CLOUD` (master, padrão 0), `JARVIS_BRAIN_PROVIDER_CLAUDE`, `JARVIS_BRAIN_PROVIDER_OPENAI` (padrão 0). Segue o padrão existente de env. |
| Segredos | Só via `SecretProvider` (`anthropic_api_key`, `openai_api_key` → `JARVIS_SECRET_*`). Não são criados agora. Ausente → provider inelegível. |
| Timeout | Por tentativa = menor entre o teto do provider e o que resta do `deadline_s`. |
| Retry | Local: nenhum além dos fallbacks já existentes no `OllamaClient`. Cloud: no máximo 1, só em timeout/429/5xx, se deadline e orçamento ainda permitirem. |
| Circuit breaker | Por provider, em RAM: 3 falhas seguidas → aberto por 5 min → meia-abertura com 1 tentativa. |
| Fallback | Cloud falhou → local, se houver deadline. Local falhou → `failed`; pelo adapter vira `OllamaError`, e o especialista usa a resposta degradada que já tem. |
| Rollback | Flag master em 0. Nenhuma migração é necessária para desligar. |

## 8. Observabilidade

- `BrainObservation` imutável por chamada: `request_id`, `conversation_id`, `caller`,
  `task_class`, sensibilidade efetiva, providers avaliados com código de recusa, provider
  escolhido, `route_reason`, fallback, status, `error_code`, latência, tokens, custo estimado e
  real, itens enviados e descartados, `redaction_applied`, timestamp. **Sem** prompt, contexto ou
  resposta.
- Guardada em observer bounded em RAM (mesmo padrão do `ShadowObserver`). O `GET /diagnostics` já
  existente ganha a seção `brain`: as 20 observações mais recentes e o consumo por provider no
  dia e no mês.
- Toda tentativa **ou recusa** de cloud gera `AuditEvent` com capability `brain:<provider>`,
  decisão `permitido` ou `negado`, `intent` = classe da tarefa e erro redigido. Chamadas locais não
  geram evento de auditoria novo (evita ruído; já ficam na observação).

## 9. Arquivos que seriam criados ou modificados (na Sprint 1.1, não agora)

| Arquivo | Mudança |
|---|---|
| `core/brain_contract.py` (novo) | Enums, `BrainContextItem`, `BrainRequest`, `BrainResult`, `BrainObservation`, validação e a função de redação compartilhada. Sem I/O. |
| `core/brain_gateway.py` (novo) | `route()` pura, `BrainGateway.think()`, `LocalProvider` (envolve `OllamaClient`), breaker e orçamento em RAM, adapter `generate()`. Sem cliente cloud. |
| `core/tests/test_core.py`, `core/tests/suite.py` | Classe `TestBrainGatewaySprint1` no bucket `unit`: política, redação, orçamento, breaker, adapter com payload Ollama idêntico e um teste provando que o Gateway não importa approval, policy, developer, executores, orchestrator ou rede. |
| `00_CONTEXT/DECISIONS.md`, `MODULES.md`, `ARCHITECTURE.md`, `core/README.md` | Registro da implementação. |
| Mais tarde, com gate próprio | `jarvis_core._especialistas_padrao` (injeção do adapter), `runtime.py` (`/diagnostics` → `brain`), `persistence.py` (schema v10, ledger), providers cloud. |

## 10. Riscos

**P0:** nenhum para implementar o contrato com cloud desligada. Estes itens bloqueiam **ativar
qualquer provider cloud**:
- ledger durável de custo ainda não existe;
- redação atual não cobre e-mail, telefone, CPF e nomes próprios;
- prompts atuais são strings opacas e não podem ser minimizados por item.

**P1:**
- chamador pode classificar errado a sensibilidade (mitigado por padrões fail-closed e
  sensibilidade que só sobe);
- a DEC-008 e o "Claude Code" podem ser confundidos com a API como provider (esclarecido na
  DEC-044);
- estimativa de tokens por caracteres é imprecisa (mitigada pela reserva de pior caso com
  margem);
- especialistas precisam passar contexto estruturado para usar cloud, o que exige refatorar os
  builders de prompt.

**P2:**
- tabela de preços desatualizada;
- latência cloud versus deadline da UI;
- SDKs oficiais não são necessários e precisariam de avaliação para o bundle Python 3.9;
- Developer e Semantic continuam fora do Gateway;
- o Roadmap Canônico v2.0 não está versionado no repositório.

## 11. O que NÃO implementar ainda

Clientes cloud, HTTP externo, SDKs, chaves, créditos e faturamento; ledger persistido (schema
v10); override do usuário por pedido ("usa o Claude nisso"); fallback automático local → cloud;
classificação de tarefa ou sensibilidade por LLM; streaming; tool use ou function calling;
embeddings; alertas por mensagem; dashboard novo; passar Developer ou Semantic pelo Gateway; mudar
router, Approval Gate, `policy.py` ou especialistas.

## Estado implementado (Sprint 1.1, DEC-045)

Implementado só o necessário para tornar o provider substituível sem mudar comportamento:

- `core/brain_contract.py`: `BrainRequest` (`task`, `caller`, `task_class`, `request_id`,
  `max_output_tokens`, `output_format`, `allow_cloud`), `BrainResult`, `BrainObservation` e
  `safe_error()` (reusa `audit.redigir`). `PROVIDERS = ("local",)`.
- `core/brain_gateway.py`: `route()` (sempre `local`; motivo `cloud_unavailable` quando
  `allow_cloud=True`), `BrainGateway.think()` com observações bounded em RAM e o adapter
  `BrainClient.generate(prompt, num_predict, format_json)`.
- Integração incremental: só o **Study** usa o Gateway (`JarvisCore._especialistas_padrao`);
  Research, Career, candidatura assistida, Developer e Semantic continuam no `OllamaClient`
  direto. `GET /diagnostics` ganhou a seção `brain` (metadados, sem prompt/resposta).

Ainda **não** implementados (dependem do gate de cloud): limites de custo e ledger, deadline
próprio, retry, circuit breaker, flags de provider, auditoria de cloud e classificação por chamada
(o adapter usa `standard` fixo).

## Estado implementado (Sprint 1.2, DEC-046) — barreira de dados

- `core/brain_privacy.py`: `detect()`, `redact()`, `assess()` → `PrivacyAssessment`
  (sensibilidade, `cloud_eligible`, motivo, tipos de achado, contagens e payload candidato). Não
  escolhe provider, não faz rede, não lê arquivo.
- `BrainRequest` ganhou `task_origin` (`opaque_prompt` padrão | `user_request`) e `context`
  (`BrainContextItem`). A seção 5 fica implementada como aprovada: documento enviado
  (`document_excerpt`, inclui currículo) e origem Career/Job Hunter (`caller`) são `restricted`
  (`restricted_origin`); MKB e conversa são `personal` e cloud-ineligible sem opt-in;
  `web_snippet` é `public`; prompt opaco e origem desconhecida são `restricted`. Duas
  especificações da DEC-046: **CPF é `restricted`**, e o texto do pedido é classificado pelo
  conteúdo (público se não houver sinal).
- O Study continua com prompt opaco, logo `restricted`. Nenhum especialista foi migrado.

Bloqueios de ativação cloud após a Sprint 1.2:
1. ledger durável de custo: **implementado na Sprint 1.3** (ver abaixo);
2. redação e minimização: **barreira implementada**, mas falta opt-in por categoria e há
   limitações conhecidas (nomes/endereços em texto livre, cartão, RG);
3. contexto estruturado: contrato pronto; os especialistas ainda mandam prompt opaco.

## Estado implementado (Sprint 1.3, DEC-047) — orçamento e ledger

- `core/brain_budget.py`: `BudgetLimits` (micro-USD; padrão 0), `PriceCatalog` (injetável;
  vazio), `CostBudget.reserve/complete/release/fail/summary`. A seção 6 fica implementada com
  dinheiro em micro-USD inteiros em vez de `Decimal` persistido, reserva atômica sob
  `BEGIN IMMEDIATE` e ledger `brain_cost_ledger` (schema v10).
- `BrainObservation.cloud_gate` registra até onde um pedido de cloud chegaria; o Gateway não
  reserva e não muda a rota. `GET /diagnostics` → `brain_budget`.
- Não implementados: providers simulados (Sprint 1.4), provider cloud real (Sprint 1.5, com novo
  gate humano), configuração de limites pelo usuário, auditoria persistente de negações e
  reconciliação de reservas órfãs.
- Invariantes de custo para a 1.4 em diante (DEC-047): chamada que possa representar cobrança
  termina com `complete()`; `fail()` só com certeza de custo zero; custo incerto segue
  contabilizado de forma conservadora e nunca é apagado.

Bloqueios de ativação cloud após a Sprint 1.3:
1. ledger durável e hard stop: **implementados**; limites seguem 0 e o catálogo vazio até um gate
   humano;
2. privacidade: barreira pronta; falta opt-in por categoria;
3. contexto estruturado: contrato pronto; especialistas ainda mandam prompt opaco;
4. não existe provider cloud: a Sprint 1.4 traz só providers simulados/fake, sem chave e sem
   tráfego real; o primeiro provider real, com chave e preço real, é a Sprint 1.5 e depende de
   novo gate humano.

## Estado implementado (Sprint 1.4, DEC-048) — providers simulados e confiabilidade

- `core/brain_provider.py`: `CloudPayload`, `ProviderResponse` (custo `None` | `0` | `> 0`),
  `BrainProvider` (Protocol), `SimulatedProvider` (cenários: success, timeout antes/depois do
  dispatch, rate limit, 5xx, resposta malformada, falha com custo zero, falha com custo
  desconhecido, indisponível) e `CircuitBreaker`.
- Gateway com provider injetado: Privacy → orçamento ligado → circuito → `reserve()` → provider
  → reconciliação (`complete`/`fail`/`cost_uncertain`) → fallback local; no máximo 1 retry, só
  com custo zero certo. A seção 7 fica implementada, exceto flags de provider e modo offline
  (sem provider real, não há o que ligar).
- Produção: nenhum provider registrado; o contrato aceita só provider simulado (`sim-*`).

Bloqueios para a Sprint 1.5 (primeiro provider real, com novo gate humano):
1. chave via `SecretProvider`, adapter HTTP e tabela de preços reais definidos e revisados;
2. limites de orçamento > 0 e catálogo de preços injetados explicitamente (hoje 0 e vazio);
3. opt-in por categoria de dado pessoal (hoje `personal` nunca sai);
4. especialistas ainda mandam prompt opaco (nenhum pedido produtivo é elegível);
5. backoff/`Retry-After` e timeout por tentativa do provider real.

## Estado implementado (Sprint 1.5.1, DEC-049) — Claude Code CLI pela assinatura

- `core/brain_provider_claude.py`: `ClaudeSubscriptionProvider` (`name="claude_subscription"`,
  `simulated=False`, `billing_mode="subscription"`). Executa `claude -p --safe-mode --tools ""
  --disallowedTools "*" --max-turns 1 --no-session-persistence --output-format json` sem shell,
  em diretório temporário, com ambiente por lista permitida e verificação prévia de login por
  assinatura (`auth status`: `claude.ai` + `firstParty`). Lê só o JSON final.
- Contrato: `BrainProvider.billing_mode` (`pay_as_you_go` | `subscription`); allowlist
  `SUBSCRIPTION_PROVIDERS`; `BILLING_SUBSCRIPTION`; `ProviderResponse.model`,
  `usage_equivalent_usd` e `error`.
- Gateway: assinatura não passa por Budget/Ledger (dinheiro incremental 0), uma tentativa,
  circuito e fallback local. Pay-as-you-go real segue bloqueado.
- Produção: nenhum provider injetado; Study e demais especialistas seguem no local.

Evidência real: QA isolado do provider e canário pelo Gateway completo (Sprint 1.5.2) — PASS
(DEC-049).

## Estado implementado (Sprint 1.5.3, DEC-050) — uso controlado pelo Runtime

- Flag master `JARVIS_BRAIN_CLAUDE_SUBSCRIPTION` (desligada por padrão) + modelo obrigatório
  `JARVIS_BRAIN_CLAUDE_MODEL` + limite `JARVIS_BRAIN_CLAUDE_DAILY_LIMIT` (padrão 5) + caminho
  opcional `JARVIS_BRAIN_CLAUDE_CLI`. Sem flag, modelo ou limite válidos, o Runtime não injeta o
  provider.
- `ClaudeDailyQuota`: uma geração enviada = um evento `brain_claude_generation` em
  `operational_events`; auth check não conta; checada entre circuito e geração; esgotada =
  `quota_exhausted` → local.
- Ainda nenhum caller produtivo usa `allow_cloud=True`; Claude não é rota nem fallback automático.
- `GET /diagnostics` → `brain_claude` (habilitado, motivo de configuração, modelo, limite, usadas
  hoje, restantes, último bloqueio).

## Estado implementado (Sprint 1.5.4, DEC-051) — primeiro caller produtivo

- `BrainRequest.cloud_only` (exige `allow_cloud=True`): se a cloud não responder, o Gateway devolve
  `failed`/`cloud_not_used` sem gerar no local; o chamador usa o próprio caminho local.
- Study: mensagem iniciada por `@claude` + pergunta pública independente (explicação ou resposta
  acadêmica) → `BrainRequest` estruturado com só a instrução do Study e a pergunta; resposta com
  `resultado.cerebro` e linha de origem. Todos os demais especialistas seguem com prompt opaco.
- QA real (2026-10-02): PASS, com Product Utility Gate aprovado — Claude Sonnet corrigiu um erro
  técnico da resposta local na mesma pergunta de estudo (DEC-051).
