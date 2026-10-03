# Jarvis Local — Roadmap

> **Documento legado/histórico.** Desde 02/10/2026 a fonte canônica de prioridade, sequência e
> estado é [`ROADMAP_CANONICO.md`](ROADMAP_CANONICO.md) (Roadmap Canônico v2.1, DEC-059). Esta
> página fica como histórico (Fases 1–5, trilhas e registro das sub-sprints) e não decide
> prioridade; em caso de divergência, vale o roadmap canônico e o estado real do projeto.

Status: Planejamento incremental
Regra: cada fase deve entregar valor verificável antes da expansão seguinte

## Fase 1 — Fundação

### Objetivo

Estabelecer a identidade, os limites e os contratos básicos do Jarvis Local.

### Entregas previstas

- Contexto oficial do projeto.
- Arquitetura de referência.
- Princípios e decisões arquiteturais.
- Catálogo inicial de módulos.
- Limites entre IA, MKB, n8n e ferramentas de desenvolvimento.
- Contrato mínimo para solicitações, decisões, aprovações e resultados.
- Critérios de segurança, privacidade e operação local.

### Critério de conclusão

Um desenvolvedor ou uma IA consegue explicar o sistema, suas responsabilidades e seus limites sem depender do histórico das conversas.

## Fase 2 — Conversação

### Objetivo

Criar uma experiência única de diálogo com roteamento central.

### Entregas previstas

- Chat Gateway local.
- Jarvis Core inicial.
- Identificação de intenção.
- Roteamento entre conversa geral e módulos existentes.
- Memória de trabalho limitada à sessão.
- Respostas com indicação de fontes, incertezas e próxima ação.
- Aprovação humana integrada ao diálogo.

### Critério de conclusão

O usuário consegue iniciar uma conversa, pedir ajuda e receber uma resposta do módulo correto sem operar diretamente cada workflow.

## Fase 3 — Conhecimento

### Objetivo

Permitir que o Jarvis consulte conhecimento pessoal e documentos com precisão e rastreabilidade.

### Entregas previstas

- Camada de acesso seletivo à MKB.
- Busca por módulos e fontes oficiais.
- Leitura e resumo de PDFs.
- Pesquisa e comparação de documentos locais.
- Registro das fontes usadas em cada resposta.
- Separação entre memória de trabalho, histórico operacional e fatos oficiais.
- Processo humano para propor atualizações da MKB.

### Critério de conclusão

As respostas baseadas em conhecimento podem ser rastreadas até suas fontes e não transformam inferências em fatos pessoais.

## Fase 4 — Especialistas

### Objetivo

Expandir capacidades por módulos independentes e reutilizáveis.

### Entregas previstas

- Consolidação do Job Hunter como módulo do Jarvis.
- Career Assistant.
- Study Assistant.
- Research Assistant.
- Document Assistant.
- Personal Organization (organização local de tarefas, prioridades e rotinas; lembretes e notificações programadas evoluem na Fase 5).
- Contratos comuns entre Core e especialistas.
- Reutilização de leitura, memória, aprovação e execução.
- Testes específicos por módulo.

### Critério de conclusão

Cada especialista resolve seu domínio sem duplicar infraestrutura nem assumir responsabilidades do Core ou de outros módulos.

## Fase 5 — Evolução

### Objetivo

Melhorar autonomia assistida, experiência de uso e confiabilidade sem perder o controle humano.

### Entregas previstas

- Notificações e resumos programados.
- Interface por voz, se houver benefício comprovado.
- Painel de tarefas, aprovações e resultados.
- Seleção de modelos por custo, privacidade e qualidade.
- Avaliação contínua de respostas e workflows.
- Recuperação de falhas e reprocessamento seguro.
- Sincronização opcional entre dispositivos.
- Novos módulos orientados por necessidades reais.

### Critério de conclusão

O sistema opera de forma estável, observável e extensível, com autonomia proporcional ao risco e sem dependência obrigatória de serviços pagos.

## Trilhas especializadas

Algumas capacidades evoluem em uma trilha própria, paralela às cinco fases acima, porque têm
ciclo de vida e governança distintos. Uma trilha **compõe** o roadmap principal — reusa Core,
Memory, Approval Gate, auditoria e persistência — mas tem numeração independente. As fases 1–5
desta página não são renumeradas nem reinterpretadas por nenhuma trilha.

### Jarvis Developer / Autonomous Workspace

Trabalho assistido sobre repositórios de código explicitamente autorizados, com ciclo
`INVESTIGAR → PROPOR → APROVAR → EXECUTAR → VALIDAR → RELATAR` e capabilities default-deny.

- **Estado: Developer Agent v1 (Developer 0–9) — concluído e congelado** como subsistema
  estável (DEC-031). Correções de defeito são permitidas; qualquer expansão exige novo gate
  humano. Developer 10 não foi iniciado.
- Roadmap, estado implementado, limites, gate final e backlog pós-v1:
  [`01_DOCUMENTATION/DEVELOPER_ROADMAP.md`](../01_DOCUMENTATION/DEVELOPER_ROADMAP.md).
- Decisões arquiteturais: DEC-014 a DEC-031 em [DECISIONS.md](DECISIONS.md).
- Numeração própria: **Developer 0 … 9**. "Developer 3" (Investigation) e "Developer 4"
  (Change Planning) **não** são a Fase 3 (Conhecimento) nem a Fase 4 (Especialistas) desta
  página.

### Contextual Intelligence

- **Estado: congelada** (Fases A–C, D.1–D.4 e hardenings DEC-039/041/042). D.4 não aprovada;
  Legacy é a única autoridade; Fast/Hybrid em shadow; Semantic fora do caminho crítico.
- Estado canônico, QA multi-domínio, baseline, riscos, rollback, condições de reabertura e
  backlog de hipóteses: DEC-043 em [DECISIONS.md](DECISIONS.md).

## Foco atual

- **Fonte canônica de prioridade, sequência e estado (desde 2026-10-02):
  [`00_CONTEXT/ROADMAP_CANONICO.md`](ROADMAP_CANONICO.md)** (Roadmap Canônico v2.1, DEC-059). Ele
  substitui esta página como fonte de prioridade; as fases acima ficam como histórico e critério
  de escopo. O DOCX "Roadmap Jarvis Canônico 2026 — v2.0" (2026-09-30) é apenas snapshot
  histórico.
- **Sprint 0 — Fechamento e congelamento da Contextual Intelligence** (DEC-043): concluída.
- **Sprint 1 — Brain Gateway híbrido, etapa 1.0 (Contract Gate):** contrato proposto em
  [BRAIN_GATEWAY_CONTRACT.md](../01_DOCUMENTATION/BRAIN_GATEWAY_CONTRACT.md) (DEC-044). Sem
  código, sem provider cloud, sem chave e sem gasto.
- **Sprint 1.1 — Brain Gateway local / cloud desligada** (DEC-045): Study passa pelo Gateway com
  provider local; cloud inexistente.
- **Sprint 1.2 — Data Privacy, Minimization & Redaction** (DEC-046): barreira de dados
  (`public`/`personal`/`restricted`, `cloud_eligible`) sem provider cloud.
- **Sprint 1.3 — Budget + Cost Ledger** (DEC-047): hard stop financeiro persistente (schema v10),
  limites padrão 0; nenhum provider cloud, nenhum gasto.
- **Sprint 1.4 — Simulated Cloud Providers & Reliability Gate** (DEC-048): caminho cloud completo
  só com provider simulado injetado (cobrança, retry, circuit breaker, fallback); produção segue
  local. Sprint 1.5 (primeiro provider real) depende de novo gate humano. Voz e Morning Briefing
  não foram iniciados.
- **Sprint 1.5 — Claude pela assinatura** (DEC-049 a DEC-051): provider externo controlado,
  canário no Runtime e Study como primeiro caller produtivo por opt-in `@claude`; Ollama segue o
  padrão e não há seleção automática.
- **Sprint 2.0 — Morning Briefing, Contract Gate** (DEC-052): contrato read-only (seções, estados
  `ok`/`empty`/`unavailable`/`error`, origem e horário por seção), adapter `BriefingSource` sem
  escrita, fontes falsas determinísticas e agregador manual. Sem fonte real, scheduler,
  notificação, voz, modelo, endpoint ou persistência ligada.
- **Sprint 2.1 — Morning Briefing manual no Runtime** (DEC-053): `POST /briefing/run` e botão
  "Gerar briefing" no dashboard; uma execução por vez; resumo em `operational_events` e seção
  `briefing` no diagnostics. Produção sem fontes (seções `not_configured`) e sem fonte falsa.
- **Sprint 2.2 — Primeira fonte real do briefing** (DEC-054): `tarefas_pendencias` a partir das
  pendências locais que o Jarvis já registra (aprovações, propostas de memória, etapas de
  estudo), somente leitura. MKB segue `not_configured` (sem estrutura de "hoje"); clima e
  notícias ficam para o próximo incremento.
- **Sprint 2.2.1 — Clima real** (DEC-055): `clima` pelo Open-Meteo (sem chave, uso pessoal),
  só com localização configurada por ambiente; coordenadas arredondadas; falha do clima não
  afeta as demais seções. QA real com 1 request: PASS.
- **Sprint 2.2.2 — Notícias reais** (DEC-056): `noticias` pelo RSS oficial "Últimas notícias" da
  Agência Brasil, com opt-in `JARVIS_BRIEFING_NEWS=1`; até 5 itens recentes, sem corpo, com
  atribuição e link para a publicação original. QA real com 1 GET: PASS.
- **Sprint 2.3A — Google Calendar read-only** (DEC-057): Auth Gate documentado (scope
  `calendar.events.owned.readonly`, loopback + PKCE S256 + `state`, refresh token no Keychain),
  adapter de agenda, Keychain e fluxo OAuth (`python3 -m core.google_oauth conectar`) prontos e
  testados com fakes; OAuth real conectado e canário real de `events.list` PASS (agenda vazia
  → `empty`).
- **Sprint 2.3B — Gmail read-only, metadata-first** (DEC-058): Privacy & Auth Gate (scope
  restricted `gmail.metadata`, credenciais separadas por integração) e adapter de metadados
  (From, Subject, Date e labels; sem corpo); OAuth do Gmail separado da agenda (variável
  `JARVIS_GOOGLE_GMAIL_OAUTH_CLIENT_FILE`, Keychain `jarvis-local.google-gmail`, CLI
  `python3 -m core.google_oauth --gmail status|conectar|desconectar`) e seção ligada na produção,
  tudo testado com fakes; OAuth real do Gmail conectado (agenda intacta) e canário real PASS: 1
  `messages.list` e 5 `messages.get(format=metadata)`, 5 e-mails exibidos (`ok`), sem corpo.
- **Backlog imediato:** BUG operacional — `start_jarvis.py --headless stop` às vezes não
  reconhece processos existentes após reinícios e deixa Runtime/Dashboard órfãos nas portas
  8765/3000 (`core/runtime_manager.py`). Fora do escopo do briefing; tratar em correção própria.
- A trilha Developer segue congelada (DEC-031) e não é o foco imediato.

## Regras de evolução

- Não iniciar uma fase sem critérios mínimos da anterior.
- Validar um fluxo completo antes de multiplicar módulos.
- Reutilizar componentes antes de criar equivalentes.
- Manter novos recursos desativáveis e independentes.
- Registrar decisões que alterem responsabilidades ou fontes oficiais.
- Medir utilidade, precisão, privacidade e esforço de manutenção.
- Tratar ideias não prioritárias como backlog, não como escopo implícito.
