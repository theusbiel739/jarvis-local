# Jarvis Developer / Autonomous Workspace — Fase 1 (Workspace de Projetos)

Status: Candidato a QA humano
Versão: 0.1
Escopo: representar e inspecionar um projeto autorizado em modo **somente leitura**.
Nenhuma capability mutável é conectada; nenhum projeto real é aberto automaticamente.

## Objetivo

Permitir que o Jarvis **represente** e **inspecione** um projeto explicitamente autorizado
sem nunca alterá-lo, sustentando futuramente perguntas como "abra o FinanceAI", "qual branch
está ativa?", "esse projeto está limpo?", "qual é a stack?", "quais são os pontos de entrada?",
"existem instruções locais?" e "onde paramos?". Esta fase entrega apenas a **evidência
observável do momento**; interpretação semântica profunda e memória de projeto são Fase 2+.

## Regra central — abrir/inspecionar NÃO muta

Registrar, abrir e fazer snapshot de um projeto não altera arquivos, timestamps evitáveis,
Git index/HEAD/branch/worktree, dependências, lockfiles, configuração, banco, caches ou
processos do projeto. Nenhum comando mutável é necessário para descobrir um workspace. O
gate automatizado de **não-mutação** compara, antes e depois do ciclo completo
(registro + abertura + snapshot + resumo): lista e hashes de arquivos, `HEAD`, branch,
`git status --porcelain`, `git diff --cached` e `git diff` — todos devem permanecer idênticos.

## Componentes (contrato público mínimo)

- **`WorkspaceRegistry`** — registro **explícito** de projetos autorizados (sem descoberta
  irrestrita de disco). `registrar(nome, caminho)`, `obter(id)`, `por_nome`, `listar`,
  `abrir(id)`. Cada projeto tem `project_id` estável derivado do caminho canônico (realpath);
  nomes parecidos com caminhos distintos (FinanceAI × FinanceAI-copy) recebem ids diferentes.
- **`ProjectIdentity`** — identidade imutável: `project_id`, nome lógico, caminho canônico,
  allowlist de leitura, diretórios ignorados, metadados. `politica()` devolve a fronteira.
- **`ProjectSnapshot`** — evidência somente-leitura do momento: `project_id`, caminho,
  `timestamp`, existência/acessibilidade, stack detectada, Git (repo?/branch/HEAD/detached/
  clean/staged/unstaged/untracked/commit), instruções locais, pontos de entrada, avisos e
  **proveniência** por campo. Não se renova sozinho: `desatualizado(agora, ttl)` sinaliza
  frescor — um snapshot antigo não é apresentado como estado atual sem indicação.
- **`GitReader`/`GitSnapshot`** — inspeção Git somente leitura (ver abaixo).
- **`StackEvidence`** / **`LocalInstruction`** — evidência explicável de stack e de arquivos
  de instrução.
- **`resumo_onde_paramos(snapshot)`** — separa **estado atual observável** de
  **histórico/inferência** (ver "Onde paramos?").

## Detecção de stack (heurística e explicável)

Por marcadores objetivos no diretório raiz; um projeto pode ser multi-stack:

- **Python:** `pyproject.toml`, `requirements*.txt`, `setup.py`, `setup.cfg`, `Pipfile`, `environment.yml`.
- **JavaScript/TypeScript:** `package.json`, `tsconfig.json`, `jsconfig.json`, `vite.config.*`, `next.config.*`, `deno.json`.
- **Java:** `pom.xml`, `build.gradle`, `build.gradle.kts`, `gradlew`, `settings.gradle(.kts)`.

Não executa instalação, package manager nem build; não carrega dependências.

## Estado Git somente leitura

`GitReader` roda **apenas** subcomandos read-only (`rev-parse`, `status --porcelain`, `log -1`),
com `git -C <raiz>`, argv estruturado, **sem shell**, `timeout` e captura limitada de saída.
Todo comando passa pelo classificador de `core.code_policy`: se não for `READ_ONLY`, é
recusado (fail-closed). Detecta repo sim/não, branch, HEAD, HEAD destacado, clean/dirty e as
listas staged/unstaged/untracked. **Proibido** (não existe caminho de código para tal):
`add`, `commit`, `checkout/switch`, `reset`, `restore`, `clean`, `stash`, `pull`, `fetch`,
`push`, `merge`, `rebase`, `tag`. Sem rede.

## Instruções locais

Detecta arquivos de instrução/documentação (`README*`, `AGENTS.md`, `CLAUDE.md`,
`CONTRIBUTING*`, equivalentes) **dentro** do workspace autorizado, registrando caminho
relativo, tamanho e se é carregável. Respeita o boundary; **não segue symlink**; arquivos
acima de `MAX_INSTRUCTION_BYTES` (256 KiB) são registrados mas **não carregados**. Não há
interpretação semântica (Fase 2).

## Boundary e segurança de path

Cada projeto é contido por `core.code_policy.PathPolicy` (`realpath` + `commonpath`),
reutilizado da Sprint 10. Default deny quando não se prova que o recurso está **dentro** da
raiz. Defende contra: `../` traversal, symlink escape (diretório e arquivo, incluindo cadeias
aninhadas), caminhos absolutos fora, caminho inexistente/inacessível, e projeto A alcançando
recurso de B. A varredura nunca segue symlinks.

## Limites de varredura (inventário leve — não é indexador da Fase 2)

- Profundidade: `MAX_DEPTH = 4`.
- Arquivos por snapshot: `MAX_FILES = 2000` (excedente → aviso de truncamento).
- Instrução carregável: `MAX_INSTRUCTION_BYTES = 256 KiB`.
- Diretórios ignorados: `.git`, `node_modules`, `.venv`, `venv`, `dist`, `build`, `target`,
  `coverage`, `__pycache__`, caches equivalentes.
- Symlinks nunca são seguidos.

## Auditoria e proveniência

Snapshot e negações de boundary são eventos auditáveis via `core.audit.AuditTrail` (com
redação de PII/segredos). Cada campo do snapshot carrega a origem da informação
(`proveniencia`): filesystem, marcadores de stack, git read-only, varredura contida.

## "Onde paramos?" nesta fase

Não existe Project Memory na Fase 1. O resumo separa explicitamente:

- **Estado atual observável:** branch/HEAD atuais, mensagem do commit atual, status Git,
  stack, instruções locais, estrutura superficial autorizada, metadados objetivos.
- **Histórico/inferência:** declaradamente insuficiente — não se afirma qual era a próxima
  tarefa por inferência fraca. Exemplo de saída honesta: *"branch main, HEAD abc123, working
  tree limpa; commit '…'. Não há evidência suficiente nesta fase para afirmar a próxima tarefa."*

Essa honestidade é parte do produto.

## Riscos residuais

- Somente leitura e somente em memória: não há persistência do registro, autenticação de
  quem autoriza o projeto, nem watch de mudanças (TOCTOU entre snapshot e uso posterior).
- Detecção de stack/pontos de entrada é heurística por evidência de arquivos, não semântica.
- `git status` pode atualizar o cache de stat do índice; os invariantes de não-mutação
  verificados (HEAD/branch/porcelain/diffs/hashes de arquivo) permanecem intactos.

## Depende de fases futuras

- **Fase 2:** Project Memory, interpretação semântica de instruções, índice/CodeIndex.
- **Fase 3:** terminal seguro / execução; **Fase 7:** integração operacional real.
- Abertura de projeto **real** e QA correspondente são autorizados separadamente.

## Explicitamente NÃO implementado nesta fase

Edição/patch de código, terminal genérico, instalação, build, execução de testes de projetos
reais, Git mutável, commit, push, pull/fetch, rede, secrets, Project Memory, CodeIndex/RAG/
embeddings/vector DB, agente programador operacional, Supervisor novo, Always-On, servidor,
Sprint 12 e voz.

## Referências

- `core/workspace.py` — implementação somente leitura da Fase 1.
- `core/code_policy.py` — `PathPolicy` (boundary) e `classificar_comando` (git READ_ONLY).
- `core/audit.py` — auditoria/redação reutilizadas.
- `01_DOCUMENTATION/DEVELOPER_CONTRACT.md` — contrato da Fase 0 (preservado).
