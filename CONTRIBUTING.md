# Contribuindo com o Jarvis Local

Este guia se aplica a desenvolvedores, agentes de IA e ferramentas de desenvolvimento que atuem no projeto.

## Princípios obrigatórios

- A IA decide; o n8n executa.
- A MKB é a única fonte oficial de conhecimento pessoal.
- O usuário mantém o controle de ações sensíveis.
- Processamento local é a opção preferencial.
- Reutilização vem antes de criação.
- Simplicidade vem antes de escala.
- Nenhuma informação da MKB pode ser inventada ou ampliada sem evidência.
- Ferramentas de desenvolvimento não são componentes operacionais do Jarvis.

Os princípios completos estão em [00_CONTEXT/PRINCIPLES.md](00_CONTEXT/PRINCIPLES.md).

## Fluxo de trabalho

Toda mudança deve seguir esta sequência:

1. **Planejamento**
   - definir o problema;
   - confirmar a fase atual;
   - localizar componentes existentes;
   - registrar limites, riscos e critérios de sucesso.

2. **Documentação**
   - atualizar contratos ou decisões afetadas;
   - definir entradas, saídas e responsabilidades;
   - evitar documentação paralela ou duplicada.

3. **Implementação**
   - trabalhar no menor escopo que entregue valor verificável;
   - reutilizar módulos e contratos existentes;
   - manter mudanças reversíveis;
   - não ampliar permissões ou dependências silenciosamente.

4. **Revisão**
   - validar comportamento e critérios de aceitação;
   - verificar privacidade, segurança e regressões;
   - confirmar que documentação e implementação permanecem alinhadas;
   - registrar limitações e evidências reais.

Nenhuma etapa autoriza automaticamente commit, publicação, envio externo ou alteração da MKB.

## Alterações arquiteturais

Uma mudança é arquitetural quando altera:

- responsabilidades entre IA, MKB, n8n ou módulos;
- fonte oficial de informação;
- contratos entre componentes;
- fluxo de aprovação;
- dependência obrigatória;
- modelo de memória ou armazenamento;
- limites de privacidade e segurança;
- sequência das fases do projeto.

Antes de implementar uma mudança arquitetural:

1. consultar `00_CONTEXT/`;
2. verificar decisões existentes;
3. apresentar motivo, impacto e alternativas;
4. registrar uma nova decisão ou substituir explicitamente uma anterior;
5. obter aprovação antes de alterar componentes dependentes.

Decisões antigas não devem ser apagadas. Quando substituídas, devem apontar para a decisão sucessora.

## Boas práticas

### Organização

- Manter cada arquivo em sua área responsável.
- Usar nomes claros e preferencialmente em ASCII.
- Evitar arquivos como `final`, `final_v2` ou `novo`.
- Não duplicar contratos, prompts ou fatos pessoais.
- Referenciar a fonte oficial em vez de copiar conteúdo desnecessariamente.

### Código e automação

- Separar decisão probabilística de execução determinística.
- Usar estruturas de dados explícitas e versionadas.
- Tratar erros e estados incompletos.
- Incluir aprovação humana quando houver impacto externo.
- Não armazenar segredos, credenciais ou dados pessoais no código.
- Não adicionar serviço pago como dependência obrigatória.

### Prompts

- Definir objetivo, contexto, entradas, saídas e limites.
- Exigir distinção entre fato, inferência e ausência de evidência.
- Não embutir dados pessoais que pertencem à MKB.
- Manter instruções internas fora das saídas públicas.
- Versionar alterações que mudem comportamento ou contrato.

### Documentação

- Escrever para pessoas e IAs que não conhecem o histórico das conversas.
- Priorizar clareza e decisões verificáveis.
- Registrar estado real; não descrever funcionalidades futuras como prontas.
- Atualizar documentos existentes antes de criar documentos equivalentes.

## Critérios para novas funcionalidades

Uma funcionalidade só deve avançar quando:

- resolve uma necessidade real e recorrente;
- está alinhada à fase atual do roadmap;
- não duplica capacidade existente;
- possui responsável e limites claros;
- tem entradas e saídas definidas;
- identifica dados e permissões necessários;
- define quando a aprovação humana é obrigatória;
- possui critérios de aceitação e teste;
- tem comportamento seguro em caso de falha;
- pode operar sem criar dependência paga obrigatória, ou apresenta justificativa aprovada;
- não altera fatos da MKB automaticamente.

## Checklist de revisão

- [ ] O escopo está explícito?
- [ ] A fase atual foi respeitada?
- [ ] Houve reutilização antes de criação?
- [ ] Entradas e saídas estão definidas?
- [ ] A MKB continua sendo a fonte oficial?
- [ ] Ações sensíveis exigem aprovação?
- [ ] Dados pessoais e segredos estão protegidos?
- [ ] Falhas interrompem a execução com segurança?
- [ ] Testes e evidências sustentam o resultado?
- [ ] A documentação descreve o estado real?
- [ ] Nenhuma mudança externa ou commit ocorreu sem autorização?
