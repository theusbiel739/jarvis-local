# Jarvis Local — Contexto do Projeto

Status: Fundação arquitetural
Nome provisório: Jarvis Local
Escopo deste documento: visão geral do produto

## Missão

Construir um segundo cérebro digital pessoal que ajude o usuário a compreender informações, tomar decisões e executar tarefas com segurança, usando a MKB como fonte oficial de conhecimento pessoal e o n8n como camada de execução.

## Visão

O Jarvis Local deverá evoluir para um assistente pessoal modular, prioritariamente local e controlado pelo usuário. Ele deverá reunir conversação, conhecimento, agentes especialistas e automações em uma experiência única, sem transformar cada necessidade em um sistema isolado.

O produto deverá:

- compreender pedidos em linguagem natural;
- consultar o contexto pessoal autorizado;
- selecionar o módulo adequado;
- propor uma decisão ou plano;
- pedir confirmação quando a ação tiver impacto;
- delegar a execução ao n8n;
- apresentar resultados e evidências de forma clara.

## Objetivos

- Apoiar estudos, pesquisas e organização de conhecimento.
- Ler, resumir e comparar PDFs e outros documentos.
- Apoiar carreira, vagas, currículos e candidaturas.
- Gerar documentos a partir de informações verificadas.
- Organizar tarefas e rotinas pessoais.
- Executar ações por meio de workflows controlados no n8n.
- Reutilizar a MKB como contexto oficial, evitando informações conflitantes.
- Crescer por módulos independentes, sem perder uma governança central.

## Escopo

### Incluído na visão

- Interface conversacional.
- Orquestração de módulos especialistas.
- Consulta controlada à MKB.
- Memória de trabalho e histórico operacional.
- Processamento local de documentos.
- Integração com n8n para execução de tarefas.
- Confirmação humana para ações sensíveis ou externas.
- Notificações e resumos programados, em fases futuras.

### Fora do escopo inicial

- Autonomia irrestrita.
- Alteração automática de fatos na MKB.
- Execução de ações externas sem autorização.
- Dependência obrigatória de serviços pagos.
- Substituição de decisões humanas importantes.
- Treinamento de modelos próprios.
- Disponibilidade pública ou multiusuário.

## Tecnologias e papéis

| Componente | Papel no projeto |
|---|---|
| IA local | Interpretação, análise, planejamento e decisão assistida |
| Ollama | Execução local dos modelos de linguagem |
| n8n Community | Orquestração e execução de workflows |
| MKB | Fonte oficial de conhecimento pessoal |
| Markdown | Formato principal da documentação e da MKB |
| Armazenamento local | Documentos, resultados e estado operacional autorizado |
| Claude Code | Ferramenta externa de desenvolvimento; não integra a arquitetura do Jarvis |

As tecnologias específicas poderão evoluir. Os papéis arquiteturais devem permanecer estáveis.

## Estado atual

O projeto já possui uma base funcional voltada para carreira:

- MKB organizada em módulos e utilizada como fonte oficial.
- Ollama em execução local.
- n8n Community em execução local.
- `JOB_HUNTER_001_Discovery_MVP` para descoberta e análise de compatibilidade.
- `RESUME_PIPELINE_001` para planejar a adaptação de currículo.
- `RESUME_GENERATOR_001` para gerar currículo estruturado em JSON.
- Portão de aprovação humana antes da preparação de candidatura.
- Contratos e schemas específicos do Job Hunter.

Esses componentes representam o primeiro domínio especialista do Jarvis Local. Eles não constituem ainda um assistente pessoal completo.

## Próxima fronteira

A próxima etapa arquitetural é estabelecer o Core, o canal conversacional e o acesso governado ao conhecimento. Somente depois dessa fundação os novos especialistas deverão ser incorporados.
