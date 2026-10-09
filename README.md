# Jarvis Local

Assistente pessoal modular, prioritariamente local, com roteamento de intenções, memória de trabalho, aprovação humana e integração opcional com modelos executados pelo Ollama.

O projeto separa três responsabilidades:

- o **Jarvis Core** interpreta, classifica e coordena solicitações;
- a **MKB** fornece somente o contexto pessoal autorizado;
- o **n8n** executa automações controladas fora do Core.

O objetivo é apoiar estudos, pesquisa, carreira e leitura de documentos sem executar ações sensíveis silenciosamente ou transformar inferências em fatos pessoais.

## Estado atual

O repositório contém uma implementação local funcional do Core e sua documentação arquitetural.

Principais capacidades:

- interface de linha de comando interativa e execução de pedidos únicos;
- classificação de intenção, avaliação de risco e roteamento por módulo;
- aprovação humana vinculada à solicitação para ações sensíveis;
- memória de trabalho limitada à sessão e histórico operacional;
- acesso governado a arquivos Markdown da MKB;
- leitura local de Markdown, TXT, DOCX e PDF com texto extraível;
- pesquisa web e integração opcional com Ollama;
- especialistas de estudo, pesquisa e carreira em evolução;
- respostas estruturadas com fontes, lacunas e próxima ação sugerida.

O Core não executa candidaturas, publicações ou outras ações externas. Os workflows n8n e a base pessoal de conhecimento permanecem fora deste repositório.

## Arquitetura

```mermaid
flowchart LR
    U["Usuário"] --> G["Chat Gateway (CLI)"]
    G --> C["Jarvis Core"]
    C <--> K["MKB e memória autorizada"]
    C --> M["Módulos especialistas"]
    C --> A["Aprovação humana"]
    A --> N["n8n"]
    N --> C
```

A descrição completa está em [00_CONTEXT/ARCHITECTURE.md](00_CONTEXT/ARCHITECTURE.md). As decisões arquiteturais ficam registradas em [00_CONTEXT/DECISIONS.md](00_CONTEXT/DECISIONS.md).

## Requisitos

- Python 3.10 ou superior;
- `pypdf` para leitura de PDFs e execução integral dos testes;
- `defusedxml` ([`requirements-security.txt`](requirements-security.txt), instalado à parte e com hash conferido) — o parser XML seguro de DOCX/XLSX; sem ele, DOCX e XLSX são recusados (não há fallback);
- Ollama opcional para tarefas que utilizam um modelo local.

Nenhum serviço pago é obrigatório.

## Como executar

Clone o repositório, entre na pasta e crie um ambiente virtual:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install pypdf
python3 -m pip install --require-hashes -r requirements-security.txt
```

Inicie a interface interativa:

```bash
python3 -m core.cli
```

Outras opções:

```bash
python3 -m core.cli "monte um plano de estudos de Python"
python3 -m core.cli --json "explique o que é SQL"
python3 -m core.cli --demo
python3 -m core.cli --demo-aprovacao
```

Quando o Ollama não está disponível, o Core mantém respostas estruturadas e informa a limitação sem interromper o fluxo.

## Runtime local (HTTP)

Além da CLI, o Core pode ser usado por outros sistemas locais (n8n, scripts, testes) através de um runtime HTTP mínimo, em biblioteca padrão, que faz apenas o transporte: recebe JSON, encaminha ao `JarvisCore` e devolve a resposta estruturada. O Approval Gate e toda a validação factual permanecem intactos.

Inicie o serviço (bind apenas em `127.0.0.1`):

```bash
python3 -m core.runtime            # http://127.0.0.1:8765
python3 -m core.runtime --port 9000
```

Endpoints:

- `GET /health` — verificação de saúde;
- `POST /process` — processa uma solicitação.

Entrada do `POST /process` (apenas `texto` é obrigatório; `request_id` é gerado se ausente, `origem` assume `api` e `metadados` é opcional):

```json
{ "request_id": "opcional", "texto": "pedido do usuário", "origem": "cli|n8n|api|teste", "metadados": {} }
```

Saída (envelope de runtime em torno do contrato do Core, sem alterá-lo):

```json
{
  "request_id": "req-...",
  "status": "sucesso|parcial|erro|pendente_aprovacao",
  "solicitacao": { "...": "contrato do Core" },
  "resposta": { "...": "contrato do Core" },
  "runtime": { "versao": "6.1", "duracao_ms": 0, "origem": "api" }
}
```

Exemplos com `curl`:

```bash
curl -s http://127.0.0.1:8765/health
# {"status":"ok","service":"jarvis-local"}

curl -s -X POST http://127.0.0.1:8765/process \
  -H 'Content-Type: application/json' \
  -d '{"texto":"monte um plano de estudos de Python","origem":"teste"}'
```

Erros de contrato (JSON inválido, `texto` ausente, corpo acima do limite) retornam um erro estruturado e nunca expõem stack trace. O runtime não abre porta em rede pública, não usa HTTPS e não possui autenticação nesta fase — é destinado a uso estritamente local.

### Persistência operacional (SQLite)

O runtime persiste automaticamente o estado operacional em um banco SQLite local (somente `sqlite3` da biblioteca padrão), para que solicitações, respostas, histórico operacional e aprovações pendentes sobrevivam a um reinício. Documentos, PDFs, CandidateFacts completos, prompts e credenciais **não** são persistidos.

Caminho do banco: `data/jarvis_operational.db` por padrão, sobrescrito por `JARVIS_DB_PATH` ou pela opção `--db`:

```bash
JARVIS_DB_PATH=/tmp/jarvis_qa.db \
JARVIS_ATTACHMENTS_DIR=/tmp/jarvis_qa_attachments \
python3 -m core.runtime

JARVIS_ATTACHMENTS_DIR=/tmp/jarvis_qa_attachments \
python3 -m core.runtime --db /tmp/jarvis_qa.db
```

Bancos customizados exigem uma raiz de attachments explicitamente associada. Não reutilize a mesma raiz de attachments entre bancos diferentes.

O arquivo do banco (e seus auxiliares WAL/SHM) está no `.gitignore` e nunca deve ser versionado.

Endpoints de consulta (somente `127.0.0.1`, para QA e uso operacional básico):

- `GET /executions` — lista resumida das execuções persistidas;
- `GET /executions/{request_id}` — execução completa (solicitação + resposta);
- `GET /history` — eventos operacionais persistidos;
- `GET /study/plans?conversation_id=` — planos de estudo de uma conversa (Sprint 9.3, só-leitura);
- `GET /study/plans/{plan_id}` — um plano de estudo completo (só-leitura);
- `GET /memory?conversation_id=` — visão agregada das memórias (Sprint 9.4, só-leitura): `{conversation, study, profile, projects, preferences}`.

Testar a persistência com reinício:

```bash
JARVIS_DB_PATH=/tmp/jarvis_qa.db \
JARVIS_ATTACHMENTS_DIR=/tmp/jarvis_qa_attachments \
python3 -m core.runtime &                                           # sobe o runtime
curl -s -X POST http://127.0.0.1:8765/process -H 'Content-Type: application/json' \
  -d '{"texto":"envie minha candidatura para esta vaga","origem":"cli"}'   # -> pendente_aprovacao
curl -s http://127.0.0.1:8765/executions                            # execução gravada
kill %1                                                             # encerra o runtime
JARVIS_DB_PATH=/tmp/jarvis_qa.db \
JARVIS_ATTACHMENTS_DIR=/tmp/jarvis_qa_attachments \
python3 -m core.runtime &                                           # reinicia no mesmo banco
curl -s -X POST http://127.0.0.1:8765/process -H 'Content-Type: application/json' \
  -d '{"texto":"nao","origem":"cli"}'                              # resolve a aprovação restaurada
```

Se houver mais de uma aprovação pendente, o runtime restaura de forma determinística a **mais recente**. Falhas do banco retornam erro estruturado (`persistencia_falhou`) sem gravação parcial e sem expor stack trace.

## Dashboard web (MVP)

Interface web mínima para conversar com o Jarvis sem terminal/curl/JSON. É uma tela única (HTML/CSS/JS puro, tema escuro) servida por um pequeno servidor local que faz *proxy* das chamadas do navegador para o Runtime — assim o navegador usa uma única origem (sem CORS) e a interface consome **exclusivamente** o Runtime via `POST /process`. Não altera o Runtime nem o Core.

**Abrir com um duplo-clique — Jarvis.app (Sprint 9.6, macOS).** A experiência oficial é
o **Jarvis.app**: um app de **menu bar** que só *controla* o RuntimeManager headless
(Sprint 9.5) — não reimplementa nada. Duplo-clique → sobe Runtime + Dashboard → health
OK → o Dashboard abre no navegador. Sem terminal, sem comandos, sem Tkinter.

**Build reproduzível (Sprint 9.7).** Um único comando roda testes → limpa → build →
valida o bundle (no macOS, da raiz do projeto, com o venv do app ativo):

```bash
python3 -m pip install rumps py2app          # dependências só do app (macOS), uma vez
python3 app/build.py all                     # test + clean + build + validate
python3 app/build.py install                 # copia dist/Jarvis.app → /Applications (ditto)
open /Applications/Jarvis.app                # ou abra pelo Finder
```

Etapas avulsas: `python3 app/build.py test|clean|build|validate|install`. A validação
(`app/validar_bundle.py`) confere os essenciais do bundle (o `Contents/MacOS/python`, o
`Info.plist` com `LSUIElement`, o pacote `core`, a extensão nativa `_sqlite3` e a
`libsqlite3.dylib`). **Os dados do usuário ficam FORA do bundle** em
`~/Library/Application Support/Jarvis` (SQLite, PID/lock e `app_logs/`) — por isso copiar
o `.app` para `/Applications` não perde nada.

O menu bar (ícone "J") tem: **Abrir Dashboard**, **Reiniciar Jarvis**, **Parar Jarvis**,
**Status**, **Iniciar com o Mac** e **Sair**. Se o Jarvis já estiver rodando ao abrir, ele
**não sobe outro** — só abre o Dashboard e avisa "Jarvis já está em execução". Ao
**Sair/Parar**, encerra **somente** os processos que o próprio manager iniciou (prova de
posse da Sprint 9.5 — nunca mata processo externo). **Iniciar com o Mac** liga/desliga um
LaunchAgent (`~/Library/LaunchAgents/com.jarvislocal.app.plist`) com **efeito imediato**
(via `launchctl`); o item mostra um ✓ quando ativo. O ícone é um placeholder trocável
(`app/resources/`; ou aponte `JARVIS_APP_ICON`).

Modo desenvolvimento / scripts (o **RuntimeManager headless permanece idêntico**):

```bash
python3 -m core.runtime_manager --headless start|stop|status   # sem janela
python3 -m app.jarvis_app                                       # menu bar em dev (requer rumps)
python3 start_jarvis.py                                         # janela Tkinter — só p/ desenvolvimento
```

> A janela **Tkinter** (Sprint 9.5.x) deixou de ser a interface oficial; permanece apenas
> como ferramenta de desenvolvimento/diagnóstico (`--ui-debug`). Ao ficar **Online**, o
> Dashboard abre automaticamente (desligue com `JARVIS_AUTO_OPEN_BROWSER=0`). O manager
> avisa se a porta 8765/3000 já estiver ocupada por outro processo. Variáveis opcionais:
> `JARVIS_RUNTIME_PORT`, `JARVIS_DASHBOARD_PORT`, `JARVIS_DASHBOARD_URL`,
> `JARVIS_AUTO_OPEN_BROWSER` (reaproveita `JARVIS_DB_PATH`, `JARVIS_UPLOADS_DIR`,
> `OLLAMA_*`, `JARVIS_RUNTIME_URL`).

**Troubleshooting.** Se ao iniciar aparecer "Falha ao iniciar", o traceback completo do
subprocesso fica em `~/Library/Application Support/Jarvis/app_logs/servico_runtime.log`
(e `servico_dashboard.log`); o log geral do app é `jarvis_app.log` na mesma pasta. Porta
8765/3000 ocupada por outro processo → o app avisa (não mata processo externo). Para
resetar os dados locais, feche o app e apague `~/Library/Application Support/Jarvis`.

**QA do Jarvis.app instalado (Sprint 9.7).** Roteiro manual no Mac depois de
`app/build.py install`: abrir por **/Applications no Finder** (sem Terminal) → ícone "J"
no menu bar → **Runtime online** e **Dashboard online** (127.0.0.1:3000) → **Status** = 🟢
online → **Abrir Dashboard** abre o navegador → **Parar** libera 8765/3000 → **Reiniciar**
volta a Online → **Sair** encerra só os processos próprios → **abrir de novo** funciona →
**persistência** (uma conversa criada continua lá após reabrir) → **Iniciar com o Mac**:
ativar (✓), reiniciar/relogar o Mac e conferir que o app sobe sozinho; desativar remove o
início automático.

**Limitações (9.7):** o `.app` só é **construído/rodado no macOS** (rumps/pyobjc/py2app
não existem em Linux) — por isso os testes cobrem a *camada* do app (lógica, menu,
LaunchAgent, build, validação do bundle, logs) com fakes, e o build + QA visual do menu
bar são **manuais no Mac**. O ícone é provisório. Fora do escopo desta sprint: DMG, auto
-update, assinatura Developer ID, notarização e App Store.

Alternativa manual (dois serviços; o Runtime precisa estar rodando):

```bash
python3 -m core.runtime &                                   # Runtime em 127.0.0.1:8765
python3 -m core.dashboard                                   # Dashboard em 127.0.0.1:3000
# opcional: python3 -m core.dashboard --port 3000 --runtime http://127.0.0.1:8765
```

Abra **http://127.0.0.1:3000** no navegador e converse. O cabeçalho mostra o estado do Jarvis local (🟢 Jarvis local ativo ou 🔴 Offline), a versão e a persistência (via `GET /health`). Escreva no campo de texto e pressione **Enter** para enviar (**Shift+Enter** quebra linha). Cada mensagem vira `POST /process` com `origem: "dashboard"`.

Quando uma resposta vem com `status = pendente_aprovacao`, aparece um card **⚠ Aprovação necessária** com os botões **Aprovar** e **Recusar**, que enviam `sim`/`não` pelo mesmo `POST /process` — o Approval Gate do Core é preservado.

A barra lateral tem uma aba **Conversas** (padrão, estilo ChatGPT): o botão **+ Nova conversa** cria uma conversa e a seleciona; a lista mostra as conversas (mais recente no topo, ativa destacada) e clicar reabre **todas** as mensagens anteriores. Cada mensagem enviada pertence à conversa aberta e é persistida; a conversa é nomeada automaticamente pela primeira mensagem. As conversas sobrevivem a reinício do Runtime e do Dashboard. O Runtime ganhou endpoints aditivos `GET /conversations`, `POST /conversations` e `GET /conversations/{id}`, e o `POST /process` aceita um campo opcional `conversation_id` (sem ele, o comportamento é o de antes).

Quando a conversa tem um **plano de estudos** (Sprint 9.3), um painel só-leitura aparece no topo dela com o tema, o status, o progresso percentual, as etapas concluídas/total, a lista de etapas (com indicador visual) e a próxima etapa recomendada. O plano é criado ao pedir "monte um plano de estudos de X" e o acompanhamento é por **linguagem natural** no próprio chat ("concluí a etapa 1", "qual é meu progresso?", "o que falta estudar?", "continue o plano") — não há botão de edição nesta fase. O painel lê os endpoints só-leitura `GET /study/plans?conversation_id=` e `GET /study/plans/{plan_id}`, atualiza após cada mensagem e reaparece após reinício.

A mesma barra lateral também tem a aba **Histórico**, que lista as execuções persistidas (via `GET /executions`), mostrando o texto da solicitação, a hora e um indicador de status (🟢 sucesso, 🟠 aprovação pendente, 🔴 erro). Clicar em um item abre aquela execução (via `GET /executions/{request_id}`) na área de conversa, só para leitura: uma aprovação pendente aparece como "🟠 Aprovação pendente. Decida no card da conversa de origem.", sem botões. A lista se atualiza sozinha a cada nova mensagem. O dashboard consome apenas endpoints já existentes — nenhuma API nova.

### Fluxo de candidatura no dashboard (Sprint 8)

A barra lateral tem três abas — **Histórico**, **Biblioteca** e **Aprovações** — e a área principal alterna entre **Conversa** e **Candidatura**. Na aba Candidatura você conduz quase todo o fluxo sem terminal:

1. **Carregar documentos** — botões *Currículo* e *Vaga* aceitam PDF, DOCX, TXT ou Markdown. O arquivo é gravado em `data/uploads/<slot>/` (nunca no banco) e pode ser substituído. Opcionalmente, cole a descrição da vaga como texto.
2. **Analisar candidatura** — o dashboard chama o pipeline existente via `POST /process` e mostra **compatibilidade (%)**, **tecnologias encontradas/ausentes**, **pontos fortes/fracos** e **recomendações**. A análise roda em contexto próprio, independente da conversa aberta: não herda o modo, não grava mensagem nem muda o título da conversa e nunca lê ou decide aprovação pendente (o pedido vai sem `conversation_id`, com `metadados.fluxo = "assisted_application"` — DEC-075).
3. **Ver rascunho da candidatura** — revela o **currículo adaptado**, a **mensagem de apresentação** e as **perguntas previstas** do mesmo pacote, com o aviso "⚠ RASCUNHO — revise antes de usar. O Jarvis não envia candidaturas: o envio é feito por você fora do Jarvis."; a edição do texto é temporária ("Alterações não são salvas.").
4. **Sem envio** — não há botão de envio: o Jarvis não envia candidaturas, e o envio é feito por você fora do Jarvis (DEC-069).

A **Biblioteca** lista os currículos e vagas carregados (de `GET /uploads`) e as candidaturas persistidas (de `GET /executions`); clicar reutiliza ou reabre o item. A fila **Aprovações** é somente leitura e reflete o estado real do SQLite (pendentes, decisões registradas e recusas registradas); a decisão é só no card da conversa de origem, e aprovar apenas registra a decisão — nada é executado nesta versão. O upload usa uma rota local do dashboard (`POST /upload`); o Runtime e o Core não ganharam nenhuma API nova. A **geração de texto** da candidatura depende do Ollama local (passo de homologação); upload, leitura, análise determinística, persistência e fila funcionam sem IA.

Suba os dois serviços como acima; para escolher o diretório de uploads use `--uploads` ou a variável **`JARVIS_UPLOADS_DIR`** (nome oficial, no plural). O nome antigo no singular `JARVIS_UPLOAD_DIR` ainda é aceito por compatibilidade; a precedência é: `--uploads` > `JARVIS_UPLOADS_DIR` > `JARVIS_UPLOAD_DIR` > `data/uploads` (padrão).

## Testes

```bash
python3 -m unittest discover -s core/tests -v
```

A suíte cobre contratos, roteamento, aprovação humana, memória, leitura de documentos, pesquisa, integração local e cenários de falha.

## Estrutura

```text
Jarvis/
├── core/                 # Core, CLI, integrações locais e testes automatizados
├── app/                  # Jarvis.app (Sprint 9.6): launcher de menu bar do RuntimeManager
├── 00_CONTEXT/           # Missão, princípios, arquitetura, decisões e roadmap
├── 01_DOCUMENTATION/     # Contratos e documentação transversal
├── 02_MKB/               # Limites da integração com a base pessoal
├── 03_N8N/               # Limites e futuros artefatos de automação
├── 04_MODULES/           # Especificações dos módulos
├── 05_PROMPTS/           # Prompts versionados
├── 06_TESTS/             # Estratégia e critérios de teste
├── CONTRIBUTING.md
├── LICENSE
└── README.md
```

## Privacidade e segurança

- credenciais, arquivos `.env`, chaves, bancos locais e dados privados são ignorados pelo Git;
- a MKB real e os workflows locais não são incluídos;
- ações externas exigem aprovação humana;
- fixtures de teste usam somente dados sintéticos ou anonimizados;
- segredos não devem ser adicionados ao código, aos prompts ou à documentação.

## Roadmap

O desenvolvimento é incremental:

1. fundação arquitetural;
2. conversação e Core;
3. conhecimento e documentos;
4. especialistas;
5. evolução, observabilidade e novas interfaces.

Consulte [00_CONTEXT/ROADMAP.md](00_CONTEXT/ROADMAP.md) para o escopo e os critérios de conclusão de cada fase.

## Contribuição

Antes de propor mudanças, leia [CONTRIBUTING.md](CONTRIBUTING.md). Alterações devem preservar a operação local, a aprovação humana e a separação entre decisão e execução.

## Licença

Distribuído sob a [Licença MIT](LICENSE).
