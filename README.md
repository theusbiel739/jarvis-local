# Jarvis Local

Assistente pessoal modular, prioritariamente local, com roteamento de intenções, memória de trabalho, aprovação humana e integração opcional com modelos executados pelo Ollama.

O projeto separa três responsabilidades:

- o **Jarvis Core** interpreta, classifica e coordena solicitações;
- a **MKB** fornece somente o contexto pessoal autorizado;
- o **n8n** executa automações controladas fora do Core.

O objetivo é apoiar estudos, pesquisa, carreira e leitura de documentos sem executar ações sensíveis silenciosamente ou transformar inferências em fatos pessoais.

## Estado atual

O repositório contém uma implementação local funcional do Core e sua documentação arquitetural.

Principais capacidades:

- interface de linha de comando interativa e execução de pedidos únicos;
- classificação de intenção, avaliação de risco e roteamento por módulo;
- aprovação humana vinculada à solicitação para ações sensíveis;
- memória de trabalho limitada à sessão e histórico operacional;
- acesso governado a arquivos Markdown da MKB;
- leitura local de Markdown, TXT, DOCX e PDF com texto extraível;
- pesquisa web e integração opcional com Ollama;
- Runtime HTTP local para integrações privadas;
- cliente n8n Community local homologado para `POST /process`;
- especialistas de estudo, pesquisa e carreira em evolução;
- respostas estruturadas com fontes, lacunas e próxima ação sugerida.

O Core não executa candidaturas, publicações ou outras ações externas. A base operacional do n8n e a MKB pessoal permanecem fora deste repositório; apenas o workflow cliente homologado é versionado em `03_N8N/`.

## Arquitetura

```mermaid
flowchart LR
    U["Usuário"] --> G["Chat Gateway (CLI)"]
    G --> C["Jarvis Core"]
    C <--> K["MKB e memória autorizada"]
    C --> M["Módulos especialistas"]
    C --> A["Aprovação humana"]
    A --> N["n8n"]
    N --> C
```

A descrição completa está em [00_CONTEXT/ARCHITECTURE.md](00_CONTEXT/ARCHITECTURE.md). As decisões arquiteturais ficam registradas em [00_CONTEXT/DECISIONS.md](00_CONTEXT/DECISIONS.md).

## Requisitos

- Python 3.10 ou superior;
- `pypdf` para leitura de PDFs e execução integral dos testes;
- Ollama opcional para tarefas que utilizam um modelo local.

Nenhum serviço pago é obrigatório.

## Como executar

Clone o repositório, entre na pasta e crie um ambiente virtual:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install pypdf
```

Inicie a interface interativa:

```bash
python3 -m core.cli
```

Outras opções:

```bash
python3 -m core.cli "monte um plano de estudos de Python"
python3 -m core.cli --json "explique o que é SQL"
python3 -m core.cli --demo
python3 -m core.cli --demo-aprovacao
```

Quando o Ollama não está disponível, o Core mantém respostas estruturadas e informa a limitação sem interromper o fluxo.

## Runtime local (HTTP)

Além da CLI, o Core pode ser usado por outros sistemas locais (n8n, scripts, testes) através de um runtime HTTP mínimo, em biblioteca padrão, que faz apenas o transporte: recebe JSON, encaminha ao `JarvisCore` e devolve a resposta estruturada. O Approval Gate e toda a validação factual permanecem intactos.

Inicie o serviço (bind apenas em `127.0.0.1`):

```bash
python3 -m core.runtime            # http://127.0.0.1:8765
python3 -m core.runtime --port 9000
```

Endpoints:

- `GET /health` — verificação de saúde;
- `POST /process` — processa uma solicitação.

Entrada do `POST /process` (apenas `texto` é obrigatório; `request_id` é gerado se ausente, `origem` assume `api` e `metadados` é opcional):

```json
{ "request_id": "opcional", "texto": "pedido do usuário", "origem": "cli|n8n|api|teste", "metadados": {} }
```

Saída (envelope de runtime em torno do contrato do Core, sem alterá-lo):

```json
{
  "request_id": "req-...",
  "status": "sucesso|parcial|erro|pendente_aprovacao",
  "solicitacao": { "...": "contrato do Core" },
  "resposta": { "...": "contrato do Core" },
  "runtime": { "versao": "6.1", "duracao_ms": 0, "origem": "api" }
}
```

Exemplos com `curl`:

```bash
curl -s http://127.0.0.1:8765/health
# {"status":"ok","service":"jarvis-local"}

curl -s -X POST http://127.0.0.1:8765/process \
  -H 'Content-Type: application/json' \
  -d '{"texto":"monte um plano de estudos de Python","origem":"teste"}'
```

Erros de contrato (JSON inválido, `texto` ausente, corpo acima do limite) retornam um erro estruturado e nunca expõem stack trace. O runtime não abre porta em rede pública, não usa HTTPS e não possui autenticação nesta fase — é destinado a uso estritamente local.

### Persistência operacional (SQLite)

O runtime persiste automaticamente o estado operacional em um banco SQLite local (somente `sqlite3` da biblioteca padrão), para que solicitações, respostas, histórico operacional e aprovações pendentes sobrevivam a um reinício. Documentos, PDFs, CandidateFacts completos, prompts e credenciais **não** são persistidos.

Caminho do banco: `data/jarvis_operational.db` por padrão, sobrescrito por `JARVIS_DB_PATH` ou pela opção `--db`:

```bash
JARVIS_DB_PATH=/caminho/local/jarvis.db python3 -m core.runtime
python3 -m core.runtime --db /caminho/local/jarvis.db
```

O arquivo do banco (e seus auxiliares WAL/SHM) está no `.gitignore` e nunca deve ser versionado.

Endpoints de consulta (somente `127.0.0.1`, para QA e uso operacional básico):

- `GET /executions` — lista resumida das execuções persistidas;
- `GET /executions/{request_id}` — execução completa (solicitação + resposta);
- `GET /history` — eventos operacionais persistidos.

A persistência foi homologada manualmente com dois reinícios do Runtime, incluindo restauração e recusa de uma aprovação pendente. Se houver mais de uma aprovação pendente, o runtime restaura de forma determinística a **mais recente**. Falhas do banco retornam erro estruturado (`persistencia_falhou`) sem gravação parcial e sem expor stack trace.

## Testes

```bash
python3 -m unittest discover -s core/tests -v
```

A suíte contém 332 testes e cobre contratos, roteamento, aprovação humana, memória, leitura de documentos, pesquisa, integração local, persistência e cenários de falha.

## Estrutura

```text
Jarvis/
├── core/                 # Core, CLI, integrações locais e testes automatizados
├── 00_CONTEXT/           # Missão, princípios, arquitetura, decisões e roadmap
├── 01_DOCUMENTATION/     # Contratos e documentação transversal
├── 02_MKB/               # Limites da integração com a base pessoal
├── 03_N8N/               # Limites e futuros artefatos de automação
├── 04_MODULES/           # Especificações dos módulos
├── 05_PROMPTS/           # Prompts versionados
├── 06_TESTS/             # Estratégia e critérios de teste
├── CONTRIBUTING.md
├── LICENSE
└── README.md
```

## Privacidade e segurança

- credenciais, arquivos `.env`, chaves, bancos locais e dados privados são ignorados pelo Git;
- a MKB real e os workflows locais não são incluídos;
- ações externas exigem aprovação humana;
- fixtures de teste usam somente dados sintéticos ou anonimizados;
- segredos não devem ser adicionados ao código, aos prompts ou à documentação.

## Roadmap

O desenvolvimento é incremental:

1. fundação arquitetural;
2. conversação e Core;
3. conhecimento e documentos;
4. especialistas;
5. evolução, observabilidade e novas interfaces.

Consulte [00_CONTEXT/ROADMAP.md](00_CONTEXT/ROADMAP.md) para o escopo e os critérios de conclusão de cada fase.

## Contribuição

Antes de propor mudanças, leia [CONTRIBUTING.md](CONTRIBUTING.md). Alterações devem preservar a operação local, a aprovação humana e a separação entre decisão e execução.

## Licença

Distribuído sob a [Licença MIT](LICENSE).
