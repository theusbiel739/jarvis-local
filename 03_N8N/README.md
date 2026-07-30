# 03_N8N

Área destinada à integração e ao versionamento controlado dos workflows do n8n.

## Conteúdo previsto

- exports revisados de workflows;
- contratos de entrada e saída;
- dependências locais;
- instruções de importação e validação;
- exemplos de payloads sem dados sensíveis;
- inventário dos workflows e seus estados.

## Limites

- Não versionar banco local, credenciais, segredos ou diretório de runtime.
- Não considerar um workflow exportado como prova de execução bem-sucedida.
- Não permitir que o n8n assuma decisões que pertencem à IA ou ao usuário.
- Não modificar workflows existentes apenas para adequá-los à estrutura do repositório.

Os pipelines atuais permanecem no n8n local até uma migração futura, explicitamente planejada e validada.
