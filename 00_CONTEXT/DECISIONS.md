# Jarvis Local — Registro de Decisões Arquiteturais

Status: Ativo
Finalidade: preservar decisões que orientam a evolução do produto

## JARVIS-DEC-001 — O produto passa a ser um assistente pessoal

**Status:** Aceita
**Decisão:** o Job Hunter deixa de representar o projeto inteiro e passa a ser um módulo especialista do Jarvis Local.

**Motivo:** a visão atual inclui estudos, pesquisa, documentos, organização pessoal e execução de tarefas.

**Consequência:** novos componentes comuns devem pertencer ao Core ou à infraestrutura, não ao Job Hunter.

## JARVIS-DEC-002 — A MKB é a única fonte oficial de conhecimento pessoal

**Status:** Aceita
**Decisão:** fatos pessoais persistentes são consultados e mantidos na MKB.

**Motivo:** uma fonte oficial reduz contradições e facilita validação.

**Consequência:** memória de conversa e logs operacionais não podem substituir ou atualizar silenciosamente a MKB.

## JARVIS-DEC-003 — IA e execução possuem responsabilidades separadas

**Status:** Aceita
**Decisão:** a IA decide e o n8n executa.

**Motivo:** separar interpretação de execução melhora controle, auditoria e segurança.

**Consequência:** ações operacionais devem chegar ao n8n como comandos estruturados e validados.

## JARVIS-DEC-004 — O funcionamento é prioritariamente local

**Status:** Aceita
**Decisão:** modelos, documentos, workflows e armazenamento devem operar localmente sempre que possível.

**Motivo:** privacidade, controle de custos e independência.

**Consequência:** integrações externas são opcionais e devem justificar dados enviados, custo e dependência.

## JARVIS-DEC-005 — A arquitetura é modular

**Status:** Aceita
**Decisão:** capacidades são organizadas em Core, infraestrutura e módulos especialistas com contratos explícitos.

**Motivo:** permitir evolução incremental e reduzir acoplamento.

**Consequência:** especialistas não controlam o sistema inteiro e não duplicam serviços comuns.

## JARVIS-DEC-006 — O controle humano é preservado

**Status:** Aceita
**Decisão:** ações sensíveis, externas ou irreversíveis exigem aprovação humana.

**Motivo:** recomendações probabilísticas não equivalem a autorização.

**Consequência:** módulos devem retornar propostas e estados de aprovação antes da execução.

## JARVIS-DEC-007 — Evitar dependências pagas obrigatórias

**Status:** Aceita
**Decisão:** a arquitetura base não dependerá de assinaturas ou APIs pagas para funcionar.

**Motivo:** sustentabilidade financeira e autonomia.

**Consequência:** serviços pagos poderão existir apenas como melhoria opcional e substituível.

## JARVIS-DEC-008 — Claude Code não integra a arquitetura

**Status:** Aceita
**Decisão:** Claude Code é uma ferramenta de desenvolvimento, assim como outras ferramentas usadas para construir ou manter o projeto.

**Motivo:** separar o produto de seu processo de construção.

**Consequência:** nenhum fluxo operacional do Jarvis pode depender de uma sessão de Claude Code.

## JARVIS-DEC-009 — O Job Hunter existente será preservado e integrado gradualmente

**Status:** Aceita
**Decisão:** os workflows e contratos existentes do Job Hunter formam o primeiro módulo especialista e não serão reescritos apenas para adotar a nova visão.

**Motivo:** reutilizar trabalho validado e reduzir regressões.

**Consequência:** a integração futura deverá ocorrer por contratos, sem alterar prematuramente os pipelines atuais.

## JARVIS-DEC-010 — Memória possui categorias distintas

**Status:** Aceita
**Decisão:** separar conhecimento pessoal, contexto temporário e histórico operacional.

**Motivo:** cada categoria possui finalidade, validade e risco diferentes.

**Consequência:** somente conhecimento confirmado pertence à MKB; conversas pertencem à memória de trabalho; execuções pertencem ao histórico operacional.

## JARVIS-DEC-011 — Contratos precedem novas automações

**Status:** Aceita
**Decisão:** toda integração nova deve definir entradas, saídas, limites, aprovações e tratamento de falhas antes de receber automações.

**Motivo:** evitar fluxos frágeis e responsabilidades implícitas.

**Consequência:** documentação de contrato faz parte do critério de prontidão de cada módulo.

## JARVIS-DEC-012 — A evolução será orientada por fases

**Status:** Aceita
**Decisão:** Fundação, Conversação, Conhecimento, Especialistas e Evolução formam a sequência de maturidade do projeto.

**Motivo:** limitar escopo e validar valor continuamente.

**Consequência:** ideias futuras entram no backlog até que os critérios da fase atual sejam atendidos.

## JARVIS-DEC-013 — Memory é o módulo que encapsula os componentes de memória

**Status:** Aceita
**Decisão:** MKB Access, Working Memory e Operational History são componentes internos de um único módulo, o **Memory**, e não módulos independentes.

**Motivo:** a DEC-010 já separa as três categorias de memória por finalidade, validade e risco. Tratá-las como um módulo único evita duplicar a governança de contexto e oferece uma fronteira clara para o Core e os especialistas, preservando a distinção interna entre as categorias. A alternativa — três módulos separados — aumentaria o acoplamento e a superfície de manutenção sem benefício correspondente.

**Consequência:** o Core e os especialistas conversam com o módulo Memory; a diferença entre consultar a MKB, usar contexto de sessão e ler o histórico operacional é interna ao Memory. `ARCHITECTURE.md` e `MODULES.md` descrevem essa relação explicitamente. Esta decisão esclarece e complementa a DEC-010, sem substituí-la.

## JARVIS-DEC-014 — O Jarvis Developer nasce com contrato e default deny

**Status:** Candidata a aprovação humana
**Decisão:** a trilha Jarvis Developer / Autonomous Workspace usa o ciclo explícito INVESTIGAR → PROPOR → APROVAR → EXECUTAR → VALIDAR → RELATAR. Capabilities mutáveis ou externas permanecem desabilitadas por padrão e cada autorização é vinculada, temporária e de uso único para uma operação do plano e escopo atuais.

**Motivo:** aprovação genérica ou inferida de linguagem natural permitiria escalada acidental de leitura para escrita, de commit para push ou de uma correção limitada para ações externas não autorizadas.

**Consequência:** a policy determinística é a autoridade de permissão; modelo/LLM apenas interpreta intenção. Leitura, escrita, rede, instalação, processos, Git mutável, commit, push, publicação e segredos são capabilities distintas. A Fase 0 não conecta nenhuma delas a executores reais.

**Alternativas rejeitadas:** ampliar diretamente o contrato genérico do Core criaria risco de regressão nos especialistas atuais; confiar apenas no classificador de comandos não vincularia aprovação ao plano/operação; criar novo Approval Gate, auditoria ou orquestrador duplicaria componentes existentes.

## Como registrar novas decisões

Uma nova decisão deve conter:

- identificador sequencial;
- status;
- decisão;
- motivo;
- consequências;
- alternativas relevantes, quando existirem.

Decisões substituídas devem permanecer no histórico e apontar para sua sucessora.
