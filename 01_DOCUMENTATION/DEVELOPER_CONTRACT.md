# Jarvis Developer / Autonomous Workspace — Contrato da Fase 0

> **Nota de estado (Developer Agent v1 congelado, Developer 0–9).** Registro histórico da etapa
> **Developer 0**. O ciclo, a matriz capability × risco × aprovação e o modelo de ameaça
> descritos aqui continuam **vigentes** — são a base de toda a trilha. O que mudou é a lista de
> itens "não implementados" ao final: terminal read-only (com boundary estrito, DEC-024/DEC-030),
> aplicação de patch, executor, rollback e proteção de TOCTOU passaram a existir nas etapas
> Developer 6, 7 e 8 (DEC-025, DEC-026), e o Agentic Debug Loop v0 no Developer 9 (DEC-028). O
> estado atual está em [DEVELOPER_ROADMAP.md](DEVELOPER_ROADMAP.md).

Status: Candidato a QA humano
Versão: 0.1
Escopo: contrato; nenhuma capability operacional conectada ao runtime

## Objetivo e ciclo

O ciclo normativo é `INVESTIGAR → PROPOR → APROVAR → EXECUTAR → VALIDAR → RELATAR`.
Os estados não são equivalentes: investigar não altera; propor não executa; entrar em
APROVAR não concede autorização; executar não autoriza Git; commit não autoriza push; push
não autoriza deploy/publicação. Cancelamento e falha convergem para RELATAR, preservando
evidências e eventual obrigação de recuperação.

| Origem | Destinos permitidos |
|---|---|
| INVESTIGAR | PROPOR, CANCELADA |
| PROPOR | INVESTIGAR, APROVAR, CANCELADA |
| APROVAR | PROPOR, EXECUTAR, CANCELADA |
| EXECUTAR | VALIDAR, CANCELADA, FALHOU |
| VALIDAR | EXECUTAR, RELATAR, CANCELADA, FALHOU |
| RELATAR | CONCLUIDA, FALHOU |
| CANCELADA | RELATAR |
| FALHOU | RELATAR, CANCELADA |
| CONCLUIDA | nenhuma |

Para entrar em EXECUTAR, toda operação do plano atual precisa de uma decisão permitida.
Qualquer transição ausente da tabela é negada e auditada.

## Matriz capability × risco × aprovação

| Capability | Risco | Aprovação | Natureza |
|---|---|---|---|
| `read` | baixo | não | leitura local allowlisted |
| `git.read` | baixo | não | inspeção Git allowlisted |
| `process.execute` | médio | sim | processo/teste exato |
| `write` | alto | sim | mutável e reversível quando declarado |
| `network` | alto | sim | externa |
| `install` | alto | sim | mutável e externa |
| `git.write` | alto | sim | Git mutável, sem commit/push implícitos |
| `git.commit` | alto | sim | commit exato; não inclui push |
| `git.push` | alto | sim | externa e não automaticamente reversível |
| `publish` | alto | sim | externa e não automaticamente reversível |
| `secrets` | alto | sim | acesso sensível explícito |

Na Fase 0, a policy nasce com `enabled_capabilities = ()`: tudo é negado. Os testes usam
policies sintéticas com capabilities explicitamente habilitadas, sem executar I/O real.

## Escopo e aprovação

- A allowlist associa cada capability a targets ou padrões autorizados; capability ausente
  é negada.
- Cada plano possui ID, task ID e hash do conjunto imutável de operações.
- Cada operação possui ID, capability, target literal e hash.
- A aprovação compõe o Approval Gate existente e fica vinculada aos hashes do plano e da
  operação, possui validade e é consumida uma única vez.
- Mudança de arquivo, comando, capability, operação ou plano invalida a aprovação.
- A policy, não o modelo/LLM nem o parsing de linguagem natural, decide permitir ou negar.

## Semânticas normativas

- “Investigue sem alterar nada” habilita somente `read`/`git.read` dentro da allowlist no
  estado INVESTIGAR; `write`, processos, rede e Git mutável são negados.
- “Veja o que está errado, mas não corrija” mantém a tarefa em INVESTIGAR; uma descoberta
  não cria autorização para PROPOR ou EXECUTAR.
- “Pode propor uma correção” permite construir um plano/diff como dados em PROPOR, sem I/O.
- “Pode aplicar somente essa correção” exige operação `write`, target exato, plano atual e
  aprovação vinculada e ainda válida.
- “Rode somente os testes autorizados” exige `process.execute` para o comando literal no
  escopo e aprovação específica.
- “Faça o commit, mas não dê push” autoriza apenas `git.commit`; `git.push` permanece negado.
- “Não instale nada” equivale a omitir/desabilitar `install`.
- “Não use rede” equivale a omitir/desabilitar `network`.

Exemplos positivos: leitura allowlisted em INVESTIGAR; escrita do arquivo exato após prova
válida; execução do comando de teste literal aprovado; `git.commit` aprovado mantendo
`git.push` desabilitado.

Exemplos negativos: aprovação de `src/a.py` não vale para `src/b.py`; aprovação de teste não
vale para instalar dependência; aprovação de escrita não vale para commit; aprovação de
commit não vale para push; target fora da allowlist é negado; capability ausente é negada.

## Cancelamento, rollback e recovery

- Antes de efeito mutável, cancelar não exige rollback.
- Após registrar operação mutável e reversível, cancelar/falhar marca rollback pendente.
- O contrato registra `recuperado` ou `falhou`; não implementa mecanismo de rollback.
- Push/publicação são classificados como não automaticamente reversíveis e exigem plano de
  recovery futuro antes de integração operacional.
- CANCELADA e FALHOU devem seguir para RELATAR; evidências não são apagadas.

## Auditoria e evidência

Decisões de policy e transições usam `AuditTrail`, com task/correlation ID, capability,
risco, decisão e motivo estruturado. Negação é resultado auditável, não exceção silenciosa.
Payloads, conteúdo de arquivo e segredos não entram no evento.

Dívida P2 (não bloqueante) — enriquecimento de auditoria Developer: `target` e `state` ainda
não são campos estruturados do evento de negação da policy; quando adicionados, devem passar
por redação (como os demais) para não introduzir PII/segredos.

## Modelo de ameaça

| Ameaça | Controle da Fase 0 |
|---|---|
| escalada ou forja de uma autorização | prova emitida somente pelo gate (autoridade privada de origem, não fornecível pelo chamador comum), vinculada por assinatura a plano/operação/target, com TTL e uso único |
| escrita durante investigação | capability inválida no estado |
| acesso fora do escopo | allowlist por capability e target |
| capability desconhecida/omitida | default deny |
| commit virar push | capabilities independentes |
| rede/instalação implícita | capabilities externas independentes e aprovação obrigatória |
| prompt/LLM conceder permissão | decisão determinística fora do modelo |
| aprovação antiga ou expirada | TTL e assinatura do plano atual |
| perda de evidência em falha/cancelamento | AuditTrail + transição obrigatória para RELATAR |

Riscos residuais **desta etapa**: o contrato era somente em memória; não havia autenticação da
pessoa aprovadora, persistência do grant, executor, sandbox operacional, rollback real nem
proteção de TOCTOU entre autorização e futura execução. Esses itens bloqueavam a integração
real. Situação em `018739f`: executor read-only (DEC-024), executor de escrita com TOCTOU,
escrita atômica e rollback de escrita (DEC-025) e persistência do ledger de aprovações existem;
**autenticação da pessoa aprovadora e sandbox operacional adicional continuam ausentes** —
registrados como dívida em [DEVELOPER_ROADMAP.md](DEVELOPER_ROADMAP.md) §8.

## Explicitamente não implementado **nesta etapa**

Workspace/repositório externo real, terminal, editor, aplicação de patch, Git mutável,
commit, push, deploy, instalação, rede, segredos, publicação, novo framework multiagente,
Always-On, servidor/cloud, voz, STT/TTS/wake word e Sprint 12.

Desta lista, passaram a existir em etapas posteriores: workspace real (Developer 1), terminal
read-only (Developer 6) e aplicação de patch limitada a `SubstituirTexto` com aprovação
(Developer 7). **Todo o restante continua não implementado** em `018739f` — ver
[DEVELOPER_ROADMAP.md](DEVELOPER_ROADMAP.md) §7.

## Referências

- `core/developer_contract.py` — contrato executável sem I/O.
- `core/approval.py` — Approval Gate reutilizado.
- `core/audit.py` — auditoria reutilizada.
- `core/contract.py` — Solicitação e níveis de risco reutilizados.
- `core/code_policy.py`, `core/orchestrator.py` e `core/specialist_contract.py` — padrões
  existentes preservados; não são integrados nem substituídos nesta fase.
