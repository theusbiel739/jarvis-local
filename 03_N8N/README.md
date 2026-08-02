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

## Workflow: `jarvis_process.workflow.json` (Sprint 6.2)

Primeiro cliente n8n do Runtime local. Fluxo: **Manual Trigger → Set → HTTP Request**. O nó Set define o contrato oficial (`texto`, `origem: "n8n"`) e o HTTP Request envia `POST http://127.0.0.1:8765/process`.

Homologado em 2026-08-02 com n8n Community Edition local `2.32.5`, instalado nativamente no Mac. O teste confirmou HTTP 200, envelope do Runtime `6.1` e preservação do Approval Gate (`pendente_aprovacao` sem aprovação automática).

Pré-requisito: o Runtime precisa estar rodando localmente (`python3 -m core.runtime`).

Importar no n8n: menu do workflow → *Import from File* → selecione `03_N8N/jarvis_process.workflow.json` → *Execute Workflow*. A resposta do nó HTTP Request traz o envelope do Runtime (`request_id`, `status`, `solicitacao`, `resposta`, `runtime`).

O nó HTTP Request usa `onError: continueRegularOutput`, então respostas de erro de contrato (ex.: `texto` ausente → HTTP 400 `texto_ausente`) também seguem no fluxo em vez de interromper a execução. Pedidos sensíveis retornam `status: "pendente_aprovacao"` — o Approval Gate do Core é preservado; o n8n não decide a aprovação.

Smoke test ponta a ponta (sobe o Runtime e reproduz a requisição declarada pelo workflow, sem depender do n8n instalado):

```bash
python3 03_N8N/smoke_test.py
```
