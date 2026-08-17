# Observabilidade, segurança e permissões — fundação (Sprint 3)

Controles transversais que qualquer capacidade futura do Jarvis deve obedecer. Fundação
local-first, pequena e testável. Não é framework corporativo, SIEM nem telemetria pública.

## Contrato de evento/auditoria (`core/audit.py`)

`AuditEvent` — campos ALLOWLIST (nunca o payload/mensagem do usuário):

| campo | origem/semântica |
|---|---|
| `correlation_id` | = `Solicitacao.id` (`req-…`, uuid local), propagado a Resposta e eventos |
| `task_id` | opcional, para operações multi-etapa (`task-…`) |
| `actor` | quem originou (padrão `usuario_local`) |
| `intent` | `Solicitacao.intencao` (rótulo classificado, não texto cru) |
| `capability` | `Solicitacao.modulo` |
| `risk` | `baixo` \| `medio` \| `alto` |
| `decision` | `permitido` \| `negado` \| `pendente_aprovacao` \| `aprovado` \| `recusado` |
| `status` | `Resposta.status` (`sucesso`/`parcial`/`erro`/`pendente_aprovacao`) |
| `error` | tipo/curto, redigido |
| `timestamp` | relógio injetável |

`AuditTrail` é append-only (RAM; `sink` opcional para persistir/exportar), com
`por_correlation(id)` para correlacionar do pedido ao resultado. **Compõe** os contratos
existentes — não substitui o `OperationalHistory` nem estende o `Evento`.

Redação (`redigir`): mascara home/usuário (`/Users/<user>`) e segredos conhecidos
(`Authorization`/`Bearer`/`api_key`/`token`/`password`/`senha`) em qualquer string. O
`to_dict()` do evento já sai redigido.

## Níveis de risco (reusa `core/contract.NIVEIS_RISCO`)

`baixo`, `medio`, `alto` — sem taxonomia nova.

## Matriz capability × permissão × aprovação (`core/policy.py`)

| capability | risco típico | permissão | aprovação |
|---|---|---|---|
| study, research (leitura, IA local) | baixo | permitido | não |
| document/pdf (ler arquivo do usuário) | baixo | permitido | não |
| gerar/criar/editar/salvar (artefato local) | **medio** | permitido | **sim** |
| enviar/publicar/candidatar/submeter (externo) | alto | permitido | sim |
| deletar/comprar/pagar/agendar/alterar MKB | alto | permitido | sim |
| capability desconhecida/desabilitada | — | **negada** | — |

Regras: `exige_aprovacao(risco)` → **médio e alto** exigem aprovação (fechou o gap onde o
médio executava sem gate). `pode_executar(risco, aprovado, auditoria_ok)` é **FAIL-CLOSED**:
uma ação de risco só executa se **aprovada E com auditoria registrada**. Capability fora da
allowlist é negada e nunca vira execução.

Distinção preservada e nunca colapsada: **pedido ≠ proposta ≠ aprovação ≠ execução ≠
resultado**. Inferência/proposta jamais viram execução automática.

## Secrets abstraction (`core/secrets.py`)

`SecretProvider.get(nome)/exists(nome)/nomes()` sobre variáveis de ambiente
(`JARVIS_SECRET_<NOME>`). O app é local-first e hoje **keyless** — esta é a fundação para
capacidades futuras não embutirem chaves. Regras: nunca lê segredo do repositório; **nunca
loga/`repr` o valor** (só nomes); backend trocável depois (keychain/config cifrada) sem tocar
chamadores.

## Health mínimo (`core/health.py`)

`resumir_saude(manager_health, ultimo_erro, correlation_id)` **compõe** o
`RuntimeManager.health()` existente (não o reescreve) e projeta:

- componentes `app`/`runtime`/`dashboard`/`persistence` em `ok` \| `degraded` \| `down`
  (mapeados de verde/amarelo/vermelho);
- `estado` geral;
- `last_error{mensagem (redigida), correlation_id}` — para correlacionar a última falha.

Superfície: exposto pela superfície de Status já existente via
`AppController.saude_resumida()` (Sprint 3, Gap 1) — read-only, COMPÕE `manager.health()` +
`manager.ultimo_erro`, **sem** alterar `health()`/`status_texto`/`estado_efetivo` nem criar
UI nova. O `correlation_id` é reportado quando disponível (no nível do manager pode ser
`None`; a correlação por ação vive no `AuditTrail` do Core).

Responde: app saudável? runtime? dashboard? persistência? última falha e seu correlation_id?
Sem dashboard novo nem mudança de UI.

## Política de logs e dados sensíveis

- **Allowlist de campos estruturados** — auditoria só grava os campos acima; nunca o payload
  completo nem conteúdo textual do usuário.
- **Redação explícita** — home/usuário e segredos conhecidos são mascarados; o diagnóstico da
  Sprint 2 (`app/diagnostico.py`) já redige `/Users/<nome>`.
- **Segredos nunca por padrão** — o `SecretProvider` não loga valores; o `redigir` mascara
  `Authorization`/`token`/`api_key` se aparecerem em strings.
- Logs existentes (app JSONL em `app_logs/jarvis_app.log`; `servico_*.log` de subprocesso)
  permanecem locais; o export para compartilhar deve passar pelo diagnóstico redigido.

### Retenção (política local simples)

- Trilha de auditoria e histórico operacional: **em RAM**, por sessão (somem ao encerrar).
- Logs em arquivo (`app_logs/`): locais, append; limpeza é manual pelo usuário (apagar o
  diretório). Sem envio externo, sem analytics, sem SIEM.

## Fora de escopo / próximos passos

Não implementados nesta fundação (evitando regressão/UI): wiring do `AuditTrail` ao
runtime/dashboard HTTP ao vivo; persistência da trilha em disco; backend de segredos além de
env. São passos futuros que consomem estas estruturas sem alterá-las. (O health mínimo já
está exposto pela superfície de Status — ver acima.)

## Testes (regressões)

`TestSprint3Secrets`, `TestSprint3Audit`, `TestSprint3Policy`, `TestSprint3Health`,
`TestSprint3CoreIntegracao` cobrem: correlation propagado; audit event completo/redigido;
médio/alto bloqueados sem aprovação; aprovação libera só a ação aprovada; recusa permanece
recusa; segredo não aparecendo em log; PII redigida; erro com correlation_id; health
representando falha; **falha de auditoria não libera ação arriscada** (fail-closed). Suítes
das Sprints 1 e 2 preservadas.
