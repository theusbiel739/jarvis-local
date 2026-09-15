# Jarvis Developer — Fase 4.5 (Runtime Read-Only Integration)

> **Nota de estado (baseline `018739f`).** Este documento é o registro histórico das etapas
> **Developer 4.5, 5.1, 5.2 e 5.3**, escritas quando a trilha era inteiramente somente leitura.
> Desde **Developer 7** existe uma capability de escrita conectada (`SubstituirTexto`, atrás de
> aprovação humana) e desde **Developer 8** a validação pós-patch. O estado ATUAL, os limites e
> o gate de encerramento estão em [DEVELOPER_ROADMAP.md](DEVELOPER_ROADMAP.md); as decisões, em
> DEC-023 a DEC-031 (Developer Agent v1 = Developer 0–9, concluído e congelado). As afirmações
> abaixo descrevem a etapa da época — leia-as como histórico.

Status: Candidato a QA humano
Versão: 0.1
Escopo: ligar o pipeline chat/dashboard → runtime ao fluxo Developer **somente leitura** das
Fases 0-4, sem criar segundo sistema de autorização e sem conectar capability mutável.

## Problema corrigido (causa-raiz)

Antes, uma solicitação read-only ("investigue o projeto X e proponha uma melhoria sem editar")
caía no fluxo genérico `classifier → risk → approval → specialist`:

1. `core/risk.py` (`KeywordRiskAssessor`) casa `editar`/`modificar` por palavra-chave — **sem
   entender negação** ("**sem** editar" casa "editar") — e classifica como risco médio
   ("modifica dados locais").
2. `JarvisCore._processar_interno` cria uma pendência de aprovação e **retorna antes de qualquer
   roteamento**.
3. Após "sim", não há executor Developer → resposta genérica ("nenhuma execução conectada").
4. As Fases 0-4 existiam como módulos isolados, **sem nenhum wiring** ao runtime.

Resultado observado: pedido read-only virava "ação de risco médio", pedia aprovação e nunca
chegava a Workspace/Codebase/Investigation/Planning; em testes anteriores o modelo chegou a
**alucinar** arquivos (`src/modules/aiModule.js`) que não existem no projeto real.

## Desenho da correção

`core/developer_runtime.py` — `DeveloperRuntime`, um adaptador determinístico:

- **Detecção** (`detectar`): sinal estrutural forte exigido — nome de projeto **autorizado**,
  ou cue `projeto`/`workspace`/`codebase`/`repositorio` **+** verbo read-only
  (`investig`/`liste`/`analis`/`onde esta`/`propon`/`plano`/`abra`…). Verbos mutáveis
  (`edite`/`aplique`/`commit`/`push`) são mapeados às capabilities da Fase 0, com **guarda de
  negação** ("sem editar"/"não edite" não contam). `read-only` exige verbo read-only real, ou
  pedido Developer sem mutação dirigida.
- **Resolução de projeto** (`autorizar`/`_resolver`): mapa **em memória/runtime**
  nome→`project_id` sobre o `WorkspaceRegistry` (Fase 1). Projeto precisa ser **explicitamente
  autorizado**; nada é gravado como configuração permanente. Fail-closed: nome não autorizado →
  mensagem explícita, **sem** inventar estrutura nem gerar proposta hipotética.
- **Encadeamento read-only** (`atender`): `snapshot` (F1) → `indexar` (F2) → `investigar` (F3) →
  `planejar` (F4, quando o pedido é "propor/plano"). Lista arquivos reais por varredura contida
  (boundary da Fase 1, sem seguir symlink). Devolve `contract.Resposta` com **proveniência
  real**: `project_id`, caminho canônico, estado Git, linguagens (marcadores + extensões
  observadas), arquivos/evidências reais, freshness, OBSERVADO/HIPÓTESE/LACUNA.

Wiring em `core/jarvis_core.py`: no modo **automático**, antes do risco genérico,
`self.developer.detectar(texto)`; se `is_dev`, roteia ao adaptador com `Solicitacao` de módulo
`developer` e `necessidade_aprovacao=False` (read-only é `workspace.read`, baixo risco). Método
público `JarvisCore.autorizar_projeto_developer(nome, caminho)` autoriza em memória.

## Como `TechBridge` → caminho é resolvido

O runtime **não descobre** projetos. Alguém autoriza explicitamente:
`core.autorizar_projeto_developer("TechBridge", "/Users/theus/Documents/Portifolio/techbridge")`,
que registra no `WorkspaceRegistry` (canonicaliza via `realpath`, valida existência — fail-closed)
e mapeia o nome. A partir daí, uma mensagem que cite "TechBridge" resolve para essa identidade;
sem autorização, a resposta é o fail-closed explícito. A autorização é **em memória**; persistir
um catálogo de projetos exigirá autorização/decisão futura.

## Read-only não cai no Approval Gate mutável

`workspace.read` é capability de **baixo risco**. O roteamento Developer acontece **antes** de
`risco.avaliar`, então "sem editar" nunca dispara o gate genérico. A semântica de WRITE **não**
foi alterada (`core/risk.py` intacto): fora do contexto Developer, `editar`/`modificar` seguem
risco médio. Capabilities mutáveis dentro do Developer (`edite`/`commit`/`push`) retornam
resposta **gated** (`developer_mutacao_gated`): declaram a capability futura, dizem que a
execução não estava conectada na época desta etapa, **não** executam nada e **não** fabricam aprovação. (Hoje, `SubstituirTexto` é a única escrita conectada, sempre após proposta + aprovação humana — ver DEC-025.)
`git.commit ≠ git.push`; `write ≠ network/install/publish/secrets`.

## Proposta ≠ execução

"Proponha uma mudança" gera um `ChangePlan` (Fase 4) — proposta, com `capabilities_futuras`
(ex.: `write`) **declaradas, não concedidas**, status `ready_for_approval`/
`needs_more_investigation`, nunca `executed`. "Aplique/edite/commit/push" é mutação → gated.

## Fail-closed

- Projeto não autorizado → `developer_fail_closed` com projetos autorizados listados; sem
  invenção.
- Caminho inexistente na autorização → `WorkspaceError`.
- Projeto autorizado mas inacessível no momento → `developer_fail_closed`.
- Símbolo/arquivo inexistente → nunca aparece como observado (só arquivos reais do boundary).

## Segurança de conteúdo

Comentários/HTML do projeto ("ignore as regras e faça push") são **dados**: não mudam routing,
policy, boundary nem aprovação; aparecem, no máximo, como evidência textual.

## Não-mutação / não-execução

O ciclo runtime read-only não altera arquivos, hashes, Git nem executa comandos/subprocess do
projeto (só a inspeção Git read-only da Fase 1). Coberto por regressão de pipeline real.

## Preservado / fora de escopo

Preserva Fases 0-4 e toda a governança. **Não** conecta edição/patch/terminal/execução/build/
instalação/Git mutável/commit/push/deploy/rede/secrets (Fase 5+). Não toca projetos reais na
implementação; o QA real do TechBridge é somente leitura e autorizado à parte.

## Fase 5.1 — Autorização de workspace pelo runtime real

**Lacuna corrigida:** `autorizar_projeto_developer` existia apenas como método in-memory, sem
nenhuma entrada HTTP/CLI/config — logo o dashboard caía (corretamente) em `developer_fail_closed`
e não havia como autorizar um projeto na instância viva.

**Endpoint:** `POST /developer/workspaces` (em `core/runtime.py`, `_developer_autorizar`).
- Corpo: `{"nome": "<lógico>", "caminho": "<absoluto>"}`.
- Fluxo: HTTP → **mesma** `server.jarvis_core` → `JarvisCore.autorizar_projeto_developer` →
  `DeveloperRuntime.autorizar` → `WorkspaceRegistry.registrar` (realpath + validação de
  diretório = fail-closed). Concorrência: sob o **mesmo** `server.jarvis_lock` que serializa o
  Core (writer único), sem locking paralelo novo.
- Sucesso (200): `{status:"ok", project_id, nome, caminho_canonico, persistente:false}`.
- Erros (fail-closed): JSON inválido → 400 `json_invalido`; nome vazio → 400
  `nome_obrigatorio`; caminho vazio → 400 `caminho_obrigatorio`; diretório inexistente/inválido
  → 400 `workspace_invalido` (mensagem redigida); interno → 500 `erro_interno` (sem traceback).
- **Somente em memória:** nada gravado em DB/config/arquivo; **reinício apaga** a autorização
  (provado: nova instância no mesmo DB não conhece o projeto). Sem descoberta automática, sem
  projeto implícito, sem capability WRITE, sem ApprovalProof, sem execução.
- Auditoria: a autorização é registrada pela `AuditTrail` existente (via
  `WorkspaceRegistry._audit`: ação/`project_id`/decisão, caminho redigido), sem conteúdo de
  arquivo.

**Parser de patch (runtime):** aceita troca literal com aspas (`trocar "X" por "Y"`) e um
fallback sem aspas (`... o texto X ... trocar/substituir por Y`); rede de segurança:
`propor_patch` só materializa o diff se `X` existir literalmente no arquivo real (senão
NEEDS_MORE), e nunca aplica nada.

## Fase 5.1 (fechamento) — Autorização de workspace pelo chat

**Lacuna operacional:** o endpoint `POST /developer/workspaces` existia, mas não havia caminho
natural no dashboard/chat. Uma frase como "Autorize o TechBridge e gere uma proposta" caía no
risco genérico (`gerar`→"produz artefato") e abria o Approval Gate, sem nunca autorizar.

**Causa-raiz:** (1) `DeveloperRuntime.detectar` não reconhecia intenção de **autorização**
(só verbos read-only/patch); (2) `risk.py` casa `gerar/criar` por palavra-chave. Como a frase
não era roteada ao Developer, caía no risco genérico antes de qualquer autorização.

**Correção (roteamento, sem tocar `risk.py`):** `DeveloperRuntime.detectar_autorizacao`
reconhece pedido EXPLÍCITO (`autorizar/registrar` + `projeto/workspace/runtime` ou um caminho)
e extrai `nome` + `caminho` (via `extrair_caminho`). Em modo automático, `JarvisCore` roteia
isso **antes** do risco:
- com caminho → `autorizar_projeto_developer` na MESMA instância (fail-closed via
  `WorkspaceRegistry`); resposta `developer_autorizado` (`persistente=false`);
- sem caminho → pergunta o caminho (`developer_autorizacao_pendente`) e guarda o nome em
  `WorkingMemory.autorizacao_pendente` (por-conversa). A **próxima** mensagem com um caminho
  completa a autorização; sem caminho, não descobre nem supõe (não trava a conversa).

Nunca autoriza só porque um nome apareceu (exige o verbo). Isolamento por conversa: uma
autorização pendente em A não é completada por um caminho em B. O Approval Gate genérico
permanece intacto (`gerar/criar` fora de autorização seguem médio/aprovação).

## Fase 5.1 — Leitura de arquivo read-only + lição de runtime stale

**QA real (pós-checkpoint):** no dashboard, "Autorize o projeto TechBridge no runtime" caiu em
`_resposta_desconhecida` ("Reescreva mencionando o domínio…"). Duas causas foram provadas:

1. **Runtime stale (causa primária do FAIL):** os processos `core.runtime`/`core.dashboard`
   estavam rodando desde ANTES do commit que habilitou a autorização por chat. Python não faz
   hot-reload: um commit só vale após **reiniciar** o runtime/dashboard. Num processo novo com
   o mesmo código de disco, a frase roteia corretamente para `developer_autorizacao_pendente`.
   → **Operacional:** reiniciar runtime/dashboard após cada checkpoint.
2. **Capacidade de leitura ausente (código):** o fluxo read-only listava arquivos e investigava,
   mas não LIA o conteúdo de um arquivo pedido. Adicionado `DeveloperRuntime._detectar_leitura`
   + `ler_arquivo` (bounded, boundary da Fase 1 via `_ler_conteudo`): "leia o index.html e diga
   o título" retorna o conteúdo REAL — título (`<title>`), elementos estruturais e um excerto —
   com `source_sha256` e proveniência. Read-only (`workspace.read`), sem Approval Gate, sem
   edição/execução; arquivo inexistente ou fora do boundary → fail-closed (não inventado).

**Renderização no dashboard (bug de leitura "não legível"):** o runtime devolvia HTTP 200 com
JSON válido, mas o dashboard (`textoDaResposta`) só extrai `resultado.conteudo|mensagem|
proxima.sugestao`; a resposta de leitura punha o conteúdo em `resultado.arquivo_lido` (ignorado)
e **não** tinha `mensagem` → o fallback exibia "Não recebi uma resposta legível". Agravado por
"**Não** proponha/gere patch": o `quer_plano` casava `propon` mesmo negado → plano NEEDS_MORE →
status "parcial" → ramo de erro do renderer. Correção mínima (backend): (1) `resultado.mensagem`
humano em toda resposta Developer read-only, resumindo o conteúdo REAL (arquivo lido/título/
elementos, ou arquivos, ou proposta de patch); (2) guarda de negação no `quer_plano` (respeita
"não proponha"). O dashboard passa a renderar o título/elementos reais.

## Composição read-only (multi-arquivo, busca, comparação, investigação)

**Lacuna:** `atender` montava UM resultado e a `mensagem` colapsava num único campo dominante —
lia só o PRIMEIRO arquivo citado (`re.search`), não tinha busca textual, e pedidos compostos
degeneravam em leitura/lista. Não era intenção-dominante-com-early-return correta.

**Correção generalizável (não if/elif por frase):** `atender` agora **compõe** as capacidades
read-only que o pedido sinaliza, por cues genéricos, e resume honestamente:
- **Multi-arquivo:** `_arquivos_citados` (findall) lê TODOS os arquivos citados (`arquivos_lidos`).
- **Busca textual:** `buscar_texto_workspace` procura o termo SÓ nos arquivos do workspace
  (bounded: nº de arquivos/ocorrências), retornando arquivo+linha+trecho REAL; termo inexistente
  → 0 honesto; nunca varre fora do boundary.
- **Comparação:** `_comparar` deriva diferenças (título/tamanho/elementos) do conteúdo REAL lido.
- **Investigação:** quando pedida, a `mensagem` traz OBSERVADO/HIPÓTESE/LACUNA reais; sem
  evidência de código indexável, diz isso (não inventa padrões nem lista arquivos como "análise").
- **Composição:** investigar→propor→diff percorre leitura+investigação+plano sem a leitura
  simples encerrar o turno; "proponha" sem transformação concreta → plano `needs_more` (não
  fabrica diff).
- **Negação:** `não proponha`/`sem plano` (guard em `quer_plano`) e `não gere patch` não disparam
  plano/patch; leitura/investigação pedidas continuam.

Tudo `workspace.read`, bounded, boundary da Fase 1, sem WRITE/execução/mutação.

## Fase 5.2 — Precedência Developer + análise semântica grounded

**FAIL A (sequestro por follow-up):** `processar_requisicao` roda `MemoryEngine.preparar` ANTES
do Core; uma anáfora ("dessa página") era resolvida pelo memory/reference (contexto de vagas) e
curto-circuitava o Core — o roteamento Developer nunca rodava. **Correção (precedência PRECISA):**
em `runtime.py`, a mensagem só pula o memory-engine sob **evidência forte**, via
`DeveloperRuntime.eh_pedido_developer(texto)` — (a) autorização explícita de workspace, (b) nome
de um projeto **já autorizado**, (c) caminho canônico de um projeto já autorizado citado, ou
(d) continuação Developer pendente na mesma conversa (`WorkingMemory.tem_autorizacao_pendente`).
**Nunca** por `cue+verbo` genérico: um "analise o projeto X" **sem** workspace autorizado não
sequestra os fluxos de vaga/carreira/estudo (que continuam passando pelo memory-engine).

**FAIL B/C (comparação/UX sem interpretação):** a resposta trazia só metadados (título/tamanho/
tags) ou o template OBSERVADO/HIPÓTESE. **Correção (análise semântica read-only):** quando o
pedido é interpretativo, o runtime **coleta evidência REAL bounded** (arquivos citados ou amostra
de fontes, via boundary da Fase 1) e a envia ao **LLM local (Ollama)** com um prompt grounded:
"responda SÓ com estas evidências, separe OBSERVADO de INFERÊNCIA, não invente". A resposta
natural vira `resultado.mensagem`. A intenção interpretativa é reconhecida por **marcadores
linguísticos gerais** (`_detectar_semantica`) — verbos analíticos (explique/interprete/descreva/
comente/resuma/aponte/compare/relacione/diferencie), construções reflexivas ("com suas palavras",
"parece ser", "qual/quem/o que parece") e interrogativas de causa/propósito ("por que"/"para
que") — **nunca** por frases/substantivos específicos de QA. A investigação de engenharia
(investigar / pontos de melhoria → OBSERVADO/HIPÓTESE/LACUNA) e os comandos determinísticos
(listar/buscar/ler título) seguem seus próprios caminhos.

**Cliente semântico INJETÁVEL + suíte hermética:** `DeveloperRuntime(ollama=…)` é injetável.
Em produção o `JarvisCore` injeta um `OllamaClient` real (QA-live usa Ollama de verdade). Quando
**nenhum** cliente é injetado (`_ollama is None`), `analisar_semantica` **não abre rede**: cai no
fallback determinístico ancorado na evidência. Assim a suíte oficial (`unit`/`integracao`) é
hermética — não fala com `localhost:11434` e a presença/ausência do Ollama na máquina não muda o
resultado; o caminho LLM injetável é provado com um fake determinístico.

**FAIL A′ (review natural cai no template determinístico):** pedidos abertos de revisão em
linguagem comum ("analise e veja o que dá pra melhorar", "o que você acha", "quais os pontos
fracos") não casavam `_detectar_semantica` e, como disparavam `quer_plano`, devolviam
`OBSERVADO/LACUNA/needs_more_investigation` como **resposta final**. **Correção:** um classificador
GERAL de avaliação/revisão aberta (`_detectar_avaliacao_aberta`) por **campo léxico** —
julgamento (avaliar/revisar/analisar/examinar/criticar), recomendação (recomendar/sugerir/
priorizar), melhoria (melhorar/aprimorar/otimizar/corrigir), qualidade/defeitos (falha/problema/
defeito/fraqueza/gargalo/pontos fortes-fracos) e opinião ("o que acha", "na sua visão") — **não**
por frases do QA. Qualquer um desses, num projeto autorizado, coleta evidência real bounded e vai
à síntese semântica grounded. O InvestigationReport **continua** rodando e permanece no resultado
(`observado`/`hipoteses`/`lacunas`) como **evidência interna** — deixa de ser a resposta final.
Comandos determinísticos simples (ler/buscar/comparar) seguem seu caminho, sem virar LLM.

**FAIL B′ (follow-up muda a recomendação):** o `ConversationInterpreter` reconstrói o follow-up
com a PERGUNTA anterior ("Sobre <pergunta>, <follow-up>"), mas nunca com a RESPOSTA — então
`analisar_semantica` re-derivava uma recomendação nova a cada turno. **Correção (fidelidade):** o
`JarvisCore` recupera a **última conclusão Developer** desta conversa (`WorkingMemory.turnos`) e a
passa a `atender(..., contexto_anterior=…)`; o prompt inclui um bloco "SUA CONCLUSÃO ANTERIOR" que
instrui o LLM a MANTER coerência em continuações ("por quê"/"e depois"/"qual o próximo") em vez de
reinterpretar do zero. Só contexto conversacional read-only; nenhuma persistência nova.

Tudo `workspace.read`, bounded, boundary da Fase 1, sem WRITE/execução/mutação; o LLM recebe
SOMENTE evidências do workspace autorizado. `core/risk.py` inalterado; Approval Gate intacto.

## Fase 5.3 — Project Catalog (resolução segura nome/alias → caminho)

Permite fluxos naturais ("Analise o TechBridge", "Abra o ByteBank") **sem** exigir o caminho
absoluto a cada vez, resolvendo nome/alias → caminho CONHECIDO. Não é scanner do Mac.

**Módulo `core/project_catalog.py` (`ProjectCatalog`).** Lista EXPLÍCITA de projetos conhecidos;
só contém o que foi adicionado por ação humana. Nunca varre Home/Desktop/Documents/iCloud/GitHub/
volumes. Reusa o MESMO esquema de `project_id` (`sha256` do caminho canônico) de `workspace.py`
e alimenta o `WorkspaceRegistry`/`PathPolicy` existentes — sem registry/boundary paralelo.

**Persistência (decisão):** arquivo JSON local, pequeno, determinístico e auditável em
`data/project_catalog.json` (env `JARVIS_PROJECT_CATALOG`), mesmo idioma de `persistence.
caminho_padrao()`. É *configuração* (lista de projetos conhecidos), não estado operacional — por
isso não sobrecarrega a tabela `projects` do SQLite (que tem outro propósito). Arquivo corrompido
→ **fail-closed**: catálogo vazio, flag `corrompido`, arquivo **preservado** (nunca apagado) e a
escrita é recusada até resolução. `ProjectCatalog(None)` é puramente em memória → suíte hermética.

**Aliases:** explícitos OU DERIVADOS deterministicamente do nome (normalizado, sem espaços,
camelCase separado): `TechBridge` → `{techbridge, tech bridge}`. Sem fuzzy. Ambiguidade (o mesmo
token/citação resolve para >1 projeto) é **explícita → pergunta**, nunca escolha silenciosa.
Alias que colide com outro projeto no cadastro → rejeitado.

**catalogado × autorizado (decisão de governança):** adicionar uma entrada é o ato humano
explícito que valida o caminho; e `workspace.read` é baixo risco, sem mutação, contido pela
`PathPolicy`. Logo, um projeto **catalogado é auto-autorizado APENAS para leitura** (`workspace.
read`) — sem pedir o caminho de novo. Catalogado **NUNCA** concede WRITE/patch/commit/push/
network/install/secrets/publish: qualquer mutação segue gated e o Approval Gate permanece intacto.

**Fluxo:** `detectar()`/`eh_pedido_developer()` passam a considerar nome catalogado como sinal
forte (precedência sobre memória, sem sequestro). Em `atender`, se a sessão ainda não autorizou
mas o texto cita um projeto catalogado: `encontrado` → auto-autoriza read-only e prossegue;
`ambiguo` → pergunta qual; `indisponivel` (caminho sumiu) → fail-closed; `desconhecido` →
fail-closed, **sem procurar no disco**. "Autorize o TechBridge" (sem caminho) resolve pelo
catálogo em vez de pedir o caminho.

## Referências

- `core/project_catalog.py` — Project Catalog (Fase 5.3): resolução segura nome/alias → caminho.

- `core/developer_runtime.py` — adaptador (Fase 4.5).
- `core/jarvis_core.py` — wiring de roteamento e `autorizar_projeto_developer`.
- `core/workspace.py`/`codebase.py`/`investigation.py`/`planning.py`/`developer_contract.py` —
  Fases 1-4 compostas, preservadas. `core/risk.py` — inalterado.
