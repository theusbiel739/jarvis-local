# Jarvis Local

![Status](https://img.shields.io/badge/status-em%20desenvolvimento-yellow)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![Licença](https://img.shields.io/badge/licen%C3%A7a-MIT-green)

> [!WARNING]
> **Work in Progress.** Projeto pessoal em desenvolvimento ativo. Parte das funcionalidades é experimental e a interface está em migração. Não é um produto pronto para produção.

Assistente pessoal modular em Python que roda na sua máquina. Ele interpreta o pedido, avalia o risco, encaminha para um especialista e pede aprovação humana antes de ações sensíveis. Os modelos rodam localmente pelo Ollama; o uso de Claude ou OpenAI é opcional e só acontece quando o usuário pede.

## O que já funciona

| Área | O que faz |
|---|---|
| **Core** | Classificação de intenção por regras, avaliação de risco (baixo, médio, alto) e roteamento explicável |
| **Aprovação humana** | Ações sensíveis ficam pendentes até um "sim" ou "não". Para ações externas, aprovar só registra a decisão: o Jarvis não envia candidaturas, mensagens ou publicações |
| **Especialistas** | Estudos, Pesquisa (web, via DuckDuckGo), Carreira e Vagas |
| **Documentos** | Leitura local de PDF, DOCX, XLSX, CSV, TXT e Markdown, com anexos na conversa |
| **Memória** | Conversas, planos de estudo com progresso, perfil e preferências em SQLite |
| **Conhecimento** | Ingestão de arquivos com busca textual (FTS5) e grafo de conhecimento com origem rastreável |
| **Candidatura assistida** | Compara currículo e vaga e gera um rascunho com validação factual. O envio é sempre do usuário |
| **Morning Briefing** | Resumo manual e somente leitura: pendências locais, clima, notícias, Google Agenda e metadados do Gmail |
| **Developer Agent v1** | Investiga projetos autorizados, propõe mudanças e, após aprovação, aplica substituições de texto e valida o resultado |
| **Brain Gateway** | Camada única de acesso a modelos: Ollama por padrão; Claude Code CLI e Codex CLI por opt-in, com barreira de privacidade e limite diário |
| **Interfaces** | CLI, API HTTP local, dashboard web e app de barra de menu para macOS |
| **n8n** | Workflow de exemplo que chama a API local do Jarvis |

## Em desenvolvimento

- **Dashboard v2** (`/v2/`): a tela *Hoje* já tem lembretes do iPhone (macOS), prioridades do dia e foco de 25 minutos. Conversas e as demais funções continuam no dashboard atual.
- **Compreensão de contexto**: os módulos de interpretação semântica rodam só em modo de observação e não decidem rotas.
- **Documentos** e **Organização pessoal** como especialistas próprios: previstos no catálogo, ainda não conectados ao Core.
- **Execução pelo n8n** de ações aprovadas: prevista na arquitetura, ainda não implementada.
- **App macOS**: funciona em build local; ainda sem assinatura válida, notarização ou atualização automática.

## Arquitetura

```mermaid
flowchart TD
    CLI["CLI"] --> CORE
    DASH["Dashboard web<br/>127.0.0.1:3000"] --> RT
    N8N["n8n (opcional)"] --> RT
    APP["App macOS"] -. inicia e monitora .-> RT
    APP -. inicia e monitora .-> DASH

    RT["Runtime HTTP<br/>127.0.0.1:8765"] --> CORE["Jarvis Core<br/>intenção, risco e roteamento"]
    RT <--> DB[("SQLite local")]

    CORE --> GATE["Aprovação humana"]
    CORE --> ESP["Especialistas<br/>Estudos, Pesquisa, Carreira, Vagas"]
    CORE --> DEV["Developer Agent"]
    DEV --> GATE

    ESP --> BG["Brain Gateway<br/>privacidade e limites"]
    BG --> OLL["Ollama (padrão)"]
    BG -. opt-in .-> CLOUD["Claude Code CLI<br/>Codex CLI"]
```

Princípios do projeto:

- **O modelo gera texto, não autoriza ações.** Risco, aprovação e validação são código determinístico.
- **Local por padrão.** Runtime e dashboard só escutam em `127.0.0.1`.
- **Falha segura.** Sem modelo, sem permissão ou sem fonte, o Jarvis informa a limitação em vez de inventar.

Detalhes em [ARCHITECTURE.md](00_CONTEXT/ARCHITECTURE.md) e nas decisões registradas em [DECISIONS.md](00_CONTEXT/DECISIONS.md).

## Tecnologias

- **Linguagem:** Python, com o Core quase todo em biblioteca padrão
- **Dados:** SQLite (com FTS5)
- **IA:** Ollama; Claude Code CLI e Codex CLI opcionais
- **Documentos:** pypdf, openpyxl e defusedxml
- **Interface:** HTML, CSS e JavaScript sem framework
- **macOS:** rumps, PyObjC e py2app
- **Testes:** unittest
- **Integração:** n8n, Google Calendar e Gmail (somente leitura)

## Como executar

Requisitos: Python 3.10 ou superior. O [Ollama](https://ollama.com) é opcional.

```bash
git clone https://github.com/theusbiel739/jarvis-local.git
cd jarvis-local

python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 -m pip install --require-hashes -r requirements-security.txt
```

**Terminal**

```bash
python3 -m core.cli "monte um plano de estudos de Python"
python3 -m core.cli --demo-aprovacao    # demonstra o fluxo de aprovação
python3 -m core.cli                     # modo interativo
```

**Dashboard** (em dois terminais)

```bash
python3 -m core.runtime      # API em http://127.0.0.1:8765
python3 -m core.dashboard    # abra http://127.0.0.1:3000
```

**API**

```bash
curl -s -X POST http://127.0.0.1:8765/process \
  -H 'Content-Type: application/json' \
  -d '{"texto":"monte um plano de estudos de Python","origem":"api"}'
```

**Com modelo local:** explicações, resumos e textos de candidatura usam o Ollama. Sem ele, o Jarvis usa respostas por regras quando existem e avisa quando não consegue responder.

```bash
ollama pull llama3
OLLAMA_MODEL=llama3 python3 -m core.runtime
```

Configuração do runtime, persistência, uploads e build do app: [guia de operação](01_DOCUMENTATION/OPERACAO.md).

## Testes

```bash
python3 -m pip install setuptools    # necessário no Python 3.12 ou superior
python3 -m core.tests.suite          # suíte offline completa, leva alguns minutos
python3 -m core.tests.suite unit     # só os testes unitários
python3 03_N8N/smoke_test.py         # contrato com o n8n
```

A suíte tem 3.187 testes e não usa internet, modelos reais nem arquivos pessoais da pasta `data/`. Parte dos testes executa o JavaScript do dashboard e é pulada sem o Node.js.

No Linux com Python 3.10, 2 testes de isolamento falham. Eles proíbem o módulo `subprocess`, que o próprio Python carrega junto com `uuid` nessa combinação. Com Python 3.13, eles passam.

## Privacidade e limitações conhecidas

- Bancos, uploads, logs e credenciais ficam fora do repositório.
- Os tokens do Google ficam no Keychain do macOS.
- Conversas com anexos são marcadas como somente locais e não vão para a nuvem.
- A pesquisa web envia a consulta ao DuckDuckGo.
- A API local não tem autenticação: outros usuários do mesmo computador podem acessá-la. Não exponha as portas na rede.

## Estrutura

```text
core/               Core, runtime, dashboard, especialistas e testes
app/                App de barra de menu para macOS e build
00_CONTEXT/         Arquitetura, decisões e roadmap
01_DOCUMENTATION/   Contratos e guias técnicos
03_N8N/             Workflow de exemplo e smoke test
scripts/            Ambiente de build e verificações de migração
```

`02_MKB/`, `04_MODULES/`, `05_PROMPTS/` e `06_TESTS/` guardam, por enquanto, só as regras de cada área.

## Roadmap

- [x] Core, aprovação humana, runtime local e persistência
- [x] Brain Gateway e Morning Briefing manual
- [x] Developer Agent v1 e anexos locais na conversa
- [ ] **Agora:** Dashboard v2
- [ ] Voz com push-to-talk
- [ ] Consolidação das integrações
- [ ] Briefing agendado e sugestões proativas
- [ ] Distribuição do app (assinatura e atualização)

O planejamento completo está no [roadmap canônico](00_CONTEXT/ROADMAP_CANONICO.md).

## Sobre o desenvolvimento

Projeto criado por [Matheus da Silva Santos](https://github.com/theusbiel739), com Claude Code e Codex como apoio na implementação, na revisão e nos testes.

## Licença

[MIT](LICENSE)
