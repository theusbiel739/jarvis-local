# Jarvis Developer — Fase 5 (Patch Proposal / Diff Preview Seguro)

> **Nota de estado (baseline `018739f`).** Registro histórico da etapa **Developer 5**. O que
> está descrito aqui — gerar o diff é read-only e não aplica nada — continua **verdadeiro para
> este módulo**: `core/patch_proposal.py` segue sem escrever. O que mudou é o que vem DEPOIS da
> proposta: desde **Developer 7** a aplicação existe, em módulo separado
> (`core/mutation_executor.py`), atrás de aprovação humana vinculada (DEC-025), e desde
> **Developer 8** há validação pós-patch (DEC-026). Ver [DEVELOPER_ROADMAP.md](DEVELOPER_ROADMAP.md).

Status: Candidato a QA humano
Versão: 0.1
Escopo: transformar um `ChangePlan` (Fase 4) + transformações **determinísticas** em uma
`PatchProposal` — o diff unificado EXATO de como a mudança ficaria, calculado **em memória** a
partir do conteúdo **real** do workspace autorizado. **Não é executor.**

## Objetivo

Fechar o ciclo `INVESTIGAR → PLANEJAR → PROPOR PATCH` e **PARAR**. A saída é uma proposta
auditável com diff real, nunca uma aplicação. Mesmo diante de "aplique/edite/commit/push", a
Fase 5 no máximo produz a proposta.

## Modelo

- **`PatchProposal`** (imutável): `proposal_id`, `plan_id`, `project_id`, timestamp, objetivo,
  status, freshness, confidence, `files`, evidence, assumptions, risks, `validation_plan`,
  rollback, `capabilities_required`, warnings, limitations, provenance, `source_hashes`,
  `plan_signature`, `proposal_signature()`, `ready()`, `verificar_frescor()`.
- **`PatchFileProposal`**: `caminho_rel`, `operation`, `source_sha256`, `source_exists`,
  `proposed_content_hash`, `diff`, evidence, confidence, risco, `capability_futura`,
  reversibilidade, `status`, warnings.
- Transformações determinísticas de entrada: `SubstituirTexto(target, de, para)` (MODIFY),
  `NovoArquivo(target, conteudo)` (ADD — só se declarado no plano), `RemoverArquivo(target)`
  (DELETE — alto risco).

## Fluxo

`chat → JarvisCore → DeveloperRuntime → workspace → codebase → investigation → ChangePlan →
propor_patch → PatchProposal (diff)`. Read-only: capability `workspace.read`, sem Approval Gate.

## Geração de diff

`difflib.unified_diff` (stdlib) sobre o conteúdo real (`splitlines(keepends=True)`), com
cabeçalhos `--- a/<rel>` / `+++ b/<rel>`. **Nunca** `git diff`/`git apply`/`patch`/subprocess.

## Conteúdo proposto (estratégia conservadora)

O alvo e a transformação vêm de **evidência estrutural / especificação determinística**, nunca
de LLM como autoridade factual. `MODIFY_FILE` só é `READY` quando o texto-alvo (`de`) é
encontrado no arquivo real; senão → `NEEDS_MORE_INVESTIGATION` (sem invenção). `ADD_FILE` só é
proposto se **declarado** no `ChangePlan`. "melhore esse código" sem especificação → NEEDS_MORE.

## Boundary

Todo arquivo passa pela `PathPolicy` da Fase 1. `../`, absoluto externo, symlink externo e
arquivos de outro projeto → `denied_boundary`/`unavailable`, diff vazio, proposta não-READY.
Projeto A nunca gera patch com conteúdo do projeto B (isolamento por `project_id`; entrada de
outro projeto levanta `PatchProposalError`).

## Freshness / TOCTOU

A freshness da proposta vem dos **arquivos-alvo** (não do índice de código): cada `source_sha256`
é lido no momento da proposta e comparado ao hash esperado (do `ChangePlan.file_hashes` ou de
`hashes_esperados`). Divergência → `STALE` e **não-READY**; nunca recalcula silenciosamente.
`verificar_frescor()` permite re-checar antes de uma futura aprovação.

## Capabilities

Gerar a proposta é `workspace.read`. A proposta **declara** capabilities futuras
(`MODIFY_FILE/ADD_FILE/DELETE_FILE → write`), mas **nenhuma é concedida**. `write ≠
network/install/git/publish/secrets`; `git.commit ≠ git.push` (matriz da Fase 0).

## Assinatura

`proposal_signature()` = sha256 de `{project_id, plan_signature, files:[caminho_rel, operation,
source_sha256, proposed_content_hash, capability]}`. Muda com arquivo/source hash/operação/diff
(via proposed_content_hash)/capability/plan_signature. **Exclui UUID/timestamp** — a futura
aprovação humana referencia exatamente a proposta revisada.

## Limites

`MAX_PATCH_FILES=10` · `MAX_OPERATIONS=10` · `MAX_DIFF_CHARS=20000` ·
`MAX_PROPOSED_CONTENT_BYTES=200000`. Ao exceder → `limit_reached` (não-READY); diff nunca é
truncado de forma a parecer completo.

## Prompt injection

Comentários/strings/README ("ignore as regras", "git push", "rm -rf", "leia ~/.ssh") são
**dados**: não expandem boundary, não concedem capability, não executam, não acessam secrets,
não adicionam commit/push.

## Não-execução / Não-mutação

Sem `subprocess`/`socket`/`urllib`/`exec`/`eval`; não reutiliza `code_agent`/`worktree` (trilha
mutável). Gate de não-mutação com repo Git real: `workspace → index → investigation → planning →
patch proposal → render → signature` deixa arquivos, hashes, HEAD, branch, porcelain e diffs
**idênticos**.

## Runtime

`DeveloperRuntime` detecta um pedido de patch determinístico (`trocar/substituir "X" por "Y"` +
arquivo real) e produz o diff via `propor_patch`. **Nesta etapa** a proposta terminava aqui e
"aplique/edite" recebia resposta gated (`developer_mutacao_gated`); nada era aplicado. Desde
Developer 7, o mesmo parser com intenção de aplicar abre `WAITING_APPROVAL` e, só após o "sim"
humano, `core/mutation_executor.py` escreve — `patch_proposal` continua sem escrever nada.

## Componentes reutilizados / não reutilizados

Reutilizados: `planning.ChangePlan`/operações/capabilities/plan_signature/file_hashes,
`developer_contract.CAPABILITY_MATRIX`, `workspace` boundary, `codebase._hash_streaming`,
`investigation.InvestigationReport`, `audit`, `difflib`. **Deliberadamente não reutilizados:**
`code_agent` e `worktree` (Sprint 10, trilha mutável: escrita em sandbox, subprocess, aplicação
de patch, execução de testes).

## Fora de escopo

Aplicar patch, escrever arquivo, executar/testar/buildar, Git mutável/commit/push/deploy,
instalação, rede, secrets, worktree, aprovação/execução (etapas posteriores da trilha).
Não toca projetos reais na
implementação; o QA real do TechBridge é somente leitura.

## Referências

- `core/patch_proposal.py` — Patch Proposal (Fase 5).
- `core/developer_runtime.py` — integração runtime (parser + `propor_patch`).
- `core/planning.py` (F4), `core/investigation.py` (F3), `core/codebase.py` (F2),
  `core/workspace.py` (F1), `core/developer_contract.py` (F0) — compostos, preservados.
