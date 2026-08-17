# Memória confiável e segundo cérebro — base (Sprint 4)

Separa memória de **sessão**, **histórico operacional** e **fatos oficiais**, e liga o Jarvis
à MKB **sem duplicá-la**. A MKB é externa, autoritativa e **read-only**. Inferência **nunca**
vira fato oficial automaticamente; a MKB **nunca** é escrita nesta sprint.

## Camadas de memória (reuso do existente)

| camada | onde | persistência |
|---|---|---|
| Sessão | `WorkingMemory` (RAM, últimos turnos + pendência) | não persiste |
| Operacional | `OperationalHistory` (RAM) + `AuditTrail` (Sprint 3) + tabelas `executions`/`operational_events`/`approvals` | RAM + SQLite |
| Persistente do usuário | `MemoryEngine` → `conversations`/`messages`/`study_plans`/`user_profile`/`projects`/`preferences` | SQLite |
| **Fato oficial (MKB)** | `MKBAccess` sobre `02_MKB/*.md` | externa, **read-only** |
| **Proposta de memória (novo)** | `ProposalQueue` → tabela `memory_proposals` | SQLite (aditivo, schema v5) |

## Memory API — contratos (`core/memory_proposals.py`)

`MemoryProposal` (persistida em `memory_proposals`) com **proveniência completa**:

| campo | significado |
|---|---|
| `id` | `mem-…` (uuid local) |
| `correlation_id` | correlação com a ação (Sprint 3) |
| `source` | de onde veio (ex.: `chat`, `import`) |
| `kind` | tipo (ex.: `fato_proposto`) |
| `content` | o que se propõe lembrar |
| `mkb_ref` | referência ao fato oficial consultado (arquivo/trecho) ou `null` |
| `conflito` | `novo` \| `redundante` \| `conflito` |
| `confidence` | `alta` \| `media` \| `baixa` (enum do contrato) |
| `status` | `pendente` \| `aceita` \| `rejeitada` \| `corrigida` \| `esquecida` |
| `substitui` | id da proposta corrigida (histórico encadeado) |
| `created_at` / `expires_at` | proveniência temporal / validade |

`ProposalQueue`: `criar`, `listar`, `buscar`, `aceitar`, `rejeitar`, `corrigir`, `esquecer`.
`store` injetável (PersistenceStore v5 ou fake); `mkb` injetável (MKBAccess read-only);
`auditoria` (AuditTrail) e `actor`.

## Adaptador MKB read-first e fluxo de conflito

Ao criar/corrigir, `detectar_conflito(content, mkb)` consulta a MKB (`MKBAccess.buscar`):
`novo` (a MKB não afirma nada), `redundante` (a proposta já é o oficial), `conflito` (difere
do oficial). **Conflito é sinalizado, nunca resolvido** — fica no campo `conflito`, com o
`mkb_ref` do trecho confrontado. Aceitar uma proposta em conflito **não** silencia o conflito
nem edita a MKB.

## Fila de propostas e decisões

- **criar/propor** = risco **baixo** (auditado, sem aprovação): entra como `pendente`.
- **aceitar/corrigir/rejeitar/esquecer** = risco **médio** → **exigem aprovação** (policy da
  Sprint 3) e são auditados. **Fail-closed**: sem aprovação OU sem auditoria registrada, a
  ação **não efetiva** (`pode_executar`).
- **aceitar** persiste a decisão **localmente** (`status=aceita`) — **não escreve na MKB**
  (a MKB não tem caminho de escrita nesta base; escrita autorizada fica para o futuro).
- **corrigir** marca a original `corrigida` (histórico) e cria uma **nova** proposta
  `pendente` vinculada (`substitui`), reavaliando o conflito.
- **esquecer** é **soft** (`status=esquecida`) — nunca apaga histórico.
- Uma proposta já decidida (`aceita`/`rejeitada`/`corrigida`/`esquecida`) **não é
  reutilizável** (mesmo princípio do Approval Gate).

## Busca mínima

`buscar(texto, source, status, desde, ate, min_confianca)` sobre `memory_proposals`
(`content` LIKE, igualdade de source/status, intervalo de data, limiar de confiança). **Sem
vector DB.**

## Expiração/validade

`sem_expiracao` (padrão) | `expira_em` (`expires_at`). Na leitura, uma proposta `pendente`
vencida recebe `status_efetivo = superseded` (obsoleta) — **derivado, não destrutivo**: o
`status` persistido e o histórico permanecem. (Estados `invalida`/`superseded` explícitos
podem ser marcados no futuro pelo mesmo caminho, sempre sem apagar.)

## Auditoria e Approval Gate

Toda operação emite `AuditEvent` (capability `memory`, `correlation_id`, `decision`,
`risk`, `status`) na `AuditTrail`. Nenhuma mutação de estado de risco médio ocorre sem
aprovação, e **nenhuma mutação de fato oficial ocorre** (não há escrita de MKB nesta sprint).

## Superfície operacional (runtime — Sprint 4, Gap 1)

Exposta pelo `MemoryEngine` (ponto único) no runtime HTTP local, sem UI nova (a UX unificada
é da Sprint 11). Endpoints:

| método | rota | ação | risco |
|---|---|---|---|
| GET | `/memory/proposals?status=&source=&texto=&min_confianca=` | listar/buscar | baixo |
| GET | `/memory/proposals/{id}` | consultar uma | baixo |
| POST | `/memory/proposals` `{content, source, kind?, confidence?, expires_at?, correlation_id?}` | criar/propor | baixo |
| POST | `/memory/proposals/{id}/accept` `{aprovado, correlation_id?}` | aceitar | médio |
| POST | `/memory/proposals/{id}/reject` `{aprovado}` | rejeitar | médio |
| POST | `/memory/proposals/{id}/correct` `{content, aprovado}` | corrigir | médio |
| POST | `/memory/proposals/{id}/forget` `{aprovado}` | esquecer | médio |

A resposta de leitura expõe **origem e confiança**: `id`, `source`, `created_at`, `status`,
`confidence`, `expires_at`, `status_efetivo`, `conflito`, `mkb_ref`. As mutações exigem
`aprovado: true`; sem aprovação a fila levanta `MemoriaBloqueada` e o runtime responde **403
(memoria_bloqueada) sem alterar o SQLite** (fail-closed). Aceitar = `status=aceita` local; a
**MKB nunca é escrita** (nenhum endpoint/método escreve em `02_MKB`).

## Migração v4→v5 (aditiva) — QA no Mac

A tabela `memory_proposals` entra por `CREATE TABLE IF NOT EXISTS` + bump de `SCHEMA_VERSION`;
nenhuma tabela existente muda. Prova automatizada: `TestSprint4Migracao` (v4 sintético → v5,
preservando conversas/mensagens/perfil/projetos/preferências, idempotente, sem MKB no SQLite).

No Mac, sobre uma **CÓPIA** (nunca o original):

```
DB="$HOME/Library/Application Support/Jarvis/jarvis_operational.db"
cp "$DB" "$DB.v4.bak"                 # backup seguro
cp "$DB" /tmp/jarvis_copia.db
.venv-build39/bin/python scripts/migracao_v5_check.py /tmp/jarvis_copia.db
```

O script abre a cópia com o store atual (aplica a migração) e verifica os 6 pontos: banco
abre; `memory_proposals` criada; schema=5; tabelas/linhas antigas preservadas; reinicializar
idempotente; nenhuma tabela de MKB no SQLite.

## Fora de escopo / próximos passos

Não implementados (evitando regressão/UI ampla): UX unificada (Sprint 11); escrita autorizada
na MKB; knowledge graph; ingestão de disco; sincronização entre dispositivos. A base e a
superfície local ficam prontas para consumo.

## Testes

`TestSprint4Persistencia` (tabela v5 aditiva), `Proveniencia`, `Conflito` (novo/redundante/
conflito), `Estados` (fail-closed, não-reutilização, correção encadeada), `Expiracao`
(superseded sem apagar), `Busca`, `NaoInvencao` (aceitar não escreve na MKB; conflito não
silenciado), `Auditoria` (baixo/médio, fail-closed). Sprints 1–3 preservadas.
