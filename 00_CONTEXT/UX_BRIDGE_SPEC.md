# JARVIS — UX Bridge: especificação canônica (Dashboard v2 / Personal AI OS)

**Decisões:** [DEC-065](DECISIONS.md) (especificação), [DEC-066](DECISIONS.md) (arquitetura do
Dashboard v2), [DEC-067](DECISIONS.md) (Chat Attachments v1), [DEC-068](DECISIONS.md) (M1A — Local
Web + File Boundary Security), [DEC-069](DECISIONS.md) (M1B — verdade da interface atual),
[DEC-070](DECISIONS.md) (M3 — Meu Dia), [DEC-071](DECISIONS.md) (M4 — Integrações e Sistema),
[DEC-072](DECISIONS.md) (M5 — Conversa, Estudos, Carreira e Memória), [DEC-075](DECISIONS.md)
(M1B — Candidatura em contexto isolado), [DEC-076](DECISIONS.md) (M1C — HTTP, limites e erros
públicos dos anexos), [DEC-077](DECISIONS.md) (M1C — anexos no `/process`, extração local e
retenção), [DEC-078](DECISIONS.md) (M1C — conversas com histórico derivado de anexos),
[DEC-079](DECISIONS.md) (M1C — composer, seleção, reuso e estado local protegido) e
[DEC-083](DECISIONS.md) (M2 — Dashboard v2 Foundation) ·
**Estado:** G2 PASS em 06/10/2026
([DEC-073](DECISIONS.md)) — UX Bridge em implementação; **M1A PASS em 07/10/2026**
(`main @ 914d89f`); **M1B PASS em 09/10/2026** (`main @ 078e002`); **M1C PASS em 11/10/2026**
(`main @ c1871e0`); M1D (DEC-080) e DEC-082 encerradas — baseline declarado pelo dono em
19/10/2026 (`main @ 96ecbeb`), registro formal do PASS pendente; próxima etapa: M2 — Dashboard v2
Foundation (DEC-083) · **Baseline inspecionado:**
`main @ b601e14` (DEC-065), `main @ 71e8f20` (DEC-066), `main @ f55d428` (DEC-067),
`main @ 97eff07` (DEC-068), `main @ 7549b97` (DEC-069), `main @ 22fa31e` (DEC-070),
`main @ 2c4782a` (DEC-071), `main @ 5fb12b1` (DEC-072), `main @ 5cd07dc` (DEC-075) e
`main @ 96ecbeb` (DEC-083) · Fonte de
prioridade:
[ROADMAP_CANONICO.md](ROADMAP_CANONICO.md) (UX Bridge) · Aparência, tokens e acessibilidade:
[DESIGN_BIBLE.md](DESIGN_BIBLE.md).

A UX Bridge é uma trilha entre a Sprint 2 e a Sprint 3, não uma sprint: não cria capability, dado
novo nem autoridade; muda a superfície de uso, do dashboard técnico atual para uma central pessoal
diária. Única exceção, decidida à parte: Chat Attachments v1 (M1C, DEC-067).

**Regra central:** a UI nunca apresenta como disponível uma capability que o runtime não possui
ou para a qual não tem autoridade. Toda ação visível aponta para uma linha da matriz da seção 3;
o que não está nela aparece como "Em breve", sem ação, ou fica fora.

## 1. Estado da fase

O G1 (Product Utility Gate da Sprint 2) terminou com **G2 PASS em 06/10/2026** (DEC-073). A fase
só de design e documentação acabou: a UX Bridge está liberada para implementação, na ordem da
seção 10, começando pela **M1A**. Cada fase é um checkpoint próprio com testes, rebuild e QA real.
A **M1A** (Local Web + File Boundary Security, DEC-068) terminou com **PASS em 07/10/2026**, após
build, ship e QA real no `/Applications/Jarvis.app` (baseline de código `main @ 914d89f`). A
**M1B — Truthfulness** (verdade da interface atual, DEC-069) terminou com **PASS em 09/10/2026**,
também após build, ship e QA real no `/Applications/Jarvis.app` (baseline de código
`main @ 078e002`); inclui a DEC-075 (Candidatura em contexto isolado), implementada na M1B.4 e
validada no QA real da M1B.5. A **M1C — Chat Attachments v1** (DEC-067, com os contratos das
DEC-076 a DEC-079) terminou com **PASS em 11/10/2026**, após build, instalação e QA real no
`/Applications/Jarvis.app` (baseline de código `main @ c1871e0`; banco operacional migrado para o
schema v12). A **M1D — OpenAI General via Codex CLI** (DEC-080: `@openai`, cérebro e modelo) e a
DEC-082 (disponibilidade persistente do OpenAI) estão encerradas, conforme o baseline declarado
pelo dono em 19/10/2026 (`main @ 96ecbeb`); o registro formal do PASS fica pendente. A próxima
etapa é a **M2 — Dashboard v2 Foundation**, com contrato na [DEC-083](DECISIONS.md): v2 em `/v2/`
durante a M2 e a M3, e a raiz `/` só vira v2 depois do PASS do gate da M3.

**Risco aceito durante o gate (DEC-068):** os P1 da seção 2.4 são reais, mas sem P0 nem evidência
de exploração. A restrição de não haver código da M1A, rebuild nem mudança no candidato em uso
valeu até o G2 PASS; os P1 de segurança da seção 2.4 foram corrigidos na M1A (PASS em
07/10/2026), e o Jarvis continua só em loopback.

## 2. Inventário da UI atual

Três superfícies, todas locais (`127.0.0.1`). Inventário do G1, atualizado no fechamento da M1B
(09/10/2026), no da M1C (11/10/2026) e na M2.1 (19/10/2026, DEC-083) nos pontos que mudaram.

### 2.1 Dashboard principal (`:3000`)

Página única com HTML/CSS/JS dentro de `core/dashboard.py` (sprints legadas 7.1–8, 9.x e 11). O
servidor só faz proxy do Runtime (`:8765`); nenhuma regra de negócio vive nele.

| Área | Conteúdo | Contrato usado |
|---|---|---|
| Cabeçalho | "Jarvis Local", "🟢 Jarvis local ativo" ou "🔴 Offline" (M1B), versão, persistência | `GET /health` |
| Sidebar — Conversas | criar, abrir, excluir; não há renomear (o `PATCH` só altera o modo e o título é a primeira mensagem — corrigido na DEC-072) | `/conversations` (GET/POST/PATCH/DELETE) |
| Sidebar — Histórico | execuções persistidas; reabrir é só leitura, sem card de aprovação (M1B) | `GET /executions` |
| Sidebar — Biblioteca | currículos, vagas, candidaturas | `GET /uploads`, `GET /executions` |
| Sidebar — Aprovações | fila de pendentes, decisões registradas e recusas registradas, somente leitura ("Decida no card da conversa de origem." — M1B) | `GET /executions` (`approval_status`) |
| 💬 Conversa | seletor de modo (Automático, Pesquisa, Estudos, Vagas & Carreira, Documentos; "Geral" só em conversas antigas, desabilitado — M1B); ☀️ Gerar briefing (manual, card efêmero); card Aprovar/Recusar (decisão; desfecho só pela resposta do Core — M1B); indicador "🔒 Local" quando a conversa tem histórico derivado de anexos (M1C) | `POST /process`, `POST /briefing/run`, `GET /conversations/{id}` (`privacy_state`) |
| 📋 Candidatura | upload de CV/vaga, colar vaga, Analisar, Ver rascunho da candidatura, editar texto temporariamente, preview A4; sem envio (M1B); análise em contexto próprio, sem a conversa aberta (DEC-075) | `POST /upload`, `POST /process` (sem `conversation_id`, com `metadados.fluxo = "assisted_application"`) |
| 🕸 Grafo | vizinhos por ID de entidade, só leitura | `GET /graph/*` |
| Rodapé | entrada de texto (Enter envia, Shift+Enter quebra linha); "📎 Anexar arquivo" e prateleira de anexos da conversa, com seleção para a próxima mensagem — ativo em Automático, Estudos e Documentos (M1C); cérebro da próxima mensagem `Automático \| Local \| OpenAI`, com modelo e raciocínio do OpenAI declarados pelo backend, estado e limite diário só depois de escolher OpenAI (M1D.5); respostas em Markdown seguro com rodapé do cérebro usado (M1D.5) | `POST /process` (com `attachment_ids` quando há seleção e `openai` quando há escolha de modelo), `/conversations/{id}/attachments` (GET/POST/DELETE), `GET /diagnostics` (`brain_openai`) |

### 2.2 Painel "🛰️ Operações" (overlay, sprint legada 11)

Aberto por botão flutuante, com navegação própria:

| Tela | Conteúdo | Contrato usado |
|---|---|---|
| Home | online/degradado, persistência, schema, aprovações pendentes, tarefas ativas, falhas recentes, especialistas conectados (só `conectado=true` — M1B) | `GET /status`, `GET /agents` |
| Tasks | board do Supervisor; Pausar, Cancelar, Pausar e assumir, Retomar | `GET /tasks`, `POST /tasks/{id}/{ação}` |
| Timeline | eventos operacionais com detalhe técnico | `GET /history` |
| Aprovações | pendentes e decididas, somente leitura (M1B); a rota antiga de decisão segue no Runtime, sem uso pela UI (M4) | `GET /approvals` (`POST /approvals/{id}/decision` sem uso) |
| Memória | perfil e, da conversa ativa, foco e plano de estudo; sem contador de propostas (M1B) | `GET /memory?conversation_id=` |
| Grafo | exploração por nome de entidade | `GET /graph/*` |
| Fontes | fontes ingeridas; importar arquivo; aviso "Fontes alimentam o Grafo. O chat ainda não usa Fontes diretamente nas respostas." (M1B) | `/ingest/sources` |
| Skills & Agentes | especialistas conectados e "Não conectado" (M1B); skills só como registro local — o chat não usa skills; `code_agent` DEV-ONLY | `GET /agents`, `GET /skills` |
| Saúde | runtime, persistência, tarefas por estado, eventos, nota do Ollama | `GET /diagnostics` (parte) |
| Privacidade | só nomes de segredos | `GET /privacy` |

### 2.3 Menu bar (Jarvis.app)

Abrir Dashboard, Reiniciar Jarvis, Parar Jarvis, Status, Iniciar com o Mac, Sair. É o único
controle oficial de lifecycle (DEC-062); notificações do sistema só para lifecycle.

### 2.4 Problemas observados

- **Violação da regra central — P1, corrigido na M1B (PASS em 09/10/2026):** o botão "Enviar
  candidatura (requer aprovação)" da view Candidatura envia ao chat "envie minha candidatura para
  esta vaga"; depois da aprovação o Core só registra a decisão e responde `execucao: nao_conectada`
  (`core/jarvis_core.py`, `_resposta_aprovada`). Nada é enviado, mas o rótulo promete envio — e o
  roadmap proíbe qualquer ação "Candidatar". Não é corrigido durante o G1 (mudar o Jarvis.app
  contaminaria o gate). Decidido na DEC-069: o botão sai, sem CTA substituto.
- **Achados da G1.4 — corrigidos na M1B (PASS em 09/10/2026; DEC-069):** P1 — o gate pede aprovação
  para ações de risco alto sem executor (a verdade só aparece depois, com jargão); o card e a fila
  marcam "✅ Aprovado." sem conferir a resposta, e a fila manda "sim/não" para a conversa ativa, não
  para a dona da aprovação; Operações → Aprovações só altera o banco e o diálogo diz que passa pelo
  Core. P2 — "💬 Geral" sempre responde com um texto fixo da "Fase 2"; módulos inexistentes aparecem
  como "Tente novamente"; Operações conta especialistas não conectados, mostra Memória sem a
  conversa e "0 propostas" sem fonte; Fontes não alimentam o chat, sem aviso; o briefing esconde
  parcial e truncado por seção e chama de "relevantes" e-mails escolhidos por recência.
- **Achado da auditoria da M1B.4 — P1 de privacidade, corrigido pela DEC-075 (implementada na
  M1B.4, validada no QA real da M1B.5):** a aba Candidatura mandava o pedido pela conversa aberta
  e herdava o modo dela; em Pesquisa, trechos do caminho local dos uploads, o nome do arquivo e o
  conteúdo da vaga podiam ir à pesquisa externa, e palavras da vaga ("para", "pode", "ok")
  podiam decidir uma aprovação pendente da conversa ou restaurada no reinício. Agora a Candidatura
  roda em contexto descartável próprio: sem `conversation_id`, com o marcador fechado
  `metadados.fluxo = "assisted_application"`, sempre no pipeline da candidatura assistida.
- **Residuais da M1B:** P2 — pendência órfã após reinício (a aprovação restaurada não volta à
  conversa de origem; M4); pendência de mutação do Developer sem o diff; rota antiga
  `POST /approvals/{id}/decision` (só banco, sem uso pela UI; M4); card de aprovação não
  reidratado após recarregar a página (o "sim"/"não" digitado na conversa segue valendo). P3 —
  briefing "parcial" quando só a MKB não está configurada; tasks FAILED em alguns pedidos que só
  pedem aprovação; orientação do Ollama sobre fontes também em Estudos; heurística
  `objetivo_de_candidatura_anterior` (linha de experiência como "Estágio … na Empresa X" lida
  como objetivo de candidatura anterior, deixando o rascunho incompleto).
- **Perímetro web local — P1 de segurança, corrigido na M1A (PASS em 07/10/2026; DEC-066):** no
  Dashboard (`:3000`), nenhum GET valida `Host` — nem a página nem os proxies de `/conversations`,
  `/executions`,
  `/memory` e `/history`, o que torna plausível a leitura de dados pessoais por DNS rebinding;
  `POST /process`, `/upload` e `/conversations` não validam `Host`, `Origin` nem `Content-Type`
  (só as rotas de mutação da sprint legada 11 validam), o que torna plausível CSRF por requisição
  simples; o `/process` do Runtime (`:8765`) também não valida; nenhuma resposta impede framing
  (clickjacking dos botões de aprovação). Achado por inspeção de código, não explorado. Contrato
  da correção na DEC-068.
- **Achados da G1.3 — P1, corrigidos na M1A (PASS em 07/10/2026; DEC-068):** o Runtime aceita
  mutações sem `Host`, `Origin` ou `Content-Type` também em `/conversations`, `/memory/proposals`
  (inclusive aceitar
  proposta com `aprovado: true` no corpo), `/ingest/sources` (inclusive excluir fonte) e
  `/developer/workspaces`; o anti-CSRF da sprint legada 11 é contornável (`Origin` comparado por
  substring — `http://localhost.evil.example` passa — e `Content-Type` ausente aceito); o proxy do
  Dashboard reescreve `Host`, remove `Origin` e fixa JSON, então a validação tem de ser feita na
  borda. Achado por inspeção e por chamadas puras aos métodos de checagem, não explorado.
- **Fronteira de arquivos — P1, pré-requisito da M1C, corrigida na M1A (PASS em 07/10/2026;
  DEC-067):** o Estudos lê qualquer caminho local citado no texto da mensagem (regex `_DOC_RE` do
  `StudySpecialist`), não
  só arquivos enviados; o `IngestionEngine` do Runtime roda sem allowlist de diretório em produção
  (ninguém define `JARVIS_UPLOADS_DIR`); o `/upload` checa só a extensão, confia no
  `Content-Length`, lê o corpo inteiro em memória e grava seguindo symlink; DOCX e XLSX são lidos
  sem limite de descompressão (zip bomb), e o Python 3.9.6 do bundle traz expat 2.2.8, anterior à
  proteção contra expansão de entidades XML. Achado por inspeção de código, não explorado.
- **Conversa sem anexo (uso real no G1):** não há como anexar arquivo; hoje só funciona escrevendo
  na mensagem o caminho de um arquivo enviado pelo upload (desde a M1A, só dentro da raiz de
  uploads, inclusive com espaço no caminho), nos modos Estudos e Documentos. Resolvido na M1C
  (PASS em 11/10/2026; DEC-067).
- Duplicações: duas filas de Aprovações (sidebar via `/executions`; Operações via `/approvals`),
  dois Grafos, duas "Home".
- O Morning Briefing é um botão na barra do chat; o card é efêmero e some ao trocar de conversa
  ou recarregar.
- O `/diagnostics` já expõe briefing (seções configuradas, motivos, última execução por seção),
  `config_local`, Brain (local, Claude, orçamento), mas a UI não mostra; não existe tela de
  Integrações.
- Tokens só no painel Operações (`--s11-*`); o dashboard principal usa cores fixas. A regra de
  `prefers-reduced-motion` existe (injetada com o painel, vale para a página toda); a
  responsividade cobre só o overlay; emojis são usados como ícones.
- **Achados da M2.1 (19/10/2026, DEC-083):** P2 — largura estreita quebrada (sidebar fixa de
  288 px; a 375 px a área principal fica com 87 px e a página rola na horizontal); P2 — Operações
  com até 760 px esconde a navegação inteira, inclusive "Voltar à conversa" (só Esc fecha); P2 —
  "+ Nova conversa" grava a conversa na hora e a página abre sempre a mais recente, que costuma
  estar vazia; P2 — três navegações concorrentes e nenhuma URL; P3 — `brain_openai.estado =
  available` só significa "nenhum bloqueio desde o início do Runtime" e o "hoje N / M" é o limite
  local do Jarvis, não a franquia da conta; P3 — o status do cabeçalho não é atualizado
  periodicamente. A página atual não é corrigida: o v2 nasce sem esses defeitos (DEC-083).

## 3. Matriz capabilities × autoridade (o que a UI pode representar como real)

| Capability | Fonte de verdade | Limite de autoridade/observação |
|---|---|---|
| Morning Briefing | `POST /briefing/run`; `/diagnostics.briefing` | manual e read-only; 409 se já em execução; conteúdo nunca persistido |
| Agenda, Gmail, clima, notícias, pendências | **só como seções do briefing** | sem endpoint por fonte: sem gerar o briefing, não há dado; Gmail só remetente, assunto e data |
| MKB "relevante hoje" | seção `unavailable/not_configured` | deferida: aparece como "Não configurado" |
| Chat | `/process`, `/conversations` | "Automático" é roteamento de conversa, não proatividade; conversa livre ("Geral") não existe (DEC-069); módulo ausente não é falha temporária |
| Estudos | modo Estudos, `/study/plans`, `@claude` | cloud só por opt-in `@claude` (DEC-051), sempre sinalizada |
| Candidatura Assistida | `/upload`, `/process`, `/executions` | gera pacote para revisão humana; **não envia** |
| Anexos da Conversa (a partir da M1C) | rotas de attachments por conversa e `attachment_ids` no `/process` (DEC-067) | local-only (`restricted`, nunca vai à cloud); Automático, Estudos e Documentos; PDF, DOCX, TXT, MD, CSV, XLSX; na v1, nenhuma gravação na MKB nem ingestão automática; sem preview/download; antes da M1C, a UI não mostra 📎 |
| Memória | `/memory`, `/memory/proposals`, `/ingest/*`, `/graph/*` | propostas exigem aprovação; grafo read-only; Fontes alimentam o Grafo, não as respostas do chat; foco e plano só com a conversa ativa (DEC-069) |
| Integrações (estado) | `/diagnostics` (`briefing`, `config_local`, `brain_claude`) | só leitura; vocabulário da seção 7 (inclui "Desligado"); conectar, reconectar e desconectar só pelo método atual da CLI, sem ação web (DEC-061, DEC-071) |
| Sistema | `/health`, `/diagnostics`, `/approvals`, `/privacy`, `/agents`; `/tasks`, `/history` e `/skills` só em Avançado | parar/reiniciar só pelo menu bar; especialistas contados só com `conectado=true` em `/agents` (DEC-069); Orb e Saúde com a mesma função (DEC-071) |
| Aprovações | card do chat (decisão pelo Core); `/approvals` só leitura, com `conversation_id`, `encerramento` e `decidable` a partir da M4 (DEC-071) | decisão humana, uso único; **decisão ≠ execução**: nesta versão nada externo é executado (DEC-069); a conversa é o único lugar de decisão; contador e Home só na M5 |

Cérebro e modelo (DEC-080, aceita): a interface atual não tem seletor de cérebro nem de modelo e
não reconhece `@openai`. Na v1, `@openai` vale só no Automático e em Estudos (emenda mínima à
DEC-069, só para esse override); `@claude` continua só em Estudos; em 🔒 Local nenhum dos dois sai
da máquina. O seletor — Cérebro `Local | OpenAI | Claude`, modelo e esforço vindos da allowlist do
backend, estado de cada cérebro — entra na M1D.5, depois do canário real; nenhuma tela antes.
A proveniência das mensagens (DEC-081) é interna: nenhuma API nem tela a mostra.

Limites que a UI não pode esconder:
- `auth_required` só é conhecido depois de um briefing (`last_section_details`, em RAM; reinício
  zera); a validade do token não é exposta (backlog O1 da DEC-061).
- O Runtime não verifica o Ollama (a nota do `/diagnostics` remete ao RuntimeManager): a UI web
  não sabe se o modelo local está pronto.
- Developer (`/developer/workspaces`, `code_agent`) é DEV-ONLY e fica fora da UI de produto.

## 4. Capacidades futuras

| Capability | Dependência | Tratamento na G3 |
|---|---|---|
| Voz (push-to-talk) | Sprint 3 | fora da sidebar, nem como "Em breve" (DEC-083, que ajusta o "Em breve" da DEC-065); volta só com decisão própria |
| Jarvis Home / IoT | Sprint 9 | fora da sidebar, nem como "Em breve" (DEC-083, que ajusta o "Em breve" da DEC-065); volta só com decisão própria |
| Job Scout, Career Navigator | Sprint 5 (5D, 5E) | **fora** na M5, nem "Em breve" (DEC-072, ajusta a DEC-065); sem vagas sintéticas, contadores, botões ou card na Home |
| Projetos | sem capability de produto aprovada (Project Catalog é DEV-ONLY) | **fora** — nem "Em breve" |
| Ouvindo, falando, transcrevendo, wake word, hands-free | Sprint 3 / bloqueado | fora: nenhum estado, ícone ou animação de voz |
| Briefing agendado | Sprint 5B (DEC-064) | fora: nenhum toggle |
| Notificações proativas, Daily Snapshot | 5B, 5A | fora |
| Academic Intelligence, portal da faculdade, celular, mensagens | 5C, Sprint 4 | fora |
| Always-On, "Sempre com você", iPhone | Sprint 8 | fora |
| Síntese do briefing por modelo | gate futuro (Sprint 1) | fora |
| Candidatura automática, "Candidatar", visão/câmera, progresso sem fonte | rejeitados | nunca |
| Anexo → "Adicionar às Fontes" | ação separada futura (DEC-067) | fora da v1 |
| Conteúdo de anexo → memória/MKB ou proposta | ação explícita e decisão própria (DEC-067); nunca consequência automática do upload | fora da v1; sem UI "Salvar na MKB" |
| Conteúdo de anexo para cloud (`@claude` ou outro provider) | DEC própria (DEC-067) | fora; com anexo, a resposta diz que o arquivo permaneceu local |
| Imagens, OCR, áudio e vídeo como anexo | fora da v1 (DEC-067) | fora |
| Conversa livre (modo "Geral") | sem capability | oculta para novas escolhas; conversas antigas recebem texto honesto (DEC-069) |
| Organização pessoal, Document Assistant (módulos do catálogo) | sem especialista conectado | rotulados "não conectado"; nunca contados nem tratados como falha temporária (DEC-069) |
| Fontes usadas nas respostas do chat | sem integração | fora; a UI diz que Fontes alimentam só o Grafo (DEC-069) |
| Envio de candidatura, execução de ação aprovada | sem executor | nunca prometidos; aprovação é só decisão (DEC-069) |

## 5. Navegação do Dashboard v2

Contrato da navegação na [DEC-083](DECISIONS.md), que ajusta esta seção da DEC-065.

Shell: sidebar recolhível + barra superior (Orb com texto de estado; contador de aprovações e
avatar só mais tarde). O contador de aprovações só entra na M5, contando só aprovações
`decidable=true` com `conversation_id` válido e navegação exata; até lá, a barra superior não o
exibe (DEC-070, DEC-071). O avatar (monograma) é da M6. Rotas por hash na mesma página (`#/hoje`,
`#/conversa`, `#/sistema`, …), mais `#/conversa/<conversation_id>` a partir da M5 (DEC-072):
nenhuma rota nova no servidor do Runtime. Durante a M2 e a M3 o v2 fica em `/v2/`; a raiz `/` só
vira v2 depois do PASS do gate da M3 (DEC-083).

**Regra (DEC-083):** um item só entra na sidebar quando tem tela própria; nada de placeholder para
espelhar o roadmap.

```
Hoje (Home)      ← tela inicial (#/hoje) — fundação na M2; blocos do Meu Dia na M3
Conversas        #/conversa — na M2, aponta para o Dashboard atual; conversa v2 na M5: lista
                 (100 mais recentes) · conversa por id · cabeçalho + modo · mensagens com
                 detalhes (fontes, vagas) · composer com 📎
Sistema          #/sistema — na M2, estado do Runtime e da persistência + menu bar; na M4: saúde ·
                 Integrações (contas pessoais: Agenda, Gmail · fontes: Clima, Notícias · IA
                 opcional — só estado) · aprovações (só leitura) · capacidades · privacidade ·
                 avançado (tasks, timeline, skills — links para o Dashboard atual)
───────
Dashboard atual ↗  (/legacy — link permanente até o G3 PASS)
```

Entram na sidebar só quando tiverem tela própria (M5, DEC-072): **Estudos** (planos de estudo como
porta de entrada para a conversa · Claude one-shot), **Carreira** (conversar sobre carreira ·
candidaturas recentes, leitura · candidatura assistida com geração no Dashboard atual) e
**Memória** (o que o Jarvis registrou automaticamente · Conhecimento: Fontes e Grafo no Dashboard
atual). **Voz** e **Casa** não aparecem na M2 nem como "Em breve"; voltam só com decisão própria
(DEC-083 ajusta a DEC-065).

Consolidações: uma só lista de Aprovações (em Sistema, só leitura a partir da M4), com contador
global e bloco na Home a partir da M5, quando houver navegação exata até a conversa de origem
(DEC-070, DEC-071); a decisão continua só no card da conversa — antes de remover a fila da
sidebar, a G3 verifica se `/approvals` cobre as pendências do chat; um só
Grafo (em Memória); Integrações como seção de Sistema (DEC-083); a Home do painel Operações vira o
bloco "Precisa da sua ação". Lifecycle não aparece como ação web: Sistema aponta para o menu bar.

## 6. Home ("Hoje")

Contrato da M3 na [DEC-070](DECISIONS.md), que ajusta esta seção da DEC-065, com os ajustes da
[DEC-083](DECISIONS.md): a tela se chama **Hoje** (`#/hoje`, `h1` "Hoje" — o "Meu dia" do desenho
abaixo; a fase continua sendo "M3 — Meu Dia"), Continuar ignora conversas vazias, entra o bloco
**Cérebros** e o polling de `/health` segue a DEC-083 (seção 5). Na M2, a tela só tem o estado do
Jarvis e o texto "O briefing e as conversas continuam no Dashboard atual."

```
┌ ● Jarvis local ativo · seg, 05/10 ─────────────────────────────────── [av] ┐
│ ▲ faixa global — só offline ou persistência indisponível                   │
│ 1 Precisa da sua ação   só ação humana resolvível: "Autorização            │
│                         necessária" no último briefing (aprovações: M5)    │
│ 2 Briefing de hoje   [Gerar briefing]   último: 14:40 · conteúdo não salvo │
│   Agenda · E-mails · Clima · Notícias · Pendências · MKB (não configurado) │
│ 3 Continuar   última conversa (+ plano de estudo, se for da mesma conversa)│
│ 4 Estado      Jarvis local ativo · modo discreto · sem cloud neste briefing│
└────────────────────────────────────────────────────────────────────────────┘
```

- **Fontes ao carregar:** `/health`, `/diagnostics`, `/conversations` e `/study/plans`, em paralelo
  e com cards independentes. `/status` e `/approvals` não são usados na M3. Nunca
  `POST /briefing/run` ao carregar.
- **Precisa da sua ação:** só `auth_required` de seção do último briefing
  (`/diagnostics.briefing.last_section_details`), com o horário dele e o disclosure "Como
  reconectar (método atual)" — `python3 -m core.google_oauth --calendar conectar` ou
  `--gmail conectar` e, se continuar, "Reiniciar Jarvis" pelo menu bar (DEC-061) — até a M4; a
  partir da M4, o item leva a Integrações, que mostra o mesmo método (DEC-071). Aprovações
  pendentes ficam fora da Home até a M5 (DEC-071: só `decidable=true`, `conversation_id` válido e
  navegação exata; hoje sem `conversation_id`, podem não ser decidíveis após reinício e `/legacy`
  não abre a conversa de origem). Sem item: "Nenhuma ação pendente."; sem
  verificação: "Não foi possível verificar agora." `acao_necessaria` e `falhas_recentes` nunca
  geram tarefa, contador ou degradação.
- **Briefing de hoje:** ordem canônica das seções (DEC-052), sem ranking por relevância (5B).
  Manual, nunca ao carregar; resultado só na memória da página (o reload perde). Antes de gerar:
  "O briefing de hoje ainda não foi gerado." ou o horário e o estado por seção da última execução
  (metadados de `/diagnostics.briefing`), com "o conteúdo não é salvo". Durante: "Gerando
  briefing…". Depois: rótulo, estado, origem, horário, itens, "parcial" (`partial`), "mais itens não
  exibidos" (`truncated`) e o vocabulário da seção 7 pelo `error_code`. "Sem cloud" só com
  `cloud_used == false` no payload.
- **Continuar:** só a última conversa, com o CTA "Continuar no Dashboard atual" (`/legacy`, que
  abre exatamente a mais recente) até a M5 — no v2, conversa e CTA substituídos pelo ajuste da
  DEC-083 abaixo. Plano de estudo ativo aparece no mesmo card só quando
  `plan.conversation_id == ultima_conversa.id` ("Plano de estudo · etapa n de m"); de outra
  conversa, não aparece até a M5. A partir da M5 (DEC-072), com navegação exata, Continuar abre
  `#/conversa/<id>` e pode mostrar plano ativo de outra conversa. Nunca candidatura, task ou
  execução. Sem conversa: "Nada para continuar ainda." Job Scout e Career Navigator nunca aparecem
  na Home.
  **Ajuste da DEC-083 (só no v2):** o card Continuar mostra a conversa mais recente **com
  mensagens** (`titulo` não vazio); conversas vazias são ignoradas e a página atual não muda o
  carregamento. Até a navegação exata da M5, o CTA é sempre "Abrir conversas no Dashboard atual"
  (`/legacy`), com a ajuda "Escolha esta conversa na lista do Dashboard atual." — nunca
  "Continuar no Dashboard atual" nem promessa de que a conversa abre automaticamente. Sem conversa
  com mensagens: "Nada para continuar ainda." Na M2.5 (errata da DEC-083), o card não expõe título
  nem preview: só "Conversa mais recente com mensagens" e o horário da atualização.
- **Cérebros (DEC-083, só no v2):** depois de Continuar, sobre o `/diagnostics` já carregado; lê só
  `brain_openai.{enabled, estado, used_today, daily_limit}` e `brain_claude.{enabled,
  config_blocked_reason, used_today, daily_limit}`. Local: "Modelo local — não verificado pela
  interface". OpenAI: "Desligado", "Habilitado · nenhum bloqueio registrado", "Último bloqueio:
  …", "Limite diário do Jarvis atingido" e "N de M hoje (limite do Jarvis)". Claude: vocabulário
  da seção 7. Nunca "disponível agora", "online", "conectado" ou "cota OpenAI"; os textos da
  página atual não mudam.
- **Contadores:** só itens realmente exibidos, "etapa n de m" e conjuntos completos de semântica
  objetiva; nunca "coisas pendentes", "falhas recentes", "e-mails importantes", "tarefas urgentes"
  ou aprovações.
- **Modo discreto — ligado por padrão:** oculta assunto e remetente de e-mail, título e detalhes de
  agenda (o horário continua visível), títulos pessoais de pendências, título da conversa e tema do
  plano. Revelar é explícito, temporário e por card ou seção; o reload volta a ocultar. Clima e
  notícias não são ocultados. A preferência (ligado/desligado) fica só no navegador, sem conteúdo
  pessoal (Design Bible, seção 7).

## 7. Integrações: vocabulário e evidência

Não se usa "conectado", "autorizado", "online" nem "sincronizado": a evidência disponível prova
configuração, não validade de token. Contrato da tela Integrações na [DEC-071](DECISIONS.md), que
ajusta esta seção. Estrutura: Contas pessoais (Google Agenda, Gmail) · Fontes (Clima, Notícias) ·
IA opcional (Claude); Ollama fica em Sistema; n8n é infraestrutura; MKB e Pendências ficam fora.
Vocabulário:

| Estado | Evidência exigida | Fonte |
|---|---|---|
| **Configurado** | seção em `configured_sections` e nenhuma evidência negativa na última execução (ou nenhuma execução desde o início do Runtime); nunca prova de funcionamento | `/diagnostics.briefing` |
| **Não configurado** | seção em `not_configured_reasons` (ex.: `oauth_client_missing`, `oauth_client_invalid`, `location_missing`); Claude com modelo ausente ou limite inválido | `/diagnostics.briefing`, `brain_claude` |
| **Desligado** | só com enable/opt-in explícito em OFF: notícias `news_disabled`; Claude `flag_off` (DEC-071) | `/diagnostics.briefing`, `brain_claude` |
| **Autorização necessária** | `error_code = auth_required` no último briefing | `last_section_details` |
| **Indisponível** | `unavailable/source_unavailable` ou `error/*` (`timeout`, `source_error`, `invalid_output`) no último briefing, com o código como detalhe secundário; Claude com cota diária esgotada | `last_section_details`, `brain_claude` |

- Qualificadores (DEC-071): execução desta instância do Runtime → "Último uso OK no briefing das
  HH:MM" ou o estado com "no briefing das HH:MM"; depois de reinício, com os metadados reidratados
  do `briefing_run` em SQLite → "Último estado conhecido no briefing das HH:MM". Estado histórico
  nunca vira afirmação atual nem altera o Orb. Calendar e Gmail nunca aparecem como funcionando só
  porque a credencial OAuth está indicada; presença de token não é mostrada.
- Escopos, em texto fiel às constantes `SCOPE`: Agenda — permissão pedida para ver eventos das
  agendas que você possui, somente leitura (o Jarvis consulta só a agenda principal); Gmail —
  metadados (cabeçalhos e marcadores), sem o corpo (o Jarvis usa só remetente, assunto, data e
  marcadores da caixa de entrada).
- Nenhum probe de rede novo é criado só para alimentar a UI. Nunca exibir tokens, client secret,
  caminho do arquivo de credencial, e-mail ou lat/lon.
- Conectar/reconectar (opção A): a tela mostra o método atual (`python3 -m core.google_oauth
  --calendar conectar` / `--gmail conectar`) e lembra de "Reiniciar Jarvis" pelo menu bar quando
  necessário; nenhum botão "Conectar" ou "Reconectar". Desconectar: só o método atual em ajuda
  (`python3 -m core.google_oauth [--gmail] desconectar`), sem execução pela web; ação gráfica
  futura pertence ao app/menu bar, com DEC própria.
- Claude (IA opcional): Desligado / Não configurado / Configurado / Indisponível (cota) a partir de
  `brain_claude.enabled` e `config_blocked_reason`; cota (`daily_limit`, `used_today`, `remaining`)
  mostrada como veio; uso só com `@claude` em Estudos. Modelo local (Ollama) fica em Sistema como
  "Modelo local — não verificado pela interface".

## 8. Orb pré-voz

O Orb é visualização de estado, nunca autoridade nem atalho para "falar com o Jarvis".

| Estado | Sinal real |
|---|---|
| **offline** | `/health` falha ou o Dashboard não responde |
| **processando** | há requisição desta janela em curso (`/process`, `/briefing/run`) ou `briefing.running = true` |
| **erro** | a última ação terminou em falha (5xx, 403, briefing com falha) |
| **degradado** | só sinal atual e explícito (DEC-070): persistência indisponível agora; último briefing conhecido com `auth_required` ou erro de fonte, apresentado como estado do último briefing; falha atual de uma fonte usada pela tela (`mkb` `not_configured` não conta). Nunca `falhas_recentes` nem falha histórica antiga |
| **local ativo** | `/health` online e persistência ok (DEC-070; `/status` não é necessário) |

Precedência: **offline > processando > erro > degradado > local ativo**. Uma nova ação em
andamento mostra `processando` mesmo que a anterior tenha falhado. Ao terminar: sucesso →
recalcula o estado pelos sinais; falha → `erro`. Sempre com texto ao lado (nunca só cor),
`role="status"`. Clique abre Sistema › Saúde a partir da M4; antes disso, o Orb não é clicável
(DEC-070). O Orb e Sistema › Saúde usam a mesma função pura e o mesmo estado compartilhado;
`falhas_recentes` e estado histórico (última falha, briefing reidratado) nunca alteram o Orb
(DEC-071). Proibidos: ouvindo, transcrevendo, pensando como voz, falando, wake word, onda sonora,
anel de escuta. "Local ativo" não significa "modelo local
pronto".

## 9. Estados de tela

| Estado | Gatilho | Comportamento |
|---|---|---|
| loading | requisição em curso | esqueleto do cartão, nunca eterno (o proxy desiste do Runtime em 5 s e vira `error`; no v2, a página só desiste em 7 s, depois do proxy, que é a autoridade sobre o timeout do Runtime — errata da DEC-083); no briefing, indicador único "Gerando briefing…" (DEC-070) — sem barra de progresso falsa, porque a resposta chega de uma vez; 409 vira "Já existe um briefing em execução"; `aria-busy` |
| empty | `empty` ou lista vazia | "Nenhum item" + próximo passo possível |
| degraded | "Autorização necessária", "Indisponível", `partial`, `truncated` | aviso no próprio cartão; os demais seguem; `not_configured` é neutro ("Não configurado"), não degradação |
| offline | `/health` falha | faixa fixa "Jarvis offline — inicie pelo menu bar"; ações que dependem do Runtime desabilitadas; conteúdo já exibido marcado como desatualizado; nova tentativa pelo polling existente |
| error | `error/*` da seção ou falha HTTP | mensagem fixa do contrato (nunca texto de exceção); "Tentar de novo" só em ações idempotentes (briefing, leituras); `role="alert"` |

## 10. Migração (M0–M6)

A partir do G2 PASS (06/10/2026, DEC-073). Cada fase é um checkpoint próprio com testes, rebuild
e QA real; o Dashboard continua só proxy, sem API nova no Runtime (qualquer necessidade de API é
decisão separada; a única decidida até aqui é a da M1C, na DEC-067). Arquitetura da página nova:
[DEC-066](DECISIONS.md) (seção 10.1).

- **M0 — agora (G1):** esta especificação, a Design Bible e as DEC-066, DEC-067 e DEC-068.
- **M1A — Local Web + File Boundary Security (primeira etapa de código após o G2 PASS; contrato
  na DEC-068):** corrige os P1 de segurança da seção 2.4 no Dashboard (`:3000`, superfície de
  navegador) e no Runtime (`:8765`, superfície não-browser) — `Host` exato em todas as rotas,
  `Origin` exato ou ausente no Dashboard, recusa de sinal de navegador no Runtime, allowlist de
  métodos e `Content-Type` por rota, sem CORS, cabeçalhos de framing — e na fronteira de arquivos
  — roots absolutos, `realpath` + `commonpath`, caminho digitado fora dos roots bloqueado,
  ingestão confinada, `.part` + rename atômico, assinatura, limites de ZIP/XML e cleanup
  determinístico. Pré-requisito obrigatório da M1C. Subfases: M1A.1 políticas puras + prova do
  parser XML → M1A.2 Runtime → M1A.3 Dashboard boundary → M1A.4 File boundary/uploads/parsers →
  M1A.5 QA real. Nenhuma mudança no JS da página atual. **PASS em 07/10/2026** (`main @ 914d89f`).
- **M1B — verdade da interface ("Truthfulness"; DEC-069; só depois da M1A PASS):** a UI nunca
  apresenta decisão como execução, preparação como envio, módulo ausente como falha temporária, dado
  não consultado como estado real nem capability futura como disponível. Remove "Enviar candidatura"
  e "Envio bloqueado" sem CTA substituto; aprovações só como decisão ("Decisão registrada" só com
  confirmação do Core; fila da sidebar e Operações → Aprovações somente leitura; a conversa segue
  como único lugar de decisão — DEC-071); Automático, Geral (oculto) e Documentos com texto honesto;
  módulo inexistente com mensagem própria; briefing com estados vindos do payload; especialistas por
  `conectado` em `/agents` (exceção B); strings do Core ajustadas (exceção A). Subfases: M1B.1 P1
  candidatura + aprovações → M1B.2 modos + respostas do chat → M1B.3 briefing + Operações + status →
  M1B.4 testes consolidados → M1B.5 rebuild + QA visual. **PASS em 09/10/2026** (`main @ 078e002`;
  inclui a DEC-075 — Candidatura em contexto isolado — e a causa dos erros do chat pela lacuna,
  igual na tela e no histórico).
- **M1C — Chat Attachments v1 (DEC-067; contratos nas DEC-076 a DEC-079):** anexos locais na
  Conversa do Dashboard atual — 📎, chips, enviando/pronto/erro, remover e envio com
  `attachment_ids`; o Runtime é dono do registro e do arquivo. Única capability nova da UX
  Bridge; comportamento na seção 10.2. Depende da M1A. Na página atual, M1B e M1C são as únicas
  mudanças aprovadas antes de ela virar `/legacy`. Subfases: M1C.1 contrato, persistência e
  lifecycle → M1C.2 HTTP → M1C.3 `/process`, extração local e conversa protegida (schema v12)
  → M1C.4 página → M1C.5 build, instalação, QA real e rollback. **PASS em 11/10/2026**
  (`main @ c1871e0`).
- **M2 — Dashboard v2 Foundation (DEC-083; sem portar as telas atuais):** shell do Dashboard v2 em
  `core/dashboard_assets/`, servido em `/v2` e `/v2/`; tokens `--jv-*`; sidebar (Hoje · Conversas ·
  Sistema, com o link permanente "Dashboard atual" → `/legacy`) e barra superior; rotas por hash;
  Orb básico (Verificando estado… · Offline · Degradado · Local ativo; a derivação completa da seção
  8 fica na M6); polling de `/health` a cada 30 s só com a página visível, com um único timer.
  Nenhuma capability futura, nem como "Em breve" (sem Voz e Casa na M2). Hoje e Conversas dizem que
  o briefing e as conversas continuam no Dashboard atual e apontam para `/legacy`. A página atual
  passa a ser servida também em `/legacy`, sem ser reescrita além da M1B e da M1C; a raiz `/`
  continua com ela até a M3.7. Subfases: M2.1 discovery e contrato → Foundation Bundle (M2.2
  servidor, M2.3 tokens e AppShell e M2.4 estado, entregues juntas — errata da DEC-083) → M2.5
  Hoje com Continuar e Cérebros, validada com build e smoke do bundle (errata da DEC-083); a
  instalação, o QA real no Jarvis.app e o rollback ainda não foram feitos.
- **M3 — Meu dia (DEC-070):** Home sobre endpoints existentes (`/health`, `/diagnostics`,
  `/conversations`, `/study/plans`), sem endpoint, schema ou mudança no Runtime/Core; briefing
  manual sobre o payload atual de `/briefing/run`; "Precisa da sua ação" só com `auth_required`
  (aprovações na M4); Continuar só com a última conversa; modo discreto. Subfases: M3.1 shell +
  carregamento independente + estados + faixa global → M3.2 briefing → M3.3 Precisa da sua ação →
  M3.4 Continuar → M3.5 modo discreto + responsividade + acessibilidade → M3.6 estado/Orb + testes +
  rebuild + QA real. Ajustes da DEC-083: a tela se chama Hoje; Continuar e Cérebros adiantados para
  a M2.5 (errata); Continuar ignora conversas vazias; bloco Cérebros; depois do PASS do gate da M3,
  **M3.7 — virada da raiz** (`/` → v2; testes de `GET /` migrados para `/legacy`; rebuild; QA real;
  rollback).
- **M4 — Integrações e Sistema (DEC-071):** Integrações só leitura sobre `/diagnostics` (seção
  7), com "Desligado", qualificadores de horário e reidratação dos metadados do último briefing;
  conectar, desconectar e reiniciar sem ação web. Sistema com Saúde (mesma função do Orb, agora
  clicável), Aprovações (só leitura, com `conversation_id`, `encerramento` e `decidable`; expiração
  das pendências interativas no reinício, na exclusão e no descarte da conversa), Capacidades
  (`conectado`), Privacidade (só afirmações comprováveis) e Avançado fechado (Tasks como
  "Execuções internas do Jarvis", Timeline e Skills por links ao Dashboard atual). Subfases: M4.1
  modelo de estado + Integrações → M4.2 Sistema + Saúde + Orb + Capacidades + Privacidade → M4.3
  aprovações (contrato, lifecycle, lista só leitura) → M4.4 reservada → M4.5 testes + rebuild + QA.
- **M5 — Conversa, Estudos, Carreira, Memória (DEC-072):** Conversa v2 com
  `#/conversa/<conversation_id>`, lista das 100 mais recentes (sem renomear, busca ou paginação),
  modos Automático/Pesquisa/Estudos/Vagas & Carreira (Documentos consolidado em Estudos; Geral
  oculto), detalhes do turno (fontes e vagas passam a aparecer) e UX de anexos migrada da M1C (não
  criada de novo); aprovações decidíveis abrem a conversa exata, com `🔔 N` e Meu Dia; Estudos como
  porta de entrada, com controle one-shot "Tentar usar Claude nesta pergunta"; Carreira com
  candidaturas só leitura e geração no Dashboard atual (Job Scout e Career Navigator fora);
  Memória enxuta (registros automáticos + Fontes e Grafo no Dashboard atual; sem propostas, ações
  ou MKB como estado); sem backend novo. Subfases: M5.1 Conversa + navegação → M5.2 anexos → M5.3
  aprovações + TopBar + Meu Dia → M5.4 Estudos + Claude → M5.5 Carreira → M5.6 Memória → M5.7
  integração + testes + rebuild + QA.
- **M6 — acabamento:** Orb com estados derivados (seção 8), avatar (monograma), responsividade e
  passe de acessibilidade; o overlay Operações sai quando houver paridade.

A migração funcional das telas acontece nas M3–M5.

**`/legacy` (decisão humana):** o Dashboard atual continua servido em `/legacy` pelo próprio
Dashboard (não pelo Runtime) como rollback funcional durante a migração, até o G3 PASS. Demais
rollbacks: `Jarvis.app.bak` do pipeline de build e revert por fase.

### 10.1 Arquitetura do Dashboard v2 (DEC-066)

- **Assets estáticos empacotados no `core`, sem build frontend:** nada de React, Vite, Node, npm,
  bundler, CDN ou recurso externo; ES modules nativos. Estrutura inicialmente plana:

  ```
  core/dashboard_assets/
      __init__.py      # pacote só de dados: garante a cópia pelo py2app (packages=["core"])
      index.html
      tokens.css       # tokens --jv-* da Design Bible (fonte única)
      app.css
      app.js           # bootstrap + rotas por hash
      api.js           # chamadas às rotas do próprio Dashboard; sem regra de negócio
      orb.js           # derivação pura do estado do Orb, sem DOM
      view_*.js        # uma por área
  ```

- **Localização:** `Path(__file__)`, como os datasets de `core/semantic_evaluation.py` e
  `core/hybrid_evaluation.py`; mesmo caminho relativo no repositório e no bundle.
- **Servidor:** allowlist explícita (nome → MIME explícito: `text/html`, `text/css`,
  `text/javascript`, com `charset=utf-8`), comparação exata do caminho, nenhum caminho de arquivo
  montado a partir da URL, sem listagem de diretório; qualquer outro caminho → 404.
- **Cabeçalhos:** v2 com CSP estrita, incluindo `frame-ancestors 'none'` (detalhe na Design Bible,
  seção 10); `/legacy` com `Content-Security-Policy: frame-ancestors 'none'`, sem `script-src`
  incompatível com os handlers inline legados; as duas com `X-Frame-Options: DENY` (estendido ao
  v2 pela DEC-068), `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` e
  `Referrer-Policy: no-referrer`. Respostas JSON com `nosniff` e `no-store`; CORS nunca habilitado.
- **Offline-first:** tudo local; a CSP impede recurso externo por engano.
- **Endereço (DEC-083 e errata):** durante a M2 e a M3 o v2 fica em `/v2` e `/v2/` (mesmo
  documento; `/v2/index.html` responde 404), com os assets sob `/v2/<nome>`: o HTML os referencia
  por caminho absoluto e os módulos JS importam uns aos outros por caminho relativo (`./api.js`).
  `/` e `/index.html` continuam com a página atual, também servida em `/legacy`. Depois da M3.7,
  `/` e `/v2/` servem o v2; a retirada de `/v2/` fica para o G3.
- **Rotas por hash:** o servidor só recebe o endereço da página; `#/hoje`, `#/conversa` etc. ficam
  no navegador (`hashchange`); hash desconhecido leva a `#/hoje`; o hash carrega só o nome da tela,
  nunca conteúdo — com uma exceção a partir da M5 (DEC-072): `#/conversa/<conversation_id>`, com id
  opaco, formato fechado e limite, sempre codificado, nunca usado como caminho nem como autoridade
  (o backend decide se a conversa existe; id inexistente → "Esta conversa não existe mais.", sem
  criar conversa).
- **Prova no `app/build.py ship`:** cada asset da allowlist presente e não vazio no bundle;
  autoverificação com o Python empacotado; SHA-256 repositório × bundle; o smoke do app instalado
  reaproveita as checagens.
- **Testes:** allowlist × arquivos nos dois sentidos; MIME e bytes de cada asset; 404 para
  traversal (`..`, `%2e%2e`), nome desconhecido e diretório; cabeçalhos; regras estáticas da
  Design Bible (seções 9 e 10). Teste de lógica pura do `orb.js` via JavaScriptCore/JXA só como
  suplementar, macOS-only e pulado se indisponível — nunca requisito da suíte oficial, do build,
  do G3 ou de CI futura.
- Os testes atuais que importam `INDEX_HTML` seguem valendo para `/legacy`; os que fazem `GET /`
  não mudam na M2 e passam a usar `/legacy` na virada da raiz (M3.7, DEC-083).

### 10.2 M1C — Chat Attachments v1 (DEC-067)

Contrato do Runtime (registro, validação do `/process`, exclusão e auditoria) na DEC-067; rotas
HTTP, limites (15 MiB por arquivo; 10 anexos e 64 MiB por conversa) e erros públicos na DEC-076;
uso no `/process`, extração local, orçamento de 8.000 caracteres por pedido e retenção na DEC-077;
conversa marcada como somente local depois do primeiro uso de anexo (schema v12) na DEC-078;
composer, prateleira de chips, seleção para a próxima mensagem, reuso, textos de erro, estado
público `privacy_state` e indicador "🔒 Local" na DEC-079, que prevalece sobre o fluxo abaixo onde
diferir (o anexo fica na conversa depois do envio, não há chip no histórico e só o anexo
selecionado entra na mensagem).
Aqui, o comportamento visível. Vale no Dashboard atual (M1C, entregue — PASS em 11/10/2026) e na
migração para o v2 (M5).

- **Escopo:** um attachment pertence a uma só conversa e dura enquanto ela existir; não é
  reutilizado em outra. O Runtime guarda registro e arquivo; a UI nunca envia nem recebe caminho
  absoluto.
- **Fluxo:** 📎 com nome acessível ("Anexar arquivo") abre o seletor de arquivo, limitado aos
  formatos da v1. Ao selecionar, o upload começa e um chip aparece na hora, em "Enviando…" →
  "Pronto" ou "Erro" (mensagem fixa do contrato); nada sobe sem chip visível. O anexo só entra numa
  mensagem quando o usuário aciona Enviar (`attachment_ids`). ✕ remove antes do envio (`DELETE`).
  Depois de um reload, os pendentes da conversa voltam do servidor. No histórico, o chip é só
  informativo. Sem preview, download ou drag-and-drop obrigatório na v1.
- **Modos:**

  | Modo | Com anexo |
  |---|---|
  | Automático | document-aware: lê o documento |
  | Estudos, Documentos | permitido |
  | Pesquisa, Vagas & Carreira, Geral | estado/erro explícito de modo não suportado na v1; nunca troca de modo em silêncio |

- **Perguntas:** não só resumo — "resuma", "explique", "o que fala sobre X?", "compare A e B", "me
  ajude com esta parte", com as primitivas locais. Quando o documento é recortado, a resposta
  mostra parcial/truncado (regra central).
- **Formatos:** PDF, DOCX, TXT, MD, CSV e XLSX (valores armazenados; fórmulas não são avaliadas).
  Fora: imagens, OCR, áudio e vídeo.
- **Local-only:** anexo é `restricted`. Com anexo presente, `@claude` não envia nada à cloud, e a
  resposta diz que o arquivo permaneceu local.
- **Memória:** anexar arquivo ≠ salvar na memória/MKB. Na v1: nenhuma gravação na MKB, nenhuma
  ingestão automática, nenhuma UI "Salvar na MKB". Transformar conteúdo do anexo em memória ou
  proposta exige ação explícita e decisão própria, nunca consequência do upload. "Adicionar às
  Fontes" fica para uma ação separada futura.
- **Exclusão:** excluir a conversa remove anexos e arquivos e não deixa conteúdo do anexo em
  outros stores (requisito de privacidade da M1C); auditoria mínima sem filename, caminho, texto
  extraído, conteúdo ou resposta derivada. Artefatos criados explicitamente pelo usuário (como um
  plano de estudos) mantêm lifecycle próprio.
- **Separação:** não usa `/upload`, os slots nem a Biblioteca da Candidatura Assistida.
- **Privacidade:** nome, conteúdo e caminho do anexo nunca em URL, `localStorage` ou logs;
  eventos e auditoria sem conteúdo nem filename.

## 11. G3 — gate humano da UX Bridge

**Entrada:** G2 PASS; esta especificação, a Design Bible e a DEC-065 aceitas.

**Saída (PASS), tudo com evidência:**
1. Verdade da interface: cada elemento interativo mapeado à matriz da seção 3; teste automático
   de que nenhum rótulo proibido (Design Bible, seção 6) aparece como funcional e de que todo
   "Em breve" está desabilitado; testes de truthfulness da M1B (DEC-069) verdes.
2. Nenhuma autoridade nova: nenhum endpoint ou contrato do Runtime alterado sem decisão própria
   (a M1C tem a DEC-067; o campo `conectado` de `/agents`, a DEC-069); perímetro web e fronteira
   de arquivos conforme o contrato da M1A (DEC-068); Dashboard só proxy.
3. Paridade: todas as capacidades do inventário continuam acessíveis, inclusive os anexos da M1C;
   suíte oficial offline verde com os testes novos de UI.
4. Estados: os cinco estados da seção 9 cobertos por testes; no QA real, ao menos offline (parar
   pelo menu bar) e degradado.
5. Orb: derivação e precedência testadas com entradas determinísticas; nenhum estado de voz.
6. Acessibilidade e reduced-motion conforme a Design Bible (seção 8).
7. Privacidade: modo discreto ligado por padrão; nenhum conteúdo pessoal em URL, `localStorage`,
   logs ou tráfego externo; briefing continua não persistido; nome, caminho e conteúdo de anexo
   nunca em URL, `localStorage`, logs ou tráfego externo.
8. QA real no Jarvis.app reconstruído e rollback testado (`/legacy` e bundle anterior); assets
   provados no bundle conforme a seção 10.1.
9. **Uso real:** mínimo de **2 dias diferentes** e **pelo menos 3 sessões reais**, cobrindo
   (1) Home + Morning Briefing, (2) Conversa e (3) ao menos uma entre Estudos, Carreira, Memória
   ou Sistema. Não é outro Product Utility Gate: valida UX, navegação, verdade da interface,
   estados, acessibilidade e privacidade. Registro só com metadados (data, telas usadas,
   achados P0–P2).

**P0 ou P1 aberto impede PASS.** FAIL → corrigir antes da Sprint 3.

## 12. Decisões humanas (2026-10-05)

- Projetos: fora da G3, nem como "Em breve".
- Job Scout / Career Navigator: só em Carreira, "Em breve", sem ação, com dependência da Sprint 5
  (ajustado pela DEC-072: não aparecem na M5).
- Modo discreto: aprovado, ligado por padrão; clima e notícias não ocultados.
- `/legacy`: aprovado até o G3 PASS.
- Tema: só escuro na G3; tema claro fora do escopo.
- Uso real na G3: 2 dias diferentes, ≥ 3 sessões, cobertura acima; P0/P1 aberto impede PASS.
- "Enviar candidatura": não corrigir no G1; P1 corrigido na M1B, logo após o G2 PASS (era "M1"
  antes da reorganização da DEC-066).
- Orb: precedência offline > processando > erro > degradado > local ativo.
- Integrações: vocabulário Configurado / Não configurado / Autorização necessária /
  Indisponível; sem "conectado/autorizado" e sem probe novo.

**Arquitetura (G1.1, DEC-066, 2026-10-05):** opção B (assets estáticos no `core`); M2 entrega só a
fundação, com "Ainda disponível no Dashboard atual" → `/legacy`; JXA só suplementar; P1 de
segurança registrado e corrigido na M1A, primeira etapa de código após o G2 PASS; fases
reorganizadas em M1A, M1B, M2 e M3–M6; regra DOM/XSS da Design Bible (seção 10.2).

**Chat Attachments (G1.2, DEC-067, 2026-10-05):** implementado depois do G2 PASS e antes da
fundação do Dashboard v2, como **M1C**, sem Sprint nova; sequência M1A (Local Web + File Boundary
Security) → M1B → M1C → M2 → M3–M6. Attachment de uma só conversa, durando enquanto ela existir;
Runtime dono do registro e do arquivo; cliente sem caminho absoluto; upload ao selecionar, com
chip enviando/pronto/erro; pendentes recuperados do servidor após reload; `attachment_ids[]` no
`/process` com `400 anexo_invalido`; Automático document-aware, Estudos e Documentos permitidos,
demais modos com estado explícito de não suportado; PDF, DOCX, TXT, MD, CSV e XLSX; local-only
(`restricted`); na v1, nenhuma gravação na MKB nem ingestão automática (memória a partir de anexo
só com ação explícita e decisão própria); exclusão da conversa apaga anexos e arquivos sem deixar
conteúdo do anexo em outros stores. A fronteira de arquivos é P1 e pré-requisito da M1C,
corrigida na M1A; o contrato completo da M1A ficou para a G1.3 (DEC-068, abaixo).

**M1A — Local Web + File Boundary Security (G1.3, DEC-068, 2026-10-05):** contrato fixado como
documento; implementação só depois do G2 PASS, como primeira etapa de código. Risco aceito durante
o gate: P1 reais, sem P0 nem evidência de exploração; nenhum código da M1A, rebuild ou mudança no
candidato em uso; Jarvis só em loopback. Decisões:
- `Host` exato (`127.0.0.1` ou `localhost`); `[::1]` fora enquanto os serviços forem IPv4-only;
  porta, se presente, igual à real do servidor; `Host` ausente ou vazio recusado.
- Dashboard: `Origin` exato ou ausente; `null` ou externo → 403. Runtime: superfície não-browser,
  recusa `Origin` de navegador ou sinal equivalente.
- Allowlist de métodos e `Content-Type` por rota; JSON estrito; nunca multipart; CORS nunca
  habilitado.
- `X-Frame-Options: DENY` também no v2, com `frame-ancestors 'none'`; `nosniff`, `no-store` e
  `Referrer-Policy: no-referrer`.
- `--host` fora de loopback recusado.
- Caminho digitado fora dos roots autorizados bloqueado já na M1A, sem allowlist de pastas em
  `config.json`.
- `/upload` legado endurecido sem mudar o comportamento funcional.
- RuntimeManager passa roots absolutos aos processos; operações críticas sem dependência de `cwd`.
- DOCX/XLSX nunca chegam a parser XML/ZIP sem limites; `defusedxml` preferido só se a M1A.1 provar
  Python 3.9, openpyxl, `DocumentReader`, py2app e build reproduzível — senão, parar para decisão
  humana, sem fallback silencioso; limites de ZIP obrigatórios em qualquer caso.
- Sequência M1A.1 → M1A.5, depois M1B → M1C → M2.

**M1B — verdade da interface atual (G1.4, DEC-069, 2026-10-05):** implementação só depois de
G2 PASS → M1A PASS. Decisões:
- Regra: nunca decisão como execução, preparação como envio, módulo ausente como falha
  temporária, dado não consultado como estado real nem capability futura como disponível;
  decisão, execução, capability e estado sempre distintos.
- Candidatura: "Enviar candidatura" e "Envio bloqueado — rascunho incompleto" removidos, sem CTA
  substituto; "⚠ RASCUNHO — revise antes de usar. O Jarvis não envia candidaturas: o envio é feito
  por você fora do Jarvis."; "Ver rascunho da candidatura"; "✅ Sem problemas factuais
  detectados"; "Editar texto temporariamente" com "Alterações não são salvas."
- Aprovação = decisão, nunca execução, sempre conforme a resposta do Core: "✅ Decisão registrada."
  + "Nada foi executado: o Jarvis não executa ações externas nesta versão."; "⛔ Recusa
  registrada." + "Nada foi executado."; "Não havia aprovação pendente nesta conversa."; pendência
  de ação externa: "Esta ação não é executada pelo Jarvis nesta versão. Aprovar apenas registra sua
  decisão. Você aprova? (sim/não)" (a mutação do Developer fica fora); fila da sidebar e
  Operações → Aprovações somente leitura ("Decida no card da conversa de origem."); unificação na
  M4, sem backend novo na M1B.
- Exceção A aprovada (strings de `_resposta_pendente`, `_resposta_aprovada`, `_resposta_geral`,
  `_resposta_desconhecida` e "E-mails recentes"); exceção B aprovada (`conectado` em `/agents`);
  exceção C rejeitada (contador de propostas oculto).
- Modos: "✨ Automático (escolhe pela mensagem)" com ajuda; "💬 Geral" oculto para novas escolhas;
  "📚 Documentos (leitura local)" com ajuda, sem simular 📎.
- Módulo inexistente: "Ainda não sei fazer isso: este módulo não está disponível nesta versão.",
  sem "tente novamente".
- Operações → Memória com a conversa ativa; Fontes "alimentam o Grafo; o chat ainda não usa Fontes
  diretamente nas respostas"; briefing com "não configurado", "autorização necessária", "parcial"
  e "mais itens não exibidos" só com evidência do payload.
- `@claude`, cota, cloud e integrações não aparecem na M1B (M5); rodapés Claude/local preservados.
- Sequência M1B.1 → M1B.5; preservar "Gerando briefing…", loader, erros reais do Ollama, rodapés,
  análise de candidatura, prévia A4, plano de estudos, DEV-ONLY, Grafo somente leitura e menu
  bar.

**M3 — Meu Dia (G1.5, DEC-070, 2026-10-05):** implementação depois de G2 PASS → M1A PASS → M1B →
M1C → M2. Ajusta a DEC-065 nas seções 6, 8 e 9. Decisões:
- Composição: faixa global (só offline/persistência) → Precisa da sua ação → Briefing de hoje →
  Continuar → estado/modo discreto.
- Precisa da sua ação: só `auth_required` do briefing, com "Como reconectar (método atual)" até a
  M4; aprovações fora da Home até a M4; "Nenhuma ação pendente." / "Não foi possível verificar
  agora."; `acao_necessaria` e `falhas_recentes` fora da M3.
- Briefing manual, nunca ao carregar, só na memória da página; "Gerando briefing…"; `partial`,
  `truncated` e `error_code` honestos; "sem cloud" só com o payload.
- Modo discreto ligado: e-mail, agenda, títulos de pendências, título da conversa e tema do plano
  ocultos; revelar temporário por card/seção.
- Continuar: só a última conversa ("Continuar no Dashboard atual"); plano só se for da mesma
  conversa; nada de candidatura, task ou execução.
- Orb: precedência mantida; degradado só com sinal atual; sem clique até a M4.
- Carregamento: `/health`, `/diagnostics`, `/conversations`, `/study/plans`; sem `/status` e sem
  `/approvals`; nunca `POST /briefing/run` ao carregar.
- Backend congelado (sem endpoint, schema ou mudança no Runtime/Core); política de testes da
  DEC-066 mantida, com a lista obrigatória da DEC-070.

**M4 — Integrações e Sistema (G1.6, DEC-071, 2026-10-05):** implementação depois de G2 PASS →
M1A → M1B → M1C → M2 → M3. Ajusta a DEC-070 (aprovações e contador passam para a M5) e a seção 7
(DEC-065). Decisões:
- Integrações: Contas pessoais (Agenda, Gmail), Fontes (Clima, Notícias), IA opcional (Claude);
  Ollama em Sistema; n8n é infraestrutura; MKB e Pendências fora.
- Vocabulário: Configurado, Não configurado, Autorização necessária, Indisponível e Desligado (só
  com enable/opt-in explícito em OFF: Claude `flag_off`, notícias `news_disabled`); nunca
  Conectado, Online ou Sincronizado sem evidência.
- Estado conhecido: "Último uso OK no briefing das HH:MM" (execução desta instância) × "Último
  estado conhecido no briefing das HH:MM" (reidratado do `briefing_run` em SQLite, só metadados);
  estado histórico nunca vira afirmação atual.
- Conectar/reconectar: opção A (método atual da CLI + "Reiniciar Jarvis"); B rejeitada; C só com DEC
  própria. Desconectar: só o método atual em ajuda. Nenhum restart pela web.
- Sistema: Saúde (mesma função do Orb; Orb clicável → Sistema › Saúde; Ollama "não verificado pela
  interface"), Aprovações (só leitura), Capacidades (`conectado`), Privacidade (afirmações
  comprováveis) e Avançado fechado (Execuções internas do Jarvis, Timeline e Skills por links ao
  Dashboard atual; última falha técnica só como histórico).
- Aprovações: campos aditivos `conversation_id` (join), `encerramento` e `decidable`, sem
  migration; pendência interativa expira no reinício, na exclusão e no descarte da conversa;
  aprovações sem conversa (CLI/n8n) inalteradas e fora do produto; Developer com contrato próprio;
  estados pendente decidível, pendente obsoleta/órfã, aprovada, recusada e expirada; sem botões na
  M4.
- TopBar e Meu Dia sem aprovações até a M5 (`decidable=true` + `conversation_id` válido +
  navegação exata).
- Polling: `/health` no shell; `/diagnostics` ao abrir Integrações/Sistema, após o briefing e ao
  recuperar o foco; sem poll de aprovações, agents, skills ou privacy.

**M5 — Conversa, Estudos, Carreira e Memória (G1.7, DEC-072, 2026-10-05):** implementação depois
de G2 PASS → M1A → M1B → M1C → M2 → M3 → M4. Ajusta a DEC-066 (hash com `conversation_id`), a
DEC-070 (plano de outra conversa em Meu Dia), a DEC-071 ("Abrir conversa" em Sistema ›
Aprovações) e a decisão sobre Job Scout/Career Navigator (fora na M5). Decisões:
- Navegação: `#/conversa/<conversation_id>` (id opaco, formato fechado e limite, codificado, nunca
  caminho nem autoridade); reload e voltar/avançar preservam; id inexistente → "Esta conversa não
  existe mais.", sem criar conversa.
- Lista: nova, 100 mais recentes ("Mostrando as 100 conversas mais recentes."), selecionada,
  título, modo, excluir; sem renomear (não existe), busca, favoritas, tags, pastas ou paginação.
- Modos novos: Automático, Pesquisa, Estudos, Vagas & Carreira; Documentos consolidado em Estudos
  ("Documentos agora faz parte de Estudos." nas conversas antigas, sem mudar o modo persistido);
  Geral oculto.
- Conversa: detalhes do turno sob demanda; "Fontes (N)" e vagas reais com links seguros (só na
  M5, não na M1B); anexos da M1C migrados sem mudar a DEC-067.
- Aprovações: só `decidable=true` + `conversation_id` válido → "Abrir conversa", `🔔 N` e Meu Dia,
  todos para `#/conversa/<id>`; decisão só no ApprovalCard da conversa.
- Estudos: porta de entrada (planos, progresso, próxima etapa, atualização, "Nova conversa de
  estudo"); sem botão de concluir etapa; Meu Dia pode mostrar plano de outra conversa.
- Claude: controle one-shot "Tentar usar Claude nesta pergunta", só em Estudos, equivalente ao
  `@claude`, volta a OFF depois do envio; desabilitado com Claude Desligado, Não configurado, cota
  esgotada, anexo ou outro modo; `@claude` digitado fora de Estudos recebe aviso explícito.
- Carreira: conversar sobre carreira · candidaturas recentes · candidatura assistida (leitura no
  v2; "Criar candidatura no Dashboard atual"); sem Job Scout/Navigator, contador, score ou meta.
- Memória: só o que o Jarvis registrou automaticamente (último tema, última pesquisa) e
  Conhecimento (Fontes e Grafo no Dashboard atual; MKB só como explicação). Sem Projetos,
  Preferências, propostas ou ações de memória; sem proxy de propostas.
- Modo discreto só na Home; exclusão de conversa com o texto fiel aos efeitos; histórico de
  execuções e geração de candidatura no Dashboard atual; nenhum backend novo além da M1C e da M4.

**M2 — Dashboard v2 Foundation (M2.1, DEC-083, 2026-10-19):** discovery somente leitura sobre
`main @ 96ecbeb`; implementação em M2.2 → M2.5, cada uma com gate humano. Ajusta as DEC-065,
DEC-066, DEC-070, DEC-071 e DEC-072. Decisões:
- v2 em `/v2/` durante a M2 e a M3; a raiz `/` só vira v2 depois do PASS do gate da M3 (M3.7);
  `/legacy` criado na M2; a página atual não ganha link para o v2 e não muda.
- Início e Meu Dia fundidos em **Hoje** (`#/hoje`): a M2 cria a fundação, a M3 acrescenta o Meu
  Dia; nenhuma feature futura apresentada como disponível na M2.
- Sidebar da M2: Hoje · Conversas · Sistema, com Integrações dentro de Sistema; sem placeholders
  de Estudos, Carreira, Memória, Voz ou Casa.
- Continuar (só no v2): conversa mais recente com mensagens; CTA "Abrir conversas no Dashboard
  atual", sem promessa de abrir a conversa até a navegação exata; o carregamento da página atual não
  muda; a M5 pode redefinir o contrato de Conversa.
- Vocabulário dos cérebros só no v2; os textos da página atual não mudam por consistência visual.
- Errata (20/10/2026, M2.5): Continuar e Cérebros entraram na M2.5; Continuar sem título nem
  preview (só texto genérico e horário); Ações rápidas rejeitadas por falta de contrato; "Local
  disponível" não é inferido sem evidência canônica; preview rejeitado por privacy-by-default.
- Errata (19/10/2026, implementação): M2.2–M2.4 entregues como Foundation Bundle; rota canônica
  `#/conversa`; `/v2` e `/v2/` servem o v2 e `/v2/index.html` dá 404; HTML com caminhos absolutos
  `/v2/...` e imports JS relativos; abaixo de 1024 px a navegação é horizontal nesta versão; token
  `--jv-on-strong`; timeout da página (7 s) maior que o do proxy (5 s).
- `/health` a cada 30 s com a página visível, na hora ao recuperar o foco e depois de ações
  relevantes; suspenso com a página oculta; um único timer.
