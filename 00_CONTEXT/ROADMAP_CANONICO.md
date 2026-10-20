# JARVIS — Roadmap Canônico de Produto e Engenharia

**Versão 2.1** · Estado reconciliado em 02/10/2026 · Baseline: `main @ 64b9c53`

Este arquivo é a **fonte canônica** de prioridade, sequência e estado do Jarvis (DEC-059). O
DOCX "Roadmap Jarvis Canônico 2026 — v2.0" (30/09/2026, fora do repositório) passa a ser
snapshot/exportação histórica. [`ROADMAP.md`](ROADMAP.md) fica como roadmap legado (Fases 1–5,
trilhas e registro das sub-sprints) e não decide prioridade.

## 1. Regras de governança deste roadmap

- **Estado real prevalece.** Código, `git log`, testes e QA real valem mais que qualquer status
  escrito. Divergência encontrada se corrige aqui, com registro em [DECISIONS.md](DECISIONS.md).
- **Ideia registrada não autoriza implementação.** Itens de backlog, gates futuros e conceitos de
  UX deste documento só viram trabalho com decisão humana explícita para aquele gate.
- **Toda sprint fecha por gate humano**, com evidência (testes herméticos, QA real quando houver
  integração, Product Utility Gate quando houver promessa de utilidade).
- **Leitura antes de escrita; local primeiro; cloud só por opt-in** (orçamento padrão 0); o Brain
  Gateway gera texto, nunca autoriza ação; nenhuma porta pública direta (runtime só em
  127.0.0.1); candidatura, envio e qualquer ação externa irreversível continuam humanos.
- **Sem Sprint 10/11/12.** Ideias novas entram numa sprint existente, no backlog ou num gate
  futuro; nova sprint só com razão arquitetural ou de governança concreta.
- **"Sprint N" sem qualificador significa a numeração deste documento.** As numerações antigas
  estão no glossário (seção 9) e não são renomeadas nos arquivos históricos.

## 2. Estado geral em 02/10/2026

- Baseline `main @ 64b9c53` ("feat(briefing): adiciona Gmail metadata read-only"), árvore limpa.
  Suíte oficial offline (`python3 -m core.tests.suite`, trava de rede): 265 classes, 2.300
  testes, OK (2 skipped), medida na árvore publicada nesse commit.
- Contextual Intelligence congelada (DEC-043). Developer Agent v1 concluído e congelado
  (DEC-031).
- Brain Gateway concluído para o escopo atual: local por padrão; Claude pela assinatura só por
  opt-in `@claude` no Study (DEC-044 a DEC-051).
- Morning Briefing funcional e manual (DEC-052 a DEC-058): pendências locais, clima
  (Open-Meteo), notícias (Agência Brasil), agenda (Google Calendar read-only) e e-mails (Gmail só
  metadados), cada integração Google com projeto, cliente, scope e Keychain próprios. Product
  Utility Gate iniciado em 03/10/2026 e encerrado antecipadamente: **G2 = PASS em 06/10/2026**
  (DEC-073), por decisão do Product Owner baseada no uso real acumulado (6 execuções reais em
  três dias, 3 úteis avaliadas); a janela de sete dias não foi cumprida. O drill de revogação e
  isolamento de fonte segue como checklist operacional final. Modo agendado deferido para a
  Sprint 5B (DEC-064).
- App local (Jarvis.app, menu bar, LaunchAgent, build/instalação com rollback, health e
  diagnóstico) já existe, herdado das sprints legadas.
- UX Bridge: design e documentação do G1 concluídos — especificação canônica e Design Bible
  (DEC-065), arquitetura do Dashboard v2 (DEC-066), Chat Attachments v1 como M1C (DEC-067), M1A —
  Local Web + File Boundary Security (DEC-068), M1B — verdade da interface atual (DEC-069), M3 —
  Meu Dia (DEC-070), M4 — Integrações e Sistema (DEC-071) e M5 — Conversa, Estudos, Carreira e
  Memória (DEC-072). Com o G2 PASS (06/10/2026), a implementação segue a ordem M1A → M1B → M1C →
  M2 → M3 → M4 → M5. **M1A = PASS em 07/10/2026** (baseline de código `main @ 914d89f`; build,
  ship e QA real no `/Applications/Jarvis.app`): os P1 de segurança da DEC-068 foram corrigidos e
  o Jarvis continua só em loopback. **M1B = PASS em 09/10/2026** (Truthfulness — verdade da
  interface atual, DEC-069; baseline de código `main @ 078e002`; build, ship e QA real no
  `/Applications/Jarvis.app`): a UI atual não apresenta decisão como execução, preparação como
  envio, módulo ausente como falha temporária, dado não consultado como estado real nem capability
  futura como disponível; a Candidatura roda em contexto isolado (DEC-075, implementada na M1B.4 e
  validada no QA real da M1B.5). **M1C = PASS em 11/10/2026** (Chat Attachments v1, DEC-067 e
  DEC-076 a DEC-079; baseline de código `main @ c1871e0`; build, instalação e QA real no
  `/Applications/Jarvis.app`; banco operacional no schema v12): anexos locais na Conversa (PDF,
  DOCX, TXT, MD, CSV, XLSX), processados só na máquina, e a conversa que os usa fica marcada como
  somente local ("🔒 Local"). **M1D — OpenAI General via Codex CLI** (DEC-080) e DEC-082
  (disponibilidade persistente do OpenAI) encerradas, conforme o baseline declarado pelo dono em
  19/10/2026 (`main @ 96ecbeb`; registro formal do PASS pendente). Próxima etapa: **M2 — Dashboard
  v2 Foundation** (DEC-083): v2 em `/v2/` durante a M2 e a M3; a raiz `/` só vira v2 depois do PASS
  do gate da M3.

## 3. Mapa das Sprints

| Sprint | Nome | Status v2.1 |
|---|---|---|
| 0 | Contextual Intelligence | Concluída / Congelada |
| 1 | Brain Gateway híbrido | Concluída para o escopo atual |
| 2 | Morning Briefing | **Concluída — G2 PASS em 06/10/2026** (DEC-073; decisão do Product Owner; janela de 7 dias encerrada antecipadamente; drill de revogação como checklist final) |
| — | UX Bridge (Dashboard v2) | Trilha entre Sprint 2 e 3 — não é sprint · design do G1 concluído (DEC-065 a DEC-072); implementação liberada pelo G2 PASS · **M1A PASS em 07/10/2026** (`main @ 914d89f`) · **M1B PASS em 09/10/2026** (`main @ 078e002`) · **M1C PASS em 11/10/2026** (`main @ c1871e0`) · M1D e DEC-082 encerradas (baseline declarado pelo dono: `main @ 96ecbeb`; registro formal pendente); próxima: M2 — Dashboard v2 Foundation (DEC-083) |
| 3 | Voice Gateway | Planejada |
| 4 | Integration Gateway | Planejada — parcialmente antecipada (Calendar/Gmail read-only) |
| 5 | Daily Intelligence + Proatividade | Planejada — sub-gates 5A–5E |
| 6 | Developer Agent | Planejada — v1 existe; reabertura controlada; próxima capability TBD |
| 7 | Distribuição / App | Planejada — parcialmente antecipada pelo app legado |
| 8 | Always-On Infrastructure | Planejada — gateada |
| 9 | Jarvis Home / IoT | Longo prazo |

## 4. Sprints

### Sprint 0 — Contextual Intelligence · Concluída / Congelada

Baseline consolidada em `c2416c7` (DEC-043). Legacy é a única autoridade de rota; Fast/Hybrid em
shadow; Semantic fora do caminho crítico; D.4 não promovida. Nenhuma heurística nova por
perfeccionismo. Correção de defeito que quebre invariante é permitida; reabrir a D.4 exige as
quatro condições da DEC-043 e decisão humana.

### Sprint 1 — Brain Gateway híbrido · Concluída para o escopo atual

Entregue (DEC-044 a DEC-051): Gateway local, barreira de privacidade, orçamento e cost ledger com
hard stop, providers simulados e reliability gate, Claude pela assinatura via Claude Code com
feature flag, cota e diagnóstico, Study como primeiro caller produtivo por opt-in `@claude`
(Product Utility Gate PASS). Nenhuma autoridade de tool foi transferida para a cloud.

"Concluída para o escopo atual" **não** encerra o roteamento cloud futuro: outros providers
(OpenAI/API paga), seleção automática de modelo, novos callers e síntese de texto do briefing
são gates futuros, cada um com decisão própria.

**DEC-080 (aceita em 14/10/2026) — Multi-Brain Subscription Gateway:** OpenAI pelo Codex CLI
oficial, standalone e em versão stable fixada, autenticado pela conta ChatGPT num `CODEX_HOME`
dedicado (`~/.codex-jarvis-general`), sem API key nem API paga. Perfil `openai_general` isolado;
`@openai` explícito por mensagem no Automático e em Estudos, ao lado do `@claude` (Estudos);
padrão local, sem fallback automático para a cloud, 🔒 Local absoluto. Implementação na **M1D**
(M1D.1 contrato → M1D.2 adapter com CLI falso → M1D.3 canário real → M1D.4 `@openai` + Brain
Gateway → M1D.5 UI e build/QA), encerrada conforme o baseline declarado pelo dono em 19/10/2026
(`main @ 96ecbeb`; registro formal do PASS pendente); a M2 vem depois (DEC-083).

**DEC-081 (aceita em 14/10/2026) — proveniência das mensagens:** schema v13 com
`messages.proveniencia` (interna, gravada no próprio INSERT, vocabulário fechado; mensagens antigas
ficam `NULL` e inelegíveis) decide que turnos podem entrar no histórico do OpenAI. A prova isolada
das skills do Codex contra servidor falso local mostrou que elas podem ser desligadas por chaves
oficiais `[skills]`, com `HOME` vazio no processo. Implementação na M1D.1.

**DEC-082 (aceita em 16/10/2026) — disponibilidade persistente do OpenAI:** arquivo dedicado
`brain_openai.json`, ao lado do `config.json` e independente dele (a DEC-060 não muda); sem toggle
no Dashboard nem no banco. Implementação em 082.1 a 082.3; encerrada e operacional conforme o
baseline declarado pelo dono em 19/10/2026 (`main @ 96ecbeb`).

### Sprint 2 — Morning Briefing · Concluída — G2 PASS (06/10/2026)

**Morning Briefing manual read-only. Modo agendado deferido por DEC-064. G2 = PASS em 06/10/2026,
por decisão do Product Owner; janela de sete dias encerrada antecipadamente.**

Entregue: contrato e engine read-only; Runtime manual e botão no dashboard; pendências locais;
clima Open-Meteo; notícias Agência Brasil; Google Calendar read-only
(`calendar.events.owned.readonly`); Gmail metadata read-only (`gmail.metadata`, sem corpo,
snippet ou anexo); OAuth separado e revogável por integração (refresh token no Keychain, access
token só em memória); testes herméticos, mutation testing e QA real PASS de cada fonte externa.
Calendar e Gmail foram antecipados da Sprint 4 para dar dados reais ao briefing.

**MKB "relevante hoje" está deferida** e não bloqueia o fechamento da Sprint 2 enquanto não
existir um contrato determinístico útil. A seção continua `not_configured`; nenhuma heurística é
criada só para marcar o item.

**Modo agendado está deferido para a Sprint 5B** (DEC-064). O v2.0 previa "modo manual e
agendado" na Sprint 2; o v2.1 o omitiu sem decisão, e a DEC-064 formaliza o deferimento. Nenhum
scheduler na Sprint 2, e o modo agendado não bloqueia o fechamento. Execução com o app fechado
continua fora (Always-On, Sprint 8).

**Product Utility Gate (decisão humana):** 03/10/2026 = Dia 1/7. Os dois Morning
Briefings manuais desse dia (13:44 e 14:40) são execuções reais do Dia 1; o protocolo do G0.4
(DEC-063) registra os metadados técnicos e a avaliação subjetiva do usuário em
[`PRODUCT_UTILITY_GATE_SPRINT2.md`](PRODUCT_UTILITY_GATE_SPRINT2.md). Avaliação do usuário: a de
13:44 foi teste técnico/exploratório e não conta; a de 14:40 conta como útil. O Dia 2 (04/10) não
teve execução; as duas da manhã do Dia 3 (05/10, 07:27 e 08:17) contam como úteis. Depois houve
mais duas execuções reais (05/10 19:28 e 06/10 06:54), observadas pelos metadados, sem avaliação
humana individual — não contam como úteis. Exceção à DEC-061: o Dia 1 começou antes
da reconexão OAuth; Calendar e Gmail foram reconectados manualmente em 03/10 (≈ 16:28), antes da
execução seguinte, e isso está registrado como fricção. Rollback do Jarvis.app validado somente
leitura (backup `.bak` íntegro).

**Fechamento — G2 = PASS (06/10/2026, decisão do Product Owner — DEC-073):** o requisito de sete
dias **não foi cumprido** — foi encerrado antecipadamente, no Dia 4/7, por decisão humana depois de
uso real espontâneo em múltiplos dias, e substituído por essa decisão explícita baseada na evidência
acumulada. Placar final: **6 execuções reais em três dias — 3 úteis avaliadas**; o critério de cinco
úteis é coberto pela justificativa equivalente (a decisão do Product Owner), não pelo placar.
Evidência preservada em [`PRODUCT_UTILITY_GATE_SPRINT2.md`](PRODUCT_UTILITY_GATE_SPRINT2.md) (seção
9): utilidade percebida e redução de passos/carga mental nas 3 avaliadas; nenhuma correção
substancial recorrente; latência de 5,1 a 8,0 s, sem `timeout`, aceita com "Gerando briefing…"
visível; `cloud_used=false` e `model_calls=0` em todas, scopes read-only e conteúdo não persistido;
`partial` só por `mkb` `not_configured`, aceito; fricções registradas: reconexão manual de 03/10
(exceção da DEC-061) e aparência da interface (UX Bridge). O drill de revogação e isolamento de
fonte segue como checklist operacional final do fechamento, sem reabrir o gate.

**Critério de conclusão (Product Utility Gate):**
- sete dias de uso real;
- pelo menos cinco execuções úteis, ou justificativa equivalente;
- revisão de qualidade;
- economia de tempo, passos ou carga mental;
- custo e privacidade;
- latência e custo aceitáveis durante uso real — princípio do critério v2.0 preservado pela
  DEC-064, sem threshold novo; o G2 avalia com a observabilidade existente (duração total e por
  seção, falhas/`timeout`, `cloud_used`, `model_calls` e fricções dos sete dias);
- reversibilidade.

Riscos conhecidos observados no gate: seção do Gmail entre ≈ 2,8 e 3,7 s dos 5 s por fonte (P1,
rede lenta → `timeout`; nenhum `timeout` no gate); endereço de e-mail dentro do nome de exibição
do `From`, só no card local (P1); refresh tokens de 7 dias com os projetos Google em "Testing".

### UX Bridge — Dashboard v2 / Personal AI OS · trilha entre Sprint 2 e 3

**G2 PASS em 06/10/2026 (DEC-073): design do G1 concluído; implementação liberada. M1A PASS em
07/10/2026 (`main @ 914d89f`); M1B PASS em 09/10/2026 (`main @ 078e002`); M1C PASS em 11/10/2026
(`main @ c1871e0`); M1D (DEC-080) e DEC-082 encerradas (baseline declarado pelo dono: `main @
96ecbeb`; registro formal pendente); próxima etapa: M2 — Dashboard v2 Foundation (DEC-083).**
Especificação canônica em
[`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) e Design Bible em [`DESIGN_BIBLE.md`](DESIGN_BIBLE.md)
(DEC-065); arquitetura do Dashboard v2 na DEC-066; Chat
Attachments v1 na DEC-067 (rotas HTTP, limites e erros públicos na DEC-076; uso no `/process`,
extração local e retenção na DEC-077; conversa com histórico derivado de anexos e schema v12 na
DEC-078; composer, seleção, reuso e estado local protegido — o contrato da M1C.4 — na DEC-079).

Não é sprint de produto: não cria capability, dado novo nem autoridade; muda a superfície de uso.
Única exceção, por decisão própria: **Chat Attachments v1 (M1C, DEC-067)** — anexos locais na
Conversa (PDF, DOCX, TXT, MD, CSV, XLSX), de uma só conversa e com o Runtime dono do registro e
do arquivo; nunca vão à cloud (`restricted`); na v1, nenhuma gravação na MKB nem ingestão
automática; Automático document-aware, Estudos e Documentos permitidos, demais modos com estado
explícito de não suportado na v1; excluir a conversa remove anexos e arquivos sem deixar conteúdo
do anexo em outros stores. **PASS em 11/10/2026:** M1C.1 `bd1856f` (contrato, persistência e
lifecycle), M1C.2 `3a0b2c7` (HTTP, limites e erros — DEC-076), M1C.3 `a606c0e` (`attachment_ids`
no `/process`, extração local, conversa protegida no schema v12 e um Runtime por banco — DEC-077
e DEC-078), M1C.4 `c1871e0` (📎, prateleira de chips, seleção, reuso e "🔒 Local" — DEC-079)
e M1C.5 = build, instalação e QA real no `/Applications/Jarvis.app` (os seis formatos, lote,
acompanhamento, reuso, remoção, truncamento, erros, barreiras da conversa protegida, restart e
exclusão da conversa; migração real do banco de v10 para v12; rollback ensaiado e documentado na
DEC-078). No fechamento, o passo de testes de `app/build.py` (`test`, `all`, `ship`) passou a
aplicar por conta própria o ambiente offline da suíte oficial: desde a M1C.1 ele só passava com
`JARVIS_ATTACHMENTS_DIR` e as demais variáveis exportadas no shell. Esse contrato offline, fonte
única da suíte e do build, também passou a levar banco, catálogo de projetos, pasta de dados do
app, uploads e anexos para um único espaço temporário por execução, apagado quando ela termina:
o que o shell do operador exporta para esses recursos (`JARVIS_DB_PATH`, `JARVIS_APP_DATA_DIR`,
`JARVIS_PROJECT_CATALOG`, `JARVIS_UPLOADS_DIR`, `JARVIS_ATTACHMENTS_DIR`, `JARVIS_SKILLS_DIR`,
`JARVIS_SKILLS_REGISTRY`) não chega aos testes, e um teste só usa outro banco, raiz ou catálogo
quando ele mesmo troca a variável. `test` e `all` foram executados de shell limpo e de shell
contaminado com sentinelas; `ship` **não** foi executado de ponta a ponta na M1C.5 (as etapas
rodaram em separado: `all`, `install`, smoke e QA real) — ele chama o mesmo passo de testes de
`test` e `all`, o que fica coberto por teste estrutural, não por execução.
A Home deixa de ser principalmente chat e passa a ser central pessoal diária (Meu dia, Conversa,
Estudos, Carreira, Memória, Integrações, Sistema; Projetos fica fora da G3, nem como "Em breve" —
DEC-065). Direção visual: dark, glass discreto,
azul/violeta elétrico com detalhes amarelos, identidade urbana/tecnológica original, sidebar
recolhível, cards, System/Diagnostics separado, avatar pessoal e Orb do Jarvis. Princípio:
"interface futurista, comportamento familiar".

Entregas: Design Bible, mapa de telas, Home, Briefing redesenhado, Chat/input (com anexos desde a
M1C), System, Orb visual básico, avatar, responsividade e acessibilidade.

**Regra da Design Bible:** "A UI nunca apresenta como disponível uma capability que o runtime não
possui ou não tem autoridade para executar." Consequências: nenhum número sem fonte (progresso,
percentuais); lacuna e indisponibilidade sempre visíveis; nada de "Sempre com você" antes do
Always-On; "Automático" é o modo de **roteamento** de conversa que já existe, não proatividade;
Voz e Jarvis Home aparecem desabilitados/"em breve"; Job Scout e Career Navigator não fingem
funcionar (fora da Carreira na M5 — DEC-072, que ajusta o "Em breve" da DEC-065); nenhuma ação
"Candidatar" — candidatura continua humana. Modo discreto ligado por padrão (remetente/assunto de
e-mail e detalhes de agenda ocultos de relance); integrações só com o vocabulário Configurado /
Não configurado / Autorização necessária / Indisponível (DEC-065).

**Orb (visualização de estado, nunca autoridade), pré-voz:** local ativo · processando ·
degradado · offline · erro — derivados do health e das requisições reais do runtime, com
precedência offline > processando > erro > degradado > local ativo (DEC-065). Estados de voz
(ouvindo, transcrevendo, pensando, falando) só entram na Sprint 3.

**P1 conhecidos (não corrigidos durante o G1; risco aceito até o G2 PASS — DEC-068):**
- **Segurança do perímetro web local — corrigido na M1A (PASS em 07/10/2026); achado do G1:** no
  Dashboard (`:3000`), GETs sem validação de `Host` (inclusive proxies de dados pessoais),
  `POST /process`, `/upload` e `/conversations` sem validação de `Host`, `Origin` ou `Content-Type`,
  e nenhuma proteção contra framing; o Runtime (`:8765`) aceita mutações sem checagem também em
  `/conversations`, `/memory/proposals` (inclusive aceitar proposta com `aprovado: true`),
  `/ingest/sources` e `/developer/workspaces`; o anti-CSRF da sprint legada 11 é contornável
  (`Origin` por substring, `Content-Type` ausente aceito). Achado por inspeção, não explorado
  (DEC-066, DEC-068).
- **Fronteira de arquivos — corrigida na M1A (PASS em 07/10/2026), pré-requisito da M1C; achado do
  G1:** o Estudos lê qualquer caminho local citado na mensagem; a ingestão do Runtime roda sem
  confinamento de diretório em produção; o `/upload` checa só a extensão (sem assinatura), confia no
  `Content-Length` e grava seguindo symlink; DOCX/XLSX sem limite de descompressão (zip bomb), com
  expat 2.2.8 no Python do bundle. Achado por inspeção, não explorado (DEC-067, DEC-068).
- **"Enviar candidatura" — corrigido na M1B (PASS em 09/10/2026):** o botão "Enviar candidatura
  (requer aprovação)" do dashboard atual prometia um envio que não existe (aprovado, o Core
  responde `execucao: nao_conectada`). Removido na M1B, sem CTA substituto (DEC-069).
- **Aprovação apresentada como execução — corrigida na M1B (PASS em 09/10/2026; DEC-069):** o gate
  pede aprovação para ações sem executor; o card e a fila marcavam "✅ Aprovado." sem conferir a
  resposta, e a fila decidia na conversa ativa; Operações → Aprovações só alterava o banco e dizia
  passar pelo Core.
- **Candidatura herdava a conversa ativa — P1 de privacidade achado na auditoria da M1B.4,
  corrigido pela DEC-075 (implementada na M1B.4, validada no QA real da M1B.5):** a aba Candidatura
  mandava o pedido pela conversa aberta e herdava o modo dela; em Pesquisa, trechos do caminho
  local, o nome do arquivo e o conteúdo da vaga podiam ir à pesquisa externa, e palavras da vaga
  podiam decidir uma aprovação pendente. Agora roda em contexto descartável próprio.

**M1B (DEC-069):** a UI nunca apresenta decisão como execução, preparação como envio, módulo
ausente como falha temporária, dado não consultado como estado real nem capability futura como
disponível. Candidatura sem envio; aprovação como decisão ("Decisão registrada" só com confirmação
do Core; fila e Operações → Aprovações somente leitura até a M4); Automático, Geral (oculto) e
Documentos com texto honesto; módulo inexistente com mensagem própria; briefing com estados do
payload e "E-mails recentes"; especialistas por `conectado` em `/agents` (exceção B); Memória com a
conversa ativa; contador de propostas oculto (exceção C rejeitada); strings do Core ajustadas
(exceção A); `@claude` e integrações fora (M5/M4). Subfases: M1B.1 P1 candidatura + aprovações →
M1B.2 modos + respostas do chat → M1B.3 briefing + Operações + status → M1B.4 testes consolidados
→ M1B.5 rebuild + QA visual. **PASS em 09/10/2026:** M1B.1 `1bd1201`, M1B.2 `83afe14`, M1B.3
`5cd07dc`, M1B.4 `078e002` (auditoria consolidada; DEC-075 — Candidatura em contexto isolado; causa
dos erros do chat pela lacuna — busca externa, IA local ou genérica — igual na tela e no histórico)
e M1B.5 = build, ship e QA real no `/Applications/Jarvis.app` (Candidatura nos seis modos, com a
saída externa bloqueada e registrada).

**M3 — Meu Dia (DEC-070):** só endpoints existentes (`/health`, `/diagnostics`, `/conversations`,
`/study/plans`), sem endpoint, schema ou mudança no Runtime/Core. Faixa global só para offline e
persistência; "Precisa da sua ação" só com `auth_required` do briefing ("Como reconectar (método
atual)" até a M4), sem aprovações nem contador delas até a M5 (DEC-071); briefing manual, nunca
ao carregar, só na memória da página, com `partial`/`truncated`/`error_code` honestos; Continuar
só com a última conversa — ajustado pela DEC-083: a mais recente com mensagens, com o CTA "Abrir
conversas no Dashboard atual" até a navegação exata da M5 —, plano só se for da mesma conversa;
modo discreto ligado (e-mail, agenda, pendências, título da conversa e tema do plano); Orb
degradado só com sinal atual, sem `falhas_recentes`, e sem clique até a M4. Subfases: M3.1 shell +
estados → M3.2 briefing → M3.3 Precisa da sua ação → M3.4 Continuar → M3.5 modo discreto +
acessibilidade → M3.6 estado/Orb + testes + rebuild + QA real.

**M4 — Integrações e Sistema (DEC-071):** Integrações só leitura (Contas pessoais: Agenda, Gmail;
Fontes: Clima, Notícias; IA opcional: Claude) com Configurado / Não configurado / Autorização
necessária / Indisponível / Desligado (só com opt-in em OFF), "Último uso OK" × "Último estado
conhecido" e reidratação só dos metadados do último `briefing_run`; conectar e desconectar só pelo
método atual da CLI (opção A; menu bar só com DEC própria; OAuth pelo Dashboard rejeitado);
nenhum restart pela web. Sistema com Saúde (mesma função do Orb, que passa a ser clicável),
Aprovações só leitura (`conversation_id` por join, `encerramento`, `decidable`; pendências
interativas expiram no reinício, na exclusão e no descarte da conversa; sem conversa: inalteradas
e fora do produto), Capacidades (`conectado`), Privacidade comprovável e Avançado fechado
(Execuções internas do Jarvis, Timeline e Skills pelo Dashboard atual). Sem endpoint novo nem
migration. Contador e aprovações na Home só na M5. Subfases: M4.1 estado + Integrações → M4.2
Sistema + Saúde + Orb + Capacidades + Privacidade → M4.3 aprovações → M4.4 reservada → M4.5 testes
+ rebuild + QA.

**M5 — Conversa, Estudos, Carreira e Memória (DEC-072):** navegação exata por
`#/conversa/<conversation_id>` (ajusta a DEC-066); lista das 100 conversas mais recentes, sem
renomear, busca ou paginação; modos Automático, Pesquisa, Estudos e Vagas & Carreira (Documentos
consolidado em Estudos; Geral oculto); fontes e vagas reais renderizadas; anexos da M1C migrados;
aprovações decidíveis abrem a conversa exata, com `🔔 N` e Meu Dia (ajusta DEC-070/DEC-071);
Estudos como porta de entrada, com controle one-shot "Tentar usar Claude nesta pergunta" só em
Estudos; Carreira com candidaturas só leitura e geração no Dashboard atual, sem Job Scout ou
Career Navigator; Memória enxuta (registros automáticos; Fontes e Grafo no Dashboard atual; sem
propostas, ações de memória ou MKB como estado); modo discreto só na Home; nenhum backend novo
além da M1C e da M4. Ficam no Dashboard atual: Fontes, Grafo, Tasks, Timeline, Skills detalhadas,
Histórico e geração de candidatura. Subfases: M5.1 Conversa + navegação → M5.2 anexos → M5.3
aprovações + TopBar + Meu Dia → M5.4 Estudos + Claude → M5.5 Carreira → M5.6 Memória → M5.7
integração + testes + rebuild + QA.

**Arquitetura (DEC-066):** Dashboard v2 como assets estáticos em `core/dashboard_assets/`
(estrutura plana, ES modules nativos), sem build frontend nem recurso externo; allowlist com MIME
explícito; CSP estrita com `frame-ancestors 'none'`; `innerHTML` nunca com conteúdo dinâmico
externo ou pessoal; assets provados no bundle pelo `ship` (presença, conteúdo, autoverificação com
o Python empacotado, SHA-256 repositório × bundle).

**M1A (DEC-068):** `Host` exato (`127.0.0.1`/`localhost`, porta igual à real, sem `[::1]` enquanto
IPv4-only); Dashboard como superfície de navegador (`Origin` exato ou ausente) e Runtime como
superfície não-browser (recusa sinal de navegador); allowlist de métodos e `Content-Type` por
rota, sem CORS; `X-Frame-Options: DENY` + `frame-ancestors 'none'`, `nosniff`, `no-store`,
`no-referrer`; `--host` fora de loopback recusado; roots absolutos passados pelo RuntimeManager,
`realpath` + `commonpath`, caminho digitado fora dos roots bloqueado, ingestão confinada, escrita
`0600`, `.part` + rename atômico, assinatura, limites finitos e cleanup determinístico; DOCX/XLSX
nunca chegam a parser XML/ZIP sem limites (`defusedxml` só com prova na M1A.1; se falhar, decisão
humana). Subfases: M1A.1 políticas puras + prova do parser XML → M1A.2 Runtime → M1A.3 Dashboard
boundary → M1A.4 File boundary/uploads/parsers → M1A.5 QA real. **PASS em 07/10/2026:** M1A.1
`20edd87`, parâmetros na DEC-074 (`1b6b711`), M1A.2 `28cfd81`, M1A.3 `7013b7b`, M1A.4 `914d89f`
(inclui caminhos com espaço sob a raiz de uploads do app) e M1A.5 = build, ship e QA real no
`/Applications/Jarvis.app`; `defusedxml` 0.7.1 provado, empacotado e conferido no bundle real.

Gates: durante G1 só design e documentação avançam; a implementação (G3) começa após G2 PASS, em
fases **M1A** (Local Web + File Boundary Security, primeira etapa de código), **M1B** (verdade da
interface atual, só depois da M1A PASS — DEC-069), **M1C** (Chat Attachments v1, funcional
também no dashboard atual — DEC-067), **M2** (Dashboard v2 Foundation — DEC-083: shell em
`/v2` e `/v2/`, tokens, sidebar Hoje · Conversas · Sistema, rotas por hash, Orb básico, polling de
`/health` só com a página visível e link permanente para `/legacy`, sem portar as telas atuais e
sem capability futura, nem como "Em breve") e **M3–M6** (migração funcional e acabamento; a M5
migra a UX de anexos para o v2), com o dashboard atual servido em `/legacy` como rollback até o G3
PASS. A raiz `/` só vira v2 depois do PASS do gate da M3 (M3.7 — DEC-083). O G3 é gate humano com verdade
da interface, paridade, estados, acessibilidade, privacidade, QA real e uso real (mínimo de 2 dias
diferentes e pelo menos 3 sessões reais); P0 ou P1 aberto impede PASS. Só tema escuro na G3.

### Sprint 3 — Voice Gateway · Planejada

ElevenLabs como caminho preferido; push-to-talk; indicação clara de microfone; transcrição
revisável; cancelamento; fallback textual; retenção mínima. Hands-free e wake word continuam
bloqueados. Áudio é dado pessoal: barreira de privacidade, orçamento e opt-in valem como no Brain.

### Sprint 4 — Integration Gateway · Planejada, parcialmente antecipada

Antecipado na Sprint 2: **Calendar read-only ✅**, **Gmail metadata read-only ✅**, OAuth por
integração com Keychain. A Sprint 4 consolida isso num Integration Gateway, sem refazer o que
existe: consentimento; health; revogação; expiração e reconexão; capabilities de leitura e escrita
separadas; integração com o celular (futura); mensagens read-only (futuras); adapters de
integrações educacionais (por exemplo, portal da faculdade). A primeira mutação, isolada, só
depois de uma bateria read-only aprovada. A Sprint 4 não está concluída.

### Sprint 5 — Daily Intelligence + Proatividade · Planejada, sub-gates 5A–5E

Daily Intelligence nasce como read-model/agregação derivada das fontes, sem autoridade nova — não
como "mega agente". Cada sub-gate tem Product Utility Gate próprio.

```
Sources → Daily Snapshot → Daily Intelligence → Home · Morning Briefing ·
                                                Academic Intelligence · Job Scout · Career Navigator
```

- **5A — Daily Snapshot:** agregação do dia a partir das fontes existentes; persistência de
  conteúdo pessoal só com decisão de privacidade própria.
- **5B — Scheduler / Proatividade controlada:** scheduler governado; triggers, relevância,
  prioridade, cooldown, deduplicação, orçamento, sugestões e notificações limitadas. Briefing
  agendado como primeiro caso candidato, sujeito à reavaliação do G2 (DEC-064).
- **5C — Academic Intelligence:** Calendar, tarefas, MKB autorizada e futuras integrações
  educacionais (adapter e autenticação na Sprint 4; inteligência derivada aqui).
- **5D — Job Scout:** até 3 vagas relevantes por dia, deduplicadas, filtradas pelo perfil
  profissional autorizado, com explicação de relevância; abrir, salvar, ignorar ou preparar
  candidatura. **Nunca** candidatura automática, envio automático de currículo ou contato
  automático com recrutador. Antes de qualquer reimplementação, verificar o que já existe: Job
  Hunter no n8n (DEC-009, `03_N8N/`), modo "Vagas & Carreira" com busca sob demanda e Candidatura
  Assistida legada (gera pacote, não envia).
- **5E — Career Navigator:** um próximo passo de carreira por vez (projeto, tema de estudo,
  curso, GitHub, currículo, candidatura, portfólio); nunca lista infinita de recomendações.

### Sprint 6 — Developer Agent · Planejada, reabertura controlada

Developer Agent v1 (Developer 0–9) já existe, concluído e congelado (DEC-031). A Sprint 6 é
reabertura controlada sobre ele; **a próxima capability ainda é TBD** e exige decisão humana. Sem
expansão de autonomia. Preservados: `INVESTIGAR → PROPOR → APROVAR → EXECUTAR → VALIDAR → RELATAR`
e gates separados para processo, escrita, rede, instalação, Git, publicação e secrets.

### Sprint 7 — Distribuição / App · Planejada, parcialmente antecipada

Já existe (sprints legadas 9.5–9.7 e série de endurecimento): Jarvis.app via py2app, menu bar,
LaunchAgent "Iniciar com o Mac", pipeline `app/build.py ship` (preflight → test → build →
validate → install → smoke), instalação com rollback, health e diagnóstico exportável sem PII.
Falta consolidar: atualização, onboarding, operação sem ambiente de desenvolvimento (a
verificar), configuração e health das integrações, integração com providers. O Dashboard v2 não
antecipa a Sprint 7.

Residual registrado na M1C.5, sem tratamento nesta fase: a assinatura ad hoc que o py2app aplica
ao fim do build recebe do `codesign`, no executável `Contents/MacOS/Jarvis` e no bundle como um
todo, a recusa "resource fork, Finder information, or similar detritus not allowed", por causa
de atributos estendidos em `dist/Jarvis.app` (`com.apple.FinderInfo`, ao lado de
`com.apple.fileprovider.fpfs#P`; o repositório fica sob `~/Documents`). O build não falha e o
`validate` passa, mas o resultado varia entre builds do mesmo código: ora o executável fica só
com a assinatura ad hoc do linker e o bundle sai sem `_CodeSignature` (`codesign --verify`: "code
object is not signed at all" — é o caso do build instalado da M1C), ora a assinatura do py2app
entra no executável, com `_CodeSignature/CodeResources`, e a verificação do bundle acusa "a
sealed resource is missing or invalid". Em nenhum dos dois casos o bundle sai com assinatura
válida como um todo. O app instalado abre e funciona nesta máquina; assinatura determinística
do bundle, notarização e build fora de pasta com esses atributos pertencem a esta sprint.

### Sprint 8 — Always-On Infrastructure · Planejada, gateada

Renomeada de "Always-On e Home Server". Sequência obrigatória:

```
Fase A — Hardware Discovery → Go / Go limitado / No Go
→ Architecture Decision Gate (Local × Cloud × Híbrido)
→ Threat / Privacy / Cost Gate
→ protótipo autorizado
```

A máquina antiga disponível (≈ 2 GB de RAM, Windows 7) pode resultar em No Go como servidor
principal; isso **não** autoriza cloud automaticamente. Arquitetura conceitual candidata — Cloud
Node, Home Edge, Mac e iPhone — **não escolhida**. Qualquer mudança para cloud exige gate próprio
para credenciais, dados pessoais, storage, identidade, custo, disponibilidade, backup e threat
model (incluindo o enquadramento do scope restrito `gmail.metadata` no Google). Tokens não são
copiados entre hosts. Nenhuma porta pública direta. A Fase A segue bloqueada até decisão humana.

### Sprint 9 — Jarvis Home / IoT · Longo prazo

Estrutura conceitual: Rooms, Devices, Scenes e Automations. Adapters candidatos: Home Assistant,
MQTT e APIs oficiais de dispositivos. Começa por baixo risco (luzes; possivelmente TV), com
allowlist de dispositivos, preview antes de agir e fail-safe. Cenas candidatas: Jogar, Filme, Boa
noite, Saindo. Smart plug não corta energia de console. Fora: fechaduras, gás, alarmes, cargas
críticas, descoberta irrestrita e automação física sem preview/fail-safe. Depende do host
definido na Sprint 8.

## 5. Sequência e próximos gates

```
main @ 64b9c53
→ G0 — Preparação operacional (gates separados, antes do relógio dos sete dias)
→ G1 — Product Utility Gate da Sprint 2 (7 dias; em paralelo só design/documentação da UX Bridge)
       [Dia 1/7 = 03/10/2026; encerrado antecipadamente em 06/10/2026 por decisão do Product Owner]
→ G2 — PASS (06/10/2026, decisão do Product Owner, DEC-073; checklist final: drill)
→ G3 — UX Bridge: implementação do Dashboard v2 (M1A–M1C, M2–M6; gate humano em UX_BRIDGE_SPEC.md)
       [M1A PASS em 07/10/2026 — main @ 914d89f; M1B PASS em 09/10/2026 — main @ 078e002;
        M1C PASS em 11/10/2026 — main @ c1871e0; M1D — OpenAI General (DEC-080,
        M1D.1–M1D.5) e DEC-082 encerradas — baseline declarado pelo dono, main @ 96ecbeb;
        próxima: M2 — Dashboard v2 Foundation (DEC-083), M2.1 → Foundation Bundle (M2.2–M2.4,
        errata da DEC-083) → M2.5 Hoje (Continuar e Cérebros; build e smoke, sem instalação);
        raiz `/` → v2 só na M3.7]
→ Sprint 3 → Sprint 4 → Sprint 5 → Sprint 6 → Sprint 7 → Sprint 8 → Sprint 9
```

**G0 — Preparação operacional** (cada item é um gate separado): G0.1 ✅ · G0.2 ✅ · G0.3 ✅ ·
G0.4 ✅ · Product Utility Gate: encerrado com G2 PASS em 06/10/2026.
1. configuração persistente para o Runtime/Jarvis.app receber as integrações sem depender de
   `export` do shell — **G0.1 concluído** (DEC-060): `config.json` privado e não secreto em
   `~/Library/Application Support/Jarvis/`; clientes OAuth em `oauth/`; banco do Terminal v10
   adotado como banco operacional do App (v7 antigo preservado em `backups/`); Jarvis.app
   reconstruído e reinstalado; QA pelo Finder PASS, com agenda, Gmail, clima e notícias
   reconhecidos sem `export`. Regra temporária do Product Utility Gate: runtime oficial =
   Jarvis.app; banco oficial = `~/Library/Application Support/Jarvis/jarvis_operational.db`; não
   iniciar runtime pelo repositório durante os 7 dias;
2. política de OAuth em "Testing" (refresh token de 7 dias) e de reconexão — **G0.2
   concluído** (DEC-061): projetos seguem em Testing, scopes inalterados; token expirado ou
   revogado → `auth_required`, sem retry, sem navegador automático, sem apagar token;
   reconexão só manual, logo antes do primeiro briefing do Dia 1 (depois do G0.3 e do G0.4);
   durante o gate, reconexão conta como fricção e `auth_required` é separado de erro técnico;
3. correção do defeito `start_jarvis.py --headless stop` (processos órfãos nas portas 8765/3000)
   — **G0.3 concluído** (DEC-062): registro persistente de posse, identidade forte,
   `foreign_instance`, stop idempotente e restart honesto; rebuild/reinstall e QA real PASS
   (restart, crash/reabertura com recuperação de posse, APP × TERMINAL com exit 3). Lifecycle
   oficial = Jarvis.app pelo menu bar; `start_jarvis.py` não controla o domínio APP e
   `foreign_instance` nunca concede autoridade;
4. protocolo simples de registro das execuções úteis — **G0.4 concluído** (DEC-063): protocolo
   e registro em [`PRODUCT_UTILITY_GATE_SPRINT2.md`](PRODUCT_UTILITY_GATE_SPRINT2.md), só com
   metadados do gate; reaproveita o evento `briefing_run` existente (sem telemetria nova);
   execução útil = benefício concreto relatado pelo usuário no dia e sem correção substancial
   que invalide o resultado, nunca inferida; critérios canônicos do gate sem thresholds novos.

**Se G1 falhar** (não ocorreu: G2 PASS em 06/10/2026)**:** corrigir a Sprint 2 antes de implementar
o Dashboard v2. No fechamento do G2,
se a principal fricção observada for reconexão/expiração de integrações, reavaliar a ordem entre
Sprint 3 e Sprint 4. Se uma das principais fricções for ter de lembrar de executar manualmente o
briefing, reavaliar a ordem do briefing agendado antes de avançar — reavaliação, não autorização
para implementar; sem essa fricção de forma relevante, o agendamento permanece na 5B (DEC-064).

## 6. Backlog explícito e gates futuros

**Backlog explícito (sem prioridade implícita):** contrato determinístico de MKB "relevante
hoje"; notícias de tecnologia (nova fonte, com gate de licença); remover `nextPageToken` não
usado da lista do Gmail (P2); leituras do Gmail em paralelo só se o G1 mostrar timeout (P1); teste
intermitente `TestSemanticShadowRuntimePhaseB` (busca web real); `MODULES.md` com status
desatualizado ("Estrutura prevista"); cenas da Sprint 9; OAuth O1–O4 da DEC-061 (P2: `status`
da CLI por presença e não validade; teste explícito de independência agenda × Gmail;
`invalid_client`/API desligada mapeados como `auth_required`; access token em memória após
revogação); botão "Enviar candidatura (requer aprovação)" prometia envio inexistente (P1 —
corrigido na M1B, PASS em 09/10/2026; DEC-065/DEC-066/DEC-069); aprovação apresentada como
execução no card, na fila e em Operações (P1 — corrigido na M1B, PASS em 09/10/2026; DEC-069); modo
"Geral" com texto fixo da "Fase 2", módulos inexistentes como falha temporária, especialistas não
conectados contados, Memória sem a conversa ativa, contador de propostas sem fonte, Fontes sem aviso
de uso e briefing sem parcial e truncado (P2 — corrigidos na M1B, PASS em 09/10/2026; DEC-069);
residuais da M1B (P2): pendência órfã após reinício — a aprovação restaurada não volta à conversa
de origem (M4) —, pendência de mutação do Developer sem o diff, rota antiga
`POST /approvals/{id}/decision` (só banco, sem uso pela UI; M4) e card de aprovação não
reidratado após recarregar a página; residuais da M1B (P3): briefing "parcial" quando só a MKB não
está configurada, tasks FAILED em alguns pedidos que só pedem aprovação, orientação do Ollama
sobre fontes também em Estudos e heurística `objetivo_de_candidatura_anterior` (uma linha de
experiência como "Estágio … na Empresa X" é lida como objetivo de candidatura anterior e deixa o
rascunho incompleto); residual da M1C (P2): o acompanhamento documental sem anexo, pela memória
de trabalho da conversa, é confiável no caso simples (logo depois do turno com o anexo), mas
perde a referência em acompanhamentos indiretos ou intercalados — só a resposta do turno
anterior entra como contexto, e o modelo local pode inventar conteúdo sobre o documento;
melhorar a recuperação contextual fica para fase posterior de Conversa/Estudos; residuais da
M1C (P3): o modelo local pode repetir o nome do anexo na resposta (fica só nas mensagens da
conversa) e, sobre anexo truncado, arriscar uma resposta apesar do aviso; o botão flutuante
"Operações" cobre parte do "Enviar"; depois de excluir a conversa ativa, o seletor de modo
mostra o modo antigo até existir conversa; unificação de aprovação chat × Operações, com
`conversation_id` e pendências que continuam decidíveis depois de reinício, pré-requisito para
aprovações e contador na Home (contrato e lifecycle na M4, exibição na M5 — DEC-069/DEC-070/
DEC-071); avisos técnicos com janela de tempo (M4 — DEC-070); plano de estudo de outra conversa em
Continuar (M5 — DEC-070); aprovações sem conversa (CLI/n8n) — política futura específica; OAuth
e desconexão iniciados pelo menu bar (opção C) — só com DEC própria; Tasks, Timeline e Skills no
v2 — sem obrigação antes do G3 (DEC-071); MKB inacessível no Jarvis.app porque `MKBAccess("02_MKB")`
resolve o caminho pelo diretório de trabalho, e disponibilidade não exposta em `/diagnostics` (P2 —
DEC-072); contrato seguro de geração de candidatura por referência/id, sem caminho absoluto (DEC
própria — DEC-072); UI de escrita de memória (aceitar, rejeitar, esquecer, corrigir) — só com DEC
própria (DEC-072); expansão do modo discreto além da Home — decisão explícita (DEC-072);
Developer read-only acessível pelo chat (P3 — DEC-069); perímetro web local do Dashboard e do
Runtime sem validação de `Host`/`Origin`/`Content-Type` e sem proteção contra framing (P1 —
corrigido na M1A, PASS em 07/10/2026; DEC-066/DEC-068); fronteira de arquivos — Estudos lê
caminho local arbitrário, ingestão sem confinamento de diretório, symlink/traversal, tipo sem
assinatura, zip bomb e expansão de entidades em DOCX/XLSX, upload sem streaming nem tamanho real
(P1, pré-requisito da M1C — corrigido na M1A, PASS em 07/10/2026; DEC-067/DEC-068); residuais da
DEC-068 (P2): outros usuários do Mac alcançam as portas locais (exigiria autenticação local),
`aprovado: true` declarado pelo cliente em `/memory` e `/ingest`, parsers sem isolamento de
processo, caminho absoluto na resposta do `/upload` legado até a Candidatura migrar,
`/developer/workspaces` ativo no app empacotado.

**Gates futuros:** estados de voz do Orb e, depois, hands-free/wake word (bloqueados); novos
providers cloud, seleção automática e síntese do briefing (sequência da Sprint 1); Daily
Snapshot, scheduler, notificações, Academic Intelligence, Job Scout e Career Navigator (Sprint 5);
celular, mensagens read-only e portal da faculdade (Sprint 4); Hardware Discovery, Cloud Node,
Home Edge e acesso pelo iPhone (Sprint 8); Rooms/Devices/Scenes/Automations (Sprint 9); anexo →
"Adicionar às Fontes" como ação separada; conteúdo de anexo → memória/proposta (ação explícita e
decisão própria, nunca consequência do upload); saída de conteúdo de anexo para cloud (DEC
própria); imagens, OCR, áudio e vídeo como anexo (fora da v1 — DEC-067).

**Rejeitado ou adiado indefinidamente:** botão "Candidatar" ou qualquer candidatura automática;
métricas de progresso sem fonte; "Visão" (câmera) fora de qualquer sprint; "Sempre com você"
antes da Sprint 8; corte de energia de console por smart plug; fechaduras, gás e alarmes.

## 7. Riscos de arquitetura acompanhados

- **Cloud Node:** tira dados pessoais e credenciais do Mac; scope restrito do Gmail processado em
  servidor pode mudar as exigências do Google; exige identidade, cofre de segredos, backup, custo
  e acesso sem porta pública. Risco de "cloud por conveniência" após um No Go do hardware local.
- **Credenciais Google:** expiração semanal em "Testing"; tokens nunca exportados; qualquer scope
  novo (por exemplo, `gmail.readonly`) é gate novo.
- **Dados pessoais na UI:** o Dashboard v2 deixa assunto, remetente e agenda visíveis de relance;
  Daily Snapshot persistido é decisão de privacidade própria.
- **Always-On:** processo 24/7 amplia a superfície de ataque; Windows 7 sem atualização de
  segurança não guarda credencial nem como edge.
- **iPhone:** exige caminho remoto e, para push, serviço externo; começar só por leitura.
- **Home Edge / IoT:** efeitos físicos, tokens de longa duração; allowlist, preview, fail-safe e
  rede local.
- **UX prometendo o que não existe:** mitigado pela regra da Design Bible; a disponibilidade de
  cada capability deve vir do que o runtime declara, não de flags fixas no front.
- **Escopo:** Sprint 5 virar "mega agente"; Dashboard v2 virar Sprint 7 disfarçada.

## 8. Decisões humanas ainda abertas

- Próxima capability da Sprint 6.
- Momento da Fase A (Hardware Discovery) da Sprint 8 — bloqueada nesta versão.
- Reavaliação da ordem Sprint 3 ↔ Sprint 4 no fechamento do G2, se a evidência pedir. Evidência
  registrada no fechamento (06/10/2026): a única reconexão foi a manual prevista de 03/10 (exceção
  da DEC-061), sem `auth_required` no gate; decisão humana pendente.
- Reavaliação da ordem do briefing agendado no fechamento do G2, se ter de lembrar de executar
  manualmente for uma das principais fricções (DEC-064). Evidência registrada no fechamento: nenhuma
  fricção desse tipo; a principal foi visual. Decisão humana pendente.
- Parser XML da M1A: **resolvido** — `defusedxml` 0.7.1 provado na M1A.1 e adotado na DEC-074
  (`requirements-security.txt`, instalado à parte com `--require-hashes`), empacotado e conferido
  no bundle real na M1A.5. O contrato da M1A foi decidido na DEC-068; a arquitetura do Dashboard
  v2, na DEC-066; Chat Attachments v1, na DEC-067.

## 9. Glossário de numerações

Três sistemas antigos convivem no repositório e **não** são renomeados nos arquivos históricos:

| Sistema | Onde aparece | Exemplos |
|---|---|---|
| Fases 1–5 + trilhas | [`ROADMAP.md`](ROADMAP.md) (legado) | Fase 4 — Especialistas; Fase 5 — Evolução |
| Sprints legadas de desenvolvimento | docstrings de `core/` e `app/`, commits até 01/09/2026 | Sprint 5.3 (candidatura assistida), 7.1–8 (dashboard), 9.5–9.7 (app), 11, "pré-sprint 12" |
| Série de endurecimento | `01_DOCUMENTATION/QA_SPRINT2_INSTALL.md`, `SECURITY_SPRINT3.md`, `MEMORY_SPRINT4.md`, `app/instalador.py`, `app/diagnostico.py`, `core/health.py` | "Sprint 2" instalação, "Sprint 3" segurança/health, "Sprint 4" memória |

Numerações internas de trilha continuam válidas dentro da própria trilha: Developer 0–9
(DEC-023/031) e Contextual Intelligence Fases A–D (DEC-032 a DEC-043). Em documento novo, uma
referência antiga deve vir qualificada (por exemplo, "Sprint legada 9.6" ou "Fase 4 do roadmap
legado").

## 10. Histórico de versões

- **v2.0** — 30/09/2026, DOCX externo (não versionado). Snapshot histórico.
- **v2.1** — 02/10/2026, este arquivo (DEC-059): reconciliação com o estado real em
  `main @ 64b9c53`; fonte canônica passa a ser versionada no repositório.
