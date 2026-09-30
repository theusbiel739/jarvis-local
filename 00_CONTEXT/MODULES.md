# Jarvis Local — Catálogo de Módulos

Status: Estrutura prevista
Regra: módulos descrevem responsabilidades; não representam implementação concluída — exceção: o Job Hunter já existe e está validado fora deste repositório (ver a seção Job Hunter)

## Core

**Objetivo:** coordenar o comportamento geral do Jarvis.

**Responsabilidades:**

- interpretar intenção;
- selecionar o módulo adequado;
- solicitar contexto;
- aplicar princípios e limites;
- consolidar respostas;
- avaliar risco e necessidade de aprovação;
- encaminhar ações aprovadas para execução.

**Integrações:** Chat Gateway, Memory, módulos especialistas, Approval Gate e Infrastructure.

**Dependências:** contratos comuns, runtime de IA e política de segurança.

**Evolução prevista:** roteamento básico, planejamento multietapas, avaliação de confiança e recuperação de falhas.

## Chat Gateway

**Objetivo:** oferecer um canal único de conversa entre usuário e Jarvis.

**Responsabilidades:**

- receber pedidos;
- apresentar respostas;
- coletar esclarecimentos e aprovações;
- exibir progresso, fontes, erros e resultados;
- preservar o contexto da sessão.

**Integrações:** Core e Memory.

**Dependências:** interface local e protocolo de mensagens.

**Evolução prevista:** texto primeiro; voz e outros canais apenas quando houver benefício validado.

## Study Assistant

**Objetivo:** apoiar planejamento, compreensão e revisão de estudos.

**Responsabilidades:**

- criar planos de estudo;
- explicar conteúdos;
- gerar exercícios e revisões;
- acompanhar objetivos;
- relacionar aprendizado a projetos e evidências práticas.

**Integrações:** Core, Memory, MKB, Research Assistant e Document Assistant.

**Dependências:** dados autorizados de formação, preferências e estudos.

**Evolução prevista:** sessões guiadas, revisão espaçada, acompanhamento de progresso e recomendações baseadas em lacunas reais.

## Research Assistant

**Objetivo:** investigar temas e produzir sínteses rastreáveis.

**Responsabilidades:**

- estruturar perguntas;
- pesquisar fontes autorizadas;
- comparar informações;
- resumir evidências;
- separar fatos, inferências e incertezas;
- registrar referências.

**Integrações:** Core, Document Assistant e Memory.

**Dependências:** ferramentas de busca autorizadas e política de fontes.

**Evolução prevista:** pesquisa local primeiro, pesquisa externa opcional, relatórios comparativos e atualização assistida de conhecimento.

## Job Hunter

**Objetivo:** apoiar descoberta, análise e preparação controlada de candidaturas.

**Estado atual:** exceção ao restante do catálogo. O Job Hunter já existe e está validado fora deste repositório (workflows e contratos no ambiente local do usuário). Ainda não foi integrado aqui; a integração está prevista para a Fase 4, por contratos, sem reescrever os pipelines atuais (ver DEC-009 em [DECISIONS.md](DECISIONS.md)).

**Responsabilidades:**

- descobrir e normalizar vagas;
- comparar requisitos com evidências da MKB;
- calcular compatibilidade;
- recomendar prioridade;
- preservar aprovação humana;
- planejar e gerar currículos estruturados;
- preparar futuras etapas de candidatura sem envio automático.

**Integrações:** Core, Career Assistant, MKB, Document Assistant e Infrastructure.

**Dependências:** contratos do Job Hunter, dados de carreira e workflows existentes.

**Evolução prevista:** integrar os pipelines existentes ao Core, incluir resumos periódicos e adicionar candidatura assistida somente após validação dos contratos e aprovações.

## Career Assistant

**Objetivo:** apoiar decisões e evolução profissional além de uma candidatura específica.

**Responsabilidades:**

- organizar objetivos de carreira;
- identificar lacunas e prioridades;
- relacionar estudos, projetos e mercado;
- apoiar portfólio, LinkedIn, networking e entrevistas;
- acompanhar decisões e próximos passos.

**Integrações:** Core, Job Hunter, Study Assistant, MKB e Document Assistant.

**Dependências:** perfil, preferências, carreira, competências, projetos e histórico confirmado.

**Evolução prevista:** planejamento trimestral, acompanhamento de evidências e recomendações consistentes entre carreira, estudos e portfólio.

## Document Assistant

**Objetivo:** compreender e produzir documentos a partir de fontes autorizadas.

**Responsabilidades:**

- ler PDFs e documentos;
- extrair texto e metadados;
- resumir e comparar conteúdo;
- produzir estruturas e versões em formatos autorizados;
- verificar consistência com as fontes;
- manter separação entre conteúdo público e instruções internas.

**Integrações:** Core, Research Assistant, Study Assistant, Job Hunter e Infrastructure.

**Dependências:** parsers locais, armazenamento autorizado e contratos de saída.

**Evolução prevista:** leitura de PDF, geração estruturada, conversão controlada de formatos e validação visual quando aplicável.

## Personal Organization

**Objetivo:** apoiar a organização de tarefas, prioridades, rotinas e compromissos pessoais.

**Responsabilidades:**

- organizar tarefas e próximos passos;
- ajudar a priorizar demandas;
- preparar rotinas e revisões periódicas;
- acompanhar pendências e decisões;
- propor lembretes e notificações;
- solicitar confirmação antes de criar ou alterar compromissos externos.

**Integrações:** Core, Chat Gateway, Memory e Infrastructure.

**Dependências:** preferências autorizadas, histórico operacional e mecanismos locais de notificação.

**Evolução prevista:** listas e revisões locais, lembretes, integração opcional com calendários e rotinas automatizadas aprovadas.

## Memory

**Objetivo:** fornecer o contexto correto sem transformar informações temporárias em fatos oficiais.

**Componentes internos:** o Memory é um módulo único que encapsula três componentes — MKB Access (consulta à MKB), Working Memory (contexto da sessão) e Operational History (histórico de aprovações e execuções). A Context Foundation da Fase A apenas constrói uma projeção passiva e bounded desses estados, mantendo `SHORT_TERM_CONTEXT`, `LONG_TERM_MEMORY` e `OPERATIONAL_STATE` separados; ela não substitui nem escreve em nenhum deles. Na Fase B, o Semantic Interpreter lê essa projeção em shadow mode para comparação observacional, sem controlar o router. Na Fase C, um evaluator offline compara esse resultado com ground truth humano, ainda sem autoridade operacional. Na Fase D.1, um contrato híbrido apenas observa lado a lado a rota legada, o Fast Context Resolver e o Semantic Interpreter, sem ligação ao Runtime e sem autoridade. Na Fase D.2, um evaluator offline compara os três contra o ground truth humano por família de uso, também sem autoridade. Na Fase D.3, o Runtime observa Legacy × Fast no tráfego real (RAM bounded, sem chamada extra de LLM), com o router legado como única autoridade. Após o hardening de continuidade (DEC-039), o Promotion Gate D.4 não promoveu nenhuma capability do Fast (DEC-040). Depois da continuação de estudo (DEC-041), do bloqueio de follow-up como assunto (DEC-042) e do QA real multi-domínio, a Contextual Intelligence foi **congelada** na Sprint 0 (DEC-043): Legacy continua a única autoridade, Fast/Hybrid em shadow e Semantic fora do caminho crítico. A relação está detalhada em [ARCHITECTURE.md](ARCHITECTURE.md) e nas decisões DEC-010, DEC-013 e DEC-032 a DEC-043 de [DECISIONS.md](DECISIONS.md).

**Responsabilidades:**

- consultar a MKB;
- manter memória de trabalho da sessão;
- recuperar histórico operacional relevante;
- indicar origem, validade e confiança;
- controlar o contexto entregue a cada módulo;
- propor, mas nunca efetivar silenciosamente, atualizações da MKB.

**Integrações:** Core, Chat Gateway, MKB e todos os especialistas.

**Dependências:** política de retenção, busca local e classificação das fontes.

**Evolução prevista:** busca por módulos, indexação local, recuperação semântica e processo de confirmação para novos fatos.

## Jarvis Developer / Autonomous Workspace

**Objetivo:** trabalhar de forma assistida sobre repositórios de código explicitamente
autorizados, com autonomia proporcional ao risco e controle humano em toda mutação.

**Estado atual:** **Developer Agent v1 (Developer 0–9) concluído e congelado** como subsistema
estável (DEC-031). Trilha especializada com roadmap próprio e numeração independente das fases
do produto — ver [DEVELOPER_ROADMAP.md](../01_DOCUMENTATION/DEVELOPER_ROADMAP.md) e DEC-014 a
DEC-031 em [DECISIONS.md](DECISIONS.md). Expansão exige novo gate humano.

**Responsabilidades:**

- registrar e resolver workspaces autorizados (nome/alias → caminho conhecido);
- compreender a estrutura do projeto por evidência, sem executar seu código;
- investigar separando observado, hipótese e lacuna;
- planejar mudanças e apresentar o diff real antes de qualquer escrita;
- executar comandos locais **somente leitura** por `argv`, sem shell, com a propriedade
  read-only garantida no execution boundary por política estrita de argv (DEC-030);
- aplicar uma alteração mutável apenas após aprovação humana vinculada à operação exata;
- validar a alteração aplicada com o teste **declarado pelo projeto** e reportar a evidência;
- após uma validação que falha, formular hipótese grounded e preparar a próxima tentativa, que
  só é aplicada com **nova** aprovação humana (Agentic Debug Loop v0);
- auditar toda decisão, permissão e negação.

**Componentes internos:** `workspace`, `codebase`, `investigation`, `planning`,
`patch_proposal`, `project_catalog`, `command_executor`, `mutation_executor`,
`post_patch_validation`, `debug_loop` e `developer_runtime` (adaptador para o Core).

**Integrações:** Core, Approval Gate, Memory (Working Memory), Infrastructure (persistência) e
Chat Gateway. Reusa esses componentes — não os duplica.

**Dependências:** autorização humana explícita do workspace, `PathPolicy`, classificação de
comandos, política estrita de somente-leitura e Approval Gate.

**Limites:** a única operação de escrita conectada é `SubstituirTexto` em um arquivo por
aprovação. Criar, remover e renomear arquivo existem apenas como proposta. Git mutável
(`add`, `commit`, `push`, branches, worktrees), instalação, rede, secrets e deploy permanecem
negados. Falha do teste pós-patch é reportada e pode gerar uma hipótese e uma próxima
tentativa (Debug Loop v0) — mas nunca é corrigida automaticamente nem revertida: cada tentativa
exige nova aprovação humana.

**Evolução prevista:** nenhuma em andamento — o v1 está congelado. Expansões possíveis
(operações de escrita adicionais, estratégias de hipótese, retomada controlada após reinício)
estão no backlog pós-v1 e só entram após novo gate humano, sempre atrás de aprovação humana e
com decisão arquitetural registrada antes da implementação.

## Infrastructure

**Objetivo:** executar, observar e sustentar os serviços operacionais do Jarvis.

**Responsabilidades:**

- integrar o Core ao n8n;
- executar workflows aprovados;
- operar o runtime local de IA;
- acessar arquivos com permissões controladas;
- registrar status, duração, falhas e evidências;
- gerenciar configurações e segredos;
- oferecer mecanismos de recuperação.

**Integrações:** Core, n8n, Ollama, armazenamento local e módulos que necessitam execução.

**Dependências:** ambiente local, permissões explícitas e contratos operacionais.

**Evolução prevista:** monitoramento, filas, reprocessamento seguro, notificações e manutenção simplificada.

## Relações principais

```mermaid
flowchart LR
    Chat["Chat Gateway"] --> Core
    Core <--> Memory
    Core --> Study["Study Assistant"]
    Core --> Research["Research Assistant"]
    Core --> Job["Job Hunter"]
    Core --> Career["Career Assistant"]
    Core --> Docs["Document Assistant"]
    Core --> Personal["Personal Organization"]
    Study <--> Research
    Job <--> Career
    Research <--> Docs
    Job <--> Docs
    Memory --> MKB
    Core --> Infra["Infrastructure"]
    Infra --> n8n
    Infra --> Ollama
```

## Regra para novos módulos

Um novo módulo só deve ser adicionado quando:

- existir uma necessidade recorrente;
- sua responsabilidade não couber claramente em módulo existente;
- entradas e saídas puderem ser definidas;
- limites e aprovações estiverem documentados;
- houver benefício suficiente para justificar manutenção adicional.
