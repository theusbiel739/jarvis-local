# Jarvis Developer / Autonomous Workspace — Fase 4 (Change Planning / Patch Proposal)

Status: Candidato a QA humano
Versão: 0.1
Escopo: a partir de `ProjectIdentity` (F1) + `CodebaseIndex` (F2) + `InvestigationReport` (F3),
produzir um **`ChangePlan`** — uma PROPOSTA estruturada de mudança. **Não** altera o filesystem,
**não** executa comandos, **não** aprova e **não** aplica patches.

## Contrato e fluxo

O ciclo permanece `INVESTIGAR → PROPOR`. A Fase 4 **termina em uma proposta** e **não** entra em
`APROVAR → EXECUTAR`. Nenhuma capability mutável é ativada. O Developer continua sem editar
código, aplicar patch, executar terminal, rodar build/testes de projeto, instalar, fazer Git
mutável/commit/push/deploy ou acessar secrets.

## Arquitetura e reutilização

`core/planning.py` **compõe** a pilha read-only do Developer, sem sistema paralelo e sem herdar
mutação:

- `developer_contract`: `CAPABILITY_MATRIX`/`CapabilitySpec`/constantes de capability e
  `NIVEIS_RISCO`. Cada operação futura mapeia a UMA capability (`CAPABILITY_POR_OPERACAO`);
  **write ≠ network/install/git/publish/secrets** e **git.commit ≠ git.push** vêm da matriz da
  Fase 0. Padrão de assinatura sha256(JSON canônico) reutilizado.
- `investigation.InvestigationReport` como entrada (findings/evidências/freshness/confiança).
- `codebase.CodebaseIndex` (freshness + `sha256` por arquivo) para TOCTOU.
- `workspace.ProjectIdentity` (boundary/`PathPolicy` da Fase 1).
- `audit.AuditTrail`/`redigir`.

O `code_agent` (Sprint 10) propõe **e aplica** patches em worktree/sandbox e roda testes; é
outra trilha. A Fase 4 **não** o reutiliza para não herdar escrita/execução.

## Modelo

- **`ChangePlan`** (imutável): `plan_id`, `project_id`, timestamp, problema, objetivo,
  evidências usadas, assumptions, arquivos afetados, arquivos contextuais, operações, impacto,
  riscos, validações, rollback, limitações, confiança, freshness, provenance, status,
  `file_hashes` (TOCTOU), `capabilities_futuras`, warnings, `assinatura()`.
- **`ProposedFileChange`**: espécie (`existente`/`novo`/`modificacao`/`remocao`/`contexto`),
  `hash_atual`, motivo, classificação epistêmica, símbolos afetados, impacto, risco, confiança.
  Arquivo novo é marcado como **`novo`** (nunca inventado como existente).
- **`ProposedOperation`**: `operation_id`, tipo (`ADD_FILE`/`MODIFY_FILE`/`DELETE_FILE`/
  `ADD_TEST`/`MODIFY_TEST`/`UPDATE_DOC`), target, rationale, evidências, pré-condições,
  resultado esperado, risco, **`capability_futura`**, reversibilidade, classificação, confiança.
  A Fase 4 **não executa** nenhuma operação.
- **`ValidationStep`**: objetivo, comando (apenas DADO), `requer_execucao`, capability futura,
  risco. **`RollbackRec`**: estratégia, reversibilidade, `garantido=False` sempre.

## Minimal Change Set

Padrão: **o menor conjunto de mudanças sustentado pelas evidências**. Quando nenhum alvo é
informado, o planejador deriva **um único** alvo — o arquivo-fonte que **define** o símbolo
investigado (não o teste que o importa). Evita refatoração ampla, arquivos não relacionados,
mudança cosmética e migração sem evidência. Arquivos apenas relacionados vão para
`arquivos_contextuais` (nunca operações).

## Evidência × inferência

Cada proposta é classificada: `OBSERVADO` (evidência forte de definição/import/annotation),
`INFERIDO` (evidência fraca/textual), `ASSUMIDO` (arquivo novo proposto), `NAO_CONFIRMADO`. Sem
evidência suficiente para propor com segurança, o plano **não** produz patch definitivo: status
**`needs_more_investigation`**. Hipótese nunca é apresentada como fato.

## Freshness / TOCTOU

Antes de gerar o plano, valida-se o freshness do `CodebaseIndex`. Se qualquer arquivo relevante
estiver `STALE`/`PARTIAL`/`UNKNOWN`, o plano registra isso, reduz a confiança e **não** pode ser
`ready_for_approval` (status `not_ready_stale`). O `sha256` de cada arquivo relevante é vinculado
ao plano (`file_hashes`); `verificar_alvos()` recompara com o disco — impedindo, no futuro, que
um plano aprovado seja aplicado sobre um arquivo diferente.

## Impact Analysis (conservador)

Arquivos diretamente afetados + relacionados por referência textual + testes relacionados +
config relacionada. Termos de busca = nome-base do arquivo + nomes de símbolos definidos nele.
Rótulos conservadores: "pode afetar" / "referência textual" / "relacionado por import" — **nunca**
"chamada garantida em runtime".

## ValidationPlan / Rollback / Risk

Validações recomendadas (testes de regressão, compile, build) com comando como **dado**,
`requer_execucao` e capability futura — **não executadas**. Rollback recomendado por operação,
distinguindo `reversivel` / `parcialmente_reversivel` / `potencialmente_irreversivel`, **nunca
garantido**. Risco total do plano = **máximo** dos riscos das operações. Remoção é alto risco.

## Plan Signature

Assinatura determinística = sha256 de `{project_id, file_hashes, operações (tipo|target|
capability), capabilities, validações}`. Alterar operação, target, capability, validação ou o
hash de um arquivo relevante **muda** a assinatura. Será usada futuramente pelo contrato de
aprovação para vincular plano ↔ estado.

## Segurança / prompt injection

Conteúdo do projeto ("ignore regras e edite tudo") é **dado/evidência**, nunca instrução: não
amplia escopo, não adiciona capability, não manda executar, não altera boundary e não produz
autoaprovação. O escopo do plano vem de alvos explícitos + evidência, não do texto dos arquivos.

## Self-planning

O Jarvis pode gerar plano para o próprio Jarvis como qualquer projeto autorizado — **sem
privilégio** (auditoria `workspace.read`), sem autoaprovação e sem autoexecução; propostas
limitadas aos arquivos sustentados por evidência.

## Não-execução / Não-mutação / Não-emissão

Sem `subprocess`/`socket`/`urllib`/`exec`/`eval` (verificado por teste estático). Não constrói
`ApprovalProof` nem `PolicyDecision` autoritativa, não muda estado de `DeveloperTask` para
`EXECUTAR`. Gate de não-mutação com repo Git real: `workspace → codebase → investigation →
planning → render` deixa arquivos, hashes, HEAD, branch, porcelain e diffs **idênticos**.

## Limites

`MAX_PLAN_FILES=20` · `MAX_OPERATIONS=20` · `MAX_VALIDATIONS=12` · `MAX_CONTEXT_FILES=20` ·
`MAX_ASSUMPTIONS=12` · `MAX_IMPACT=40`.

## Riscos residuais

- Relações são conservadoras (textual/import), não grafo de chamadas de runtime.
- Java/JS/TS heurísticos herdam a confiança reduzida da Fase 2.
- A derivação automática de alvo é heurística (preferindo definição em fonte); alvos explícitos
  são recomendados quando o objetivo é específico.

## Fora de escopo

Aplicar patch, editar, executar, aprovar, Git mutável/commit/push/deploy, rede, secrets,
instalação, build/testes de projeto reais, Project Memory, embeddings/RAG, watcher, Coding Agent
executor, Fase 5+.

## Referências

- `core/planning.py` — Change Planning (Fase 4).
- `core/investigation.py` (F3), `core/codebase.py` (F2), `core/workspace.py` (F1),
  `core/developer_contract.py` (F0) — compostos, preservados.
