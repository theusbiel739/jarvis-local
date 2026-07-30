# Jarvis Local — Arquitetura

Status: Arquitetura de referência inicial
Objetivo: definir responsabilidades e relações estáveis, sem prescrever uma implementação prematura

## Visão geral

O Jarvis Local é organizado em cinco camadas:

1. **Interação:** recebe pedidos e apresenta respostas, aprovações e resultados.
2. **Core:** interpreta a intenção, consulta contexto e coordena módulos.
3. **Conhecimento:** fornece fatos oficiais da MKB e contexto temporário autorizado.
4. **Especialistas:** resolvem tarefas de um domínio específico.
5. **Execução:** realiza ações determinísticas por meio do n8n e de recursos locais.

```mermaid
flowchart TD
    U["Usuário"] --> G["Chat Gateway"]
    G --> C["Jarvis Core"]
    C <--> K["Conhecimento e Memória"]
    K --> MKB["MKB — fonte oficial"]
    C --> S["Módulos especialistas"]
    S --> C
    C --> A["Aprovação humana"]
    A -->|Aprovado| N["n8n — execução"]
    A -->|Pendente ou recusado| G
    N --> R["Resultado e evidências"]
    R --> C
    C --> G
```

## Responsabilidades

### IA

A IA interpreta pedidos, identifica intenção, consulta contexto, compara alternativas, seleciona o módulo adequado e propõe decisões.

A IA não deve:

- inventar fatos pessoais;
- executar diretamente ações operacionais externas;
- tratar uma recomendação como autorização;
- alterar a MKB sem um processo explícito de confirmação e validação.

### MKB

A MKB é a única fonte oficial de conhecimento pessoal persistente. Ela fornece fatos, preferências, histórico confirmado, projetos, estudos e contexto de carreira.

A MKB não é:

- fila de tarefas;
- log de execução do n8n;
- memória temporária de conversa;
- depósito indiscriminado de resultados.

### n8n

O n8n executa processos definidos e auditáveis. Ele recebe instruções estruturadas, valida condições, chama recursos locais, registra resultados operacionais e devolve evidências ao Core.

O n8n não deve decidir objetivos pessoais nem interpretar sozinho informações ambíguas.

### Módulos especialistas

Cada módulo concentra conhecimento e regras de um domínio. Ele recebe uma solicitação normalizada, consulta apenas o contexto necessário e retorna uma proposta estruturada ao Core.

Um especialista não deve assumir a governança do sistema inteiro nem executar responsabilidades de outro módulo.

### Aprovação humana

A aprovação humana é obrigatória quando uma ação:

- envia conteúdo a terceiros;
- cria compromisso, candidatura ou publicação;
- altera conhecimento oficial;
- modifica ou remove dados;
- gera custo;
- usa informação sensível;
- produz efeito difícil de reverter.

## Fluxo de uma solicitação

1. O Chat Gateway recebe o pedido.
2. O Core identifica intenção, risco e módulo responsável.
3. A camada de conhecimento recupera apenas o contexto necessário.
4. O especialista analisa o pedido e devolve uma proposta estruturada.
5. O Core verifica consistência, confiança e necessidade de aprovação.
6. Se houver ação operacional, o usuário aprova ou recusa.
7. O n8n executa somente a instrução aprovada.
8. O resultado retorna com status e evidências.
9. O Core apresenta a resposta e registra apenas o estado operacional necessário.

## Componentes

| Componente | Responsabilidade principal |
|---|---|
| Chat Gateway | Canal de entrada, saída e confirmação |
| Jarvis Core | Intenção, roteamento, decisão, governança e contexto |
| Memory | Módulo de contexto que reúne MKB Access, Working Memory e Operational History |
| Specialist Modules | Análise e produção por domínio |
| Approval Gate | Preservação do controle humano |
| n8n Integration | Entrega de comandos estruturados e coleta de resultados |
| Local AI Runtime | Inferência prioritariamente local |
| Observability | Status, erros, duração e evidências |

### Componentes de memória

O **Memory** não é uma memória única: é um único módulo que encapsula três componentes internos com finalidade, validade e risco distintos, conforme a DEC-010 e a DEC-013 em [DECISIONS.md](DECISIONS.md). O Core e os especialistas conversam com o módulo Memory; a distinção entre os componentes é interna a ele.

| Componente do Memory | Escopo | Estado correspondente |
|---|---|---|
| MKB Access | Consulta segura e seletiva à MKB | Fatos pessoais confirmados (somente leitura) |
| Working Memory | Contexto temporário da sessão | Conversa atual |
| Operational History | Histórico de solicitações, aprovações e execuções | Estado operacional |

Nenhum desses componentes promove contexto temporário a fato oficial: qualquer atualização da MKB segue sempre o processo explícito de confirmação humana.

## Contratos entre componentes

As integrações devem usar objetos estruturados e versionados. Todo pedido encaminhado a um especialista deve indicar, no mínimo:

- identificador da solicitação;
- intenção;
- módulo responsável;
- contexto autorizado;
- restrições;
- nível de risco;
- necessidade de aprovação.

Toda resposta deve indicar:

- status;
- resultado ou recomendação;
- fontes utilizadas;
- lacunas e incertezas;
- próxima ação sugerida;
- necessidade de aprovação;
- evidências de execução, quando aplicável.

A forma oficial e versionada desse contrato está em [01_DOCUMENTATION/CORE_CONTRACT.md](../01_DOCUMENTATION/CORE_CONTRACT.md).

## Separação de estados

| Tipo de informação | Local oficial |
|---|---|
| Fatos pessoais confirmados | MKB |
| Contexto da conversa atual | Memória de trabalho |
| Aprovações e execuções | Histórico operacional |
| Definições dos processos | n8n e documentação arquitetural |
| Documentos produzidos | Repositório de artefatos autorizado |

Essa separação evita que logs temporários se tornem fatos pessoais e que a MKB seja usada como banco operacional.

## Funcionamento local

O caminho preferencial é:

- modelos executados localmente;
- arquivos processados localmente;
- n8n local;
- armazenamento local;
- integrações externas opcionais e explicitamente autorizadas.

O funcionamento local não elimina a necessidade de segurança. Permissões, segredos, dados sensíveis e ações irreversíveis devem continuar controlados.

## Expansões futuras

- Entrada por voz.
- Notificações locais e resumos programados.
- Busca semântica na MKB e em documentos autorizados.
- Novos especialistas.
- Sincronização opcional entre dispositivos.
- Modelos locais diferentes por tipo de tarefa.
- Avaliação automática de qualidade e consistência.
- Painel de atividades, aprovações e saúde do sistema.

Essas expansões devem preservar os contratos, a modularidade e o controle humano.
