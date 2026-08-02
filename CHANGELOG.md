# Changelog — Jarvis Local

Registro das mudanças relevantes do Core. Datas no formato AAAA-MM-DD.

## Sprint 6.3 — Persistência operacional local (SQLite)

Status: **concluída e homologada em 2026-08-02**.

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
- Homologação manual concluída com dois reinícios do Runtime: execução recuperada,
  aprovação pendente restaurada, decisão `não` persistida e pendência encerrada.
- Limitação conhecida: se houver múltiplas aprovações pendentes, somente a mais
  recente é restaurada. O banco permanece local e ignorado pelo Git.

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
