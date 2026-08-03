# Jarvis Core — como rodar

Implementação do Core do Jarvis Local (Fases 2–5). Reaproveita Python stdlib
sempre que possível.

## Requisitos

- **Python 3.10+** (testado em 3.11).
- **pypdf** — dependência oficial do projeto (arquivo `requirements.txt` na raiz),
  necessária para ler arquivos `.pdf` (Study PDF e Candidatura Assistida com
  currículo em PDF). Instale as dependências do projeto:

  ```bash
  pip install -r requirements.txt
  ```

  Sem `pypdf`, os recursos de PDF degradam com erro estruturado
  (`leitor_pdf_indisponivel`) e os testes de PDF são **pulados** (skipped),
  não falham. DOCX, TXT e MD não precisam de `pypdf`.

- **Ollama** local — necessário para os recursos que usam IA (explicação,
  resumo, questionário, análise de carreira, candidatura assistida).
  Baixe um modelo, por exemplo:

  ```bash
  ollama pull qwen3:8b     # ou llama3, etc.
  ```

## Configuração do Ollama (variáveis de ambiente, opcionais)

- `OLLAMA_MODEL` — modelo usado (padrão: `llama3`).
- `OLLAMA_HOST` — padrão `http://localhost:11434`.
- `OLLAMA_TIMEOUT` — segundos (padrão `120`).
- `OLLAMA_THINK` — `1` para manter o modo de raciocínio ligado. Por padrão o
  raciocínio ("thinking") fica **desligado**, o que evita timeouts em modelos
  como o `qwen3:8b`.

## Candidatura assistida — pipeline orientado a fatos (Sprint 5.3)

A candidatura assistida foi redesenhada: em vez de **uma** geração longa, roda um
**pipeline de 14 etapas** onde o Jarvis é responsável pelos FATOS e a IA só redige
texto curto.

- O currículo é lido e um **inventário factual imutável** (`CandidateFacts`) é
  extraído — determinístico para Markdown/rótulos; IA-constrita e verificada só
  para PDF/DOCX sem estrutura.
- Requisitos da vaga, comparação, aderências e **lacunas estruturadas** (`Gap`)
  são **determinísticos** (sem IA).
- A IA faz apenas chamadas curtas (resumo, bullets por experiência, mensagem,
  perguntas), cada uma com limite de tokens próprio; o **currículo inteiro nunca
  é reenviado** após a extração.
- Toda saída passa por **validação factual e estrutural determinística**. Se a IA
  inventar tecnologia, elevar nível ou alterar data, o texto é **descartado** e
  volta ao texto-fonte; se uma etapa obrigatória falhar, o pacote inteiro é
  rejeitado (`candidatura_assistida_erro`) — nunca há candidatura parcial.
- O pacote é sempre um **rascunho para revisão humana**; nada é enviado.

Os limites por etapa (tokens, nº de reescritas por IA, retries) ficam em
`core/application_pipeline.py` (`Limites`). O `num_predict` é definido **por
etapa** pelo pipeline (não há mais 2048 fixo) e o timeout herda `OLLAMA_TIMEOUT`.

## Persistência operacional (Sprint 6.3)

`core/persistence.py` (`PersistenceStore`) é a **única** camada que conhece
`sqlite3` — Core, Runtime, Approval Gate, Working Memory e especialistas não
dependem de SQLite. O Runtime grava automaticamente execuções, eventos e
aprovações a cada `POST /process` (transação all-or-nothing) e, ao reiniciar,
restaura a aprovação pendente mais recente. Banco em `data/jarvis_operational.db`
por padrão, sobrescrito por `JARVIS_DB_PATH` ou `--db`. Não persiste documentos,
CandidateFacts completos, prompts nem credenciais. Consulta local:
`GET /executions`, `GET /executions/{request_id}`, `GET /history`. A persistência
foi homologada com dois reinícios reais; a limitação atual é restaurar somente a
aprovação pendente mais recente. O banco é estritamente local e ignorado pelo Git.

## Rodar os testes

Da raiz do repositório (`Jarvis/`):

```bash
python3 -m unittest discover -s core/tests -p 'test_*.py' -v
```

Suíte homologada da Sprint 8: 426 testes.

## Usar pela linha de comando

```bash
python3 -m core.cli "Explique o que é SQL"
OLLAMA_MODEL=qwen3:8b python3 -m core.cli "resuma o pdf /caminho/arquivo.pdf para estudar"
```
