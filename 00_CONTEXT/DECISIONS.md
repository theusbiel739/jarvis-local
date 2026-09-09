# Jarvis Local — Registro de Decisões Arquiteturais

Status: Ativo
Finalidade: preservar decisões que orientam a evolução do produto

## JARVIS-DEC-001 — O produto passa a ser um assistente pessoal

**Status:** Aceita
**Decisão:** o Job Hunter deixa de representar o projeto inteiro e passa a ser um módulo especialista do Jarvis Local.

**Motivo:** a visão atual inclui estudos, pesquisa, documentos, organização pessoal e execução de tarefas.

**Consequência:** novos componentes comuns devem pertencer ao Core ou à infraestrutura, não ao Job Hunter.

## JARVIS-DEC-002 — A MKB é a única fonte oficial de conhecimento pessoal

**Status:** Aceita
**Decisão:** fatos pessoais persistentes são consultados e mantidos na MKB.

**Motivo:** uma fonte oficial reduz contradições e facilita validação.

**Consequência:** memória de conversa e logs operacionais não podem substituir ou atualizar silenciosamente a MKB.

## JARVIS-DEC-003 — IA e execução possuem responsabilidades separadas

**Status:** Aceita
**Decisão:** a IA decide e o n8n executa.

**Motivo:** separar interpretação de execução melhora controle, auditoria e segurança.

**Consequência:** ações operacionais devem chegar ao n8n como comandos estruturados e validados.

## JARVIS-DEC-004 — O funcionamento é prioritariamente local

**Status:** Aceita
**Decisão:** modelos, documentos, workflows e armazenamento devem operar localmente sempre que possível.

**Motivo:** privacidade, controle de custos e independência.

**Consequência:** integrações externas são opcionais e devem justificar dados enviados, custo e dependência.

## JARVIS-DEC-005 — A arquitetura é modular

**Status:** Aceita
**Decisão:** capacidades são organizadas em Core, infraestrutura e módulos especialistas com contratos explícitos.

**Motivo:** permitir evolução incremental e reduzir acoplamento.

**Consequência:** especialistas não controlam o sistema inteiro e não duplicam serviços comuns.

## JARVIS-DEC-006 — O controle humano é preservado

**Status:** Aceita
**Decisão:** ações sensíveis, externas ou irreversíveis exigem aprovação humana.

**Motivo:** recomendações probabilísticas não equivalem a autorização.

**Consequência:** módulos devem retornar propostas e estados de aprovação antes da execução.

## JARVIS-DEC-007 — Evitar dependências pagas obrigatórias

**Status:** Aceita
**Decisão:** a arquitetura base não dependerá de assinaturas ou APIs pagas para funcionar.

**Motivo:** sustentabilidade financeira e autonomia.

**Consequência:** serviços pagos poderão existir apenas como melhoria opcional e substituível.

## JARVIS-DEC-008 — Claude Code não integra a arquitetura

**Status:** Aceita
**Decisão:** Claude Code é uma ferramenta de desenvolvimento, assim como outras ferramentas usadas para construir ou manter o projeto.

**Motivo:** separar o produto de seu processo de construção.

**Consequência:** nenhum fluxo operacional do Jarvis pode depender de uma sessão de Claude Code.

## JARVIS-DEC-009 — O Job Hunter existente será preservado e integrado gradualmente

**Status:** Aceita
**Decisão:** os workflows e contratos existentes do Job Hunter formam o primeiro módulo especialista e não serão reescritos apenas para adotar a nova visão.

**Motivo:** reutilizar trabalho validado e reduzir regressões.

**Consequência:** a integração futura deverá ocorrer por contratos, sem alterar prematuramente os pipelines atuais.

## JARVIS-DEC-010 — Memória possui categorias distintas

**Status:** Aceita
**Decisão:** separar conhecimento pessoal, contexto temporário e histórico operacional.

**Motivo:** cada categoria possui finalidade, validade e risco diferentes.

**Consequência:** somente conhecimento confirmado pertence à MKB; conversas pertencem à memória de trabalho; execuções pertencem ao histórico operacional.

## JARVIS-DEC-011 — Contratos precedem novas automações

**Status:** Aceita
**Decisão:** toda integração nova deve definir entradas, saídas, limites, aprovações e tratamento de falhas antes de receber automações.

**Motivo:** evitar fluxos frágeis e responsabilidades implícitas.

**Consequência:** documentação de contrato faz parte do critério de prontidão de cada módulo.

## JARVIS-DEC-012 — A evolução será orientada por fases

**Status:** Aceita
**Decisão:** Fundação, Conversação, Conhecimento, Especialistas e Evolução formam a sequência de maturidade do projeto.

**Motivo:** limitar escopo e validar valor continuamente.

**Consequência:** ideias futuras entram no backlog até que os critérios da fase atual sejam atendidos.

## JARVIS-DEC-013 — Memory é o módulo que encapsula os componentes de memória

**Status:** Aceita
**Decisão:** MKB Access, Working Memory e Operational History são componentes internos de um único módulo, o **Memory**, e não módulos independentes.

**Motivo:** a DEC-010 já separa as três categorias de memória por finalidade, validade e risco. Tratá-las como um módulo único evita duplicar a governança de contexto e oferece uma fronteira clara para o Core e os especialistas, preservando a distinção interna entre as categorias. A alternativa — três módulos separados — aumentaria o acoplamento e a superfície de manutenção sem benefício correspondente.

**Consequência:** o Core e os especialistas conversam com o módulo Memory; a diferença entre consultar a MKB, usar contexto de sessão e ler o histórico operacional é interna ao Memory. `ARCHITECTURE.md` e `MODULES.md` descrevem essa relação explicitamente. Esta decisão esclarece e complementa a DEC-010, sem substituí-la.

## JARVIS-DEC-014 — O Jarvis Developer nasce com contrato e default deny

**Status:** Candidata a aprovação humana
**Decisão:** a trilha Jarvis Developer / Autonomous Workspace usa o ciclo explícito INVESTIGAR → PROPOR → APROVAR → EXECUTAR → VALIDAR → RELATAR. Capabilities mutáveis ou externas permanecem desabilitadas por padrão e cada autorização é vinculada, temporária e de uso único para uma operação do plano e escopo atuais.

**Motivo:** aprovação genérica ou inferida de linguagem natural permitiria escalada acidental de leitura para escrita, de commit para push ou de uma correção limitada para ações externas não autorizadas.

**Consequência:** a policy determinística é a autoridade de permissão; modelo/LLM apenas interpreta intenção. Leitura, escrita, rede, instalação, processos, Git mutável, commit, push, publicação e segredos são capabilities distintas. A Fase 0 não conecta nenhuma delas a executores reais.

**Alternativas rejeitadas:** ampliar diretamente o contrato genérico do Core criaria risco de regressão nos especialistas atuais; confiar apenas no classificador de comandos não vincularia aprovação ao plano/operação; criar novo Approval Gate, auditoria ou orquestrador duplicaria componentes existentes.

## JARVIS-DEC-015 — O Workspace da Fase 1 é somente leitura e não muta o projeto

**Status:** Candidata a aprovação humana
**Decisão:** a Fase 1 do Jarvis Developer representa e inspeciona um projeto **explicitamente autorizado** apenas em modo somente leitura (`core/workspace.py`). Registrar, abrir e fazer snapshot de um projeto não altera arquivos, Git index/HEAD/branch/worktree, dependências, lockfiles, configuração, caches ou processos. Nenhum comando mutável é necessário para descobrir um workspace; o estado Git é lido só por subcomandos read-only (garantidos pelo classificador de `core/code_policy.py`).

**Motivo:** abrir um projeto para "ver onde paramos" não pode ter efeito colateral. Descoberta irrestrita de disco, symlink escape ou `..` permitiriam vazar/alterar recursos fora do boundary; inferir histórico sem evidência produziria falso estado.

**Consequência:** cada projeto é contido por `PathPolicy` (realpath + commonpath), tem `project_id` estável por caminho canônico e é isolado de outros. O snapshot é evidência datada do momento (com proveniência) e não se apresenta como atual sem checagem de frescor. Não há Project Memory nesta fase: "onde paramos?" separa estado observável de histórico/inferência e assume honestamente a ausência de evidência. Reutiliza Approval Gate/auditoria/PathPolicy existentes; não cria sistema paralelo. Preserva integralmente o contrato da Fase 0 (DEC-014).

**Alternativas rejeitadas:** varrer o disco automaticamente quebraria o registro explícito; usar `GitPython`/rede adicionaria dependência e superfície mutável; carregar conteúdo de instruções agora invadiria o escopo semântico da Fase 2; um indexador completo seria a Fase 2, não a Fase 1.

## JARVIS-DEC-016 — Codebase Intelligence (Fase 2) é leitura estrutural, nunca execução

**Status:** Candidata a aprovação humana
**Decisão:** a Fase 2 do Jarvis Developer (`core/codebase.py`) compreende a estrutura de um projeto já autorizado pela Fase 1 apenas por evidência e somente leitura. Python é analisado com `ast` da stdlib (evidência forte); Java/JS/TS por heurística textual conservadora (confiança marcada como `heuristica`). A indexação não executa, não importa código do projeto e não usa subprocess; o Git read-only da Fase 1 permanece separado.

**Motivo:** entender um codebase para responder "quais controllers existem?" ou "onde está a integração com IA?" não pode ter efeito colateral nem confiar em runtime. Regex não pode fingir semântica completa, e conteúdo do projeto (comentários/README) é dado, nunca instrução (prompt injection não altera policy/boundary).

**Consequência:** reutiliza `ProjectIdentity`/`PathPolicy`/`IGNORE_DIRS`/auditoria da Fase 1 (sem registry ou boundary paralelo). Cada símbolo/arquivo carrega proveniência e confiança; referências distinguem definição/import/textual/inferência. Busca, ranking determinístico e `build_context` têm limites explícitos e sinalizam truncamento. Freshness por `sha256` marca `atual`/`stale`/`indisponivel` — o índice nunca se apresenta como atual silenciosamente. Entrypoint Spring Boot é reconhecido por evidência (`@SpringBootApplication`/`main`) sem alterar a heurística da Fase 1. Preserva integralmente Fases 0 e 1.

**Alternativas rejeitadas:** embeddings/RAG/vector db seriam semântica da fase seguinte e adicionariam dependências pesadas; Tree-sitter/LSP via instalação violaria "sem instalação"; executar/importar o projeto para introspecção quebraria a não-execução; um watcher/daemon introduziria estado mutável e superfície fora do escopo.

## JARVIS-DEC-017 — Investigation (Fase 3) separa OBSERVADO de HIPÓTESE e nunca age

**Status:** Candidata a aprovação humana
**Decisão:** a Fase 3 do Jarvis Developer (`core/investigation.py`) investiga tecnicamente uma pergunta sobre um projeto autorizado e devolve um `InvestigationReport` somente leitura, distinguindo obrigatoriamente OBSERVADO (findings sustentados por evidência), HIPÓTESE (interpretação marcada, com confiança e o que falta), INFERÊNCIA (só dentro de hipótese/lacuna) e LACUNA (o que a análise estática não prova + próximo passo recomendado, não executado). Findings jamais representam causalidade; import/annotation/texto nunca viram "chamada em runtime".

**Motivo:** um diagnóstico útil não pode inventar relações nem transformar hipótese em fato. A investigação é conhecimento/evidência, não ação: não corrige, não executa, não usa rede/subprocess/Git mutável, e não obedece instruções encontradas no código (prompt injection é dado).

**Consequência:** compõe `codebase.CodebaseIndex` (buscas dirigidas/freshness/proveniência) + `workspace.ProjectIdentity` (boundary da Fase 1) + auditoria, sem sistema paralelo e sem autoridade de execução. Estratégia determinística e limitada (âncoras→buscas→evidência→findings→hipóteses→lacunas), com limites explícitos. Freshness (CURRENT/STALE/PARTIAL/UNKNOWN) impede apresentar índice antigo como atual. Isolamento A≠B é reforçado (índice de outro projeto é recusado com audit denied). Self-inspection do próprio Jarvis usa as mesmas policies, sem privilégio adicional, e não é executada de verdade nesta fase. A dívida P3 da Fase 2 (ruído de substring) é mitigada nas âncoras, não corrigida no ranking. Preserva Fases 0, 1 e 2.

**Alternativas rejeitadas:** usar LLM como autoridade da camada estrutural quebraria o determinismo/testabilidade e o princípio "modelo não decide sobre o filesystem"; permitir findings causais ou execução de próximos passos violaria somente-leitura; conceder privilégio de self-inspection abriria bypass de boundary; refatorar o ranking da Fase 2 estava fora do escopo desta tarefa.

## JARVIS-DEC-018 — Planning (Fase 4) propõe mudança sem aplicar, executar ou aprovar

**Status:** Candidata a aprovação humana
**Decisão:** a Fase 4 do Jarvis Developer (`core/planning.py`) produz um `ChangePlan` — proposta estruturada de mudança — a partir de `ProjectIdentity` + `CodebaseIndex` + `InvestigationReport`. O fluxo permanece `INVESTIGAR → PROPOR` e termina na proposta; não entra em `APROVAR → EXECUTAR`. Nenhuma capability mutável é ativada: não edita, não aplica patch, não executa, não roda build/testes de projeto, não instala, não faz Git mutável/commit/push, não acessa secrets.

**Motivo:** planejar uma correção não pode ter efeito colateral nem antecipar aprovação. Propostas devem ser mínimas, sustentadas por evidência, com capabilities futuras declaradas (não concedidas), freshness/TOCTOU vinculados por hash e rollback nunca afirmado como garantido. Conteúdo do projeto é dado, nunca instrução (prompt injection não amplia escopo).

**Consequência:** reutiliza `CAPABILITY_MATRIX`/`NIVEIS_RISCO`/assinatura da Fase 0 (write≠network/install/git/publish/secrets; git.commit≠git.push), a investigação da Fase 3, o índice/freshness da Fase 2 e o boundary da Fase 1 — sem sistema paralelo e sem reutilizar o fluxo mutável do `code_agent`. Operações são estruturadas (`ADD_FILE`/`MODIFY_FILE`/`DELETE_FILE`/`ADD_TEST`/`MODIFY_TEST`/`UPDATE_DOC`), cada uma com capability futura e reversibilidade. O plano distingue OBSERVADO/INFERIDO/ASSUMIDO/NAO_CONFIRMADO; sem evidência suficiente → `needs_more_investigation`. Índice STALE/PARTIAL → não `ready_for_approval`. A assinatura determinística (project + hashes + operações + targets + capabilities + validações) vinculará plano↔aprovação na fase seguinte. Self-planning do próprio Jarvis não recebe privilégio. Preserva Fases 0-3.

**Alternativas rejeitadas:** reutilizar `code_agent` traria escrita em sandbox e execução de testes (fora do escopo read-only); gerar diff/patch aplicável anteciparia a Fase 5; conceder capability ou emitir ApprovalProof/PolicyDecision no planner quebraria a separação PROPOR≠APROVAR≠EXECUTAR; propor refatoração ampla sem evidência violaria minimal change.

## JARVIS-DEC-019 — Developer read-only entra no runtime sem cair no Approval Gate mutável

**Status:** Candidata a aprovação humana
**Decisão:** a Fase 4.5 liga o chat/dashboard ao fluxo Developer somente leitura via `core/developer_runtime.py` (`DeveloperRuntime`), roteado em `JarvisCore` no modo automático, ANTES do risco genérico. Um pedido read-only sobre projeto autorizado ("investigue/liste/proponha, sem editar") encadeia snapshot→codebase→investigation→planning com proveniência real e capability `workspace.read` (baixo risco), sem passar pelo Approval Gate genérico e sem inventar arquivos (fail-closed).

**Motivo:** o `KeywordRiskAssessor` marcava "editar"/"modificar" (mesmo negados) como risco médio e o Core criava pendência de aprovação antes de qualquer roteamento; as Fases 0-4 não tinham wiring ao runtime, então o pedido nunca chegava ao Workspace e o modelo chegava a alucinar arquivos. Read-only não pode exigir aprovação de escrita, e "propor" ≠ "aplicar".

**Consequência:** projeto é autorizado explicitamente em memória (`autorizar_projeto_developer(nome, caminho)`), resolvido por nome→`project_id` sobre o `WorkspaceRegistry`; sem autorização, resposta fail-closed explícita. Capabilities mutáveis (editar/commit/push) retornam `developer_mutacao_gated` — declaradas, não executadas, aprovação nunca fabricada; git.commit≠git.push, write≠network/install/publish/secrets. `core/risk.py` NÃO foi alterado (semântica de WRITE intacta); a correção é de roteamento. Modos Research/Study/Career não são sequestrados (detecção exige sinal estrutural forte). Não conecta execução/edição (Fase 5). Preserva Fases 0-4.

**Alternativas rejeitadas:** afrouxar `risk.py`/semântica de WRITE para "passar" quebraria governança; criar novo modo obrigatório no seletor contraria "automático detecta Developer"; um segundo registry/autorização duplicaria a Fase 1; descoberta automática de projetos violaria registro explícito e fail-closed; conectar execução seria a Fase 5.

## Como registrar novas decisões

Uma nova decisão deve conter:

- identificador sequencial;
- status;
- decisão;
- motivo;
- consequências;
- alternativas relevantes, quando existirem.

Decisões substituídas devem permanecer no histórico e apontar para sua sucessora.
