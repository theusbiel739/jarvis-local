# Jarvis Developer — Trilha canônica e estado consolidado

Status: consolidação documental do baseline `018739f`
Escopo: trilha Developer / Autonomous Workspace — do contrato à mutação controlada com
validação pós-patch
Última consolidação: commit `018739f` (`feat(developer): adiciona validacao pos-patch controlada`)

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

**Developer v1 (mutável controlado)** = Developer 0 … 8. É o ciclo cujo gate de encerramento
está definido em §9.

## 3. O que o Jarvis Developer faz hoje (capabilities implementadas)

Todas as afirmações abaixo são verificáveis no código em `018739f` e cobertas pela suíte
oficial (`core/tests/test_core.py`).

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
  Ver §4.
- **Classificação de comandos** — `core/code_policy.py` (`classificar_comando`): `READ_ONLY`,
  `TEST`, `WRITE_SANDBOX`, `DESTRUCTIVE`, `NETWORK`, `INSTALL`, `VCS_PUBLISH`, `DEPLOY`,
  `UNKNOWN` (fail-closed).

### Mutação

- **Uma única operação de escrita: `SubstituirTexto`** — `core/mutation_executor.py`. Ver §5.
- **Diff/proposta sempre antes da escrita**; a proposta não escreve nada.
- **Approval Gate humano** — `core/approval.py` + `DeveloperApprovalGate`
  (`core/developer_contract.py`). Sem segundo sistema de aprovação.
- **Identidade canônica da aprovação** — o id mostrado na resposta, o persistido no ledger e o
  resolvido pelo "sim" são o **mesmo** `approval-…`; `/approvals` fica sincronizado.
- **Uso único** — a prova é consumida na decisão; reuso é negado.
- **Isolamento por conversa** — pendência aberta em A não é aprovável em B.

### Validação

- **Validação pós-patch declarada** — `core/post_patch_validation.py`. Ver §6.

## 4. Developer 6 — Terminal Seguro read-only

`core/command_executor.py` · capability de auditoria `process.execute.readonly`

Executa `argv` **estruturado** (nunca string de shell) com `shell=False`, `cwd` preso à raiz do
workspace autorizado. Gate em camadas, todas fail-closed:

1. classe canônica do comando precisa ser `READ_ONLY` (`code_policy.classificar_comando`);
2. binário precisa estar em `_EXEC_BINS` (`ls cat head tail wc stat file pwd find grep egrep rg
   diff sort uniq nl cut tree basename dirname realpath`), ou ser `git` com subcomando de
   leitura;
3. `_argv_seguro`: recusa metacaracteres (`; | & < > $ ` ( ) \n \r`), caminho absoluto, `~`,
   traversal `..`, escape de boundary por symlink, `find -exec/-delete/-L`, `grep -R`.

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
- **Sem auto-fix e sem Debug Loop.** Uma validação negativa não investiga, não gera novo patch,
  não re-executa e não abre nova aprovação. A próxima decisão é humana
  (`proxima_acao_sugerida.acao = "revisar_validacao_falha"`).
- **`VALIDATION_UNAVAILABLE` não é falha de segurança** e não dispara rollback.

### Separação de capabilities

Aprovar uma escrita **não** autoriza executar nada, e executar uma validação **não** autoriza
escrever, commitar, dar push, instalar ou acessar rede. São capabilities distintas, com
allowlists e registros de auditoria distintos. A validação não cria nem consome
`ApprovalProof`.

## 7. Fronteira: o que **não** está implementado

Negado hoje pelo código, por classificação ou por ausência de executor:

| Item | Situação em `018739f` |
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
| Debug Loop / auto-fix | não existe — ausência deliberada (§6) |
| Rollback automático por `VALIDATION_FAILED` | não existe — ausência deliberada (§6) |
| Instalação de dependências, rede, secrets, deploy | `INSTALL` / `NETWORK` / `DEPLOY` → negados |

`git diff`, `git status`, `git log`, `git show`, `git blame` **estão** disponíveis — são
`READ_ONLY` e rodam pelo Terminal Seguro (§4).

## 8. Dívidas conhecidas (registradas, não implementadas)

| # | Dívida | Severidade | Observação |
|---|---|---|---|
| D-1 | Mutação pendente não sobrevive a restart | não bloqueante | `runtime.restaurar_aprovacao_pendente` restaura o registro do ledger e `working.solicitacao_pendente`, mas **não** `working.mutacao_pendente` (RAM-only). Consequência: após restart, um "sim" cai no caminho genérico — **nenhuma escrita ocorre** (fail-closed, uso único preservado, sem pendência fantasma), porém o usuário recebe resposta de "aprovada" sem que nada tenha sido aplicado. É lacuna de UX/observabilidade, não de segurança. |
| D-2 | Sem sandbox adicional para execução de testes | não bloqueante | Contenção atual: `cwd` + `shell=False` + process-group + timeout + allowlist `TEST`. Rodar teste executa código do próprio projeto — inerente à capability. |
| D-3 | Sem allowlist de environment | não bloqueante | O subprocesso de validação herda o env do runtime. O caráter offline é garantido pela allowlist (nenhum binário de rede executável), não por isolamento. |
| D-4 | Manifesto de validação vive dentro do workspace | não bloqueante | Quem escreve no workspace escreve o manifesto. Dano limitado pela classe `TEST` (sem escalonamento). Alternativa futura: declarar a validação no Project Catalog, fora do workspace. |
| D-5 | `proxima_acao_sugerida.acao = "requer_aprovacao_e_fase5"` | cosmética | Valor de envelope com nomenclatura obsoleta; nenhum consumidor depende dele. Não alterado para preservar o envelope. |
| D-6 | `MANIFESTO_REL` usa `os.path.join` | cosmética | Em Windows produziria `\` e não casaria com o `fnmatch`. Irrelevante no alvo (macOS/POSIX). |
| D-7 | Dívida P2 de auditoria Developer (Developer 0) | não bloqueante | `target` e `state` ainda não são campos estruturados do evento de negação da policy. Herdada de `DEVELOPER_CONTRACT.md`. |
| D-8 | `resp_autorizado` devolve `"persistente": False` | cosmética / observabilidade | `DeveloperRuntime.autorizar` persiste no Project Catalog por padrão (`persistir=True`), logo o campo é factualmente errado. O **texto** da mensagem foi corrigido nesta consolidação; o campo do envelope **não** foi alterado porque corrigi-lo exigiria calcular o resultado real da persistência — mudança de lógica, fora do escopo de uma consolidação documental. Nenhum consumidor conhecido lê o campo. |
| D-9 | Sem autenticação da pessoa aprovadora | não bloqueante | Herdada de `DEVELOPER_CONTRACT.md` (riscos residuais). O Approval Gate identifica a decisão e a conversa, não a identidade humana. |

## 9. Gate de encerramento — Developer v1 (mutável controlado)

Este ciclo é considerado **pronto** quando todos os itens abaixo são verdadeiros. Todos foram
verificados no baseline `018739f`.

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

## 11. Referências

- `core/developer_contract.py` — contrato, capabilities, policy, Approval Gate (Developer 0)
- `core/workspace.py` · `core/codebase.py` · `core/investigation.py` · `core/planning.py` ·
  `core/patch_proposal.py` — Developer 1–5
- `core/project_catalog.py` — Project Catalog (Developer 5.3)
- `core/developer_runtime.py` — adaptador runtime↔Developer (Developer 4.5 em diante)
- `core/command_executor.py` — Terminal Seguro + execução de validação (Developer 6 e 8)
- `core/code_policy.py` — `PathPolicy` e classificador de comandos
- `core/mutation_executor.py` — mutação controlada (Developer 7)
- `core/post_patch_validation.py` — validação pós-patch (Developer 8)
- `core/approval.py` · `core/audit.py` · `core/persistence.py` — reusados, não duplicados
- `00_CONTEXT/DECISIONS.md` — DEC-014 … DEC-027
- `00_CONTEXT/ROADMAP.md` — roadmap principal do produto (numeração independente)
