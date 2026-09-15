# Jarvis Developer — Trilha canônica e estado consolidado

Status: **DEVELOPER AGENT v1 — CONCLUÍDO / BASELINE CONGELADA** (Developer 0–9) — ver §13
Escopo: trilha Developer / Autonomous Workspace — do contrato à mutação controlada, validação
pós-patch e Agentic Debug Loop v0, com terminal read-only garantido no execution boundary
Histórico de consolidação: `018739f` (ciclo mutável, Developer 0–8) · `e5bfa1e` (Developer 9,
G-D9 aprovado) · checkpoint final do v1 (hardening do terminal + este fechamento documental)

> **Estado canônico.** O Developer Agent v1 = **Developer 0–9** está concluído e congelado como
> subsistema estável (DEC-031). **G-D9 — Agentic Debug Loop v0: APROVADO** (§12). O terminal
> read-only é garantido no próprio execution boundary (DEC-030, §4). Qualquer expansão exige
> novo gate humano; Developer 10 **não** foi iniciado.

Este documento existe para que uma auditoria futura responda, **somente pelos arquivos do
projeto**, três perguntas: o que o Jarvis Developer consegue fazer hoje, quais são seus
limites e quando este ciclo foi considerado pronto.

## 1. Relação com o roadmap principal

`00_CONTEXT/ROADMAP.md` descreve a maturidade do **produto** em cinco fases — Fundação,
Conversação, Conhecimento, Especialistas, Evolução (DEC-012). Essa numeração **não muda** e
**não é reinterpretada** por este documento.

O Jarvis Developer é uma **trilha especializada e paralela**, com governança própria
(ciclo `INVESTIGAR → PROPOR → APROVAR → EXECUTAR → VALIDAR → RELATAR`, capabilities
default-deny, aprovação vinculada). Ele **compõe** o roadmap principal — reusa Core,
Approval Gate, Memory, Auditoria e Persistence — mas evolui em etapas próprias.

Leia assim:

- "Fase 3" sem qualificador = **Conhecimento** (roadmap principal).
- "Fase 4" sem qualificador = **Especialistas** (roadmap principal).
- "Developer 3" = **Investigation** (trilha Developer).
- "Developer 4" = **Change Planning** (trilha Developer).

### Nomenclatura de implementação (dívida histórica, encerrada aqui)

Durante a implementação das três últimas etapas foram usados, em docstrings e mensagens de
commit, os rótulos **"Fase 3.1", "Fase 3.2" e "Fase 4.2"**. Esses rótulos **nunca**
corresponderam às Fases 3 e 4 do roadmap principal, nem às etapas Developer 3 e 4 — foram
nomes internos de trabalho. A partir desta consolidação, a numeração canônica da trilha é a
da tabela abaixo, e os rótulos antigos ficam registrados apenas como equivalência histórica.

## 2. Etapas da trilha Developer

| Etapa | Nome | Documento | Nome de implementação | Estado |
|---|---|---|---|---|
| Developer 0 | Contrato e default deny | `DEVELOPER_CONTRACT.md` | Fase 0 | implementado |
| Developer 1 | Workspace de Projetos (read-only) | `DEVELOPER_WORKSPACE.md` | Fase 1 | implementado |
| Developer 2 | Codebase Intelligence | `DEVELOPER_CODEBASE.md` | Fase 2 | implementado |
| Developer 3 | Investigation / Self-Inspection | `DEVELOPER_INVESTIGATION.md` | Fase 3 | implementado |
| Developer 4 | Change Planning | `DEVELOPER_PLANNING.md` | Fase 4 | implementado |
| Developer 4.5 | Runtime Read-Only Integration | `DEVELOPER_RUNTIME_INTEGRATION.md` | Fase 4.5 | implementado |
| Developer 5 | Patch Proposal / Diff Preview | `DEVELOPER_PATCH_PROPOSAL.md` | Fase 5 | implementado |
| Developer 5.1 | Autorização de workspace (runtime + chat) | `DEVELOPER_RUNTIME_INTEGRATION.md` | Fase 5.1 | implementado |
| Developer 5.2 | Precedência Developer + análise semântica grounded | `DEVELOPER_RUNTIME_INTEGRATION.md` | Fase 5.2 | implementado |
| Developer 5.3 | Project Catalog (nome/alias → caminho) | `DEVELOPER_RUNTIME_INTEGRATION.md` | Fase 5.3 | implementado |
| **Developer 6** | **Terminal Seguro read-only** | este documento, §4 | "Fase 3.1" | implementado |
| **Developer 7** | **Mutação controlada (`SubstituirTexto`)** | este documento, §5 | "Fase 3.2" | implementado |
| **Developer 8** | **Validação pós-patch declarada** | este documento, §6 | "Fase 4.2" | implementado |
| **Developer 9** | **Debug Loop v0 — análise pós-falha + próxima tentativa com nova aprovação** | este documento, §12 | — | implementado; **G-D9 APROVADO** (QA humano) |

**Developer Agent v1** = **Developer 0 … 9** (DEC-031). O gate do ciclo mutável (Developer 0–8,
em `018739f`) está em §9; o gate do Debug Loop (G-D9) em §12; a fronteira oficial, o gate final
e o backlog pós-v1 em §13.

## 3. O que o Jarvis Developer faz hoje (capabilities implementadas)

Todas as afirmações abaixo são verificáveis no código da baseline congelada do Developer
Agent v1 e cobertas pela suíte oficial (`core/tests/test_core.py`).

### Leitura e compreensão

- **Workspace autorizado** — `core/workspace.py`. Registrar/abrir/snapshot não muta arquivos,
  índice Git, HEAD, branch, dependências nem caches.
- **Project Catalog persistente** — `core/project_catalog.py`. Lista **explícita** de projetos
  conhecidos em `data/project_catalog.json` (env `JARVIS_PROJECT_CATALOG`). Não é scanner:
  nunca varre Home/Desktop/Documents/volumes. Arquivo corrompido → fail-closed (catálogo vazio,
  flag `corrompido`, arquivo preservado, escrita recusada).
- **Resolução por nome/alias** — aliases explícitos ou derivados deterministicamente
  (`TechBridge` → `{techbridge, tech bridge}`). Sem fuzzy. Ambiguidade → pergunta explícita.
- **Codebase Intelligence** — `core/codebase.py`. Python por `ast`; Java/JS/TS por heurística
  textual marcada como `heuristica`. Nunca importa nem executa código do projeto.
- **Investigation** — `core/investigation.py`. Separa OBSERVADO / HIPÓTESE / INFERÊNCIA /
  LACUNA. Nunca transforma import em "chamada em runtime".
- **Planning** — `core/planning.py`. Produz `ChangePlan` com Minimal Change Set, impacto
  conservador e `plan_signature`.
- **Patch Proposal** — `core/patch_proposal.py`. Diff unificado real (via `difflib`, em
  memória) do conteúdo verdadeiro. `proposal_signature` exclui UUID/timestamp.

### Execução read-only

- **Terminal Seguro read-only** — `core/command_executor.py` (`SafeCommandExecutor.executar`).
  A propriedade read-only é garantida **no execution boundary** pela política estrita
  `code_policy.validar_somente_leitura` (argv completo, allowlist por programa/subcomando/opção).
  Resultado real ou negação da policy aparecem na mensagem do chat. Ver §4.
- **Classificação de comandos** — `core/code_policy.py` (`classificar_comando`): `READ_ONLY`,
  `TEST`, `WRITE_SANDBOX`, `DESTRUCTIVE`, `NETWORK`, `INSTALL`, `VCS_PUBLISH`, `DEPLOY`,
  `UNKNOWN` (fail-closed). Rotula por binário/subcomando — **necessária, mas não suficiente**
  para executar: os boundaries exigem também a política estrita.

### Mutação

- **Uma única operação de escrita: `SubstituirTexto`** — `core/mutation_executor.py`. Ver §5.
- **Diff/proposta sempre antes da escrita**; a proposta não escreve nada.
- **Approval Gate humano** — `core/approval.py` + `DeveloperApprovalGate`
  (`core/developer_contract.py`). Sem segundo sistema de aprovação.
- **Identidade canônica da aprovação** — o id mostrado na resposta, o persistido no ledger e o
  resolvido pelo "sim" são o **mesmo** `approval-…`; `/approvals` fica sincronizado.
- **Uso único** — a prova é consumida na decisão; reuso é negado.
- **Isolamento por conversa** — pendência aberta em A não é aprovável em B.

### Validação e depuração

- **Validação pós-patch declarada** — `core/post_patch_validation.py`. Ver §6.
- **Agentic Debug Loop v0** — `core/debug_loop.py`. Após `VALIDATION_FAILED`: evidência grounded
  → hipótese → sugestão → parada; a próxima tentativa só com ação humana e **nova** aprovação;
  `RESOLVED` quando a validação fica verde. Ver §12.

## 4. Developer 6 — Terminal Seguro read-only

`core/command_executor.py` · capability de auditoria `process.execute.readonly`

Executa `argv` **estruturado** (nunca string de shell) com `shell=False`, `cwd` preso à raiz do
workspace autorizado.

**Garantia canônica (DEC-030): read-only é garantido no próprio execution boundary, não pelo
tradutor.** O boundary decide pelo argv COMPLETO, independentemente de quem o montou
(`traduzir_intencao`, um argv futuro vindo de LLM, texto do usuário) e de o binário instalado ser
BSD ou GNU. Camadas, todas obrigatórias e fail-closed:

1. classe canônica `READ_ONLY` (`code_policy.classificar_comando`);
2. **política estrita** `code_policy.validar_somente_leitura`: allowlist explícita por
   programa, subcomando, opção e tipo de valor. Programa, subcomando, opção, valor ou forma
   desconhecidos → negado. A allowlist de binários do executor é **derivada** dessa política;
3. `_argv_seguro`: metacaracteres, caminho absoluto, `~`, traversal `..`, escape por symlink — e
   agora também sobre os **caminhos que chegam por valor de opção** (ex.: `find -newer X`) e
   pathspecs após `--`.

| Programa | Formas aceitas (todo o resto é negado) |
|---|---|
| `pwd`, `ls`, `cat`, `wc`, `stat`, `file`, `diff`, `cut` | flags explícitas de leitura; sem `ls -L`, `cat -`, `file -C/-m/-z`, opções de `stat` |
| `head`, `tail` | `-q -v`, `-n N`, `-c N`; sem `-f/-F/--follow` |
| `grep`, `egrep` | flags de busca, `-e`, contagens, `--include/--exclude/--exclude-dir=`; sem `-R`, `-f`, `-P` |
| `rg` | flags de busca, `-e`, `-g/--glob=`, `-t/--type=`; sem `--pre`, `--pre-glob`, `-z`, `-L`, `--hostname-bin` |
| `find` | `[-P] caminho…` + só primárias de **seleção** (`-name -iname -path -ipath -type -maxdepth -mindepth -size -mtime… -newer(contido) -perm -user -group -links -print -print0 -prune -empty -not ! -a -o -depth -xdev -mount`); caminho explícito obrigatório; sem `-exec*`, `-ok*`, `-delete`, `-fprint*`, `-fls`, `-printf`, `-L/-H/-follow` |
| `git` | só `status`, `rev-parse`, `log`, `diff`, `show`, `ls-files` e `branch` **em modo listagem**, cada um com allowlist de opções; sem `--output`, `--ext-diff`, `--textconv`, `--no-index`, pathspec mágico ou `rev:path`, e sem operandos em `branch` |

Opções capazes de **escrita** (`git … --output=`, `find -fprint0`), **alteração de
estado** (`git branch <nome>/-D/-m`) ou **execução secundária** (`rg --pre`, `find -exec`,
drivers de diff externos) são negadas mesmo quando o binário-base é de leitura. Programas sem
política própria (ex.: `sort`, `uniq`, `tree`, `sed`, `awk`) não executam.

**Git endurecido.** Toda execução git read-only roda com `GIT_OPTIONAL_LOCKS=0` (o `git status`
não reescreve o `.git/index`), `core.fsmonitor=false` e sem `GIT_DIR`, `GIT_WORK_TREE`,
`GIT_INDEX_FILE` e `GIT_EXTERNAL_DIFF`; em `diff`, `log` e `show` o boundary injeta
`--no-ext-diff --no-textconv`.

**Um boundary, dois pontos de execução.** `SafeCommandExecutor` (terminal) e `GitReader`
(`core/workspace.py`, snapshot do Developer 1) reutilizam a **mesma** política e o mesmo
ambiente git. Nenhum outro caminho de produção executa comando READ_ONLY.

**Regra para evolução.** Qualquer implantação futura (Linux, Home Server, Always-On) **deve**
reutilizar este mesmo boundary; nenhum argv — inclusive vindo de LLM — pode contornar
`validar_somente_leitura`. Não se considera uma opção segura só porque o binário instalado não a
implementa.

**Resultado visível.** A mensagem do chat mostra o `argv`, o exit code e o stdout real
(redigido, até 1500 caracteres, com aviso de truncamento); com exit ≠ 0, também o stderr (até
300). Um argv negado aparece como `NEGADO pela política somente-leitura (motivo). Nada foi
executado.` Quando existe `resultado["execucao"]`, a resposta não cai no inventário genérico.

Controle de processo: `subprocess.Popen(..., start_new_session=True)` em novo process-group;
timeout e cancelamento matam o **grupo** (`os.killpg`), sem órfãos. Saída bounded:
`MAX_STDOUT_BYTES = 64 KiB`, `MAX_STDERR_BYTES = 16 KiB`, com flag de truncamento.
Timeout padrão 10 s, teto 60 s (`EXEC_TIMEOUT_MAX`).

Não escreve, não aplica patch, não faz Git mutável, rede, install nem secrets.

## 5. Developer 7 — Mutação controlada (`SubstituirTexto`)

`core/mutation_executor.py` + `DeveloperRuntime.preparar_mutacao` / `executar_mutacao_aprovada`
· capability `write`

Única operação mutável conectada. Ciclo:

```
pedido → proposta/diff (ZERO escrita) → WAITING_APPROVAL
      → aprovação humana explícita ("sim")
      → revalidação → escrita atômica → EXECUTED
```

Revalidações **antes** de qualquer escrita, nesta ordem:

1. `conversation_id` da pendência confere;
2. `project_id` confere com o workspace resolvido;
3. `ApprovalProof` revalidada (assinatura do plano + da operação, TTL, uso único);
4. `DeveloperPolicy.avaliar` — só `write` está habilitada;
5. **TOCTOU**: `source_sha256` aprovado é reconferido contra o disco imediatamente antes de
   escrever; divergência → `STALE` e **zero** escrita;
6. o conteúdo resultante é conferido contra o `new_sha256` aprovado.

Escrita: `tempfile.mkstemp` no diretório do alvo + `os.replace` (atômica), com `os.chmod`
restaurando o modo original — **permissões preservadas**. Após escrever, relê e valida;
divergência ou erro de releitura → **rollback** para o conteúdo anterior.

Estados do executor: `EXECUTED` · `STALE` · `DENIED` · `FAILED`.

**Fingerprint da operação** (`fingerprint_substituicao`) vincula arquivo + `source_sha256` +
hash de `de` + hash de `para` + nº de ocorrências. Mudar qualquer um invalida a aprovação.

Boundary de escrita por `PathPolicy` (`realpath` + `commonpath`): `..`, caminho absoluto e
symlink que escapa da raiz são negados.

## 6. Developer 8 — Validação pós-patch declarada

`core/post_patch_validation.py` + `SafeCommandExecutor.executar_validacao`
· capability de auditoria `process.execute.test`

Roda **somente** depois de uma escrita que chegou a `EXECUTED`. Se a escrita não ocorreu,
nenhuma validação roda (`validacao = None`) — teste jamais executa antes da aprovação.

**Seleção fail-closed.** A validação não é inventada por LLM, não é descoberta por heurística e
não é lida de README. Vem de uma única fonte estrutural: o manifesto
**`.jarvis/validacao.json`** dentro do workspace autorizado, lido via `PathPolicy`
(`read_globs` exato; symlink/`..` negados).

```json
{"versao": 1,
 "validacoes": [{"alvos": ["calculadora.py"],
                 "argv": ["python", "-m", "unittest", "-v", "test_calculadora"]}]}
```

`alvos` são globs (`fnmatch`) sobre o caminho relativo alterado; entrada sem `alvos` é o
default. Escolhe-se a **primeira** entrada que casa, na ordem declarada. Limites:
manifesto ≤ 64 KiB, ≤ 20 entradas, `argv` ≤ 12 tokens.

**O manifesto declara intenção, não concede privilégio.** O `argv` declarado ainda passa por:
classe canônica `TEST` (`python -m unittest|pytest`), allowlist `_TEST_BINS`
(`python`, `python3`), `argv[0]` sem `/`, `_argv_seguro` (metacaracteres, traversal, absoluto,
`~`, symlink) e `cwd` preso à raiz. Um `python`/`python3` nu é resolvido para `sys.executable`
— não se confia no PATH. Timeout padrão 20 s, teto 60 s; mesma captura bounded do §4.

Estados observáveis:

| Estado | Significado |
|---|---|
| `VALIDATED` | validação executou e `exit code == 0` |
| `VALIDATION_FAILED` | validação executou e `exit code != 0` (ou timeout/cancelamento) |
| `VALIDATION_UNAVAILABLE` | nenhuma validação segura declarada/aplicável — **nada executado** |
| `VALIDATION_DENIED` | declarada, mas recusada pela política — **nada executado** |

Evidência devolvida: `argv` efetivo, `rc`, `stdout`, `stderr`, `duracao_ms`, `timed_out`,
`cancelled`, flags de truncamento, `motivo`, `origem`, `manifesto`.

### Ausências deliberadas

- **Sem rollback automático por teste falho.** `VALIDATION_FAILED` mantém a alteração aplicada.
  O estado observável é "mudança aplicada + validação falhou". O rollback transacional existe
  apenas para falha **da própria escrita** (§5).
- **Sem auto-fix.** Uma validação negativa nunca aplica outro patch, nunca re-executa e nunca abre
  aprovação sozinha. *Até Developer 8* ela também não investigava. **Desde Developer 9 (DEC-028)**
  o turno da falha faz uma análise **somente leitura** e pode deixar uma hipótese pronta; propor a
  próxima tentativa exige pedido humano explícito, e aplicá-la exige **nova** aprovação (§12).
- **`VALIDATION_UNAVAILABLE` não é falha de segurança** e não dispara rollback.

### Separação de capabilities

Aprovar uma escrita **não** autoriza executar nada, e executar uma validação **não** autoriza
escrever, commitar, dar push, instalar ou acessar rede. São capabilities distintas, com
allowlists e registros de auditoria distintos. A validação não cria nem consome
`ApprovalProof`.

## 7. Fronteira: o que **não** está implementado

Negado hoje pelo código, por classificação ou por ausência de executor:

| Item | Situação na baseline congelada do v1 |
|---|---|
| Mutação multi-arquivo | `preparar_mutacao` envia **uma** `SubstituirTexto` |
| Criar arquivo novo | `NovoArquivo` existe só como **proposta**; sem executor |
| Remover arquivo | `RemoverArquivo` existe só como **proposta**; sem executor |
| Renomear arquivo | não existe em nenhuma camada |
| Formatters / linters | nenhum binário de formatação no allowlist |
| `git add` | não classificado → `UNKNOWN` → negado |
| `git commit`, `git push`, `tag`, `merge`, `rebase` | `VCS_PUBLISH` → nunca automático |
| `git reset`, `clean`, `gc`, `prune` | `DESTRUCTIVE` → negado |
| `git fetch/pull/clone/remote` | `NETWORK` → negado |
| Branches / worktrees | `core/worktree.py` e `core/code_agent.py` existem como protótipo antigo e **não são importados por nenhum módulo de produção** |
| Política de working tree suja | não existe |
| Tratamento de conflitos | não existe |
| Auto-fix / mutação automática após falha | não existe — ausência deliberada (§6, §12) |
| Hipótese por LLM no Debug Loop | não existe — v0 é determinístico (§12) |
| Rollback automático por `VALIDATION_FAILED` | não existe — ausência deliberada (§6) |
| Instalação de dependências, rede, secrets, deploy | `INSTALL` / `NETWORK` / `DEPLOY` → negados |

Disponíveis em modo leitura, pelo boundary estrito (§4): `git status`, `git rev-parse`,
`git log`, `git diff`, `git show`, `git ls-files` e `git branch` (só listagem). `git blame`,
`git cat-file`, `git describe` e `git worktree` **não** fazem parte da allowlist.

## 8. Dívidas conhecidas (registradas, não implementadas)

| # | Dívida | Severidade | Observação |
|---|---|---|---|
| D-1 | ~~Mutação pendente não sobrevive a restart~~ **resolvida por DEC-029** | — | Desde Developer 9, aprovações Developer vinculadas pendentes são **expiradas** no boot (`recusada`, `decisao = expirada_reinicio`) em vez de restauradas como pendência genérica. Texto original preservado abaixo como histórico. |
| D-1 (histórico) | Mutação pendente não sobrevive a restart | não bloqueante | `runtime.restaurar_aprovacao_pendente` restaura o registro do ledger e `working.solicitacao_pendente`, mas **não** `working.mutacao_pendente` (RAM-only). Consequência: após restart, um "sim" cai no caminho genérico — **nenhuma escrita ocorre** (fail-closed, uso único preservado, sem pendência fantasma), porém o usuário recebe resposta de "aprovada" sem que nada tenha sido aplicado. É lacuna de UX/observabilidade, não de segurança. |
| D-2 | Sem sandbox adicional para execução de testes | não bloqueante | Contenção atual: `cwd` + `shell=False` + process-group + timeout + allowlist `TEST`. Rodar teste executa código do próprio projeto — inerente à capability. |
| D-3 | Sem allowlist de environment | não bloqueante | O subprocesso de validação herda o env do runtime. O caráter offline é garantido pela allowlist (nenhum binário de rede executável), não por isolamento. |
| D-4 | Manifesto de validação vive dentro do workspace | não bloqueante | Quem escreve no workspace escreve o manifesto. Dano limitado pela classe `TEST` (sem escalonamento). Alternativa futura: declarar a validação no Project Catalog, fora do workspace. |
| D-5 | `proxima_acao_sugerida.acao = "requer_aprovacao_e_fase5"` | cosmética | Valor de envelope com nomenclatura obsoleta; nenhum consumidor depende dele. Não alterado para preservar o envelope. |
| D-6 | `MANIFESTO_REL` usa `os.path.join` | cosmética | Em Windows produziria `\` e não casaria com o `fnmatch`. Irrelevante no alvo (macOS/POSIX). |
| D-7 | Dívida P2 de auditoria Developer (Developer 0) | não bloqueante | `target` e `state` ainda não são campos estruturados do evento de negação da policy. Herdada de `DEVELOPER_CONTRACT.md`. |
| D-8 | `resp_autorizado` devolve `"persistente": False` | cosmética / observabilidade | `DeveloperRuntime.autorizar` persiste no Project Catalog por padrão (`persistir=True`), logo o campo é factualmente errado. O **texto** da mensagem foi corrigido nesta consolidação; o campo do envelope **não** foi alterado porque corrigi-lo exigiria calcular o resultado real da persistência — mudança de lógica, fora do escopo de uma consolidação documental. Nenhum consumidor conhecido lê o campo. |
| D-9 | Sem autenticação da pessoa aprovadora | não bloqueante | Herdada de `DEVELOPER_CONTRACT.md` (riscos residuais). O Approval Gate identifica a decisão e a conversa, não a identidade humana. |
| D-10 | Debug Loop v0 tem uma única estratégia de hipótese | não bloqueante | Só `REGRESSAO_DA_TENTATIVA_ANTERIOR`. Falhas que não foram causadas pela tentativa anterior escalam (correto, mas limitado). Estratégias grounded adicionais (inclusive assistidas por LLM com validador determinístico) ficam para etapa futura. |
| D-11 | Sessão de depuração não sobrevive a restart | não bloqueante (deliberado) | Estado em RAM; após reinício a sessão não é retomada e a aprovação pendente é expirada (DEC-029). A trilha permanece em `executions`/`operational_events`. Retomar exigiria reconstruir `ApprovalProof` — proibido. |
| D-12 | Proposta da próxima tentativa exige um turno humano extra | não bloqueante (deliberado) | `_bookkeeping_aprovacao` persiste uma ação de aprovação por turno e a identidade canônica exige um id por turno; abrir a aprovação B no mesmo turno que resolve A deixaria A fantasma. |
| D-13 | Ledger mostra aprovação expirada no reinício como `recusada` | cosmética | O dashboard só conhece `pendente/aprovada/recusada`; o motivo real fica na coluna `decisao`. |
| D-14 | `/approvals/{id}/decision` resolve só o ledger | não bloqueante (pré-existente) | Endpoint do dashboard não passa pelo Core; para mutação Developer, a execução continua exigindo o "sim" na conversa. Fora do escopo do Debug Loop. |
| D-15 | Caminho TEST sem política de opções | P2 | O argv declarado no manifesto passa pela classe `TEST` e pela contenção de operandos, mas não por allowlist de opções: `pytest --junitxml=/abs` poderia escrever fora do workspace. Parte do risco aceito de executar código de teste do projeto (D-2/D-4). |
| D-16 | Eventos `developer.debug.*` do `AuditTrail` só em RAM | P3 | A trilha durável é `executions` (snapshot `debug`) + `operational_events` (`debug_<estado>`). |
| D-17 | `solicitacao_id` do evento `debug_waiting_approval` | P3 | Gravado com o id interno do comando de depuração, não com o `approval-…` do turno; rastreável por `request_id` e `sessao_id`. |
| D-18 | Resumo genérico da aprovação em `messages` | P3 | Turnos de proposta ficam como "Esta ação é sensível. Você aprova?"; o texto completo está em `executions`. Pré-existente. |
| D-19 | Fingerprint não recalculado na execução + corrida residual de symlink | P3 | A pendência (RAM, só construída por `preparar_mutacao`) não é re-hasheada contra a prova no instante da escrita; troca de alvo por symlink entre releitura e `os.replace` exige atacante local. |
| D-20 | Só runners Python (`unittest`, `pytest`) na validação | não bloqueante | Outros ecossistemas de teste ficam para expansão futura. |
| D-21 | Configuração local do repositório git | P3 | Comandos definidos em `.git/config` (ex.: `filter.<x>.clean`) ainda podem ser acionados por `status`/`diff`; exige escrita local prévia. fsmonitor, ext-diff e textconv já são neutralizados. |
| D-22 | `classificar_comando` segue grosseiro | P3 | Rotula `sed`/`awk`/`echo` como READ_ONLY; hoje só rotula (ex.: `code_agent`). Todo boundary de execução exige a política estrita. |
| D-23 | DEC-014 a DEC-022 com status "Candidata a aprovação humana" | governança | Etapas Developer 0–5.3 foram exercitadas nos QAs, mas não há aceitação humana explícita registrada nessas decisões. |

## 9. Gate do ciclo mutável controlado (Developer 0–8, `018739f`)

Registro histórico do gate que encerrou o ciclo mutável em `018739f`, antes do Developer 9. O
gate **final** do Developer Agent v1 (0–9) está em §13.

### Gate funcional (QA humano pelo dashboard real, workspaces sintéticos)

| # | Critério | Evidência |
|---|---|---|
| G-1 | Proposta não escreve | inventário pós-proposta idêntico ao PRE (sha256) |
| G-2 | Escrita exige aprovação humana explícita | estado `WAITING_APPROVAL` persistido antes de qualquer escrita |
| G-3 | Happy path completo | `WAITING_APPROVAL → EXECUTED → VALIDATED`, `rc = 0` |
| G-4 | Negative path completo | `WAITING_APPROVAL → EXECUTED → VALIDATION_FAILED`, `rc = 1` |
| G-5 | Zero mutação fora do alvo aprovado | arquivos-controle com sha256 inalterado nos dois QAs |
| G-6 | Permissões preservadas | alvo permanece `0644` após escrita atômica |
| G-7 | `/approvals` sincronizado | 2 registros `approval-*`, ambos `aprovada`, **0** pendências fantasma |
| G-8 | Uso único | 2 eventos `mutacao EXECUTED`, um por QA; reuso da prova negado |
| G-9 | Sem auto-fix | **0** execuções e **0** eventos após a validação falhar |
| G-10 | Sem rollback automático por teste falho | `rolled_back = False`; alteração permanece no disco |

### Gate de engenharia

| # | Critério | Resultado em `018739f` |
|---|---|---|
| G-11 | Suíte unit | 1468 testes OK |
| G-12 | Suíte integração | 400 testes OK |
| G-13 | `python -m compileall core` | exit 0 |
| G-14 | `pip check` | sem dependências quebradas |
| G-15 | `git diff --check` | limpo |

### Gate de governança

| # | Critério | Situação |
|---|---|---|
| G-16 | Contrato documentado (DEC-011) | este documento |
| G-17 | Decisões arquiteturais registradas | `DECISIONS.md` DEC-023 … DEC-027 |
| G-18 | Numeração sem colisão com o roadmap principal | §1 e §2 |
| G-19 | Módulos no catálogo | `00_CONTEXT/MODULES.md` e `core/README.md` |
| G-20 | Sem afirmação falsa de estado em código/documentação | §10 |

## 10. Correções de estado aplicadas nesta consolidação

Antes de `018739f`, código e documentação ainda descreviam a trilha como somente leitura. As
afirmações abaixo eram falsas e foram corrigidas **sem alterar lógica**:

- `core/developer_runtime.py` — docstring de módulo e de classe diziam "fluxo Developer SOMENTE
  LEITURA … sem conectar nenhuma capability mutável";
- `core/developer_runtime.py` — `_resp_mutacao` respondia ao usuário que "a execução/aplicação
  (Fase 5) NÃO está conectada"; e o aviso do caminho read-only dizia "execução (Fase 5) não
  conectada";
- `01_DOCUMENTATION/DEVELOPER_RUNTIME_INTEGRATION.md` e `DEVELOPER_PATCH_PROPOSAL.md` —
  afirmavam, no presente, que a execução não estava conectada.

Os documentos das etapas Developer 0–5.3 **descrevem o estado da sua própria etapa** e foram
preservados como registro histórico; onde afirmavam um estado presente hoje falso, receberam
uma nota apontando para este documento.

**Fechamento do Developer Agent v1.** Removidas as afirmações que ficaram falsas depois do QA do
G-D9 e do hardening do terminal: "G-D9 pendente / aguardando QA humano", "Developer v1 =
Developer 0…8", a descrição do terminal por três barreiras (§4) e `git blame` como disponível
(§7).

## 11. Referências

- `core/developer_contract.py` — contrato, capabilities, policy, Approval Gate (Developer 0)
- `core/workspace.py` · `core/codebase.py` · `core/investigation.py` · `core/planning.py` ·
  `core/patch_proposal.py` — Developer 1–5
- `core/project_catalog.py` — Project Catalog (Developer 5.3)
- `core/developer_runtime.py` — adaptador runtime↔Developer (Developer 4.5 em diante)
- `core/command_executor.py` — Terminal Seguro + execução de validação (Developer 6 e 8)
- `core/code_policy.py` — `PathPolicy`, classificador de comandos e política estrita `validar_somente_leitura` (DEC-030)
- `core/mutation_executor.py` — mutação controlada (Developer 7)
- `core/post_patch_validation.py` — validação pós-patch (Developer 8)
- `core/approval.py` · `core/audit.py` · `core/persistence.py` — reusados, não duplicados
- `core/debug_loop.py` — Debug Loop v0 (Developer 9)
- `00_CONTEXT/DECISIONS.md` — DEC-014 … DEC-031
- `00_CONTEXT/ROADMAP.md` — roadmap principal do produto (numeração independente)

## 12. Developer 9 — Debug Loop v0 (análise pós-falha + próxima tentativa com nova aprovação)

`core/debug_loop.py` · decisões **DEC-028** (loop) e **DEC-029** (restart fail-closed) ·
capability de auditoria `developer.debug`

### Posição

Primeiro passo do Agentic Debug Loop. Reusa, sem duplicar: `DeveloperRuntime.preparar_mutacao`
(proposta + diff), Approval Gate e `ApprovalProof` (Developer 0/7), TOCTOU e escrita atômica
(Developer 7), validação declarada (Developer 8), leitura com boundary (`patch_proposal`),
`WorkingMemory` por conversa, `AuditTrail`, `OperationalHistory` e a persistência de `executions`.

### Regra de ouro

**Uma aprovação = uma mutação.** `VALIDATION_FAILED` não autoriza outro patch. O módulo não
escreve, não executa comando, não chama `executar_mutacao_aprovada`, não consome nem emite
`ApprovalProof` e não avalia policy. A única interação com o gate é **retirar** (`decidir(False)`)
uma proposta que divergiu da hipótese.

### Fluxo

```
tentativa N aprovada → EXECUTED → VALIDATION_FAILED
   └─ mesmo turno, somente leitura: DebugSession
        evidência → hipótese grounded → HYPOTHESIS_READY   (nenhuma aprovação aberta)
        ou → ESCALATED (motivo)
humano: "prepare a próxima tentativa"
   └─ grounding reconferido no disco → preparar_mutacao → WAITING_APPROVAL (aprovação NOVA)
humano: "sim"   → fluxo normal Developer 7 + 8 → RESOLVED | nova análise | ESCALATED
humano: "não"   → STOPPED (tentativa_rejeitada_pelo_humano)
humano: "pare a depuração" → STOPPED (encerrada_pelo_humano)
```

### Estados da sessão

| Estado | Significado |
|---|---|
| `HYPOTHESIS_READY` | hipótese grounded pronta; **nenhuma** aprovação aberta |
| `WAITING_APPROVAL` | próxima tentativa proposta; aguarda **nova** aprovação |
| `RESOLVED` | a última tentativa validou (exit 0) |
| `ESCALATED` | parou por orçamento, evidência, repetição ou divergência — humano decide |
| `STOPPED` | encerrada por decisão humana (rejeição ou comando) |

Cada tentativa registra: número, origem (`humano`/`debug_loop`), hipótese que a originou,
arquivo, `de`/`para`, `source_sha256`, `new_sha256`, diff, `approval_id`, estado da mutação,
estado da validação e evidência extraída. O snapshot vai em `resultado["debug"]` de cada resposta.

### Evidência (somente o que a validação produziu)

`rc`, timeout/cancelamento, `argv`, testes que falharam (unittest/pytest), mensagens de exceção
(redigidas), frames de traceback **dentro** do workspace (frames externos são descartados), resumo,
excerto e `fingerprint` (rc + testes + mensagens).

### Hipótese v0 — `REGRESSAO_DA_TENTATIVA_ANTERIOR` (determinística, sem LLM)

Aceita somente se **todas** forem verificáveis: (1) tentativa anterior `EXECUTED` +
`VALIDATION_FAILED` com sinal de teste (timeout nunca vira hipótese); (2) **vínculo** entre falha e
arquivo alterado — frame no arquivo, ou módulo de teste que falhou importando o módulo alterado
(lido read-only); (3) o disco ainda contém exatamente o `new_sha256` da tentativa; (4) desfazer a
troca reproduz **exatamente** o `source_sha256` anterior. A hipótese carrega as evidências citadas
e a lacuna explícita ("o estado anterior não foi validado nesta sessão").

### Orçamento e parada (valores do v0)

| Limite / detecção | Valor | Motivo de parada |
|---|---|---|
| Tentativas (inclui a do humano) | 3 | `orcamento_tentativas_esgotado` |
| Duração da sessão | 1800 s | `orcamento_tempo_esgotado` |
| Arquivos distintos alterados | 3 | `orcamento_arquivos_esgotado` |
| Mesma hipótese de novo | — | `hipotese_repetida` |
| Mesmo patch, ou conteúdo que já falhou | — | `patch_repetido` |
| Mesma falha em tentativas consecutivas | — | `falha_repetida` |
| Sem sinal de teste / timeout | — | `evidencia_insuficiente` |
| Sem vínculo falha↔arquivo | — | `falha_sem_vinculo_com_arquivo_alterado` |
| Arquivo mudou fora da sessão | — | `arquivo_alterado_fora_da_sessao` |
| Proposta divergente da hipótese | — | `proposta_invalida` |

`hipótese A → falha X → hipótese A` e `patch A → falha → patch A` terminam em `ESCALATED`, nunca
em repetição.

### Persistência e reinício

A sessão vive na `WorkingMemory` da conversa (RAM). Após reinício: a sessão **não** é retomada;
aprovações Developer pendentes são **expiradas** no boot (DEC-029); "sim" não executa nada;
"prepare a próxima tentativa" responde fail-closed (`developer_debug_sem_sessao`). A trilha fica
em `executions` (snapshot `debug`) e `operational_events` (`debug_<estado>`).

### Correção de corretude na validação (Developer 8)

Cada validação Python roda com `PYTHONPYCACHEPREFIX` apontando para um diretório **novo e vazio**,
descartado ao final. Motivo: o CPython invalida `.pyc` por mtime em segundos + tamanho; uma escrita
no mesmo segundo e com o mesmo tamanho (exatamente o que uma reversão produz) reaproveitava
bytecode stale e a validação julgava código que não estava no disco. Efeito colateral positivo: a
validação deixa de criar `__pycache__/` no workspace.

### Gate G-D9 — Agentic Debug Loop v0: **APROVADO**

Fluxo entregue: `VALIDATION_FAILED` → evidência grounded → hipótese → sugestão da próxima
tentativa → **parada** → ação humana → nova proposta → **nova** aprovação → nova mutação → nova
validação → `RESOLVED` quando verde. Não há auto-fix, não há auto-rollback após falha de teste,
não há reutilização de `ApprovalProof`, toda tentativa exige nova aprovação, há orçamento e
deduplicação, e o restart não retoma nenhuma autorização executável.

| # | Critério | Evidência |
|---|---|---|
| D9-1 | Falha gera hipótese grounded **sem** mutação e **sem** aprovação | testes automatizados + QA humano (janela falha→pedido: 0 execuções, 0 eventos, 0 aprovações) |
| D9-2 | Próxima tentativa só com pedido humano + **nova** aprovação | testes + QA humano (`approval-ad94c6ab1c9f` ≠ `approval-2152e93ac580`) |
| D9-3 | Aprovação da tentativa N não autoriza N+1 | testes + QA humano (assinaturas distintas, 1 execução por aprovação) |
| D9-4 | Happy path `FAILED → HYPOTHESIS_READY → WAITING_APPROVAL → EXECUTED → VALIDATED → RESOLVED` | QA humano pelo dashboard, sessão `dbg-f34ada36bf0d`: T1 exit 1 → T2 exit 0 → `RESOLVED`; workspace de volta ao sha anterior |
| D9-5 | Paradas: rejeição, encerramento, orçamento, repetição, stale, falta de evidência | testes automatizados |
| D9-6 | Restart entre tentativas: sem fantasma, sem retomada, sem execução | teste automatizado HTTP + restart |
| D9-7 | Validação não usa bytecode stale | teste automatizado + QA (sem `__pycache__` no workspace) |
| D9-8 | QA humano pelo dashboard | **aprovado** e checkpointado em `e5bfa1e` |

## 13. DEVELOPER AGENT v1 — CONCLUÍDO / BASELINE CONGELADA

Fronteira oficial (DEC-031): **Developer Agent v1 = Developer 0–9.** O subsistema está congelado
como estável. Correções de defeito são permitidas; **qualquer expansão de capability exige novo
gate humano** e decisão registrada. Developer 10 **não** foi iniciado.

### Capacidades entregues

| # | Capability | Onde |
|---|---|---|
| 1 | Project Catalog persistente | `project_catalog.py` · DEC-027 |
| 2 | Autorização explícita de workspace | `developer_runtime.autorizar` · DEC-021/022 |
| 3 | Boundary / `PathPolicy` | `code_policy.PathPolicy`, `workspace` |
| 4 | Leitura e análise grounded | `workspace`, `codebase`, `investigation`, `planning` |
| 5 | Análise semântica grounded | `developer_runtime.analisar_semantica` (Developer 5.2) |
| 6 | Terminal read-only seguro (strict boundary) | `command_executor` + `validar_somente_leitura` · DEC-024/030 |
| 7 | Proposta / diff de patch | `patch_proposal` · DEC-020 |
| 8 | Approval Gate humano | `approval`, `DeveloperApprovalGate` |
| 9 | `ApprovalProof` vinculada à operação e de uso único | `developer_contract` · DEC-025 |
| 10 | Proteção TOCTOU | `mutation_executor` (`source_sha256`/`new_sha256`) |
| 11 | Mutação controlada (`SubstituirTexto`) | `mutation_executor` · DEC-025 |
| 12 | Escrita atômica | `mkstemp` + `os.replace` |
| 13 | Preservação de permissões | `os.chmod` antes do `os.replace` |
| 14 | Rollback técnico (falha da própria escrita) | `mutation_executor._rollback` |
| 15 | Validação pós-patch | `post_patch_validation` · DEC-026 |
| 16 | Manifesto de validação com execução `TEST` allowlisted | `.jarvis/validacao.json`, `executar_validacao` |
| 17 | Timeout / cancelamento / limites de saída | `SafeCommandExecutor` (process-group, 64/16 KiB) |
| 18 | Agentic Debug Loop v0 | `debug_loop` · DEC-028 |
| 19 | Nova aprovação por tentativa | `DebugLoop.preparar_proxima` → `preparar_mutacao` |
| 20 | `RESOLVED` quando a validação fica verde | `DebugLoop.apos_execucao` |
| 21 | Persistência / auditoria operacional | `executions`, `approvals`, `operational_events`, `AuditTrail` · DEC-029 |

### Gate final

| # | Critério | Evidência |
|---|---|---|
| F-1 | Gate do ciclo mutável (Developer 0–8) | §9, `018739f` |
| F-2 | G-D9 — Agentic Debug Loop v0 | §12, QA humano, `e5bfa1e` |
| F-3 | Hardening do terminal read-only no boundary | QA humano pelo dashboard no TechBridge: `git status`, `head README.md` e `find *.html` com resultado real; `find -fprint0 …` **negado** antes de qualquer execução; TechBridge PRE×POST idêntico (sha, modo, mtime, `.git/index`, HEAD) |
| F-4 | Resultado do terminal visível no chat | mesmo QA: saída real e negação explícita na mensagem |
| F-5 | Suíte unit | 1468 OK (skipped=2) |
| F-6 | Suíte integração | 434 OK |
| F-7 | `compileall` · `pip check` · `git diff --check` | OK |
| F-8 | Governança | DEC-030 e DEC-031 registradas; roadmap, módulos e READMEs coerentes com o código |

### Backlog pós-v1 (dívidas aceitas — nenhuma reabre Developer 10)

| Classe | Itens |
|---|---|
| **v1.x** (defeito ou polimento, sem nova capability) | D-12 turno humano extra para preparar a tentativa · D-14 `/approvals/{id}/decision` só no ledger · D-15 política de opções no caminho TEST · D-16 `AuditTrail` de debug em RAM · D-17 `solicitacao_id` do evento de debug · D-18 resumo genérico em `messages` · D-19 fingerprint/symlink · D-22 classificador grosseiro · D-5, D-6, D-7, D-8, D-13 |
| **v2** (nova capability, exige novo gate) | D-10 múltiplas estratégias de hipótese (inclusive assistidas por LLM com validador determinístico) · seleção entre propostas · D-11 persistência e retomada controlada da `DebugSession` · D-20 outros ecossistemas de teste · novas operações mutáveis (multi-arquivo, criar/remover/renomear) |
| **Infra futura** (Linux / Home Server / Always-On) | D-2 sandbox para execução de testes · D-3 allowlist de environment · D-4 manifesto fora do workspace · D-21 configuração local do git · reutilização obrigatória do boundary estrito (§4) |
| **Governança futura** | D-9 autenticação da pessoa aprovadora · D-23 aceitação humana explícita das DEC-014 a DEC-022 |
