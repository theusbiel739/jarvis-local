# 01_DOCUMENTATION

Área destinada à documentação transversal do Jarvis Local.

## Documentos disponíveis

- [CORE_CONTRACT.md](CORE_CONTRACT.md) — contrato oficial de comunicação (Solicitação e Resposta) entre Chat Gateway, Core, especialistas e n8n.
- [BRAIN_GATEWAY_CONTRACT.md](BRAIN_GATEWAY_CONTRACT.md) — Sprint 1.0 (proposta): contrato mínimo do Brain Gateway híbrido (local, Claude, OpenAI) sem autoridade operacional; routing, dados, custo, fallback e observabilidade.

### Trilha Jarvis Developer / Autonomous Workspace

- [DEVELOPER_ROADMAP.md](DEVELOPER_ROADMAP.md) — **entrada da trilha**: numeração canônica
  (Developer 0…9), capabilities implementadas, limites, dívidas conhecidas, gate final e backlog
  pós-v1. **Developer Agent v1 (0–9): concluído e congelado.**
- [DEVELOPER_CONTRACT.md](DEVELOPER_CONTRACT.md) — Developer 0: ciclo, matriz capability ×
  risco × aprovação, modelo de ameaça.
- [DEVELOPER_WORKSPACE.md](DEVELOPER_WORKSPACE.md) — Developer 1: workspace de projetos.
- [DEVELOPER_CODEBASE.md](DEVELOPER_CODEBASE.md) — Developer 2: codebase intelligence.
- [DEVELOPER_INVESTIGATION.md](DEVELOPER_INVESTIGATION.md) — Developer 3: investigação.
- [DEVELOPER_PLANNING.md](DEVELOPER_PLANNING.md) — Developer 4: change planning.
- [DEVELOPER_RUNTIME_INTEGRATION.md](DEVELOPER_RUNTIME_INTEGRATION.md) — Developer 4.5, 5.1,
  5.2 e 5.3: integração ao runtime, autorização de workspace e Project Catalog.
- [DEVELOPER_PATCH_PROPOSAL.md](DEVELOPER_PATCH_PROPOSAL.md) — Developer 5: patch proposal.

Os documentos das etapas Developer 0–5.3 descrevem o estado da sua própria etapa e são
preservados como registro histórico; o estado **atual** consolidado está no
`DEVELOPER_ROADMAP.md`.

## Conteúdo previsto

- contratos comuns entre componentes;
- fluxos de usuário;
- glossário;
- políticas de segurança e privacidade;
- padrões de erro, aprovação e observabilidade;
- guias operacionais;
- diagramas que detalhem a arquitetura oficial.

## Limites

- Não duplicar os documentos normativos de `00_CONTEXT/`.
- Não registrar fatos pessoais que pertencem à MKB.
- Não descrever como pronta uma funcionalidade ainda não implementada.
- Mudanças arquiteturais devem ser registradas primeiro em `00_CONTEXT/DECISIONS.md`.
