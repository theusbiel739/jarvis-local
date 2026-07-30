# Jarvis Local — Contrato do Core

Status: Normativo
Versão do contrato: 1.0
Aplicação: comunicação entre Chat Gateway, Core, módulos especialistas e n8n

## Finalidade

Este documento formaliza o **contrato mínimo** de comunicação previsto na Fase 1 do roadmap e descrito em prosa na [ARCHITECTURE.md](../00_CONTEXT/ARCHITECTURE.md). Ele define as estruturas oficiais de **Solicitação** e **Resposta** trocadas entre os componentes do sistema.

O contrato é intencionalmente genérico: qualquer especialista atual ou futuro (Study, Research, Job Hunter, Career, Document, Personal Organization) deve conseguir consumir e produzir estas estruturas sem estendê-las de forma incompatível. Extensões específicas de um domínio vivem dentro do campo `contexto_autorizado` ou `resultado`, nunca alterando o formato base.

Este documento não implementa código nem define tecnologia de transporte. Ele define **forma e responsabilidade**, conforme o princípio "Contratos antes de integrações" (PRINCIPLES.md, item 14) e a DEC-011.

## Onde o contrato se aplica

```mermaid
flowchart LR
    G["Chat Gateway"] -->|Solicitação| C["Jarvis Core"]
    C -->|Solicitação normalizada| S["Especialista"]
    S -->|Resposta| C
    C -->|Comando estruturado| N["n8n"]
    N -->|Resultado + evidências| C
    C -->|Resposta| G
```

- **Chat Gateway → Core:** encaminha o pedido do usuário como Solicitação.
- **Core → Especialista:** repassa uma Solicitação normalizada, com contexto e risco já avaliados.
- **Especialista → Core:** devolve uma Resposta com proposta estruturada (nunca executa ação externa por conta própria).
- **Core → n8n:** só após aprovação (quando exigida), envia um comando de execução derivado da Resposta aprovada.
- **n8n → Core:** devolve status e evidências, que o Core incorpora à Resposta final.

## Estrutura da Solicitação

Toda Solicitação encaminhada a um especialista (ou ao n8n) deve conter, no mínimo, os campos abaixo.

| Campo | Obrigatório | Tipo | Descrição |
|---|---|---|---|
| `id` | sim | string | Identificador único e rastreável da solicitação. Usado para correlacionar Resposta, aprovações e evidências. |
| `intencao` | sim | string | Intenção interpretada pelo Core (o que o usuário quer alcançar), independente de fraseado. |
| `contexto_autorizado` | sim | objeto | Apenas o contexto necessário para a tarefa, recuperado pelo módulo Memory. Segue o princípio de contexto mínimo (PRINCIPLES.md, item 10). |
| `modulo` | sim | string | Módulo responsável por atender a solicitação (ex.: `research`, `job_hunter`, `document`). |
| `restricoes` | sim | lista | Limites explícitos da tarefa: escopo, formatos permitidos, fontes autorizadas, o que não deve ser feito. |
| `nivel_risco` | sim | enum | Risco avaliado pelo Core: `baixo`, `medio` ou `alto`. Orienta a necessidade de aprovação. |
| `necessidade_aprovacao` | sim | booleano | Indica se a ação resultante exige aprovação humana antes de qualquer execução. |

Notas:

- `contexto_autorizado` nunca deve conter a MKB inteira nem dados não relacionados à tarefa.
- `nivel_risco` é sempre definido pelo Core, não pelo especialista.
- A presença de `necessidade_aprovacao = true` bloqueia qualquer envio ao n8n até a confirmação humana.

## Estrutura da Resposta

Toda Resposta produzida por um especialista (e consolidada pelo Core) deve conter, no mínimo, os campos abaixo.

| Campo | Obrigatório | Tipo | Descrição |
|---|---|---|---|
| `id` | sim | string | Mesmo `id` da Solicitação correspondente. |
| `status` | sim | enum | Resultado do processamento: `sucesso`, `parcial`, `erro` ou `pendente_aprovacao`. |
| `resultado` | condicional | objeto | Conteúdo produzido ou recomendação estruturada. Obrigatório quando `status` é `sucesso` ou `parcial`. |
| `confianca` | sim | enum ou número | Confiança na resposta: `alta`, `media`, `baixa` (ou um valor normalizado equivalente). |
| `fontes` | sim | lista | Fontes utilizadas (MKB, documentos, pesquisa autorizada). Vazia apenas quando não houve consulta a fontes. |
| `evidencias` | condicional | lista | Evidências de execução (status, saídas, logs relevantes) devolvidas pelo n8n. Obrigatório quando houve execução. |
| `lacunas` | sim | lista | Incertezas, informações ausentes e suposições não confirmadas. Deve distinguir fato, inferência e ausência de evidência. |
| `proxima_acao_sugerida` | sim | objeto | Próximo passo recomendado, incluindo se exige aprovação humana. Pode ser "nenhuma". |

Notas:

- Uma Resposta com `status = pendente_aprovacao` descreve o que **seria** feito; nada é executado até a confirmação.
- `lacunas` nunca pode ser omitido para simular certeza. Ausência de evidência é informação, não licença para inventar (PRINCIPLES.md, itens 2 e 11).
- `evidencias` só existe para ações efetivamente executadas pelo n8n.

## Regras de aprovação

O campo `necessidade_aprovacao` deve ser `true` sempre que a ação, conforme a ARCHITECTURE.md e a DEC-006:

- envia conteúdo a terceiros;
- cria compromisso, candidatura ou publicação;
- altera conhecimento oficial (MKB);
- modifica ou remove dados;
- gera custo;
- usa informação sensível;
- produz efeito difícil de reverter.

Nesses casos o fluxo é: Especialista devolve `status = pendente_aprovacao` → Core apresenta ao usuário via Chat Gateway → somente após aprovação o Core envia o comando ao n8n.

## Tratamento de falhas

- Em erro ou ambiguidade, o especialista devolve `status = erro` (ou `parcial`) com `lacunas` preenchidas; o Core não converte falha de análise em ação externa (PRINCIPLES.md, item 12 — falhar com segurança).
- O `id` deve ser preservado em todo o ciclo para permitir auditoria no Operational History.
- Nenhuma Resposta autoriza execução por si só; a autorização vem do fluxo de aprovação, não do conteúdo.

## Exemplos ilustrativos

Os exemplos abaixo descrevem o **formato** do contrato. Não são implementação nem dados reais da MKB.

Solicitação:

```json
{
  "id": "req-2026-0729-a1b2",
  "intencao": "comparar duas ofertas de vaga por compatibilidade",
  "contexto_autorizado": {
    "perfil": "referencia_mkb:carreira",
    "vagas": ["vaga_x", "vaga_y"]
  },
  "modulo": "job_hunter",
  "restricoes": ["nao_enviar_candidatura", "apenas_fontes_autorizadas"],
  "nivel_risco": "baixo",
  "necessidade_aprovacao": false
}
```

Resposta:

```json
{
  "id": "req-2026-0729-a1b2",
  "status": "sucesso",
  "resultado": {
    "recomendacao": "vaga_x",
    "compatibilidade": { "vaga_x": 0.82, "vaga_y": 0.61 }
  },
  "confianca": "media",
  "fontes": ["mkb:carreira", "vaga_x", "vaga_y"],
  "evidencias": [],
  "lacunas": ["salario_da_vaga_y_nao_informado"],
  "proxima_acao_sugerida": {
    "acao": "preparar_curriculo_para_vaga_x",
    "necessidade_aprovacao": true
  }
}
```

## Versionamento

- Este contrato é versionado. A versão vigente é declarada no cabeçalho.
- Mudanças que alterem campos obrigatórios, sua semântica ou o fluxo de aprovação são **arquiteturais** e exigem registro em [DECISIONS.md](../00_CONTEXT/DECISIONS.md) antes da adoção (CONTRIBUTING.md).
- Extensões compatíveis (novos campos opcionais) podem ser adicionadas com incremento de versão menor, mantendo a retrocompatibilidade dos consumidores existentes.

## Referências

- [ARCHITECTURE.md](../00_CONTEXT/ARCHITECTURE.md) — contratos entre componentes (descrição em prosa).
- [PRINCIPLES.md](../00_CONTEXT/PRINCIPLES.md) — itens 2, 10, 11, 12 e 14.
- [DECISIONS.md](../00_CONTEXT/DECISIONS.md) — DEC-006 (controle humano) e DEC-011 (contratos precedem automações).
