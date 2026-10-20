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

## JARVIS-DEC-020 — Patch Proposal (Fase 5) mostra o diff real sem aplicar nada

**Status:** Candidata a aprovação humana
**Decisão:** a Fase 5 (`core/patch_proposal.py`) transforma um `ChangePlan` + transformações determinísticas em uma `PatchProposal` com o diff unificado EXATO (via `difflib`, em memória) do conteúdo REAL dos arquivos do workspace autorizado. O ciclo termina em PROPOR PATCH e PARA: não escreve arquivo, não aplica patch, não cria worktree, não executa comando/subprocess/testes, não faz Git mutável/commit/push, não usa rede/secrets, não fabrica ApprovalProof/PolicyDecision — mesmo se o usuário disser "aplique/edite/commit/push".

**Motivo:** revisar uma mudança exige ver exatamente como ela ficaria, mas gerar a proposta é read-only (`workspace.read`) e não pode virar execução nem antecipar aprovação. O alvo/transformação vêm de evidência estrutural/especificação determinística (nunca LLM como autoridade factual); sem texto-alvo real encontrado → NEEDS_MORE (nunca inventa); ADD_FILE só se declarado no plano.

**Consequência:** reutiliza `planning`/`developer_contract`/`workspace`/`codebase`/`investigation`/`audit` + `difflib`, e deliberadamente NÃO reutiliza `code_agent`/`worktree` (trilha mutável da Sprint 10: escrita em sandbox, subprocess, aplicação de patch). Boundary da Fase 1 (fail-closed A≠B, traversal/symlink/absoluto externo negados). Freshness/TOCTOU por `source_sha256` vs hash esperado do plano → STALE bloqueia READY, sem recálculo silencioso. `capabilities_required` são declaradas, não concedidas (write≠network/install/git/publish/secrets; commit≠push). `proposal_signature` é determinística e exclui UUID/timestamp, para a futura aprovação referenciar a proposta exata. Limites explícitos (arquivos/diff/conteúdo) sinalizam truncamento sem parecer completo. Integrado ao `DeveloperRuntime` (parser determinístico de troca literal), sem Approval Gate de escrita. Preserva Fases 0-4.5.

**Alternativas rejeitadas:** reutilizar `code_agent`/`worktree` traria escrita/sandbox/subprocess/execução de testes; gerar patch aplicável (git apply) seria execução (Fase 6+); usar LLM para localizar arquivo/símbolo ou inventar conteúdo violaria a proibição de invenção; recalcular o plano para esconder stale quebraria o TOCTOU.

## JARVIS-DEC-021 — Autorização explícita de workspace Developer pelo runtime (in-memory)

**Status:** Candidata a aprovação humana
**Decisão:** a Fase 5.1 adiciona `POST /developer/workspaces` em `core/runtime.py`, que registra explicitamente um workspace Developer (nome→caminho) na MESMA instância `server.jarvis_core` que atende o chat, reusando `JarvisCore.autorizar_projeto_developer` → `DeveloperRuntime.autorizar` → `WorkspaceRegistry.registrar`. Somente leitura: nenhuma capability WRITE, nenhuma ApprovalProof, nenhuma execução. Autorização é **apenas em memória** — nada é gravado em DB/config/arquivo e o reinício do runtime apaga a autorização.

**Motivo:** a autorização in-memory existia mas era inalcançável pelo dashboard/runtime, deixando o Developer read-only inutilizável (fail-closed permanente) na instância viva. Faltava um caminho operacional explícito, sem enfraquecer o fail-closed nem introduzir descoberta automática/persistência.

**Consequência:** endpoint fail-closed (JSON inválido/nome/caminho vazios/diretório inexistente → 400; interno → 500 sem traceback), sob o mesmo `jarvis_lock` (writer único), auditado pela `AuditTrail` existente com caminho redigido. Reusa boundary/PathPolicy da Fase 1 (realpath + validação de diretório); nenhum segundo registry ou segunda instância de JarvisCore. Sem descoberta automática, sem projeto implícito, sem alteração da semântica commit/push/install/network/secrets, sem tocar `risk.py`. QA real: TechBridge autorizado via endpoint → patch proposal read-only com diff real do `<title>` verdadeiro, sem aprovação de escrita e com ZERO MUTATION. Preserva Fases 0-5.

**Alternativas rejeitadas:** seeding por CLI/env no startup (menos interativo, exige reinício por projeto); persistir a autorização em DB/config (nova persistência sem decisão explícita — fica para decisão futura); expor autorização sem lock (corromperia o writer único); descoberta automática de projetos (viola registro explícito e fail-closed).

**Atualização (DEC-027):** a parte desta decisão que deixava a PERSISTÊNCIA da autorização "para decisão futura" foi resolvida pela **DEC-027** (Project Catalog persistente). O restante da DEC-021 — endpoint fail-closed, writer único sob `jarvis_lock`, reuso do boundary da Fase 1, ausência de descoberta automática — permanece vigente.

## JARVIS-DEC-022 — Autorização de workspace Developer conduzível pelo chat (multi-turno)

**Status:** Candidata a aprovação humana
**Decisão:** fechar a lacuna operacional da Fase 5.1 permitindo que o usuário autorize um workspace Developer pelo próprio chat/dashboard. `DeveloperRuntime.detectar_autorizacao` reconhece um pedido EXPLÍCITO ("autorize/registre o projeto X [em /caminho]") e `JarvisCore` roteia isso, no modo automático e ANTES do risco genérico, para `autorizar_projeto_developer` na MESMA instância viva. Sem caminho, o Jarvis pergunta o caminho (estado `WorkingMemory.autorizacao_pendente`, por-conversa) e a próxima mensagem com um caminho completa; nunca descobre/supõe. Permanece read-only, in-memory, `persistente=false`.

**Motivo:** o endpoint HTTP funcionava, mas frases naturais de autorização caíam no risco genérico ("gerar/criar" → "produz artefato" → Approval Gate) e nunca autorizavam — a autorização não era utilizável pelo usuário. A correção é de ROTEAMENTO (reconhecer a intenção explícita antes do risco), sem tocar `risk.py` nem enfraquecer o Approval Gate.

**Consequência:** autorização explícita e humana (exige o verbo; nome sozinho nunca autoriza); sem descoberta automática de diretórios; caminho canonicalizado e validado fail-closed (`WorkspaceRegistry`/`PathPolicy`); isolamento por conversa (pendência de A não completa em B); nenhuma capability WRITE, nenhuma execução, nenhuma persistência nova; reinício apaga a autorização. Reusa `POST /developer/workspaces`/`autorizar_projeto_developer` (mesma instância, mesmo lock). Approval Gate genérico intacto. QA real (chat, runtime HTTP): TechBridge autorizado em 2 turnos → patch read-only com diff real, sem gate de escrita, ZERO MUTATION. Preserva Fases 0-5.1.

**Alternativas rejeitadas:** afrouxar `risk.py`/semântica de WRITE para "passar" (quebraria governança); só endpoint HTTP sem caminho no chat (mantém a lacuna de usabilidade); autorizar por menção de nome sem verbo/caminho (autorização implícita — proibida); descoberta automática de projetos (viola registro explícito e fail-closed); persistir a autorização (decisão futura, fora do escopo).

## JARVIS-DEC-023 — O Jarvis Developer é uma trilha canônica com roadmap próprio

**Status:** Aceita
**Decisão:** a trilha Jarvis Developer / Autonomous Workspace passa a ser oficialmente canônica e ganha documento próprio, `01_DOCUMENTATION/DEVELOPER_ROADMAP.md`, com numeração **Developer 0…8** independente das cinco fases do produto (`00_CONTEXT/ROADMAP.md`). As Fases 1–5 do roadmap principal — Fundação, Conversação, Conhecimento, Especialistas, Evolução (DEC-012) — **não** são renumeradas, apagadas nem reinterpretadas. Os rótulos internos "Fase 3.1", "Fase 3.2" e "Fase 4.2", usados durante a implementação, deixam de ser nomenclatura válida e passam a constar apenas como equivalência histórica de Developer 6, 7 e 8.

**Motivo:** a trilha Developer evoluiu em 11 etapas sem existir no roadmap canônico, e seus rótulos internos colidiam com as Fases 3 (Conhecimento) e 4 (Especialistas) do produto. A ambiguidade impedia responder, apenas pelos arquivos do projeto, o que o Developer faz e quando um ciclo foi considerado pronto. Encaixar a trilha dentro da numeração global exigiria reinterpretar fases já entregues; tratá-la como trilha paralela preserva as duas leituras.

**Consequência:** `ROADMAP.md` ganha uma seção "Trilhas especializadas" que aponta para o roadmap Developer sem alterar suas próprias fases. Os documentos `DEVELOPER_CONTRACT/WORKSPACE/CODEBASE/INVESTIGATION/PLANNING/RUNTIME_INTEGRATION/PATCH_PROPOSAL` seguem válidos como registro histórico das etapas Developer 0–5.3 e são indexados pelo novo roadmap. Toda referência futura a uma etapa Developer usa o prefixo "Developer".

**Alternativas rejeitadas:** renumerar as Fases globais para abrir espaço (reinterpretação retroativa de entregas aprovadas); manter "Fase 3.1/3.2/4.2" (perpetua a colisão); tratar Developer como um especialista comum no catálogo de módulos (perderia o ciclo e a matriz de capabilities próprios).

**Atualização (DEC-031):** a numeração canônica foi estendida a **Developer 0…9** com o Debug Loop (Developer 9), e a fronteira oficial do **Developer Agent v1** passou a ser Developer 0–9. O restante desta decisão permanece vigente.

## JARVIS-DEC-024 — Terminal Developer é execução read-only, por argv, sem shell

**Status:** Aceita
**Decisão:** o Developer 6 (`core/command_executor.py`, `SafeCommandExecutor.executar`) executa comandos locais **somente leitura** dentro de um workspace autorizado. O comando é sempre um `argv` estruturado, nunca uma string de shell: `shell=False`, `cwd` preso à raiz autorizada, e três barreiras independentes — classe canônica `READ_ONLY` (`code_policy.classificar_comando`), allowlist de binários (`_EXEC_BINS`, ou `git` com subcomando de leitura) e validação de argumentos (`_argv_seguro`: metacaracteres, caminho absoluto, `~`, traversal, symlink escape, `find -exec/-delete`, `grep -R`). O texto do usuário nunca chega ao sistema operacional: `traduzir_intencao` mapeia intenção natural para um `argv` fixo da allowlist.

**Motivo:** investigar um projeto real exige rodar `ls`, `cat`, `find`, `grep` e `git status`; fazê-lo por shell reintroduziria injeção, redirecionamento e encadeamento. A classe canônica já existia em `code_policy` desde a Sprint 10 e não precisava de segunda política.

**Consequência:** processo em novo process-group (`start_new_session=True`); timeout e cancelamento matam o grupo inteiro (`os.killpg`), sem descendentes órfãos; saída bounded (64 KiB stdout, 16 KiB stderr) com flag de truncamento; timeout padrão 10 s e teto 60 s. Toda execução e toda negação são auditadas com capability `process.execute.readonly`. Não escreve, não aplica patch, não faz Git mutável, rede, install nem secrets. `core/code_agent.py` e `core/worktree.py` (protótipo mutável da Sprint 10) continuam deliberadamente desconectados.

**Limites:** a allowlist do executor é mais conservadora que a classe `READ_ONLY` (exclui `sed`, `awk`, `echo`, que aceitam `-i`/redirecionamento). Comando desconhecido → `UNKNOWN` → negado.

**Alternativas rejeitadas:** shell com escaping (superfície de injeção); reutilizar `code_agent`/`worktree` (trazem escrita em sandbox e aplicação de patch); allowlist de binários como política única, sem a classe canônica (duplicaria a política existente).

**Atualização (DEC-030):** as "três barreiras" descritas acima não bastavam — elas decidiam por binário e ignoravam opções, e a proteção efetiva dependia do tradutor a montante e do `find` BSD. A garantia de somente-leitura passou a ser a política estrita por programa/subcomando/opção no próprio execution boundary (**DEC-030**). `shell=False`, `cwd` na raiz, process-group, timeout, saída bounded e auditoria desta decisão continuam vigentes.

## JARVIS-DEC-025 — Mutação controlada: uma operação, aprovada, atômica e reversível

**Status:** Aceita
**Decisão:** o Developer 7 conecta **uma única** capability de escrita — `SubstituirTexto(arquivo, de, para)` — em `core/mutation_executor.py`, aplicada somente após aprovação humana explícita vinculada à operação exata e ao estado exato do arquivo. Não é terminal mutável genérico: a escrita é Python puro (`tempfile.mkstemp` + `os.replace`), sem shell e sem subprocess. `DeveloperPolicy` habilita apenas `write`; `git.commit`, `git.push`, `network`, `install`, `publish` e `secrets` permanecem desabilitados.

**Motivo:** aplicar uma correção revisada é o primeiro passo mutável útil, mas só é aceitável se a aprovação for inequívoca, intransferível e o estado do disco for reconferido no instante da escrita.

**Consequência:** a proposta (diff real via `patch_proposal`) **não escreve nada** e abre `WAITING_APPROVAL`. A execução revalida, nesta ordem: `conversation_id` da pendência, `project_id` do workspace, `ApprovalProof` (assinatura do plano + da operação, TTL, uso único), `DeveloperPolicy.avaliar` e **TOCTOU** — o `source_sha256` aprovado é reconferido contra o disco imediatamente antes de escrever; divergência → `STALE` e zero escrita. O conteúdo resultante é conferido contra o `new_sha256` aprovado. A escrita preserva o modo do arquivo (`os.chmod` antes do `os.replace`); após escrever, relê e valida — divergência ou erro de releitura → **rollback** para o conteúdo anterior. Estados: `EXECUTED`, `STALE`, `DENIED`, `FAILED`. O `fingerprint_substituicao` (arquivo + `source_sha256` + hash de `de` + hash de `para` + nº de ocorrências) entra na assinatura: mudar qualquer um invalida a aprovação. A identidade da aprovação é **canônica** — o id exibido, o persistido no ledger e o resolvido pelo "sim" são o mesmo `approval-…`, sem wrapper órfão e sem pendência fantasma em `/approvals`. Boundary de escrita pela `PathPolicy` (realpath + commonpath).

**Limites:** uma operação por aprovação, um arquivo por operação. Criar, remover e renomear arquivo existem apenas como **proposta** (`NovoArquivo`, `RemoverArquivo`), sem executor. Mutação multi-arquivo não existe. `git add`/`commit`/`push`/branches/worktrees permanecem fora.

**Alternativas rejeitadas:** aplicar patch por `git apply`/`patch` (seria execução mutável de Git); terminal de escrita genérico (perde o vínculo aprovação↔operação); escrita direta sem `os.replace` (janela de corrupção); recalcular o hash na execução para "passar" (destruiria o TOCTOU).

## JARVIS-DEC-026 — Validação pós-patch é declarada pelo projeto, separada da escrita, e nunca corrige

**Status:** Aceita
**Decisão:** o Developer 8 (`core/post_patch_validation.py`) executa, **somente** após uma escrita que chegou a `EXECUTED`, uma validação proporcional **declarada pelo próprio projeto** no manifesto `.jarvis/validacao.json`, e devolve evidência factual (`argv`, `rc`, `stdout`, `stderr`, `duracao_ms`). A validação é uma capability **separada** da escrita: a `ApprovalProof` de `write` não a autoriza, ela não cria nem consome aprovação, e não autoriza escrita, commit, push, install ou rede.

**Motivo:** uma alteração aplicada sem verificação é uma afirmação sem prova. Mas descobrir sozinho o que rodar — interpretar README, adivinhar scripts de package, deixar o LLM propor um comando — transformaria a verificação em execução arbitrária. A validação precisa vir de evidência estrutural declarada, não de inferência.

**Consequência:** seleção fail-closed — manifesto ausente, ilegível, maior que 64 KiB, corrompido, sem `validacoes`, com entrada malformada, ou sem entrada cujos `alvos` (globs `fnmatch`) casem com o arquivo alterado → `VALIDATION_UNAVAILABLE`, `argv` vazio, **zero** execução, e a alteração já aplicada **permanece aplicada** (não é falha de segurança e não dispara rollback). O manifesto declara intenção, não concede privilégio: o `argv` declarado ainda passa por classe canônica `TEST`, allowlist `_TEST_BINS` (`python`, `python3`), `argv[0]` sem `/`, `_argv_seguro` e `cwd` na raiz — caso contrário `VALIDATION_DENIED` com zero execução. Um `python`/`python3` nu é resolvido para `sys.executable`, sem confiar no PATH. Reusa o **mesmo** `SafeCommandExecutor` da DEC-024 (`shell=False`, process-group, timeout 20 s / teto 60 s, saída bounded), com capability de auditoria própria `process.execute.test` — não há segundo executor nem segunda política. Estados: `VALIDATED` (`rc == 0`), `VALIDATION_FAILED` (`rc != 0`, timeout ou cancelamento), `VALIDATION_UNAVAILABLE`, `VALIDATION_DENIED`.

**Limites (ausências deliberadas):** `VALIDATION_FAILED` **não** dispara rollback — o rollback transacional existe apenas para falha da própria escrita (DEC-025) — e **não** dispara auto-fix: nenhuma investigação automática, nenhum novo patch, nenhuma nova aprovação, nenhum Debug Loop. O estado observável passa a ser "mudança aplicada + validação falhou", e a próxima decisão é humana. Nenhuma validação roda antes da aprovação. O subprocesso herda o environment do runtime (sem allowlist de env) e o manifesto vive dentro do workspace — dívidas registradas em `DEVELOPER_ROADMAP.md` §8.

**Alternativas rejeitadas:** deixar o LLM propor o comando de teste (execução arbitrária); interpretar README/package scripts (descoberta não determinística); rodar a suíte inteira de um projeto real sem necessidade; reverter automaticamente quando o teste falha (esconderia o resultado e removeria a decisão humana); encadear correção automática (Debug Loop — exige decisão própria).

**Atualização (DEC-028):** a alínea que proibia "investigação automática" e "novo patch" após `VALIDATION_FAILED` foi substituída pela **DEC-028** (Debug Loop v0): o turno da falha pode fazer análise **somente leitura** e deixar uma hipótese pronta; propor a próxima tentativa exige pedido humano e aplicá-la exige **nova** aprovação. Continuam vigentes: sem rollback automático por teste falho, sem mutação automática, nenhuma validação antes da aprovação.

## JARVIS-DEC-027 — Project Catalog persistente (sucessora da persistência adiada na DEC-021)

**Status:** Aceita
**Decisão:** a persistência da lista de projetos conhecidos, que a **DEC-021** deixou explicitamente "para decisão futura", fica decidida aqui: `core/project_catalog.py` mantém um catálogo **explícito** em arquivo JSON local (`data/project_catalog.json`, env `JARVIS_PROJECT_CATALOG`), no mesmo idioma de `persistence.caminho_padrao()`. É *configuração* — lista de projetos que o humano já autorizou —, não estado operacional, por isso não ocupa a tabela `projects` do SQLite. Esta decisão substitui apenas a alínea de persistência da DEC-021; o restante daquela decisão permanece vigente.

**Motivo:** a autorização puramente em memória exigia reinformar o caminho absoluto a cada reinício e a cada conversa nova, tornando o Developer inutilizável na prática. Persistir a resolução nome/alias → caminho remove o atrito sem introduzir descoberta automática.

**Consequência:** **autorização humana preservada** — o catálogo só contém o que foi adicionado por ação humana explícita (autorizar um projeto persiste a entrada); nunca varre Home, Desktop, Documents, iCloud, GitHub ou volumes. **Resolução segura por workspace** — reusa o mesmo esquema de `project_id` (`sha256` do caminho canônico) de `workspace.py` e alimenta o `WorkspaceRegistry`/`PathPolicy` existentes, sem registry ou boundary paralelo; a disponibilidade do caminho é rechecada ao vivo a cada resolução. **Fail-closed** — arquivo corrompido não é deduzido nem apagado: catálogo vazio, flag `corrompido`, arquivo preservado e escrita recusada até resolução humana; projeto desconhecido não é adivinhado; ambiguidade (o mesmo token resolve para mais de um projeto) é pergunta explícita, nunca escolha silenciosa; alias que colide com outro projeto é rejeitado no cadastro. **Sem escrita arbitrária** — a única escrita é o próprio catálogo, atômica (`mkstemp` + `os.replace`), determinística e sem segredos. **Mecanismo controlado, não autorização irrestrita** — catalogado concede **apenas** `workspace.read` (baixo risco, contido pela `PathPolicy`); nunca concede `write`, patch, commit, push, network, install, secrets ou publish. Qualquer mutação continua exigindo o Approval Gate da DEC-025. `ProjectCatalog(None)` é puramente em memória, mantendo a suíte hermética.

**Alternativas rejeitadas:** manter a autorização só em memória (atrito que inviabilizava o uso real); gravar na tabela `projects` do SQLite (propósito distinto, acopla configuração a estado operacional); descoberta automática de projetos no disco (viola registro explícito e fail-closed); conceder `write` a projeto catalogado (transformaria conveniência de leitura em autorização de mutação).

## JARVIS-DEC-028 — Debug Loop v0: após falha, analisar e propor; aplicar só com nova aprovação

**Status:** Aceita — G-D9 aprovado em QA humano pelo dashboard (sessão `dbg-f34ada36bf0d`: tentativa 1 exit 1 → hipótese grounded sem mutação nem aprovação → nova aprovação distinta → tentativa 2 exit 0 → `RESOLVED`) e checkpointado em `e5bfa1e`
**Decisão:** o Developer 9 (`core/debug_loop.py`) abre uma `DebugSession` quando uma alteração aprovada termina em `VALIDATION_FAILED`. No mesmo turno, **somente leitura**, extrai a evidência da validação e formula uma hipótese **grounded**; se não houver hipótese verificável, escala. A próxima tentativa só é **proposta** quando o humano pede explicitamente ("prepare a próxima tentativa") e só é **aplicada** após uma **nova** aprovação humana, pelo fluxo normal do Developer 7 e 8. **Uma aprovação = uma mutação**: uma falha de teste nunca autoriza outro patch, e a aprovação de uma tentativa nunca vale para a seguinte. Esta decisão substitui a alínea da DEC-026 que proibia investigação e novo patch após a falha; os demais limites da DEC-026 permanecem.

**Motivo:** uma falha de validação traz evidência objetiva (exit code, testes, mensagens, traceback) que o Jarvis já possuía e descartava. Transformar essa evidência em uma próxima tentativa auditável é o menor salto útil rumo ao Agentic Debug Loop — desde que a autonomia de **escrita** não cresça junto. Autorização aberta ("continue até funcionar") ou aprovação válida para N patches trocariam controle humano por velocidade.

**Consequência:** hipótese v0 **determinística, sem LLM** — `REGRESSAO_DA_TENTATIVA_ANTERIOR`, aceita só com vínculo verificável entre a falha e o arquivo alterado (frame no arquivo ou teste que falhou importando o módulo, lido read-only), disco idêntico ao `new_sha256` da tentativa e reversão que reproduz **exatamente** o `source_sha256` anterior. Cada tentativa registra hipótese, patch, aprovação, validação, resultado e evidência. Estados da sessão: `HYPOTHESIS_READY`, `WAITING_APPROVAL`, `RESOLVED`, `ESCALATED`, `STOPPED`. Orçamento: 3 tentativas, 1800 s, 3 arquivos distintos; detecção de hipótese repetida, patch/estado repetido e falha repetida → `ESCALATED`. O grounding é reconferido no disco antes de propor; proposta que diverge da hipótese é retirada (`decidir(False)`). Estado em RAM na `WorkingMemory` da conversa; trilha por `AuditTrail` (`developer.debug.*`), `OperationalHistory` (`debug_<estado>` → `operational_events`) e snapshot na resposta persistida em `executions` — sem segundo sistema de memória. O módulo não importa `subprocess`/`shutil`, não abre arquivo para escrita, não chama executor, policy nem `autorizar`. Correção de corretude associada no Developer 8: cada validação Python usa `PYTHONPYCACHEPREFIX` novo e vazio, porque o CPython invalida `.pyc` por mtime em segundos + tamanho e uma reversão no mesmo segundo reaproveitava bytecode stale.

**Limites:** uma única estratégia de hipótese; nenhuma hipótese vinda de LLM; sessão não sobrevive a reinício; a proposta exige um turno humano próprio (o ledger persiste uma ação de aprovação por turno e a identidade canônica exige um id por turno). Git mutável, instalação, rede, shell, edição fora do workspace e segunda capability mutável permanecem fora.

**Alternativas rejeitadas:** aplicar o próximo patch automaticamente após a falha (viola a regra de ouro); aprovação válida para N tentativas ou "até ficar verde" (autorização aberta); abrir a aprovação da próxima tentativa no mesmo turno que resolve a anterior (deixaria a aprovação resolvida como pendência fantasma e quebraria a identidade canônica); hipótese livre por LLM sem validador determinístico (não auditável); reverter automaticamente (esconderia o resultado e removeria a decisão humana); retomar a sessão após reinício (exigiria reconstruir `ApprovalProof`).

## JARVIS-DEC-029 — Aprovação Developer pendente é expirada no reinício, nunca restaurada

**Status:** Aceita — parte do checkpoint `e5bfa1e` aprovado pelo humano junto com o G-D9 e da fronteira do Developer Agent v1 (DEC-031). O comportamento de reinício foi comprovado por teste automatizado HTTP + restart; não houve QA manual de reinício pelo dashboard
**Decisão:** ao iniciar, o runtime **expira** toda aprovação pendente emitida pelo `DeveloperApprovalGate` (`modulo = developer`, intenção "autorizar operação Developer vinculada"): a linha do ledger passa a `recusada` com `decisao = expirada_reinicio` e **não** é restaurada no Core. As demais aprovações pendentes seguem a regra de restauração existente.

**Motivo:** uma aprovação Developer depende de estado que só existe em RAM — o vínculo da `ApprovalProof`, a operação exata, o `source_sha256` e, desde o Developer 9, a sessão de depuração. Restaurá-la como pendência genérica (comportamento anterior, dívida D-1) fazia um "sim" pós-reinício ser registrado como aprovado sem aplicar nada, e poderia fazer o humano acreditar que uma tentativa foi executada.

**Consequência:** após reinício não há aprovação Developer fantasma em `/approvals`, nenhum "sim" executa mutação, nenhuma sessão de depuração é retomada, e nenhuma `ApprovalProof` é reutilizada ou reconstruída. A próxima ação volta a ser humana: pedir a alteração de novo. `PersistenceStore` ganha `listar_aprovacoes_pendentes` e `expirar_aprovacao` (atualiza só linhas ainda `pendente`). Resolve a dívida D-1.

**Limites:** o dashboard exibe a expiração como `recusada` (só conhece `pendente/aprovada/recusada`); o motivo real fica em `decisao`.

**Alternativas rejeitadas:** restaurar a pendência genérica (dívida D-1); persistir e reconstruir a `ApprovalProof` (aprovação sobreviveria ao contexto em que foi dada); criar status `expirada` exigindo mudança de dashboard e de schema de UI nesta etapa.

## JARVIS-DEC-030 — Somente-leitura garantido no execution boundary por política estrita de argv

**Status:** Aceita — QA humano pelo dashboard no TechBridge: `git status`, `head README.md` e `find *.html` exibiram resultado real; `find -fprint0 …` foi negado antes de qualquer execução; PRE×POST do TechBridge idêntico (sha, modo, mtime, `.git/index`, HEAD)
**Decisão:** a propriedade de somente-leitura do terminal Developer é garantida **no próprio execution boundary**, e não pelo tradutor de intenção. Todo argv READ_ONLY passa por `code_policy.validar_somente_leitura`, que valida o argv **completo** contra uma allowlist explícita por programa, subcomando, opção e tipo de valor; qualquer programa, subcomando, opção, valor ou forma desconhecida é negado (fail-closed). Opções capazes de escrita (`--output=`, `-fprint*`), alteração de estado (`git branch <nome>/-D/-m`) ou execução secundária (`rg --pre`, `find -exec`, drivers de diff externos) são negadas mesmo quando o binário-base é de leitura. Caminhos que chegam por **valor** de opção e pathspecs após `--` passam pela mesma contenção dos operandos. `SafeCommandExecutor` e `GitReader` reutilizam a mesma política. Toda execução git read-only roda com `GIT_OPTIONAL_LOCKS=0`, `core.fsmonitor=false` e sem `GIT_DIR`/`GIT_WORK_TREE`/`GIT_INDEX_FILE`/`GIT_EXTERNAL_DIFF`; em `diff`, `log` e `show` o boundary injeta `--no-ext-diff --no-textconv`.

**Motivo:** a auditoria de encerramento mostrou que o executor aceitava como READ_ONLY formas que escrevem ou executam (`git diff --output=/abs`, `git branch -D`, `rg --pre=sh`, `find -fprint0`), porque decidia por binário e ignorava tokens iniciados por `-`. O argv hostil `find -fprint0 …` era alcançável pelo chat e chegou a ser executado contra um projeto real; só o `find` BSD do macOS impediu efeito. A garantia dependia de comportamento incidental do host e da forma atual dos templates do tradutor.

**Consequência:** a garantia independe do tradutor, do texto do usuário, de um futuro argv produzido por LLM e da implementação BSD/GNU do binário — não se considera segura uma opção só porque o binário instalado não a implementa. Qualquer implantação futura (Linux, Home Server, Always-On) **deve** reutilizar este boundary, e nenhum argv pode contornar `validar_somente_leitura`. A allowlist de binários do executor passou a ser derivada da política; o classificador `classificar_comando` continua necessário, mas não suficiente. O git deixou de reescrever o `.git/index` durante leituras. Junto com esta decisão, a mensagem do chat passou a exibir o resultado real do terminal (argv, exit code, stdout redigido e limitado, stderr quando exit ≠ 0) ou a negação explícita da policy ("NEGADO pela política somente-leitura … Nada foi executado."), em vez do inventário genérico.

**Limites:** o caminho TEST (manifesto de validação) não recebeu política de opções (dívida D-15); comandos definidos na configuração local `.git/config`, como filtros `clean`, não são neutralizados (D-21); o conjunto de subcomandos git foi reduzido a `status`, `rev-parse`, `log`, `diff`, `show`, `ls-files` e `branch` em listagem.

**Alternativas rejeitadas:** endurecer apenas o tradutor (a garantia continuaria fora do boundary); denylist de opções perigosas (fail-open para opções novas ou específicas de GNU/BSD); depender do `find` BSD (incidental ao host); mudar a semântica de `classificar_comando` (usado para rotulagem por outros componentes).

## JARVIS-DEC-031 — Developer Agent v1 = Developer 0–9, concluído e congelado

**Status:** Aceita — decisão humana no fechamento documental do Developer Agent v1
**Decisão:** a fronteira oficial do **Developer Agent v1** é **Developer 0–9**: contrato, workspace, codebase, investigação, planejamento, integração ao runtime, patch proposal, autorização e Project Catalog, terminal read-only com boundary estrito, mutação controlada, validação pós-patch e Agentic Debug Loop v0. O v1 está **concluído** e congelado como subsistema estável. O Developer deixa de ser o foco principal imediato do Jarvis; a próxima etapa do produto será definida pelo humano.

**Motivo:** o ciclo completo — investigar, propor, aprovar, executar, validar e depurar com nova aprovação — foi implementado, auditado e aprovado em QA humano (gate do ciclo mutável em `018739f`, G-D9 em `e5bfa1e`, hardening do terminal). Continuar expandindo sem necessidade de produto aumentaria superfície de risco e manutenção.

**Consequência:** correções de defeito no v1 continuam permitidas. **Qualquer expansão de capability exige novo gate humano e decisão registrada.** As dívidas aceitas estão classificadas em `01_DOCUMENTATION/DEVELOPER_ROADMAP.md` §13 como v1.x, v2, infra futura e governança futura; nenhuma delas reabre um Developer 10. Não há Developer 10 iniciado e nenhuma trilha nova do produto (incluindo voz / Sprint 12) foi iniciada por esta decisão.

**Alternativas rejeitadas:** fechar o v1 em Developer 0–8 e tratar o Debug Loop como v2 (ele já foi aprovado em QA humano e integra o fluxo seguro de mutação); seguir para Developer 10 sem gate de produto; corrigir todas as dívidas P2/P3 antes de congelar (sem bloqueador real; seria um ciclo aberto de micro-correções).

## JARVIS-DEC-032 — Context Foundation nasce passiva e sem autoridade de decisão

**Status:** Aceita — Contextual Intelligence v1, Fase A; checkpoint `1bbee45`

**Decisão:** `ContextBuilder` produz um `ContextSnapshot` imutável, bounded e com proveniência,
separando contexto curto, referências de memória longa e estado operacional. A integração no
Runtime é exclusivamente shadow: o router legado permanece a única autoridade de decisão, o
snapshot não é entregue a especialistas nem persistido em bruto, e a observabilidade em RAM
retém apenas IDs, contagens, foco, latência, flags e status do build. Falha do builder é fail-open.

**Motivo:** criar uma base auditável para contexto futuro sem misturar memória conversacional,
fatos duráveis e autoridade operacional, nem introduzir regressão antes de um interpretador
semântico ser desenhado e aprovado.

**Consequência:** a Fase A não usa LLM, embeddings ou ferramentas; não resolve anáforas/ordinais,
não escolhe especialista, não muda rota, não concede permissão e não altera Approval Gate ou
Developer Agent v1. Interpretação e roteamento semântico permanecem para fase posterior ainda
não iniciada.

**Alternativas rejeitadas:** alimentar imediatamente o router/especialistas com o snapshot
(mudaria comportamento); persistir contexto bruto (risco de privacidade e schema desnecessário);
copiar memória/estado operacional integralmente (mistura de autoridade e retenção excessiva).

## JARVIS-DEC-033 — Semantic Interpreter observa em shadow mode sem autoridade

**Status:** Aceita — Contextual Intelligence v1, Fase B; checkpoint `0c69715`

**Decisão:** um `SemanticInterpreter` consulta somente o Ollama local já configurado e produz
um `StructuredIntent` imutável, bounded e validado de forma fail-closed. A interpretação roda
fora do caminho crítico, num worker daemon único com fila limitada, somente depois que o fluxo
legado já decidiu a `Solicitacao`. `ShadowDecision` compara as taxonomias e registra em RAM
confidence, divergência, referências candidatas, proveniência, modelo, latência e fallback.

**Motivo:** medir entendimento contextual e ambiguidade com dados reais antes de conceder à
semântica qualquer influência sobre comportamento, permissões ou efeitos.

**Consequência:** rota, especialista, resposta, aprovação e efeitos continuam integralmente
legados. Confidence não tem threshold autoritativo; referências resolvidas são candidatas;
Ollama offline, timeout, output inválido/excessivo ou fila cheia geram apenas observação de
fallback. Prompt e snapshot bruto não são persistidos. Fase C de avaliação/calibração não foi
iniciada.

**Alternativas rejeitadas:** trocar o classificador atual pelo LLM (mudança prematura de
produção); bloquear o request aguardando geração (degradação de latência); entregar callbacks,
tools ou objetos operacionais ao interpreter (expansão de autoridade); persistir prompts/raw
snapshots (retenção desnecessária e risco de privacidade).

## JARVIS-DEC-034 — Fase C mede sem transformar métrica em autoridade

**Status:** Aceita — Contextual Intelligence v1, Fase C; checkpoint `caf844d`

**Decisão:** um evaluator offline compara o `StructuredIntent` com um Golden Dataset pt-BR de
ground truth humano, separado em calibration e holdout. O legado é outro candidato observado,
não a verdade. Métricas de acurácia, abstention, resolução de referência, confident-wrong,
calibração e latência são produzidas sem alimentar o Runtime. Benchmarks reais do Ollama ficam
fora dos gates herméticos e não mudam timeout ou modelo padrão.

**Motivo:** decidir uma eventual arquitetura futura com evidência independente, incluindo
falhas e limitações de performance, antes de conceder qualquer autoridade à semântica.

**Consequência:** confidence e resultados de avaliação continuam informativos. Dataset, fixtures
e relatórios não contêm dados privados reais nem persistem prompts/snapshots brutos. Ajustes de
prompt só podem responder a classes de erro observadas e devem preservar parser fail-closed,
grounding, privacidade, fila bounded e isolamento entre conversas.

**Alternativas rejeitadas:** usar a rota legada como ground truth; aceitar IDs inventados para
melhorar métricas; ajustar frases específicas do dataset; tornar benchmark real requisito da
suíte; promover o Semantic Interpreter a router durante a avaliação.

## JARVIS-DEC-035 — Fast Context Resolver: protótipo de laboratório, sem autoridade

**Status:** Aceita como protótipo de laboratório (checkpoint `cc5d153`). O trecho "NÃO integrado" foi
superado pela DEC-038, que passou a executar o resolver no Runtime, somente em shadow e sem autoridade.

**Contexto:** o benchmark comparativo da Fase C (qwen2.5:7b, gemma3:4b, llama3.2:3b, qwen3:8b) mostrou
que nenhum LLM local testado combinava qualidade, confiabilidade estrutural e latência para
interpretar toda mensagem de forma síncrona. Surgiu a hipótese de arquitetura híbrida: resolver
deterministicamente os casos conversacionais simples e deixar o restante para uma camada semântica.

**Decisão:** foi criado o `FastContextResolver` (`core/fast_context_resolver.py`), isolado, sem LLM,
que usa somente o `ContextSnapshot` e devolve `RESOLVED`, `ABSTAIN` ou `DEFER`. Princípio:
precisão acima de cobertura; `DEFER` é preferível a resolução errada; nunca inventa alvo. Um
avaliador offline (`core/fast_context_evaluation.py`) reutiliza o Golden Dataset da Fase C.

**Evidência:** Golden Dataset + Blind Challenge 1 + Blind Challenge 2 foram usados para
hardening das regras e NÃO constituem validação cega final. A Blind Challenge 3 foi a validação
cega final da família crítica "continuidade + alvo explicitamente escrito": 12/12 casos, 7/7
MUST RESOLVE, 0 referências inventadas, 0 targets errados ou incompatíveis, 0 falsas
continuações perigosas, p50 ≈ 0,023 ms e p95 ≈ 0,031 ms. As demais famílias (pronomes,
demonstrativos, listas) foram endurecidas com conjuntos já conhecidos.

**Limitações conhecidas:** cobertura deliberadamente baixa (≈ 48% no Golden); `ele/ela` e
demonstrativos genéricos sempre `DEFER` porque não há tipo `person` confiável; a lista de palavras
genéricas e de preenchimento é manual; só resolve contexto (continuação, alvo, tipo de
referência, especialista) e nunca intent/action; amostras pequenas e sintéticas em pt-BR.

**Consequência:** o resolver permanece fora do Runtime e do router autoritativo, sem tool calls,
Approval Gate, Developer, mutações ou autoridade operacional, e não persiste conteúdo de conversa.
Testes garantem que nenhum módulo produtivo o importa. Integração futura exige nova decisão
arquitetural. A Fase D não foi iniciada.

**Alternativas rejeitadas:** usar LLM em toda mensagem (latência e parse inviáveis); ampliar
cobertura com heurísticas para `ele/ela` e `isso` (risco de alvo errado); ligar o resultado ao
router durante o experimento.

## JARVIS-DEC-036 — Fase D.1: Hybrid Shadow Contract observa legado, Fast e Semantic lado a lado

**Status:** Aceita — Contextual Intelligence, Fase D.1; checkpoint `431af51`

**Problema real:** no uso diário o Jarvis precisa entender "e o segundo?", "continua", "agora
outra coisa" e "volta pro projeto X" sem inventar referência e sem levar dezenas de segundos.
Hoje não existe como ver, para a mesma mensagem, o que o router legado decidiu, o que o Fast
Context Resolver resolveria e o que o Semantic Interpreter sugeriu — e portanto não há evidência
para decidir se algum mecanismo merece promoção.

**Por que não LLM em toda mensagem:** o benchmark da Fase C (DEC-034/DEC-035) mostrou que nenhum
modelo local testado combina qualidade, estrutura confiável e latência para o caminho síncrono;
o `qwen2.5:7b` segue fail-open e apenas observacional.

**Por que o Fast Resolver sozinho não substitui o router:** ele resolve só contexto/referência
(continuação, alvo, tipo de referência), nunca intent/action, tem cobertura deliberadamente baixa
(≈ 48% no Golden) e adia (`DEFER`) tudo que não é simples. Ele não decide rota de produção.

**Decisão:** `core/hybrid_shadow.py` define `observe_hybrid(...)`, que recebe o snapshot, a rota
JÁ decidida pelo legado, o resolver rápido (injetado, sem import) e o `ShadowDecision` semântico
existente, e devolve uma `HybridShadowObservation` imutável com, por candidato, desfecho
(`resolved`/`abstain`/`defer`/`failed`/`timeout`/`unavailable`), latência, código de motivo, alvo,
continuação e rota normalizada, além de concordância quando comparável (rota vs legado, alvo e
continuação entre Fast e Semantic). Os contratos nativos não foram unificados: o detalhe de cada
um fica no `reason`. Reusa `ContextSnapshot`, `ShadowDecision`, `normalize_route` e o
`ShadowObserver` bounded. Única mudança em contrato existente: `ShadowDecision.continuation`
(aditivo, default `None`), necessário para comparar continuação/troca de assunto.

**Ausência de autoridade:** o legado continua a única autoridade; a observação nunca volta ao
request, a especialistas, ao Approval Gate, ao Developer ou a executores. Falhas e exceções dos
candidatos viram observação. A observação só guarda IDs, enums, códigos curtos e tempos — nada
de input, prompt, snapshot, labels ou resposta bruta do modelo. Heurísticas do Fast Resolver e
prompt/modelo do Semantic Interpreter não foram alterados.

**Escopo da D.1:** contrato + função pura + testes. A camada NÃO está ligada ao Runtime nem ao
router (teste garante que nenhum módulo produtivo a importa).

**Próximos gates ainda bloqueados:** D.2 Hybrid Evaluator; D.3 Shadow Runtime em produção real;
D.4 Promotion Gate; qualquer autoridade do Fast Resolver ou da semântica; substituição do
router legado. Cada um exige decisão humana separada.

**Alternativas rejeitadas:** um contrato único para os três sistemas (fingiria que fazem a mesma
coisa); ligar a observação ao Runtime já na D.1 (é a D.3); métricas/analytics genéricos sem uso
imediato.

## JARVIS-DEC-037 — Fase D.2: evidência por família sustenta Fast antes do Semantic (sem autoridade)

**Status:** Aceita — Contextual Intelligence, Fase D.2; checkpoint `b6123d5`. Conclusão arquitetural,
NÃO autorização de integração.

**Pergunta:** em quais situações reais o Fast Context Resolver melhora a interpretação do Jarvis
em relação ao Legacy e ao Semantic?

**Método:** `core/hybrid_evaluation.py` (offline) julga os três candidatos contra o `expected`
humano — nenhum deles é ground truth — somente em campos de contexto (rota, continuação, alvo,
tipo de referência, ambiguidade, abstenção). Desfechos: correto, errado, abstenção segura,
abstenção desnecessária, decidiu-em-caso-ambíguo, `DEFER` (não é erro) e falha. Reusa Golden
(33), `fast_context_evaluation`, `SemanticEvaluator`, `observe_hybrid` (D.1). O legado é
reproduzido sem JarvisCore (detecção de continuação + reescrita pela âncora + classificador;
`None` → `core`; sem âncora no fixture, `active_topic` faz o papel dela, o que favorece o legado).
`core/hybrid_supplement_dataset.json` acrescenta só 3 casos de famílias ausentes ("não, o outro"
×2 e "volta pro <projeto>"), com ground truth proposto na D.2 e pendente de revisão humana.

**Evidência (36 cenários, 2026-09-26):**
- Legacy: 4 corretos; rota certa em 5/28; decidiu nos 10/10 casos que exigiam abstenção.
- Fast: 11 corretos + 8 abstenções seguras = 19 seguros sem LLM; 17 `DEFER`; 0 erros e 0
  decisões em caso ambíguo. Corrigiu 10 casos em que o legado errou; o legado acertou 3 em que o
  Fast adiou (primeiro turno explícito e troca de assunto com palavra-chave).
- Semantic `qwen2.5:7b`, execução real: com o timeout de produção (1,5 s) 36/36 timeout. Com 60 s
  (duas execuções, resultado não determinístico): 2–4 corretos, 4–8 errados, 25/36 falhas (24
  saídas rejeitadas pelo parser fail-closed + 1 JSON inválido; nenhuma por timeout), p50 ≈ 19–22 s,
  p95 ≈ 31 s. Nos 17 `DEFER` do Fast, acertou 1.
- Todos falham em 14 casos: pronomes, demonstrativos genéricos, pedidos implícitos e parte das
  trocas de assunto sem alvo explícito.
- Latência p50/p95: Fast ≈ 0,04/0,07 ms; Legacy ≈ 0,3/0,5 ms.

**Por família:** Fast confiável em ordinal (2/2), continuidade (5/5, com abstenção segura sem
contexto), "o anterior/o outro" (5/5), referência ambígua (4/5) e alvo explícito nomeado (1/1).
Fast deve seguir adiando pronome, demonstrativo genérico, pedido implícito, alvo desconhecido e
pergunta nova. O legado continua melhor em pergunta nova explícita e em troca de assunto com
palavra-chave.

**Conclusão:** a evidência sustenta, como arquitetura futura, colocar o Fast antes de qualquer
camada semântica, restrito a contexto/referência e com o legado mantendo a rota. O Semantic
atual não oferece benefício no caminho crítico. O próximo gargalo real é pronome/demonstrativo/
pedido implícito, que nenhum candidato resolve hoje.

**Limitações:** amostra pequena e sintética; o Golden NÃO é cego para o Fast (usado no hardening,
DEC-035) e o suplemento também não — a taxa de 0 erro é otimista; o legado real tem Reference
Resolver de vagas, memória de estudo e modo de conversa que não foram reproduzidos; "rota errada
= core" não implica resposta ruim ao usuário.

**Consequência:** nada muda em produção. Runtime, router, Fast, Semantic, Approval Gate e
Developer permanecem inalterados. D.3 (shadow em produção real), D.4 (Promotion Gate) e qualquer
autoridade continuam bloqueados e exigem decisão humana.

**Alternativas rejeitadas:** "winner score" único (esconderia as diferenças por família); usar o
legado ou o Semantic como verdade; ampliar o dataset com dezenas de casos (as famílias já estavam
cobertas); ajustar prompt, modelo ou regras durante a medição.

## JARVIS-DEC-038 — Fase D.3: Hybrid Shadow ao vivo, Legacy continua autoridade

**Status:** Aceita — Contextual Intelligence, Fase D.3; checkpoint `2c8506a`, aprovada em QA real

**Motivo:** a D.2 (DEC-037) mostrou valor do Fast em ordinal, continuidade, "o anterior/o outro"
e abstenção segura, mas só em dados sintéticos e não cegos. Falta evidência do uso real.

**Decisão:** `processar_requisicao` chama `_hybrid_shadow_passivo` num único ponto: logo depois
de `_semantic_shadow_passivo`, quando o `ContextSnapshot` já existe e a decisão legada (`inter`)
já foi produzida, e antes da persistência e da resposta. O hook roda o `FastContextResolver`
sobre o snapshot, chama `observe_hybrid` e grava a `HybridShadowObservation` num `ShadowObserver`
bounded (100 registros, RAM). `criar_servidor` liga isso por padrão (mesmo padrão da Fase B);
um Core sem `fast_resolver`/`hybrid_observer` simplesmente não observa.

**Semantic:** nunca é chamado pela D.3. Se um `ShadowDecision` deste request JÁ estiver no
observer da Fase B, é reusado; senão fica `unavailable`, sem espera. Na prática o worker
assíncrono termina depois, então o valor usual é `unavailable`. Juntar resultados tardios exigiria
reconciliação assíncrona e fica como item futuro (D.4), não implementado.

**Ausência de autoridade:** a rota, a mensagem, os argumentos, o especialista, o Approval Gate,
o Developer e as ferramentas continuam 100% legados. Mesmo `RESOLVED` do Fast é só observação.
O hook é fail-open (exceção no Fast, no `observe_hybrid` ou no observer é engolida) e não
chama Core, runner semântico, store, executores ou LLM. Testes provam assinatura legada
idêntica com o shadow ligado/desligado, zero chamadas adicionais ao Ollama e observer bounded.

**Observabilidade:** só IDs (request/conversation id existentes, IDs opacos de entidade),
enums, códigos curtos e tempos; nada de input, snapshot, prompt ou resposta de modelo; sem
persistência nova. Para QA manual, o `GET /diagnostics` já existente (host local, redigido)
passa a incluir `hybrid_shadow` com as 20 observações mais recentes. Não há endpoint, dashboard
ou log novo.

**Overhead medido:** o hook custa ≈ 0,02–0,06 ms; no request sem LLM o p50 sobe ≈ 0,03–0,06 ms.
Irrelevante.

**Próximos gates bloqueados:** D.4 (Promotion Gate) e qualquer autoridade do Fast ou da
semântica exigem QA real e decisão humana.

## JARVIS-DEC-039 — Hardening pós-D.3: foco atendido sobrevive a follow-up não entendido

**Status:** Aceita — hardening de continuidade pós-D.3; checkpoint `4dbe2ab`, aprovado em QA real

**Problema real (QA):** em "quero estudar SQL" → "um resumo" → "continua, fale mais sobre o
assunto" → "continua", o 3º turno não foi entendido (Legacy e Fast leram "fale mais sobre o
assunto" como conteúdo novo) e, por isso, o ContextBuilder passou a usar essa tentativa
fracassada como foco; no 4º turno o assunto SQL tinha sumido do snapshot.

**Decisão:**
1. ContextBuilder: o foco (especialista, artefato/projeto/arquivos, decisão e assunto) vem do
   último turno ATENDIDO. Uma sequência final de turnos marcados pelo próprio legado como
   `intencao_nao_reconhecida` (verificada na execution persistida) não apaga o foco. Turnos
   recentes, resumo e recomendação continuam mostrando a última tentativa. Sinal explícito de
   troca de assunto (`EXPLICIT_TOPIC_SWITCH_RE`, agora definido uma vez em `context_contract` e
   compartilhado com o Fast) invalida o foco antigo. Sem evidência persistida, o comportamento
   anterior é mantido. Pedido de esclarecimento de um domínio identificado continua sendo foco.
2. FastContextResolver: "fale/explique/conte mais", "sobre o assunto/tema", "sobre isso" são
   referência ao assunto atual (`continuacao_do_assunto`), resolvidas só com âncora única. Nome
   desconhecido (Atlas, Mercúrio), alvo conhecido diferente do foco, `ele/ela` e demonstrativos
   genéricos mantêm o comportamento anterior.

**Consequência:** o legado não muda (`eh_continuacao` e o router seguem errando o 3º turno; isso
é registrado, não corrigido). O Fast continua só em Shadow. Os números da D.2 no Golden não
mudaram (Fast 11 corretos, 8 abstenções seguras, 17 DEFER, 0 inseguros).

**Limitação conhecida:** fora de estudo, o ContextBuilder não cria entidade de assunto, então
"continua" em pesquisa/carreira sem projeto ou artefato ativo segue sem âncora.

## JARVIS-DEC-040 — Fase D.4: Promotion Gate NÃO aprovado; nenhuma capability do Fast promovida

**Status:** Aceita — Promotion Gate D.4 fechado como NÃO aprovado; confirmado no congelamento da
Contextual Intelligence (Sprint 0, DEC-043)

**Pergunta:** quais capacidades do Fast Context Resolver têm evidência para influenciar o
contexto real com risco baixo? Cada capability foi avaliada separadamente, distinguindo
evidência sintética (Golden, suplemento D.2 e testes derivados das regras), evidência cega (só o
Blind Challenge 3, relatado na DEC-035: 12 casos de continuidade + alvo escrito, dataset fora do
repositório) e evidência de uso real (uma conversa de QA pós-D.3, 6 observações).

**Decisões por capability:**
- Continuação explícita com foco único: MANTER EM SHADOW. Tem as três evidências, mas a real é
  n=1 e promover só a rota não resolve o problema: com a rota travada em `study` (conversation
  mode existente), o Study responde "Não identifiquei o tipo de estudo", porque não tem ação
  "continuar". Além disso, com o 3º turno atendido como esclarecimento, a entidade de tópico
  passa a ter como rótulo a própria frase ("continua, fale mais sobre o assunto") e o Fast a
  resolve por `entidade_nomeada`: alvo presente no snapshot, mas semanticamente errado.
- Continuação natural do assunto: MANTER EM SHADOW. Criada no hardening, depois do BC3; tem
  só evidência derivada das regras + real n=1.
- Ordinal em lista: MANTER EM SHADOW. Sem evidência cega nem real. Com o builder real só dispara
  em listas de vagas, que o Reference Resolver legado já resolve ("e o segundo?", "o último").
- "o anterior" e "o outro" com duas opções: MANTER EM SHADOW. Só sintéticos; com o builder real
  nunca disparam, porque o foco real é o artefato-lista, não um item com ordinal.
- Entidade explicitamente nomeada: BLOQUEADO. Falsos alvos reproduzidos com o builder real:
  "me explica python" e "quero estudar python" resolvem para a vaga "Desenvolvedor Python
  Júnior"; "como funciona engenharia de software?" resolve para outra vaga. O casamento por token
  distintivo erra com rótulos em texto livre.
- `ele/ela`, pronome sem tipo, demonstrativo genérico, pedido implícito, alvo inexistente,
  referência ambígua, `DEFER`, `ABSTAIN` e qualquer decisão dependente do Semantic: BLOQUEADO.

**Consequência:** nada muda em produção. O Legacy segue como única autoridade; Fast e Semantic
seguem em shadow; nenhum contrato de promoção foi aprovado e nenhuma feature flag foi criada.
Contexto continua separado de permissão.

**Condições para reabrir o gate (continuidade):** (1) o Study atender um follow-up de
continuação reaproveitando a última ação e o assunto atendidos (autorização própria); (2) o
alvo de continuidade não poder ser uma entidade de tópico cujo rótulo é uma frase de
continuação; (3) evidência real de mais de uma conversa e mais de um domínio. Para entidade
nomeada: casamento só por rótulo inteiro e tipo compatível, revalidado com dados reais.

**Alternativas rejeitadas:** promover o Fast inteiro; promover a continuidade só pela rota (a
resposta continua ruim); promover o ordinal (sem ganho sobre o legado); tratar dataset aprovado
como prontidão para produção.

## JARVIS-DEC-041 — Study continua a última atividade de estudo atendida (blocker nº 1 da DEC-040)

**Status:** Aceita — correção no domínio Study; checkpoint `8a2610a`, validada no QA real multi-domínio
(DEC-043). NÃO reabre o Promotion Gate.

**Causa:** `StudySpecialist.atender` escolhe a ação só pelo texto atual; "continua" não tem
resumo/explicação/questionário/plano e cai em `_indefinido` ("Não identifiquei o tipo de
estudo"), mesmo quando o turno anterior foi um estudo atendido com sucesso.

**Decisão:** somente no caminho que hoje termina em `_indefinido`, um follow-up com sinal de
continuação (os mesmos cues que o Study já usava para histórico) reaproveita a última atividade
atendida, se houver evidência inequívoca:
- ação: `resultado.tipo` do turno Study mais recente da Working Memory, com status sucesso e
  tipo em {resumo, explicação, questionário} (plano segue com a memória de estudo da Sprint 9.3);
- assunto: o conteúdo entregue nesse turno, injetado como histórico pelo mecanismo existente
  do prompt — sem schema novo e sem `tema`;
- tentativas marcadas pelo legado como `intencao_nao_reconhecida` são ignoradas; qualquer
  outro domínio atendido ou um erro Study mais recente bloqueiam a continuação;
- troca explícita de assunto (`EXPLICIT_TOPIC_SWITCH_RE`) ou palavra de conteúdo ausente do
  conteúdo anterior (assunto novo/outro) bloqueiam. Ação explícita segue o caminho normal.

**Consequência:** com a rota `study` (hoje: conversation mode Estudos, mecanismo existente),
"continua" e "continua, fale mais sobre o assunto" geram mais conteúdo do mesmo tipo sobre o
mesmo assunto. O router legado não mudou: no modo Automático esses follow-ups ainda caem em
`core`. Fast, Hybrid Shadow, Semantic, Approval Gate e Developer inalterados. Remove a condição
(1) da DEC-040; as condições (2) e (3) continuam pendentes e o gate não foi reaberto.

## JARVIS-DEC-042 — Follow-up e troca de assunto nunca viram assunto (blocker nº 2 da DEC-040)

**Status:** Aceita — correção na Context Foundation; checkpoint `c2416c7`, validada no QA real
multi-domínio com a limitação abaixo reproduzida (DEC-043). NÃO reabre o Promotion Gate.

**Causa:** o `ContextBuilder` derivava `active_topic` (e a entidade `study_topic`) de
`ConversationMemory.foco()`, cuja âncora é o último turno que o `eh_continuacao` do LEGADO não
reconhece como continuação. Esse critério foi feito para reescrita de rota, não para definir
assunto: "continua, fale mais sobre o assunto", "continua daí", "conte mais", "continua no
Atlas" e "beleza, continua" viravam âncora. No modo Estudos (turno atendido) o tópico passava a
ser a própria frase, e o Fast resolvia o "continua" seguinte por `entidade_nomeada` para ela.
Trocas de assunto também contaminavam: "agora outra coisa" virava tópico, e "deixa isso, vamos
falar de Docker" era anexada como refinamento do tópico anterior.

**Decisão:** no ContextBuilder, só para o cálculo do assunto (o `ConversationMemory` do legado
não muda):
- turno do usuário que é follow-up (alguma oração começa com cue de continuação) nunca é âncora;
- troca explícita de assunto é barreira: nada antes dela é elegível; ela só vira assunto se
  nomear um depois do sinal ("deixa isso, vamos falar de Docker"); sem isso, não há assunto.
Os cues (`CONTINUATION_CUE_RE`, `MORE_CUE_RE`) foram movidos sem mudança do resolver rápido para
`context_contract`, como fonte única; o Fast usa os mesmos objetos e seu comportamento não mudou.

**Consequência:** o assunto representa "sobre o que estamos falando", não a última frase.
Métricas do Fast no Golden idênticas (9 resolvidos, 7 abstenções, 17 DEFER, 0 inventados).
`entidade_nomeada` continua bloqueada e não ficou mais permissiva (falsos positivos da D.4
inalterados). Remove a condição (2) da DEC-040; a condição (3) segue pendente.

**Limitações conhecidas:** resposta a um pedido de esclarecimento que o legado não lê como
continuação (ex.: "uma explicação" após "quero estudar Docker") ainda vira âncora; o rótulo do
assunto continua sendo a frase do pedido ("quero estudar SQL"), não o assunto extraído.

## JARVIS-DEC-043 — Contextual Intelligence congelada (Sprint 0 do Roadmap Canônico 2026 v2.0)

**Status:** Aceita — Sprint 0 (fechamento e congelamento); baseline `c2416c7`, 2026-09-30.

**Decisão:** o ciclo atual de Contextual Intelligence (Fases A, B, C, D.1–D.4 e hardenings
DEC-039, DEC-041, DEC-042) é encerrado e **congelado**. O Legacy segue como única autoridade
de rota, especialista, permissão e efeitos. Fast Context Resolver e Hybrid Shadow continuam em
shadow; Semantic Interpreter continua fora do caminho crítico; nenhuma capability recebeu
autoridade; Approval Gate e Developer Agent v1 (DEC-031, congelado) não mudaram. Correção de
defeito que quebre invariante existente é permitida; novo refinamento contextual, promoção ou
novo edge case NÃO entram sem nova decisão humana. A trilha seguinte (Brain Gateway) avança sem
depender de refinamento contextual.

**Estado verificado no código (`c2416c7`):** `ContextSnapshot` só chega a `_semantic_shadow_passivo`,
`_hybrid_shadow_passivo` e ao `GET /diagnostics`; nenhum módulo de rota, especialista, Approval
Gate ou Developer lê o resultado do Fast, do Hybrid ou do Semantic.

**QA real multi-domínio (evidência, pós-DEC-042):**
- Study / SQL e Corinthians: continuidade segura observada.
- Study / Docker: o pedido de esclarecimento "uma explicação" contaminou o assunto e os
  follow-ups seguintes continuaram o contexto errado (limitação já registrada na DEC-042).
- Developer / TechBridge: "continua" resolveu o projeto corretamente por continuidade explícita;
  "fale mais sobre o assunto" NÃO foi seguro e mostrou risco de `entidade_nomeada`.
- Career: evidência incompleta/inconclusiva, com timeout observado.

Conclusão: a condição (3) da DEC-040 (evidência real em mais de uma conversa e domínio) **não**
está satisfeita com segurança. D.4 segue fechado; `entidade_nomeada` segue bloqueada; Fast
segue Shadow; promoção geral continua não madura. Nenhum patch novo foi feito.

**Baseline de testes (2026-09-30, Python 3.9.6, `c2416c7`):** suíte offline completa
(`python3 -m core.tests.suite`) 248 classes, 2036 testes, OK (2 skipped), ≈ 191 s. Classes da
Contextual Intelligence (Foundation A, Semantic B, Evaluation C, Fast, Hybrid D.1/D.2/D.3,
Continuity Hardening, Study Continuation, FollowUp Never Becomes Topic): 133 testes OK.
Regressões Study/follow-up/Reference Resolver/Conversation Mode: 104 testes OK. `compileall`
e `git diff --check` limpos. O ruído de `ConnectionResetError`/"invalid pdf header" no log é
esperado dos testes de servidor local e PDF inválido, não falha.

**Riscos residuais:**
- P1 — resposta a pedido de esclarecimento ("uma explicação") ainda vira âncora de assunto no
  ContextBuilder; hoje só afeta a observação shadow, mas bloqueia qualquer promoção.
- P1 — `entidade_nomeada` produz falsos alvos com rótulos em texto livre (vagas × "python",
  TechBridge × "fale mais sobre o assunto"); bloqueada.
- P1 — o router legado segue lendo "continua, fale mais…" como conteúdo novo no modo Automático
  (cai em `core`); a continuação de estudo (DEC-041) só vale com a rota `study`.
- P2 — fora de Study e Developer não há entidade de assunto; Career sem evidência conclusiva e
  com timeout observado.
- P2 — Semantic `qwen2.5:7b` inviável no caminho síncrono (timeout de 1,5 s em 36/36, D.2).
- P2 — evidências D.2/Golden não são cegas para o Fast; amostra real pequena.
- P2 — o Roadmap Canônico 2026 v2.0 não está versionado neste repositório.

**Feature flags e rollback:** não existe feature flag de Contextual Intelligence (a D.4 não
criou nenhuma). Os componentes são ligados por injeção: `JarvisCore.__init__` cria
`context_builder`/`context_observer`; `criar_servidor` cria `semantic_shadow`/`semantic_observer`
e `fast_resolver`/`hybrid_observer` quando ausentes. Todos os hooks são fail-open e sem
autoridade, então desligá-los não é necessário para segurança. Rollback é por checkpoint:
`c2416c7` (DEC-042, baseline Sprint 0) → `8a2610a` (DEC-041, único que muda comportamento
visível: Study) → `29f2ef1` (DEC-040) → `4dbe2ab` (DEC-039) → `2c8506a` (D.3, hook ao vivo) →
`b6123d5` (D.2) → `431af51` (D.1) → `cc5d153` (Fast) → `caf844d` (C) → `0c69715` (B) →
`1bbee45` (A) → `aac2170` (Developer v1 congelado, antes da Contextual Intelligence).

**Condições para reabrir a D.4 (todas, com decisão humana explícita):**
1. esclarecimento de domínio ("uma explicação", "um resumo") não substituir o assunto ativo,
   com teste de regressão do caso Docker;
2. `entidade_nomeada` casar só por rótulo inteiro e tipo compatível, sem falso alvo nos casos
   python/vaga, engenharia de software e TechBridge × "fale mais sobre o assunto";
3. QA real em ≥ 3 domínios (Study, Developer, Career) e mais de uma conversa por domínio, com
   0 alvo errado/inventado e sem timeout inconclusivo;
4. capability avaliada isoladamente, com feature flag desligável e rollback identificado antes
   de qualquer autoridade; contexto continua separado de permissão.

**Backlog de hipóteses (sem implementação, sem prioridade implícita):**
- H1 — tratar resposta curta a pergunta de esclarecimento como refinamento do assunto anterior;
- H2 — rótulo de assunto extraído (ex.: "SQL") em vez da frase do pedido;
- H3 — entidade de assunto para Career/Research;
- H4 — reconciliação assíncrona do `ShadowDecision` tardio com a observação híbrida;
- H5 — ação "continuar" no router legado do modo Automático;
- H6 — novo Blind Challenge cego para continuação natural, ordinal e "o anterior/o outro".

**Alternativas rejeitadas:** corrigir o caso Docker/TechBridge antes do congelamento (seria novo
refinamento contextual); promover a continuidade explícita com base no TechBridge "continua"
(n=1 por domínio, e o mesmo domínio mostrou falha em "fale mais"); criar documento paralelo de
fechamento (DECISIONS, MODULES, ROADMAP e 06_TESTS são suficientes).

## JARVIS-DEC-044 — Brain Gateway: inteligência interpreta, governança autoriza (Sprint 1.0)

**Status:** Aceita — Contract Gate da Sprint 1 (Roadmap Canônico 2026 v2.0); checkpoint
`539fcdc`. Subconjunto local implementado na DEC-045.

**Decisão:** o acesso a modelos passa, no futuro, por um Brain Gateway com contrato próprio
(`BrainRequest` → `BrainResult`), definido em
[BRAIN_GATEWAY_CONTRACT.md](../01_DOCUMENTATION/BRAIN_GATEWAY_CONTRACT.md). Ele escolhe entre
local, Claude e OpenAI por uma função pura e determinística sobre classe da tarefa (`light`,
`standard`, `heavy`), sensibilidade (`public`, `personal`, `restricted`), flags, segredo,
orçamento e circuit breaker. Local é o padrão e o fallback terminal. O Gateway só gera
texto/estrutura: não executa tool, não concede permissão, não aprova mutação, não faz commit, não
envia mensagem, não compra e não publica; não importa Approval Gate, `policy.py`, Developer ou
executores.

**Motivo:** permitir qualidade de modelo cloud em tarefas difíceis sem violar local primeiro
(DEC-004), sem dependência paga obrigatória (DEC-007) e sem mover dados pessoais para fora sem
necessidade e autorização (princípio 13).

**Consequência:** com cloud desligada (padrão), o comportamento é idêntico ao atual. `light`
nunca vai para cloud; `standard` exige justificativa registrada; `restricted` nunca sai; orçamento
padrão é 0 com hard stop. Claude como provider opcional de modelo não altera a DEC-008 (Claude
Code segue só ferramenta de desenvolvimento). Ativar qualquer provider cloud exige gate humano
separado, ledger de custo durável, redação ampliada (e-mail, telefone, CPF) e contexto
estruturado nos chamadores.

**Alternativas rejeitadas:** trocar o `OllamaClient` por um cliente cloud (dependência paga e
perda do modo offline); deixar um LLM decidir a própria rota ou a sensibilidade (autoridade para
o modelo e o Semantic no caminho crítico); fallback automático local → cloud (vazamento
silencioso de dados e custo); framework genérico de providers e plugins (sem necessidade atual).

## JARVIS-DEC-045 — Sprint 1.1: Brain Gateway local, cloud inexistente

**Status:** Aceita — Sprint 1.1; checkpoint `94dd1d1`. A lista de imports do Gateway foi ampliada
pela DEC-046 (barreira de dados).

**Decisão:** `core/brain_contract.py` e `core/brain_gateway.py` introduzem o fluxo
`Especialista → BrainClient → BrainGateway → provider local (OllamaClient)`. A rota é sempre
`local` (sem LLM decidindo); `allow_cloud=True` só muda o motivo para `cloud_unavailable`. Custo
estimado local = 0. Não existe provider, flag, chave, SDK ou HTTP de cloud. O adapter mantém a
assinatura `generate(prompt, num_predict, format_json) -> str`, repassa os argumentos só quando
informados (payload do Ollama idêntico), relança a exceção original em falha do provider e, se o
Gateway falhar antes do provider, chama o cliente local direto (fail-open local, nunca cloud).

**Integração incremental:** só o Study foi migrado; demais especialistas, Developer e Semantic
seguem no `OllamaClient` direto. `GET /diagnostics` expõe `brain` (últimas 20 observações:
caller, classe, provider, motivo, status, latência, custo, erro; sem prompt nem resposta).

**Autoridade:** o Gateway só importa `brain_contract`, `ollama` e `audit`; testes provam que ele
não importa Approval Gate, policy, Developer, executores ou rede, não abre socket/processo/
arquivo e não tem campo de proof, tool, permissão ou segredo.

**Consequência:** comportamento visível do Jarvis equivalente (testes comparam Study direto ×
via Gateway em sucesso e falha). Cloud continua bloqueada pelos três itens da DEC-044: ledger
durável, redação completa e contexto estruturado.

## JARVIS-DEC-046 — Sprint 1.2: barreira de dados do Brain Gateway (privacidade e minimização)

**Status:** Aceita — Sprint 1.2 (com a reconciliação de política documento/Career);
checkpoint `bd0f83d`.

**Decisão:** `core/brain_privacy.py` classifica cada pedido em `public`, `personal` ou
`restricted` e devolve `cloud_eligible`, motivo, tipos de achado, contagens e o payload
minimizado/redigido que PODERIA sair. Local é o padrão; cloud precisa provar que pode receber os
dados. Prompt opaco, origem desconhecida ou falha da barreira = `restricted`; nunca
`unknown → cloud`. A barreira não escolhe provider: a rota continua sempre `local`.

**Classificação:**
- `restricted`: segredo em forma de credencial (`api_key=`, `senha:`, `Authorization:`, Bearer com
  dígitos, prefixos `sk-`, `ghp_`, `AKIA`, `xox*-`, `AIza`, JWT, chave privada), valor real de
  segredo local (`SecretProvider`), `ApprovalProof`, **CPF** (identificador governamental: nenhum
  uso legítimo para um modelo e vazamento irreversível; formatado vale pela forma, 11 dígitos
  soltos só com dígito verificador válido), item declarado `restricted` (local-only), origem
  desconhecida, prompt opaco e, por origem (motivo `restricted_origin`, como no contrato 1.0):
  documento enviado pelo usuário (`document_excerpt`, inclui currículo) e qualquer pedido de
  `caller` `career` ou `job_hunter`. O chamador não consegue rebaixar essas origens. Um único
  achado restrito bloqueia o pedido inteiro.
- `personal`: e-mail, telefone BR, caminho local absoluto e itens `turn` e `mkb_excerpt`.
  Continua local e cloud-ineligible até existir opt-in por categoria (não implementado).
- `public`: texto sem esses sinais e `web_snippet`.

**Contrato:** `BrainRequest` ganhou `task_origin` (`opaque_prompt` padrão | `user_request`) e
`context` (`BrainContextItem`: `kind`, `text`, `sensitivity` que só eleva); máximo 16 itens e 8000
caracteres por item (trecho, nunca MKB/arquivo inteiros). O adapter do Study continua opaco,
portanto `restricted`. Pedidos estruturados chegam inteiros só ao provider local.

**Minimização do payload candidato:** só `(kind, texto)`, sem metadados; últimos 4 turnos; 1500
caracteres por item; 6000 no total; e-mail → `[EMAIL]`, telefone → `[TELEFONE]`, CPF → `[CPF]`,
caminho → `[CAMINHO_LOCAL]`. Pedido restrito não gera payload.

**Reuso:** padrões de `ApprovalProof` e caminho idênticos aos do Semantic e do ContextBuilder
(teste garante); `SecretProvider` para detectar valores reais; `redigir` segue em erros e
diagnostics. `audit.redigir` NÃO foi estendido: é usado por ContextBuilder/Semantic e Developer
(congelados) e pela UI, e seus padrões de log (ex.: "authorization", "bearer <palavra>") destruiriam
conteúdo normal.

**Observabilidade:** a observação e o `GET /diagnostics` → `brain` ganharam `sensitivity`,
`cloud_eligible`, `privacy_reason`, `privacy_findings` (tipos), `context_items`,
`context_items_dropped` e `texts_redacted`; nunca valores, prompt ou resposta.

**Limitações:** nomes, endereços e contexto pessoal em texto livre não são detectáveis por padrão
(por isso conversa e MKB já nascem `personal`, e documento/Career `restricted`);
`Token:`/`Senha:` seguidos de palavra comum
são tratados como segredo (falso positivo no sentido seguro); cartão de crédito, RG e CNPJ não são
detectados. Cloud segue bloqueada: falta ledger durável, opt-in por categoria e migração dos
especialistas para contexto estruturado.

## JARVIS-DEC-047 — Sprint 1.3: Budget Policy + Cost Ledger (hard stop financeiro)

**Status:** Aceita — Sprint 1.3; checkpoint `97a041d`. `complete()` ganhou `reason` na DEC-048.

**Decisão:** `core/brain_budget.py` (`CostBudget`, `BudgetLimits`, `PriceCatalog`) decide se uma
FUTURA chamada cloud pode começar e registra, de forma persistente, só metadados financeiros na
tabela nova `brain_cost_ledger` (schema v10). Fluxo previsto: Privacy Barrier → `reserve()` do
pior custo → provider → `complete()` com o custo real, ou `release()`/`fail()` devolvendo o
saldo. Não existe provider cloud; o local custa 0 e nunca passa pelo orçamento. Sequência
aprovada: Sprint 1.4 = providers simulados/fake e testes de falha, sem chave e sem tráfego cloud
real; Sprint 1.5 = primeiro provider cloud real, sujeito a novo gate humano.

**Persistência:** schema 9 → 10, só aditivo (`CREATE TABLE IF NOT EXISTS` + 3 índices), sem
alterar outras tabelas; testado upgrade de banco v9 com dados, idempotência e restart. Um ledger
em RAM zeraria os limites diário/mensal a cada reinício; `operational_events` (JSON) não
suporta somas atômicas nem transições de estado; um banco separado seria um subsistema novo.
As 39 guardas `SCHEMA_VERSION == 9` dos testes sobem para 10, como na transição v8→v9.

**Dinheiro:** micro-USD inteiros (1 USD = 1.000.000) — soma exata no SQLite, sem float; texto →
micro-USD via `Decimal` (`usd('15')`), float recusado; custo arredondado para cima; preço 0
recusado (custo 0 passaria por qualquer limite).

**Limites e hard stop:** por chamada, por tarefa/request (`task_id`, ou `request_id`), diário e
mensal (fuso local), e mensal por provider (provider sem limite = 0). Todos 0 por padrão e
catálogo de preços vazio: gastar é impossível. Nega com motivo: `budget_zero`, `unknown_price`,
`cost_not_computable`, `per_call_limit`, `task_limit`, `daily_limit`, `monthly_limit`,
`provider_limit`, `ledger_unavailable`. Erro do ledger nunca libera gasto. Reserva aberta conta
o pior caso, inclusive após restart (conservador). Custo real acima do reservado é gravado como
`over_estimate` e auditado, nunca escondido. Alertas: `normal`, `warn_50`, `warn_80`, `hard_stop`.
Exemplo de piloto documentado (NÃO ativado): `BudgetLimits(monthly=usd('15'), ...)`.

**Concorrência:** a reserva roda sob `BEGIN IMMEDIATE` (`PersistenceStore._transacao_imediata`):
o lock de escrita é tomado antes de ler o saldo. Teste com 12 threads e saldo para 3 aceita
exatamente 3; o mesmo teste sem `BEGIN IMMEDIATE` aceitou até 12 (mutação verificada).

**Gateway:** a observação ganhou `cloud_gate` (`not_requested`, `privacy_blocked`,
`budget_unavailable`, `budget_zero`, `no_provider`). Privacy vem antes: pedido restrito ou pessoal
nunca consulta o orçamento. O Gateway não reserva (sem provider não há o que reservar) e a rota
segue `local`. O runtime liga um `CostBudget` zerado ao store e à auditoria do Core;
`GET /diagnostics` → `brain_budget` mostra gasto do dia/mês, reservado, limites, percentuais,
alerta, hard stop, chamadas por estado e negações por motivo — sem conteúdo.

**Autoridade:** o orçamento não importa Approval Gate, policy, Developer, executores nem rede;
só autoriza ou nega GASTO, nunca ação.

**Limitações:** limites só por injeção em código (sem configuração de usuário até o gate de
cloud); negações contadas em RAM e na `AuditTrail` (o ledger guarda reservas, não negações);
`fail()` devolve o saldo inteiro; reserva órfã (processo morto) continua contando até
reconciliação manual.

**Invariantes para a Sprint 1.4 (providers simulados) e seguintes:**
- se uma chamada simulada puder representar cobrança, ela termina com `complete()` (com o custo
  real, ou sem ele, contando o estimado);
- `fail()` só libera a reserva quando houver certeza de custo zero (a chamada não chegou a ser
  cobrada);
- custo incerto permanece contabilizado de forma conservadora — reserva aberta ou `complete()`
  pelo estimado — e nunca é apagado.

## JARVIS-DEC-048 — Sprint 1.4: providers SIMULADOS e Reliability Gate do caminho cloud

**Status:** Aceita — Sprint 1.4; checkpoint `0c31599`. Allowlist de provider ampliada na DEC-049.

**Decisão:** `core/brain_provider.py` define o menor contrato que um provider real terá de
cumprir (`BrainProvider`: `name`, `model`, `simulated`, `generate(CloudPayload) ->
ProviderResponse`), um `SimulatedProvider` determinístico guiado por roteiro e um
`CircuitBreaker` em memória. Com um provider injetado explicitamente, o Gateway segue
`Privacy → orçamento ligado → circuito → reserve() → provider → reconciliação → fallback local`.
O runtime nunca injeta provider (sem variável de ambiente): produção continua só local.

**Trava da 1.4:** o contrato só aceita provider simulado (`simulated=True` e nome `sim-*`); um
objeto com nome real ou `simulated=False` nunca é chamado (`provider_not_allowed`) e
`BrainResult` continua recusando `claude`/`openai`. Provider real só na Sprint 1.5, com gate humano.

**Custo por tentativa (DEC-047):** `ProviderResponse.cost_micros` = `None` (desconhecido), `0`
(certeza de custo zero; obrigatório quando nada foi enviado) ou `> 0` (conhecido).
- conhecido → `complete(real)`: menor que a reserva libera a diferença; igual fecha; maior grava
  `over_estimate` e audita;
- certeza de custo zero → `fail()` (reserva devolvida): timeout antes do dispatch, rate limit
  recusado sem cobrança, provider indisponível, falha com zero declarado;
- desconhecido → `complete()` pelo ESTIMADO com motivo `cost_uncertain` (timeout depois do
  dispatch, 5xx, resposta malformada, exceção do provider). Escolhido em vez de deixar a
  reserva aberta porque fecha o pedido de forma determinística, distingue de uma chamada em voo
  ou órfã e mantém o valor contado e auditável — nunca é apagado;
- se o ledger não fechar a reserva, ela fica aberta contando o pior caso (tratado como incerto).

**Retry:** no máximo 1, só depois de falha transitória (`timeout`, `rate_limited`,
`unavailable`) COM custo zero certo; cada tentativa tem a própria reserva. Custo incerto ou
cobrado nunca tem retry (evita cobrança duplicada). Sem backoff nesta Sprint.

**Circuit breaker:** 3 falhas seguidas abrem o circuito por 60 s; checado ANTES da reserva
(chamada bloqueada não cria reserva); depois da janela, uma tentativa half-open fecha com sucesso
ou reabre com falha. Estado só em memória; o ledger segue persistente.

**Fallback:** só cloud → local, sem nova cobrança; nunca cloud A → cloud B (há no máximo um
provider). Resultado: `reason` (`cloud_success`, `privacy_blocked`, `budget_blocked`,
`circuit_open`, `provider_timeout`, `provider_rate_limited`, `provider_error`,
`provider_invalid_response`, `provider_unavailable`), `fallback_used`, `simulated`,
`cloud_attempts`, `cloud_billing` (`none`, `released`, `reconciled`, `uncertain`),
`cloud_reserved_micros` e `cloud_cost_micros`. Sem provider, comportamento idêntico à 1.3.

**Privacidade:** o provider recebe só o `CloudPayload` (payload minimizado da Privacy Barrier).
`personal` sem opt-in, `restricted`, prompt opaco, Career/Job Hunter e documento nunca chegam a
ele; a reserva de entrada usa bytes UTF-8 + 64 como teto de tokens (nunca subestima).

**Observabilidade:** observação e `GET /diagnostics` ganharam `cloud_provider`, `simulated`,
`cloud_attempts`, `cloud_billing`, `cloud_reserved_micros`, `cloud_cost_micros`,
`circuit_state` e `budget_reason`; `brain_cloud` mostra provider configurado (produção:
`configured: false`), modelo, simulado e circuito. Nunca payload, resposta ou segredo.

**Evidência:** os testes também foram executados contra três bugs injetados (custo incerto
liberado, retry com custo incerto, reserva antes do circuito); todos falham como esperado.
Restart após processo morto no meio da chamada mantém a reserva aberta contando.

**Limitações:** sem backoff/`Retry-After`; half-open aceita tentativas concorrentes (runtime
serializado por `jarvis_lock`); `SimulatedProvider` não mede latência de rede real; o custo de
um retry conta como tentativa nova no limite por tarefa.

## JARVIS-DEC-049 — Sprint 1.5.1: Claude Code CLI pela assinatura como provider externo

**Status:** Aceita — Sprint 1.5.1; checkpoint `00d9ab4`. QA real isolado do provider (1.5.1) e
canário real pelo Brain Gateway completo (Sprint 1.5.2) aprovados — ver "Evidência real" abaixo.
Uso pelo Runtime controlado na DEC-050.

**Contexto:** a viabilidade (Sprint 1.5.0) mostrou caminho oficial para usar a assinatura Claude
em projeto próprio: o binário oficial `claude` sem modificação, em modo `-p`, autenticado pelo
fluxo da Anthropic. A API paga por token segue em backlog e exige decisão humana separada.

**Decisão:** `core/brain_provider_claude.py` (`ClaudeSubscriptionProvider`) cumpre o mesmo
contrato do `SimulatedProvider` (`generate(CloudPayload) -> ProviderResponse`):
- executável por configuração explícita ou `shutil.which("claude")`; `subprocess` sem shell;
  diretório temporário vazio, fora do repositório; pedido pelo stdin;
- flags fixas: `-p --safe-mode --tools "" --disallowedTools "*" --max-turns 1
  --no-session-persistence --output-format json`; `--model` só se configurado (senão, default da
  conta);
- ambiente por lista permitida (`HOME`, `PATH`, `USER`, `LOGNAME`, `LANG`, `LC_*`, `TMPDIR`):
  `ANTHROPIC_*`, `CLAUDE_CODE_*` e credenciais do host nunca chegam ao CLI;
- verificação prévia `claude auth status --json`: só segue com `loggedIn=true`,
  `authMethod=claude.ai`, `apiProvider=firstParty`; Console/API key, Bedrock/Vertex, não logado
  ou falha da verificação = recusa sem enviar nada;
- só o JSON final é lido; `result` é a resposta. Erros mapeados: CLI ausente, timeout, não
  logado, limite de uso, JSON inválido, resposta vazia, erro de processo, tentativa de tool.

**Contrato (menor mudança necessária):** `BrainProvider.billing_mode` distingue
`pay_as_you_go` (simulado; passa por Budget/Ledger com todas as invariantes da DEC-047/048) de
`subscription` (cota do plano; custo monetário incremental 0). Sem isso, o Gateway não teria
como saber que a assinatura não deve entrar no ledger monetário, que recusa preço 0 por desenho.
A allowlist aceita, além de `sim-*`, só `claude_subscription` com `simulated=False` e
`billing_mode="subscription"`; real pay-as-you-go continua `provider_not_allowed`.
`ProviderResponse` ganhou `model`, `usage_equivalent_usd` e `error` (código curto), opcionais.

**Gateway com assinatura:** Privacy → circuito → UMA tentativa (retry gastaria cota de novo) →
fallback local. Sem reserva e sem linha no ledger: `total_cost_usd` vira `usage_equivalent_usd`,
só observabilidade, nunca gasto. `cloud_billing="subscription"`.

**Observabilidade:** `billing_mode`, `cloud_model` (modelo retornado), `cloud_latency_ms`,
tokens, `usage_equivalent_usd` e `cloud_error`; `brain_cloud` mostra `billing_mode`. Nunca
prompt, resposta, e-mail da conta ou segredo.

**Gate:** produção continua local; o provider só existe por injeção explícita
(`BrainGateway(cloud_provider=ClaudeSubscriptionProvider(...))`); nenhum especialista migrado.
A suíte usa CLI falso; nenhuma chamada real ao Claude.

**Limitações:** com `--output-format json` o uso de overage (usage credits) não é observável —
pré-condição humana: usage credits desligados; sem teto de chamadas para a cota (backlog);
timeout encerra o processo com SIGKILL (sem SIGINT gracioso); `max_output_tokens` e
`output_format=json` do pedido não são repassados ao CLI; o system prompt padrão do Claude Code
continua ativo (sem ferramentas).

**Evidência real (2026-10-01, CLI 2.1.286, login `claude.ai`/`firstParty`, plano Pro, usage
credits desligados, sem API key):**
- QA isolado do provider: `JARVIS_PROVIDER_OK` exato; 1 geração; 1 turno; 0 negações de
  permissão; nenhuma sessão salva; nenhum lançamento monetário; árvore inalterada.
- Sprint 1.5.2 — canário pelo Gateway completo (`BrainRequest → Privacy → BrainGateway →
  ClaudeSubscriptionProvider → CLI → BrainResult`): **PASS**. Privacy `public`; provider
  `claude_subscription`; `billing_mode=subscription`; `JARVIS_GATEWAY_OK` exato; modelo retornado
  `claude-opus-5-5` (default da conta); ≈ 3,6 s; tokens 2/17; `usage_equivalent_usd` ≈ 0,004 só
  na observação; ledger monetário vazio antes e depois; diagnostics sem prompt, resposta ou
  segredo; 1 geração real; nenhuma alteração de código.

## JARVIS-DEC-050 — Sprint 1.5.3: canário controlado do Claude pela assinatura no Runtime

**Status:** Aceita — Sprint 1.5.3; checkpoint `a444380`. QA real pelo Runtime (autorizado) PASS em
2026-10-01: `criar_servidor` com banco temporário, flag ligada só no QA, `model=sonnet`,
`daily_limit=5`; 1 geração; `used_today` 0→1; retornado `claude-sonnet-5-5`; ≈ 3,2 s;
`billing_mode=subscription`; ledger monetário vazio; 0 aprovações/auditorias; nenhuma tool nem
sessão salva; flag desligada ao fim; árvore inalterada. Claude NÃO é rota automática.

**Decisão:** o Runtime só injeta o `ClaudeSubscriptionProvider` quando a configuração é explícita e
válida, e o Gateway só o usa quando TODAS valem: flag master ligada; provider configurado;
`allow_cloud=True`; Privacy elegível; cota diária disponível; login de assinatura válido. Ollama
continua o padrão; sem seleção por complexidade, sem Claude como fallback geral.
- Configuração (variáveis de ambiente, padrão do projeto): `JARVIS_BRAIN_CLAUDE_SUBSCRIPTION`
  (flag master, desligada por padrão), `JARVIS_BRAIN_CLAUDE_MODEL` (OBRIGATÓRIA no Runtime — sem
  ela o provider não é injetado; o modelo não é fixo no código), `JARVIS_BRAIN_CLAUDE_DAILY_LIMIT`
  (padrão 5) e `JARVIS_BRAIN_CLAUDE_CLI` (caminho opcional; o app aberto pelo Finder tem PATH
  mínimo). Valor inválido = desligado (`invalid_model`, `invalid_daily_limit`).
- Cota (`ClaudeDailyQuota`): cada geração ENVIADA ao CLI vira um evento
  `brain_claude_generation` em `operational_events` (só provider, modelo, status e erro), contado
  desde a meia-noite local; sem schema novo e fora do ledger monetário. A verificação de login
  (pedido não enviado) não conta; uma falha após o envio conta uma vez e não tem retry. Um lock
  em memória serializa verificar → gerar → registrar. Falha ao contar ou registrar = sem Claude
  (`quota_unavailable`, `quota_record_failed`).
- Gateway (assinatura): circuito → cota → geração. Cota esgotada = `quota_exhausted`, caminho
  local existente, sem tentativa escondida.
- Nenhum caller produtivo passa `allow_cloud=True`: o Study e os demais seguem com prompt opaco
  e local. Com a flag ligada, só um pedido explícito, público e com `allow_cloud=True` chega ao
  Claude.
- Diagnostics: `brain_claude` = `enabled`, `config_blocked_reason`, `model`, `daily_limit`,
  `used_today`, `remaining`, `last_block_reason`; nunca prompt, resposta, login, e-mail ou token.
- A suíte oficial remove as variáveis da flag antes de rodar: nenhum teste liga o Claude real.

**Alternativas rejeitadas:** tabela/sistema de quota novo (schema v11 sem ganho); lançar as
chamadas no `brain_cost_ledger` (misturaria cota com dinheiro); endpoint de canário (o QA usa o
Gateway do próprio Runtime); fixar o modelo da conta (`claude-opus-5-5`) no código.

**Limitações:** o lock da cota é por processo (dois runtimes simultâneos poderiam exceder o
limite; o Jarvis roda um runtime); o overage segue não observável com `--output-format json`
(usage credits devem continuar desligados).

## JARVIS-DEC-051 — Sprint 1.5.4: Study é o primeiro caller produtivo da cloud (opt-in "@claude")

**Status:** Aceita — Sprint 1.5.4 concluída; QA real e Product Utility Gate PASS (2026-10-02);
checkpoint de código pendente do commit humano. Ollama continua o padrão.

**QA real (humano, modo Estudos):** a mesma pergunta ("diferença entre interface e classe
abstrata em Java") foi feita sem e com `@claude`. O caminho local funcionou; o `@claude` acionou
Claude pela assinatura (modelo retornado `claude-sonnet-5-5`). A resposta local cometeu um erro
técnico importante sobre herança múltipla e implementação de interfaces em Java; a do Claude deu a
regra correta (uma classe estende no máximo uma classe e pode implementar múltiplas interfaces),
com ganho perceptível de qualidade e correção. **Product Utility Gate: PASS** — Claude melhora de
forma perceptível uma tarefa real de estudos, só sob pedido explícito, sem expor dados pessoais e
consumindo 1 unidade da cota por pergunta.

**Opt-in:** não existe campo de preferência de provider no `/process` (só `texto`, `origem`,
`metadados` — que nunca chega ao Core — e `conversation_id`), e os modos de conversa são de
ROTEAMENTO e valem para a conversa inteira. Usar `metadados` exigiria UI nova e levar o campo até
o Core. Escolhido o menor mecanismo que funciona na UI atual: a mensagem que COMEÇA com
`@claude` pede Claude só nela. O marcador é removido antes de qualquer processamento do Study;
perguntas SOBRE Claude ("Quem foi Claude Shannon?") não disparam. Só o Study o honra.

**Elegibilidade (na dúvida, local):** `explicação` ou `resposta acadêmica` (nunca resumo,
questionário, plano, documento ou continuação) com pergunta pública independente: até 400
caracteres, sem posse/primeira pessoa pessoal (meu, minha, nosso, moro...), sem referência a
documento, arquivo ou contexto anterior (isso, esse, pdf, currículo, anexo...) e sem cue de
continuação. Depois, a Privacy Barrier ainda precisa classificar como `public`. Nunca se "limpa"
o texto para forçar cloud.

**Contexto estruturado:** o Study monta um `BrainRequest` `user_request` só com a instrução fixa
do próprio Study + a pergunta — sem MKB, histórico, documento, perfil ou caminho. `caller=study`,
`allow_cloud=True` e o novo `cloud_only=True`: se o Claude não responder, o Gateway não gera no
local (devolve `failed`/`cloud_not_used`) e o Study segue o caminho local de sempre (com MKB e
histórico). Resultado: no máximo 1 geração Claude e no máximo 1 geração local por pedido.

**UX sem UI nova:** `resultado.cerebro` = `{solicitado, usado, estado[, modelo]}` e uma linha de
origem no fim do conteúdo: `claude` ("Respondido por Claude (<modelo>, assinatura)"),
`claude_bloqueado_privacidade`, `claude_cota_esgotada`, `claude_indisponivel_fallback_local` e
`claude_desabilitado`. Sem `@claude`, a resposta local é idêntica à anterior.

**Mantido:** cota 5/dia (uma geração enviada = uma unidade; auth check não conta), modelo só por
configuração (Runtime: `sonnet`), flag master desligada por padrão, Career/documentos/MKB/
Developer nunca na cloud, sem seleção automática, router/Approval/Developer intocados.

**Limitações:** o filtro de elegibilidade é léxico (nomes próprios e contexto pessoal sem posse
explícita passam); a resposta do Claude não usa a MKB nem o histórico (por desenho); o marcador
só funciona quando a mensagem é atendida pelo Study.

## JARVIS-DEC-052 — Sprint 2.0: contrato do Morning Briefing read-only (Contract Gate)

**Status:** Aceita — abertura da Sprint 2 do Roadmap Canônico 2026 v2.0 (Morning Briefing
read-only); checkpoint `9207ce3`. Ligado ao Runtime, em modo manual, na DEC-053.

**Contexto:** não existe Morning Briefing no repositório (verificado em `4e7accb`): há só as
palavras-chave de `personal_organization` em `intent.py` (agenda, tarefa, compromisso), sem
especialista, fonte, tabela ou integração de agenda, e-mail, clima, notícias ou tarefas.
Reuso avaliado: `SpecialistResult`/`Evidencia` (Sprint 8.1) não têm estado por fonte nem horário
e dependem de `Solicitacao`/`Resposta` (o briefing não é especialista roteado);
`ResultadoBuscaMKB` não distingue ausência de indisponibilidade (a futura fonte `mkb` vai
adaptá-lo). Reaproveitados: o padrão de dataclass imutável validada no construtor e de
observação sem conteúdo (Brain), o prefixo de origem falsa (`sim-` → `fake:`),
`contract.novo_id` para o id da execução e `operational_events` para o histórico futuro.

**Decisão:** `core/briefing_contract.py` (tipos e validação, sem I/O) e
`core/briefing_engine.py` (agregador, texto determinístico e fonte falsa).
- Seções canônicas: `agenda`, `emails_relevantes`, `clima`, `noticias`, `tarefas_pendencias`,
  `mkb`.
- `BriefingSection`: `status` `ok` (≥ 1 item) | `empty` (a fonte respondeu e não há nada) |
  `unavailable` (`not_configured`, `source_unavailable`) | `error` (`timeout`, `source_error`,
  `invalid_output`); `origin` (identificador sem `@`, `/` ou espaço: não carrega e-mail nem
  caminho); `fetched_at` (relógio do Jarvis); `as_of` (validade declarada pela fonte, só em
  `ok`/`empty`, nunca inventada); `items`; `partial` e `truncated` (só em `ok`); `duration_ms`.
  A mensagem é derivada do estado (texto fixo): nada escrito pela fonte nem texto de exceção
  chega a ela. O construtor recusa estado incoerente (item em erro, `ok` sem item, código de
  outro estado, horário sem fuso). O "BriefingSourceStatus" sugerido virou `status` +
  `error_code` da seção, não um tipo próprio.
- `BriefingItem`: `title` (≤ 200), `detail` (≤ 500), `at` (com fuso), `ref` (id opaco na fonte,
  para rastrear o item até a origem); até 20 itens por seção (padrão 10).
- `BriefingResult`: `overall` = `complete` | `partial` | `unavailable` e `to_diagnostics()`.

**Adapter read-only:** `BriefingSource` = `section`, `origin` e `fetch(BriefingQuery) ->
BriefingSourceData`. A fonte recebe só `BriefingQuery(section, day, max_items)`, imutável —
nenhum store, gateway, credencial ou objeto operacional. Ao registrar, o engine chama
`check_read_only_source`, que recusa membro público além de `section`/`origin`/`fetch`
(allowlist), qualquer membro, inclusive privado, com verbo de escrita, criação, exclusão ou envio
no nome (pt/en, snake_case e camelCase: `send`, `_create_event`, `_apagar_email`, `_sendEmail`),
origem inválida e duas fontes para a mesma seção. A origem é fixada no registro: a fonte não a
altera depois. Mutação acidental passa a exigir burlar o contrato de propósito.

**Engine:** execução manual (`BriefingEngine(fontes).run(BriefingRequest(...))`), sem scheduler.
Fontes em sequência, cada `fetch` numa thread daemon com prazo (padrão 5 s, teto 30 s): exceção
vira seção `unavailable`/`error` sem item e as demais seguem; fonte travada vira `timeout`; saída
fora do contrato (inclusive `partial` sem item) vira `invalid_output`; o teto de itens mantém o
prefixo na ordem da fonte e marca `truncated`. Seção pedida sem fonte aparece como
`unavailable`/`not_configured` — a lacuna é mostrada, nunca escondida. `render_text` monta texto
pt-BR determinístico, sem modelo, só com o que está no resultado. `FakeBriefingSource` (cenários
`ok`, `empty`, `partial`, `unavailable`, `timeout`, `error`, `invalid`, `hang`) tem origem sempre
`fake:<seção>`, sem rede e sem arquivo.

**Brain Gateway:** fora desta etapa. O briefing estruturado não depende de LLM, os módulos não
importam Brain, Ollama ou Claude e o `@claude` não é reutilizado. Síntese textual futura exige
gate próprio, local por padrão; `agenda`, `emails_relevantes`, `tarefas_pendencias` e `mkb`
devem nascer `personal` (DEC-046), portanto cloud-ineligible sem opt-in; nenhuma resposta de
modelo ganha autoridade de execução.

**Persistência:** nenhuma nesta Sprint e nenhuma tabela nova. `operational_events` já comporta o
necessário (execução, horário, status por seção, duração, erro em código, metadados): ligado ao
Runtime, uma execução será um evento `briefing_run` com `to_diagnostics()` no detalhe (teste prova
o round-trip com schema 10 inalterado). Corpo de e-mail, agenda ou MKB não é persistido.

**Observabilidade:** `to_diagnostics()` responde última execução (id, início, fim), duração,
estado/código/origem/horários/duração e contagem de itens por seção, `degraded_sections`,
`cloud_used=false` e `model_calls=0`; nunca título, detalhe, ref ou texto de exceção. "Briefing
habilitado?" depende da ligação ao Runtime, que não existe ainda.

**Autoridade:** os dois módulos só importam `__future__`, `re`, `dataclasses`, `datetime`,
`typing`, `threading`, `time`, `briefing_contract` e `contract` (teste AST) e nenhum módulo de
produção importa o briefing (não ligado a Runtime, Core, router, especialistas ou scheduler). Um
processo isolado que executa o briefing carrega só `core.briefing_*` e `core.contract`, sem
`socket`, `ssl`, `subprocess`, `http.client`, `urllib.request` ou `sqlite3`; espiões confirmam
zero chamadas a Approval Gate, Developer, Brain Gateway, Claude, Ollama, `subprocess.Popen` e
`socket`.

**Evidência (2026-10-02, Python 3.9.6):** `TestMorningBriefingSprint20`, 21 testes OK em
≈ 0,2 s. Mutation testing pontual: 15 bugs injetados, 15 detectados — falha virando item
inventado, `fetch` sem isolamento, `join` sem prazo, `as_of` inventado a partir da consulta,
indisponível tratado como erro, erro tratado como vazio, checagem read-only desligada, barreira
de nomes desligada, diagnóstico com título de item, `partial` perdido, truncamento silencioso,
fonte recebendo o pedido inteiro, origem relida da fonte na execução, contrato aceitando item
sem dados e execução parcial reportada como completa. Suíte oficial offline
(`python3 -m core.tests.suite`): 256 classes, 2177 testes, OK (2 skipped), ≈ 195 s. Grupos:
Brain 120 OK; Approval/Developer/Policy 364 OK; Runtime/Core 175 com 1 falha intermitente
pré-existente e sem relação com o briefing
(`TestSemanticShadowRuntimePhaseB.test_nao_regressao_representativa_inclui_mutation_proposal`
faz busca web real com o `WebSearcher` padrão), que passou isolada 3/3 e na suíte oficial.
`compileall`, `pip check` e `git diff --check` limpos.

**Limitações:** thread abandonada no timeout não é interrompida (fonte real precisa de prazo de
I/O próprio); consulta sequencial (pior caso = soma dos prazos, até 6 × 5 s); a barreira de nomes
é léxica — impede mutação acidental, não código mal-intencionado dentro de `fetch`; `as_of` depende
da honestidade da fonte; texto só em pt-BR.

**Fora da Sprint 2.0:** Gmail, Google Calendar, notícias e clima reais; scheduler e briefing
automático; notificações; voz/ElevenLabs; OAuth; API paga; qualquer mutação; proatividade;
endpoint, UI, diagnóstico no Runtime, persistência ligada e síntese por modelo.

**Alternativas rejeitadas:** tabela nova (`operational_events` basta); reutilizar
`SpecialistResult` (exige `Solicitacao`/`Resposta` e não distingue estados por fonte); quinto
estado `partial` (parcial é atributo de `ok`; parcial sem item é erro da fonte); mensagem livre
vinda da fonte (vazaria conteúdo ou exceção); fontes em paralelo (sem ganho com fontes falsas e
com ordem e cronometragem não determinísticas); denylist pura de métodos (fail-open para nomes
novos); expor fontes falsas por endpoint ou `/diagnostics` agora (mostraria dado falso ao usuário).

## JARVIS-DEC-053 — Sprint 2.1: Morning Briefing manual no Runtime (read-only)

**Status:** Aceita — checkpoint `139192c`; QA humano (visual) e QA técnico (diagnostics,
`operational_events`, 409 concorrente) PASS em 2026-10-02. Primeira fonte real na DEC-054.

**Superfície (menor ponto de integração):** não havia ação manual reutilizável. O chat
(`/process`) passaria pelo router legado (congelado na DEC-043), pelo risco/Approval Gate e
gravaria a resposta inteira em `executions`, o que persistiria o corpo do briefing. As ações da
UI (`/approvals/*`, `/tasks/*`) são transições de Approval Gate e Supervisor. Por isso há um
único endpoint novo, `POST /briefing/run`: sem parâmetros (o corpo é ignorado), com o mesmo
anti-CSRF local das ações da UI (Host e Origin locais, JSON), e que não passa pelo Core, router,
Approval Gate, Developer ou Brain nem usa o `jarvis_lock`. Resposta: `status` e `briefing`
(texto determinístico, seções com rótulo, estado, código, mensagem fixa, origem, horários,
duração e itens, `overall`, `partial`, `cloud_used=false`, `persisted`). Erro interno vira 500
genérico, sem traceback nem texto de exceção.

**Instância controlada:** `core/briefing_runtime.py` — `BriefingRuntime` (engine da 2.0 + lock
de execução + resumo da última execução em RAM). Uma instância por servidor
(`servidor.jarvis_briefing`, criada em `criar_servidor`), fora do `JarvisCore`, sem estado
duplicado. `PRODUCTION_SOURCES` é vazio: em produção as seis seções saem `unavailable`/
`not_configured`, nunca com dado inventado. A classe recusa SEMPRE fonte falsa
(`FakeBriefingSource` ou origem `fake:`), inclusive em testes, que usam fontes determinísticas
com origem `teste:`. Registry adulterado com fonte falsa = briefing desligado (`enabled=false`,
`POST` 503) e o resto do Runtime segue.

**Concorrência:** lock não bloqueante. Uma execução por vez; a segunda recebe na hora
`409 already_running`, sem fila e sem espera. A execução é limitada pelo prazo por fonte da 2.0
(5 s, sequencial); o lock é liberado também em falha interna.

**Persistência:** nenhuma tabela nova (schema segue 10). Cada execução grava um evento
`briefing_run` (módulo `briefing`) em `operational_events`, com o resumo da DEC-052
(`to_diagnostics()`: horários, duração, estado global, estado/código/origem/duração e contagem de
itens por seção). Corpo, texto, títulos e itens não são persistidos. Falha ao gravar não derruba
o briefing (`persisted=false`).

**Diagnostics:** `GET /diagnostics` → `briefing` = `enabled`, `configured_sources`, `running`,
`last_run_at`, `last_duration_ms`, `last_overall_status`, `last_partial`, `last_sections`
(estado por seção), `last_degraded_sections`, `last_persisted`, `cloud_used=false`. Sem item,
título, texto, prompt ou MKB. A última execução fica em RAM (reinício zera; o histórico
persistido está na Timeline/`operational_events`).

**Dashboard:** um único botão, "☀️ Gerar briefing", na barra de modo da conversa. O resultado
aparece como card efêmero (não entra na conversa nem é persistido) com borda e selo por estado:
verde `ok`, cinza `vazio`, amarelo `indisponível`, vermelho `erro`, mais o texto em
"Texto do briefing". 409 e falhas viram mensagem curta. O proxy repassa `POST /briefing/run` com
o anti-CSRF das ações da UI e timeout próprio de 45 s (pior caso: 6 fontes × 5 s). Sem página
nova e sem redesenho.

**Requisito para a primeira fonte real:** o adapter precisa ter timeout e cancelamento de I/O
próprios (o engine abandona a consulta no prazo, mas não interrompe a thread), além de escopo de
API somente leitura e gate humano para entrar em `PRODUCTION_SOURCES`.

**Evidência (2026-10-02, Python 3.9.6):** `TestMorningBriefingRuntimeSprint21`, 18 testes, e
`TestMorningBriefingSprint20`, 21 testes, OK. Mutation testing: 10 bugs injetados, 10
detectados — guarda contra fonte falsa desligada, registry de produção com fonte falsa, texto
em diagnostics, lock que espera em vez de recusar, fonte ausente virando dado inventado,
persistência do briefing completo, 200 em vez de 409, timeout curto no proxy, endpoint sem
anti-CSRF e lock preso após falha interna. QA visual no dashboard real (navegador do app): botão,
card com as seis seções `indisponível` e os quatro estados distinguíveis. Grupos: Briefing 39,
Runtime/Core com Dashboard 236, Brain 120, Approval/Developer/Policy 364 e Contextual
Intelligence 133, todos OK; suíte oficial offline 257 classes, 2195 testes, OK (2 skipped),
≈ 206 s; `compileall`, `pip check` e `git diff --check` limpos.

**Limitações:** a última execução vive em RAM; o lock é por processo (há um Runtime);
o card some ao trocar de conversa ou recarregar; o briefing não é pedido pelo chat (exigiria
mudar o router legado); com fontes reais o pior caso é 30 s.

**Fora da Sprint 2.1:** Gmail, Google Calendar, clima, notícias, MKB e tarefas reais; scheduler e
execução automática; notificações; síntese por modelo; Claude; ElevenLabs; OAuth; qualquer
escrita.

**Alternativas rejeitadas:** pedido pelo chat (router legado, risco/Approval Gate e corpo
persistido em `executions`); executar como task do Supervisor (fila/orquestração e estado novo);
`jarvis_lock` como trava (bloquearia o chat enquanto fontes respondem); lock bloqueante ou fila
(a segunda chamada esperaria); tabela nova; registrar o texto ou os itens no evento; tela nova
no painel de Operações (o pedido era uma ação simples).

## JARVIS-DEC-054 — Sprint 2.2: primeira fonte real e local do briefing (pendências)

**Status:** Aceita — checkpoint `cbd0472`. Fonte de clima na DEC-055.

**Mapeamento (antes de criar qualquer fonte):** o Jarvis não tem lista de tarefas pessoais
(`personal_organization` só tem palavras-chave no `intent.py`, sem especialista nem tabela). As
pendências que ele JÁ registra localmente, com leitura pronta no `PersistenceStore` e na fila de
propostas, são: aprovações aguardando decisão (`listar_aprovacoes_pendentes`), propostas de
memória aguardando revisão (`ProposalQueue.listar`, com status efetivo que já considera o
vencimento) e planos de estudo ativos com etapas não concluídas (`listar_planos`). No banco real
havia 2 planos ativos, 0 aprovações pendentes e 0 propostas. Nenhuma fonte duplicada: a nova
fonte é um adaptador sobre essas leituras, sem query, tabela ou índice novos.

**Decisão:** `core/briefing_sources.py` — `LocalPendingSource` para `tarefas_pendencias`
(origem `jarvis:pendencias`), em ordem fixa: aprovações pendentes, propostas de memória
pendentes (não vencidas) e a próxima etapa não concluída de cada plano ativo. Item mínimo: título
de uma linha, redigido por `audit.redigir` (segredos e caminhos pessoais mascarados) e cortado em
200 caracteres; estado real (`módulo`, `risco`, `confiança`, `k de n etapas concluídas`); data
real só quando existe (`at` = recebimento da aprovação ou vencimento da proposta; data sem fuso
ou inválida vira `None`, nunca é inventada); referência técnica (`approval:<id>`,
`memory_proposal:<id>`, `study_plan:<id>#etapa-<n>`). O plano de estudo não tem prazo, e o item
não ganha um. Aprovação decidida, proposta vencida ou decidida e plano concluído ou arquivado não
entram. O conteúdo da proposta de memória (fato pessoal candidato) nunca entra.

**Estados:** sem pendência → `empty`; todas as leituras falham (persistência inacessível) →
`unavailable/source_unavailable`; parte falha ou há linha malformada → `ok` com `partial` e só os
itens válidos; parte falha e o resto vem vazio → `error/source_error` (não dá para afirmar
`empty`). A fonte devolve no máximo `max_items + 1` itens, e o engine corta e marca `truncated`.

**Read-only:** a fonte não guarda store nem fila, só funções de leitura ligadas por
`fonte_pendencias_local` (três leituras nomeadas, verificadas em teste); um espião prova que só
essas leituras são acessadas e que o banco fica idêntico. Sem rede, modelo, Brain, Claude,
Ollama, OAuth, API externa ou autoridade nova.

**MKB:** continua `not_configured`. A MKB oficial é externa ao repositório (`02_MKB` só tem o
README) e o único acesso existente é busca por palavra-chave (`MKBAccess.buscar`). Não há
estrutura marcada como "relevante para hoje" nem pendências na MKB; selecionar trechos exigiria
heurística ou busca ampla, o que esta Sprint proíbe. A fonte não importa `mkb_access`, grafo,
busca híbrida, Ollama nem Brain (teste garante).

**Runtime:** `fontes_de_producao(store, memory)` registra só fontes disponíveis e válidas (sem
store, nenhuma). Limite por seção configurável por `JARVIS_BRIEFING_MAX_ITEMS` (1–20; inválido
→ 10). Diagnostics ganhou `configured_sections` e `max_items`. Fonte falsa continua recusada.
Correção junto: `render_text` mostra horários no fuso da execução (antes, um item em UTC aparecia
com o horário UTC); o card do dashboard mostra a data quando o item não é do dia do briefing.
Nada mais mudou na UI: seção com dados fica verde (`ok`) e sem pendência fica cinza (`empty`).

**Evidência (2026-10-02, Python 3.9.6):** `TestMorningBriefingLocalSourcesSprint22`, 14 testes
OK; as classes da 2.0 e 2.1 (39 testes) seguem OK, com a 2.1 usando registry vazio explícito.
Mutation testing: 12 bugs injetados, 12 detectados (prazo inventado na etapa, conteúdo da
proposta no título, proposta vencida como pendente, falha de leitura virando vazio, limite
ignorado, fonte que escreve ao ler, título sem redação, aprovação decidida como pendência — este
sobreviveu na primeira rodada e ganhou teste —, fonte registrada sem persistência, horário fora do
fuso, parcial reportado como completo, etapa concluída mostrada como pendente). Banco real (cópia
temporária): `tarefas_pendencias` = `ok` com 2 itens (próxima etapa dos 2 planos ativos). QA
visual com banco sintético: seção verde com a aprovação e a etapa. Grupos: Briefing 53,
Runtime/Core com Dashboard 236, Brain 120, Approval/Developer/Policy 364 e Contextual
Intelligence 133, todos OK; suíte oficial offline 258 classes, 2209 testes, OK (2 skipped),
≈ 206 s; `compileall`, `pip check` e `git diff --check` limpos. A suíte passou a remover
`JARVIS_BRIEFING_MAX_ITEMS` do ambiente, como já fazia com as variáveis do Claude.

**Limitações:** o título usa o texto do plano (às vezes a frase do pedido, DEC-042); aprovações
antigas aparecem enquanto estiverem pendentes; a fila de propostas só entra quando o Runtime tem
`jarvis_memory`; "tarefas" se limitam às pendências que o Jarvis registra (não há lista pessoal).

**Fora da Sprint 2.2:** Gmail, Google Calendar, clima, notícias, MKB, scheduler, notificações,
Claude, síntese por LLM, voz e qualquer escrita.

**Alternativas rejeitadas:** abrir o SQLite direto na fonte (quebraria a regra de que só o
`PersistenceStore` conhece SQLite); entregar o store à fonte (ela ganharia acesso a escrita);
fontes separadas por tipo de pendência (o contrato tem uma fonte por seção); incluir tasks
FAILED do Supervisor (estado operacional interno, não pendência do usuário); MKB por busca de
palavra-chave (heurística proibida); prazo derivado da cadência do plano (seria inventado).

## JARVIS-DEC-055 — Sprint 2.2.1: clima real e read-only pelo Open-Meteo

**Status:** Aceita — Sprint 2.2.1 concluída; base `cbd0472`; QA real PASS em 2026-10-02 (ver
"QA real" abaixo); checkpoint de código pendente do commit humano.

**Antes de escolher:** o Jarvis não tinha cliente de clima nem configuração de localização. Os
clientes HTTP existentes (`ollama.py`, `web_search.py`) usam `urllib` da stdlib sem SDK; o clima
segue o mesmo padrão.

**Provider escolhido: Open-Meteo** (`https://api.open-meteo.com/v1/forecast`). Termos consultados
em 2026-10-02 (open-meteo.com/en/terms): API gratuita para uso não comercial (inclui uso pessoal e
automação doméstica), sem chave e sem conta; limites de 600 chamadas/min, 5.000/h e 10.000/dia;
dados sob CC BY 4.0, com atribuição (a seção mostra `fonte open-meteo`); o serviço registra IP
para fins técnicos e mantém logs por 90 dias, sem vínculo com identidade. Custo zero, nenhum
billing. Alternativas avaliadas: MET Norway (gratuito, mas exige User-Agent com contato — e-mail
ou site —, o que identificaria o usuário), OpenWeatherMap e WeatherAPI (exigem conta e chave),
wttr.in (não oficial e, sem coordenadas, localiza por IP) e INMET/CPTEC (cobertura e
disponibilidade irregulares, formatos heterogêneos).

**Dados enviados:** só a URL de um GET — `latitude` e `longitude` arredondadas para 2 casas
(~1,1 km, suficiente para a grade do modelo), `current=temperature_2m,weather_code`,
`daily=temperature_2m_min,temperature_2m_max,precipitation_probability_max`, `timezone=auto`,
`forecast_days=1` e `temperature_unit=celsius`. Sem corpo, sem cookie, sem chave. Cabeçalhos:
`User-Agent: JarvisLocal/2.2 (uso pessoal; briefing)` e `Accept: application/json`. Nada de
nome, e-mail, MKB, histórico, planos ou qualquer conteúdo do Jarvis (teste garante).

**Localização:** configuração explícita por ambiente, `JARVIS_BRIEFING_WEATHER_LAT` e
`JARVIS_BRIEFING_WEATHER_LON` (graus decimais). Sem as duas → `clima` fica `not_configured`
(`location_missing`); inválidas → `location_invalid`. Nenhuma descoberta de localização (sem IP,
sistema ou navegador). A coordenada não aparece em origem, referência, diagnostics nem eventos.

**Decisão:** `core/briefing_weather.py` — `OpenMeteoSource` para `clima`. Itens: "Agora:
<temperatura>, <condição>" (com o horário da observação em `at` e em `as_of`) e "Hoje: mín · máx ·
chance de chuva" ("Previsão de dd/mm" se o dia da previsão não for o dia do briefing). Condição
traduzida pela tabela WMO documentada; código desconhecido fica sem texto. Valores exatamente como
vieram (sem arredondar); campo ausente ou nulo é omitido e marca `partial`. Horários usam o
deslocamento informado pelo provider (`utc_offset_seconds`); sem ele, `at`/`as_of` ficam `None`,
nunca um fuso inventado.

**Resiliência:** timeout de I/O de 4 s por operação de socket (abaixo dos 5 s do engine) e resposta
limitada a 64 KiB. Timeout → `error/timeout`; DNS, rede, HTTP 429 e 5xx →
`unavailable/source_unavailable`; outro 4xx → `error/source_error`; JSON inválido, grande demais ou
sem nenhum dado útil → `error/invalid_output`. `empty` nunca é usado para clima: uma resposta sem
dados é defeito, não ausência. Falha do clima não afeta as outras seções. Cache em memória de
10 min, só de sucesso e por dia, para não repetir a consulta durante o QA; a resposta bruta nunca é
guardada. `urllib` só é importado dentro da consulta: sem localização, nenhum módulo de rede é
carregado.

**Runtime e diagnostics:** `fontes_de_producao` registra o clima só com localização válida. O
diagnostics ganhou `not_configured_reasons` (código por seção sem fonte: `requires_oauth`,
`not_implemented`, `no_structured_source`, `location_missing`/`location_invalid`) e
`last_section_details` (estado, erro seguro, validade dos dados e latência por seção). Eventos
seguem só com o resumo da DEC-052. Sem cloud, LLM, Brain, Approval, Developer ou escrita.

**Suíte hermética:** os testes usam HTTP falso; o runner remove as variáveis de localização e
ganhou uma trava de rede — HTTP(S) via `urllib` para fora da máquina vai a um proxy inexistente
(localhost isento). Durante a primeira rodada de mutação, o mutante W15 (clima ligado sem
localização) usava o `urllib` real com coordenadas (0, 0) e pode ter feito uma consulta real ao
Open-Meteo, sem nenhum dado pessoal; a trava foi criada por isso e a W15 foi refeita com ela.

**Evidência (2026-10-02, Python 3.9.6):** `TestMorningBriefingWeatherSprint221`, 15 testes OK;
classes 2.0, 2.1 e 2.2 seguem OK. Mutation testing: 15 bugs injetados, 15 detectados (condição
inventada, urlopen sem timeout, 5xx como erro, 4xx como indisponível, coordenadas sem
arredondamento, coordenadas na origem, cache sem TTL, fuso inventado, chuva nula como 0%, JSON
inválido como vazio, resposta sem dados como vazio, sem teto de tamanho, outro dia como "Hoje",
módulo de rede no topo e clima ligado sem localização). Grupos: Briefing 68, Runtime/Core com
Dashboard 236, Brain 120, Approval/Developer/Policy 364 e Contextual Intelligence 133, todos OK;
suíte oficial offline (com a trava de rede) 259 classes, 2224 testes, OK (2 skipped), ≈ 203 s;
`compileall`, `pip check` e `git diff --check` limpos.

**QA real (autorizado, 2026-10-02):** exatamente 1 request real ao endpoint de forecast, sem
retry, geocoding ou outra API, pelo caminho de produção (`criar_briefing_producao` →
`BriefingRuntime` → `OpenMeteoSource` → `urllib`), sobre uma cópia temporária do banco (removida
ao fim; o banco de produção não foi alterado), com localização aproximada (−23,55; −46,63) passada
só ao processo do QA. Request: `api.open-meteo.com/v1/forecast` com os 7 parâmetros previstos,
coordenadas com 2 casas, timeout 4 s, HTTP 200, 641 bytes, ≈ 1,8 s. Resultado: `clima` passou de
`not_configured` para `ok` (não parcial) com "Agora: 17,5 °C, garoa fraca" (observação 08:45
−03:00) e "Hoje: mín 14,9 °C · máx 18,5 °C · chance de chuva 72%", origem `open-meteo` visível no
texto; `tarefas_pendencias` `ok` (2 itens); agenda, e-mails, notícias e MKB seguiram
`not_configured`, sem itens. Diagnostics do clima só com estado, erro seguro, validade dos dados e
latência; nenhuma coordenada no diagnostics nem no evento `briefing_run`, e nenhum trecho do
payload bruto no evento. Um segundo briefing durante a inspeção usou o cache (mesmo `as_of`,
nenhuma chamada nova). Total de requests reais: 1. **PASS.**

**Limitações:** a coordenada vai ao provider (inevitável para clima local), assim como o IP;
certificados TLS dependem do Python do sistema; o cache é por processo; a tradução WMO é fixa em
pt-BR; o `as_of` é o horário da observação do provider, não o da consulta.

**Fora da Sprint 2.2.1:** notícias, Gmail, Calendar, scheduler, notificações, Claude/Ollama para
clima, voz, geolocalização automática e API paga.

**Alternativas rejeitadas:** SDK de clima (desnecessário com `urllib`); chave/conta em provider
com faixa gratuita (credencial e cadastro sem ganho); localização pelo IP ou pelo sistema
(descoberta invasiva); persistir a resposta (só metadados); cache genérico ou em disco.

## JARVIS-DEC-056 — Sprint 2.2.2: notícias reais pelo RSS "Últimas notícias" da Agência Brasil

**Status:** Aceita — Sprint 2.2.2 concluída; base `c2c00e5` (Sprint 2.2.1); QA real PASS em
2026-10-02 (ver "QA real" abaixo); checkpoint de código pendente do commit humano.

**Antes de escolher:** o Jarvis não tinha cliente RSS/XML. `web_search.py` usa `urllib` e parser
HTML da stdlib; notícias seguem o mesmo padrão (`urllib`, `xml.etree`, `email.utils`), sem
dependência nova. Comparadas: Agência Brasil (EBC, RSS oficial, sem chave, pública, crédito à
fonte), BBC News Brasil (RSS só para uso pessoal, sem alterar o feed nem a marca), portais
comerciais (termos pouco claros), Google News RSS (seleção feita pelo Google) e NewsAPI/GNews
(exigem conta e chave). Escolha humana: exclusivamente o RSS oficial "Últimas notícias" da
Agência Brasil, `https://agenciabrasil.ebc.com.br/rss/ultimasnoticias/feed.xml`, sem fallback
para HTML.

**Regra de uso (conservadora, sem fixar versão de licença):** a documentação pública consultada
cita licença Creative Commons de atribuição, mas não há evidência oficial atual da versão, e
esta decisão não adota nenhuma versão como política vigente. Cada item mostra só título,
data/hora, categoria quando o feed informa, link e origem; atribui "Agência Brasil" no próprio
item; nunca reproduz corpo, descrição ou resumo; o clique leva à publicação original.

**Decisão:** `core/briefing_news.py` — `AgenciaBrasilSource` para `noticias` (origem
`agencia-brasil`). Seleção determinística, sem perfil, histórico, MKB ou IA: só itens com
título, link `https` do domínio `agenciabrasil.ebc.com.br` (query e fragmento removidos) e data
RFC 822 com fuso; publicados no dia do briefing ou no anterior; ordenados do mais recente ao
mais antigo (empate: ordem do feed); sem duplicatas por link normalizado ou título (fica a mais
recente); no máximo 5. Item: título de uma linha (sem marcação HTML, entidades decodificadas,
até 200 caracteres), `at` = publicação, `ref` = link, `detail` = "Agência Brasil" mais a
categoria, se houver. `as_of` = `lastBuildDate` do canal, ou `None`.

**Ligação e dados enviados:** opt-in explícito `JARVIS_BRIEFING_NEWS=1` (qualquer outro valor →
`not_configured`/`news_disabled`); sem ele, nada sai da máquina. Com ele, um GET à URL fixa, sem
parâmetro, corpo, cookie ou chave; cabeçalhos só `User-Agent: JarvisLocal/2.2 (uso pessoal;
briefing)` e `Accept` de RSS/XML. Nenhuma identidade, localização ou conteúdo do Jarvis.

**Resiliência:** timeout de I/O de 4 s por operação de socket (abaixo dos 5 s do engine) e
resposta limitada a 512 KiB; documento com `DOCTYPE` ou `ENTITY` é recusado antes do parse
(proteção contra expansão de entidades sem dependência nova). Timeout → `error/timeout`; DNS,
rede, HTTP 429 e 5xx → `unavailable`; outro 4xx → `error/source_error`; XML inválido, que não é
RSS, grande demais ou só com itens inválidos → `error/invalid_output`; feed sem itens recentes →
`empty`; itens inválidos ao lado de válidos → `ok` com `partial` (duplicata não é parcial).
Falha em notícias não afeta clima nem pendências. Cache de 15 min em memória, só de sucesso e
por dia. `urllib` e `email.utils` (que carrega `socket`) só são importados na consulta.

**Dashboard:** o título vira link apenas quando a referência é `https` (abre em nova aba com
`noopener noreferrer`; atributo escapado); demais referências continuam texto. Cor de link
legível no tema escuro. Diagnostics e eventos seguem só com metadados: nenhum título ou link.

**Evidência (2026-10-02, Python 3.9.6):** `TestMorningBriefingNewsSprint222`, 18 testes OK,
todos com XML falso; as classes 2.0 a 2.2.1 seguem OK. Mutation testing com a trava de rede
ativa: 16 bugs injetados, 16 detectados (limite ignorado, sem ordenação, sem deduplicação, link de
outro domínio ou `http`, DOCTYPE/ENTITY aceito, descrição no detalhe, notícia antiga mantida,
data inválida virando "agora", 5xx como erro, ligada por padrão, `urlopen` sem timeout, feed
vazio como erro, parcial perdido, rede carregada no topo, card aceitando link não-`https` e link
com query de rastreamento). QA visual do card com payload sintético no navegador do app.
Grupos: Briefing 86, Runtime/Core com Dashboard 236, Brain 120, Approval/Developer/Policy 364 e
Contextual Intelligence 133, todos OK; suíte oficial offline (com trava de rede) 260 classes,
2242 testes, OK (2 skipped), ≈ 203 s; `compileall`, `pip check` e `git diff --check` limpos.

**QA real (autorizado, 2026-10-02):** exatamente 1 GET real ao feed oficial, sem retry, sem
HTML e sem outra fonte, pelo caminho de produção (`criar_briefing_producao` → `BriefingRuntime`
→ `AgenciaBrasilSource` → `urllib`), com `JARVIS_BRIEFING_NEWS=1` só no processo do QA e sobre
uma cópia temporária do banco (removida; produção intocada). HTTP 200, 73.868 bytes, ≈ 267 ms.
Feed com 10 itens, todos válidos e com links HTTPS do domínio oficial; zero rejeições (título,
HTTPS, domínio, data e janela); 5 exibidos pelo limite, do mais recente ao mais antigo, sem
duplicatas, cada um com "Agência Brasil · <categoria>". Nenhuma descrição ou corpo usado (0 das 10
descrições do feed aparece no briefing). O feed não traz `lastBuildDate` utilizável, então o
`as_of` da seção ficou `None`, sem inventar. `noticias` = `ok`; `tarefas_pendencias` = `ok`;
agenda, e-mails e MKB seguiram `not_configured`. O clima permaneceu funcional por um stub local
neste QA, porque a autorização de rede permitia só o GET do RSS (nenhum request ao Open-Meteo).
Diagnostics e `operational_events` sem manchetes, links ou domínio. Um segundo briefing usou o
cache (mesmos itens, nenhum GET novo). Total de GETs reais: 1. **PASS.**

**Limitações:** item com link acima de 200 caracteres é descartado (limite de `ref` do contrato);
a janela "hoje ou ontem" usa a data do próprio item; o feed não informa `lastBuildDate`
utilizável (`as_of` fica `None`); o card só testa a regra do link por marcadores e por execução
em `node` fora da suíte.

**Fora da Sprint 2.2.2:** personalização por MKB, ranking por IA, Claude/Ollama, Gmail,
Calendar, notificações, scheduler, voz e API paga.

**Alternativas rejeitadas:** raspagem de HTML como fallback; vários feeds ou editorias nesta
sprint; ligar por padrão (faria GET real sem autorização); biblioteca de RSS ou `defusedxml`
(dependência nova); guardar resposta, descrição ou corpo da matéria.

## JARVIS-DEC-057 — Sprint 2.3A: Google Calendar read-only — Auth Gate e adapter com fakes

**Status:** Aceita — Sprint 2.3A concluída; base `e5e8180`; OAuth real e canário real PASS em
2026-10-02 (ver "QA real" abaixo); checkpoint de código pendente do commit humano. Google Cloud
preparado pelo usuário: projeto "Jarvis Local", Calendar API habilitada, consentimento
External/Testing só com a própria conta, cliente "Desktop app" fora do repositório (permissão
600).

**Antes:** o projeto não tinha integração Google nem OAuth; o `SecretProvider` (Sprint 3) só lê
variáveis de ambiente e já previa trocar o backend por Keychain. Nenhuma biblioteca Google
instalada; o app é Python 3.9.6 empacotado com py2app.

**Decisões humanas (2026-10-02):**
- scope único: `https://www.googleapis.com/auth/calendar.events.owned.readonly` (eventos de
  agendas que o usuário possui; aceito por `events.list`); só a agenda principal (`primary`);
- OAuth "Desktop app" com redirect loopback `http://127.0.0.1:<porta>`;
- PKCE `S256` obrigatório **por política do Jarvis**. Correção: a documentação atual do Google
  RECOMENDA PKCE para apps instalados (o relatório anterior disse "obrigatório pelo Google", o
  que não está correto); o Jarvis o exige por decisão interna de segurança;
- `state` obrigatório (proteção CSRF no retorno ao loopback);
- refresh token só no Keychain do macOS; access token só em memória;
- projeto Google Cloud inicialmente em "Testing" (o refresh token expira em 7 dias para tipo
  de usuário externo; reautorização semanal aceita nesta fase);
- nada de Gmail nesta sprint.

**Auth Gate (pesquisa na documentação oficial, 2026-10-02):** endpoints
`accounts.google.com/o/oauth2/v2/auth` (autorização), `oauth2.googleapis.com/token` (troca e
renovação) e `oauth2.googleapis.com/revoke` (revogação); o fluxo manual de copiar/colar (OOB)
foi descontinuado; o client secret de app desktop não é tratado como segredo. Access token dura
cerca de 1 h; o refresh token vale até revogação, 6 meses sem uso, troca de senha com escopos
Gmail (não é o caso), o limite de 100 tokens por conta e cliente ou, em "Testing", 7 dias. Uso
pessoal com menos de 100 usuários dispensa verificação do app, com aviso de "app não
verificado". Cotas: 600 requisições/min por usuário, 10.000/min por projeto e 1.000.000/dia sem
cobrança (o Google anunciou cobrança futura só acima das cotas, com 90 dias de aviso); o
briefing faz uma listagem por execução manual (cache de 5 min) e uma renovação de token por hora.
Revogação: myaccount.google.com → "Terceiros com acesso", ou `revoke` com o token, mais remover o
item do Keychain. Offline: sem rede → `unavailable`, sem afetar outras seções.

**Dados:** o Google recebe o login e o consentimento (na página dele), o client id, o refresh
token na renovação, o access token, a agenda `primary`, a janela `timeMin`/`timeMax`, os campos
pedidos e o IP. O Jarvis recebe só `items(id,summary,status,start(date,dateTime),end(date,
dateTime)),updated,nextPageToken` (parâmetro `fields`): nada de descrição, convidados, local,
anexos, Meet, notas ou histórico. Eventos ficam locais: nunca vão a Brain, Claude ou Ollama;
diagnostics e eventos só com estado, contagem, latência, horário de atualização e erro seguro.

**Decisão — adapter (`core/briefing_calendar.py`):** `GoogleCalendarSource` para `agenda`, com
UMA operação: `GET /calendar/v3/calendars/primary/events` com `timeMin` = hoje 00:00 e
`timeMax` = fim da janela no fuso local (padrão hoje + amanhã, 1 a 7 dias),
`singleEvents=true`, `orderBy=startTime`, `maxResults` = limite + 1 e `fields`. Sem SDK (o SDK
oficial expõe escrita); HTTP pela stdlib, `urllib` importado só na consulta. Token por um
`TokenProvider` injetado (só `access_token`). Item: título (ou "(sem título)" quando o evento não
tem um — marcador, não conteúdo inventado), `at` = início do evento com hora, detalhe "até HH:MM"
ou "dia inteiro" (com a data quando não é hoje e "até dd/mm" para vários dias; o `end.date` do
Google é exclusivo), referência `google-calendar:<id>`. Cancelados ficam de fora; ordem
cronológica, com "dia inteiro" primeiro no dia. Estados: eventos → `ok`; sem eventos → `empty`;
token ausente, expirado, revogado, HTTP 401 ou 403 de permissão → `unavailable/auth_required`
(novo código do contrato, mensagem "Autorização necessária: reconecte a fonte."); rede, 429, 5xx
e 403 de cota → `unavailable`; timeout → `error/timeout`; outro 4xx → `error/source_error`;
resposta inválida → `error/invalid_output`; eventos malformados ao lado de válidos → `partial`.
Timeout de I/O 4 s, resposta até 256 KiB, cache de 5 min só de sucesso. O diagnostics ganhou a
contagem de itens por seção.

**Decisão — Keychain (`core/keychain_store.py`):** `KeychainSecret(serviço, conta)` com `read`,
`write` e `delete`, pelo binário do sistema `/usr/bin/security` (sem dependência nova, funciona no
py2app): a gravação usa `security -i` e passa o comando pelo stdin, porque `-w <segredo>` em argv
é declarado inseguro pela própria ferramenta; a leitura usa `find-generic-password -w` com o
valor capturado pelo pipe; o segredo só aceita caracteres de token (sem aspas, espaço, barra
invertida ou quebra de linha, o que impede injeção na linha do `security -i`); a gravação é
confirmada por releitura; sem shell, com timeout e `PATH` mínimo; erros e `repr` nunca carregam o
segredo; nada em SQLite, env ou arquivo. Verificado só com leitura (`list-keychains` e
item inexistente → código 44). Alternativas avaliadas: `ctypes` com Security.framework (sem
subprocesso, mas muito mais código), `keyring` e PyObjC (dependências novas), arquivo 0600 e
variável de ambiente (vetados).

**Decisão — OAuth (`core/google_oauth.py`):**
- cliente: JSON "Desktop app" indicado por `JARVIS_GOOGLE_OAUTH_CLIENT_FILE`, caminho absoluto
  fora do repositório (dentro dele é recusado); só `installed.client_id` e
  `installed.client_secret` são lidos; os endpoints do JSON são ignorados (fixos no código);
  conteúdo nunca impresso, copiado ou registrado; nenhum arquivo é procurado automaticamente.
  Sem a variável → agenda `not_configured` (`oauth_client_missing`); arquivo inválido, tipo "web"
  ou fora do formato → `oauth_client_invalid`. `.gitignore` do repositório passou a ignorar
  `client_secret*.json` (sem mexer na configuração global do Git);
- `conectar` (comando humano): servidor de retorno só em `127.0.0.1:<porta efêmera>` (rejeita
  outro caminho e outro cliente, não registra a URL), navegador do sistema (`webbrowser`), URL
  com `client_id`, `redirect_uri`, `response_type=code`, scope único, `state` aleatório (32
  bytes), `code_challenge` S256 de um verifier aleatório (64 bytes), `access_type=offline` e
  `prompt=consent`; prazo de 180 s; o servidor sempre fecha; `state` conferido em tempo constante;
  `error` do Google → recusa; troca do código no endpoint de token com o `code_verifier`; o
  token só é aceito se o scope concedido for EXATAMENTE o aprovado e houver refresh token; o
  refresh token vai direto ao Keychain. Erros são códigos seguros (nunca code, state ou token);
- `GoogleTokenProvider`: só `access_token`; lê o refresh token do Keychain, renova no endpoint
  de token (segredos no corpo do POST, nunca na URL), confere o scope, guarda o access token só em
  memória até 60 s antes de expirar; sem token → `auth_required`; 400/401 (`invalid_grant`,
  `invalid_client`) → `auth_required`; 429/5xx/rede → `unavailable`; Keychain indisponível →
  `unavailable`; renovar nunca grava;
- `desconectar`: revoga no Google (token no corpo) e apaga o item do Keychain mesmo se a
  revogação falhar;
- CLI: `python3 -m core.google_oauth status|conectar|desconectar`, sem imprimir segredo.

**Produção:** a agenda só é registrada com `JARVIS_GOOGLE_OAUTH_CLIENT_FILE` válido; sem a
variável, o módulo OAuth, o Keychain e `subprocess` nem são carregados pelo briefing. Com o
cliente e sem conexão, a agenda aparece `unavailable/auth_required` (lê o Keychain, não faz rede).
Variável removida do ambiente pela suíte.

**Plano do primeiro canário real (só após aprovação humana):** (1) `export
JARVIS_GOOGLE_OAUTH_CLIENT_FILE=<caminho absoluto do JSON baixado>`; (2) `python3 -m
core.google_oauth conectar`: abre `accounts.google.com/o/oauth2/v2/auth` no navegador, o usuário
autoriza, o retorno chega em `127.0.0.1`, o código é trocado em `oauth2.googleapis.com/token` e o
refresh token vai para o Keychain (serviço `jarvis-local.google-calendar`, conta
`refresh_token`); (3) `python3 -m core.google_oauth status`; (4) um único briefing pelo caminho
de produção (`www.googleapis.com/calendar/v3/calendars/primary/events`), com estado, contagem e
latência; (5) conferir diagnostics e eventos sem títulos; (6) `python3 -m core.google_oauth
desconectar` (revoga em `oauth2.googleapis.com/revoke` e apaga o item) e conferir o retorno a
`auth_required`.

**Evidência (2026-10-02, Python 3.9.6):** `TestMorningBriefingCalendarSprint23A` (16 testes) e
`TestKeychainSecretSprint23A` (4 testes), OK, só com fakes; classes 2.0 a 2.2.2 seguem OK.
Mutation testing com a trava de rede ativa: 20 bugs injetados, 20 detectados (escopo amplo,
descrição pedida, verbo de escrita, 401 sem reautorização, 403 de cota como autorização,
`auth_required` perdido no engine, descrição como título, cancelado incluído, fim exclusivo do dia
inteiro ignorado, sem ordenação, `maxResults` amplo, janela fora do fuso, `urlopen` sem timeout,
cache sem TTL, rede no topo, segredo em argv, segredo sem validação, gravação sem confirmação,
shell ligado e erro com o segredo). Grupos: Briefing+Keychain 106, Runtime/Core com Dashboard
236, Brain 120, Approval/Developer/Policy 364 e Contextual Intelligence 133, todos OK; suíte
oficial offline (com trava de rede) 262 classes, 2262 testes, OK (2 skipped), ≈ 202 s;
`compileall`, `pip check` e `git diff --check` limpos.

**Evidência do OAuth (2026-10-02):** `TestGoogleOAuthSprint23A`, 12 testes OK (estáveis em 3
rodadas), com retorno do navegador simulado em 127.0.0.1, HTTP e Keychain falsos. Mutation testing
com trava de rede: 16 bugs injetados, 16 detectados (PKCE `plain`, `state` não conferido, retorno
fora de 127.0.0.1, scope maior aceito, sem `offline`, prazo ignorado, servidor de retorno sem
fechar, refresh token em env, erro do Google ignorado, `invalid_grant` sem reautorização,
renovação gravando no Keychain, segredo do cliente na URL, cliente dentro do repositório, cliente
"web", desconexão que só apaga se revogar e OAuth carregado sem configuração). Duas mutações
sobreviveram na primeira rodada (servidor sem fechar, cliente "web") por lacuna de teste; os
testes foram reforçados e elas passaram a ser detectadas. Grupos: Briefing+Keychain+OAuth 118,
Runtime/Core com Dashboard 236, Brain 120, Approval/Developer/Policy 364 e Contextual
Intelligence 133, todos OK; suíte oficial offline (trava de rede) 263 classes, 2274 testes, OK
(2 skipped), ≈ 204 s; `compileall`, `pip check` e `git diff --check` limpos.

**QA real (autorizado, 2026-10-02):**
- Conexão OAuth: uma única autorização pelo comando `conectar` (navegador do sistema, retorno em
  127.0.0.1, PKCE S256, `state` conferido): sucesso; scope concedido exatamente
  `calendar.events.owned.readonly`; única chamada de rede `POST oauth2.googleapis.com/token`
  (HTTP 200); refresh token gravado no Keychain (primeira gravação real pelo `security -i`,
  confirmada por releitura); access token só em memória; servidor de retorno fechado; nenhum
  token em env, nos arquivos do projeto e de `data/` (inclui o SQLite), nos logs ou no
  diagnostics do Runtime. **PASS.**
- Canário de leitura pelo caminho de produção (`BriefingRuntime` → `GoogleCalendarSource` →
  `GoogleTokenProvider` → Calendar API), com pendências numa cópia temporária do banco e clima e
  notícias em stub local: 1 refresh OAuth real (HTTP 200) e exatamente 1 `events.list` real em
  `calendars/primary/events`, HTTP 200, ≈ 432 ms, janela hoje + amanhã
  (`2026-10-02T00:00-03:00` a `2026-10-04T00:00-03:00`), sem segunda página e sem retry. A
  partial response (`fields`) confirmou na prática que só os campos mínimos voltaram (57 bytes,
  nenhuma chave além das pedidas). A agenda real estava vazia na janela e a seção retornou
  corretamente `empty`. Zero escrita no Calendar; zero chamadas a Brain, Claude, Ollama, Approval
  Gate ou Developer; diagnostics e `operational_events` sem títulos ou IDs; working tree
  inalterada. **PASS** (empty-state).
- Ordenação cronológica, remoção de cancelados e eventos de dia inteiro seguem cobertos pela
  suíte hermética com dados sintéticos, não por dados reais neste QA; uma confirmação
  oportunística com agenda preenchida pode ocorrer depois, sem bloquear a sprint.

**Riscos:** P1 — em "Testing" a reautorização é semanal (refresh token de 7 dias); título de
evento é dado pessoal e aparece no card/texto local (só lá); ordenação, cancelados e dia inteiro
ainda sem evidência com dados reais. P2 — eventos de agendas compartilhadas ou assinadas ficam
de fora pelo scope; a classificação de 403 depende do motivo no corpo da resposta; um eventual
refresh token rotacionado pelo Google não seria regravado.

**Fora da Sprint 2.3A:** Gmail, escrita no Calendar, criação/edição de eventos, notificações,
scheduler, Claude/Ollama sobre eventos, voz, contatos e scopes amplos.

## JARVIS-DEC-058 — Sprint 2.3B: Gmail read-only, metadata-first — Privacy & Auth Gate

**Status:** Aceita — Sprint 2.3B concluída; base `41a2365`; OAuth real do Gmail e canário real de
metadados PASS em 2026-10-02 (ver "QA real" abaixo); checkpoint de código pendente do commit
humano. Google Cloud preparado pelo usuário: projeto "Jarvis Local Gmail", separado do projeto da
agenda (Gmail API habilitada, consentimento External/Testing só com a própria conta, scope
`gmail.metadata`, cliente "Desktop app" "Jarvis Local Gmail macOS", JSON fora do repositório com
permissão 600).

**Antes:** não existe integração Gmail no código. O OAuth Google da DEC-057 é específico da
agenda (scope único conferido com igualdade exata, cliente em `JARVIS_GOOGLE_OAUTH_CLIENT_FILE`,
Keychain `jarvis-local.google-calendar`).

**Scope:** `https://www.googleapis.com/auth/gmail.metadata`, classificado pelo Google como
**restricted**: vê labels e headers, nunca o corpo. Restrições documentadas: `messages.list` não
aceita `q` com esse scope; `messages.get` não aceita `format=full` nem `raw`. `gmail.readonly`
(restricted e com corpo) não se justifica, porque o briefing não precisa do conteúdo. Dados de
scope restricted exigem avaliação de segurança só se forem armazenados ou transmitidos por
servidores; aqui ficam locais e não são persistidos. Uso pessoal (menos de 100 usuários) dispensa
verificação, com aviso de "app não verificado"; em "Testing" o refresh token dura 7 dias.

**Impacto no OAuth da agenda (pesquisa na documentação oficial):** apps instalados não suportam
autorização incremental; e a revogação "remove todos os escopos concedidos ao projeto,
invalidando tokens de todos os clientes registrados nele". Consequências: (a) pedir Gmail no
mesmo cliente exige novo consentimento, um token com os dois scopes, mudar a conferência exata
de scope da agenda e juntar revogação e risco; (b) um segundo cliente no MESMO projeto não isola a
revogação. **Estratégia recomendada:** credenciais separadas por integração — projeto Google
Cloud próprio para o Gmail (por exemplo "Jarvis Local Gmail"), cliente "Desktop app" próprio,
variável própria para o JSON do cliente, item próprio no Keychain (por exemplo
`jarvis-local.google-gmail`) e token provider próprio com scope exato `gmail.metadata`. A agenda
não muda nem precisa de novo consentimento; desconectar um não derruba o outro; o scope
restricted fica fora do projeto da agenda. Precisa de uma nova autorização, só para o Gmail.
Estratégia aprovada pelo usuário e implementada (abaixo).

**Decisão — adapter (`core/briefing_gmail.py`):** `GmailMetadataSource` para `emails_relevantes`,
só GET e só duas operações: (1) `users/me/messages` com `labelIds=INBOX`,
`includeSpamTrash=false`, `maxResults` = 3 × limite (até 20) e `fields=messages(id,threadId),
nextPageToken`; (2) `users/me/messages/{id}` com `format=metadata`, `metadataHeaders` = `From`,
`Subject` e `Date` e `fields=id,threadId,labelIds,payload/headers` — sem snippet, corpo, partes,
anexos, outros headers ou `internalDate`; mesmo que a resposta traga mais, o parser só usa esses
campos. Reaproveita o GET do Google e a classificação de 403 da agenda; token por `TokenProvider`
injetado.

**Decisão — OAuth separado (`core/google_oauth.py`):** o módulo passa a ser parametrizado por
`Integracao` (nome, scope, variável do JSON, serviço do Keychain). Agenda:
`JARVIS_GOOGLE_OAUTH_CLIENT_FILE`, `calendar.events.owned.readonly`,
`jarvis-local.google-calendar` — tudo como na DEC-057, que continua padrão de toda a API pública
e da CLI sem flag. Gmail: `JARVIS_GOOGLE_GMAIL_OAUTH_CLIENT_FILE`, scope exato
`https://www.googleapis.com/auth/gmail.metadata` (conferido por igualdade na conexão e em cada
renovação), Keychain `jarvis-local.google-gmail` (conta `refresh_token`), access token só em
memória. O scope de cada
pedido vem do cliente carregado, nunca de uma constante compartilhada. O cliente do Gmail é
recusado (`oauth_client_shared`) se aponta para o mesmo arquivo ou o mesmo `client_id` da agenda;
a agenda nunca é afetada por erro de configuração do Gmail. Mesmas garantias da DEC-057: loopback
só em `127.0.0.1` com porta efêmera, PKCE S256 e `state` obrigatórios, `invalid_grant` →
`auth_required` sem apagar nada, renovação nunca grava no Keychain, JSON nunca impresso nem
copiado, caminho nunca fixo nem procurado. CLI: `python3 -m core.google_oauth --gmail
status|conectar|desconectar` (`--calendar` ou nenhuma flag = agenda; as duas juntas = erro);
`status` mostra só "configurado/conectado". Produção: `emails_relevantes` liga só com a
variável do Gmail definida (sem ela o módulo OAuth nem é importado →
`not_configured/oauth_client_missing`; com cliente e sem token → `unavailable/auth_required`). O
antigo motivo `requires_oauth` saiu.

**Relevância (determinística, sem IA, MKB, histórico ou perfil):** a ordem do Gmail (mais recentes
primeiro); uma mensagem por conversa (a primeira listada; as demais nem são buscadas); no máximo 5;
descarta SPAM e TRASH e mensagens com `Date` anterior a ontem (fuso local). "não lida" e
"importante" só quando os labels `UNREAD`/`IMPORTANT` vêm na mensagem. Item: assunto (ou "(sem
assunto)"), "de <nome ou endereço>" e as marcas, `Date` em `at`, `gmail:<id>` como referência
local. Headers MIME codificados são decodificados.

**Estados:** mensagens → `ok`; nada recente → `empty`; token ausente/revogado, 401 ou 403 de
permissão → `unavailable/auth_required`; rede, 429, 5xx e 403 de cota → `unavailable`; timeout →
`error/timeout`; resposta inválida → `error/invalid_output`; mensagem que sumiu entre as chamadas
(404) ou header ausente → `partial`. Cache de 5 min só de sucesso.

**Chamadas e cotas:** no máximo 1 lista + 5 mensagens por briefing (mais 1 renovação de token por
hora) = 5 + 5 × 20 = 105 unidades de cota; limite de 6.000 unidades/min por usuário e 80 milhões
por dia no projeto; uso padrão sem custo (cobrança anunciada só acima das cotas, com 90 dias de
aviso).

**Privacidade:** e-mail é dado de alta sensibilidade. O scope dá acesso aos metadados de TODA a
caixa; o Jarvis lê só a lista de até 15 ids e os 3 headers de até 5 mensagens. Assunto e
remetente podem revelar saúde, finanças e contatos: aparecem só no card e no texto locais; nunca
vão a Brain, Claude ou Ollama; diagnostics e `operational_events` guardam só estado, contagem,
latência, horário e erro seguro — nunca remetente, assunto, ids ou token (teste garante).

**Evidência (2026-10-02, Python 3.9.6):** `TestMorningBriefingGmailSprint23B`, 14 testes OK
cobrindo os 20 itens pedidos, só com fakes; demais classes do briefing seguem OK. Mutation
testing com a trava de rede: 16 bugs injetados, 16 detectados (scope `gmail.readonly`,
`format=full`, snippet pedido, header extra, snippet no detalhe, sem deduplicar por conversa,
limite ignorado, SPAM/TRASH incluídos, mensagem antiga mantida, "não lida" inventada, 401 sem
reautorização, 5xx como erro, 404 derrubando a seção, parcial perdido, busca por `q` e
`email.utils` carregado no topo). Uma mutação sobreviveu na primeira rodada (import no topo pela
forma `import`) e o teste foi reforçado. Grupos: Briefing+Keychain+OAuth+Gmail 132,
Runtime/Core com Dashboard 236, Brain 120, Approval/Developer/Policy 364 e Contextual
Intelligence 133, todos OK; suíte oficial offline (trava de rede) 264 classes, 2288 testes, OK
(2 skipped), ≈ 202 s; `compileall`, `pip check` e `git diff --check` limpos.

**Evidência — OAuth separado (2026-10-02):** `TestGoogleOAuthSeparacaoSprint23B`, 12 testes OK
cobrindo os 16 itens pedidos com navegador, HTTP e `security` falsos (Keychain simulado por
serviço/conta): JSON e scope próprios; agenda com o scope de sempre; itens próprios no Keychain;
conectar Gmail não toca a agenda e vice-versa; desconectar Gmail revoga e apaga só o próprio item;
scopes e JSONs não se misturam (mesmo arquivo ou `client_id` → `oauth_client_shared`); nenhum
token em env, SQLite, eventos ou diagnostics; `status` sem segredo; PKCE S256, `state` e retorno
só em 127.0.0.1; `invalid_grant` → `auth_required`; nenhuma chamada real (produção ponta a ponta
com fakes). Mutation testing com a trava de rede: 25 bugs injetados, 25 detectados (variável,
scope ou Keychain da agenda no Gmail; scope extra aceito; isolamento desligado ou só por arquivo;
fábrica com Keychain ou cliente da agenda; CLI ignorando `--gmail`, usando o Keychain da agenda ou
aceitando as duas flags; scope fixo na URL, na renovação ou na conexão; conectar/desconectar Gmail
gravando/apagando a agenda; token impresso no `status` ou copiado para env; `invalid_grant`;
PKCE plain; `state` ignorado; retorno em `localhost`; runtime importando OAuth sem variável,
ligando o Gmail pela variável da agenda ou sem a seção). Uma mutação sobreviveu na primeira rodada
(Gmail ligado pela variável da agenda: só o Gmail configurado ficava sem seção) e o teste foi
reforçado. Briefing+Keychain+OAuth+Gmail 144 testes OK; suíte oficial offline (trava de rede)
265 classes, 2300 testes, OK (2 skipped), ≈ 207 s; `compileall`, `pip check` e
`git diff --check` limpos. Estado real conferido só com `status` (leitura local, sem rede): agenda
segue conectada; Gmail sem item no Keychain.

**QA real (autorizado, 2026-10-02):**
- Conexão OAuth do Gmail: uma única autorização pelo comando `--gmail conectar` (navegador do
  sistema aberto uma vez, `/authorize` do projeto do Gmail com o `client_id` do Gmail, retorno só
  em 127.0.0.1 com porta efêmera, PKCE S256, `state` conferido, `access_type=offline`,
  `prompt=consent`): sucesso; scope concedido exatamente `gmail.metadata`; única chamada de rede
  `POST oauth2.googleapis.com/token` (HTTP 200); refresh token gravado só no item
  `jarvis-local.google-gmail`; access token só em memória; servidor de retorno fechado; nenhuma
  segunda autorização; nenhuma chamada a `gmail.googleapis.com` nem a `www.googleapis.com`.
  Projeto, cliente, JSON e item do Keychain separados da agenda; o item
  `jarvis-local.google-calendar` seguiu presente e inalterado (agenda continua conectada). Nenhum
  code, `state`, token ou client secret em env, saída, diagnostics ou nos 9.647 arquivos
  varridos (repositório, `data/` com o SQLite e `data/app_logs`, área temporária). **PASS.**
- Canário pelo caminho de produção (`criar_briefing_producao` → `BriefingRuntime` →
  `GmailMetadataSource` → `GoogleTokenProvider` → Gmail API), com cópia temporária do banco
  (aberto só em leitura); agenda, clima e notícias desligados e com HTTP em stub-guarda (nenhuma
  chamada); travas de ≤ 1 renovação, 1 lista, 5 leituras e hosts só `oauth2`/`gmail`. 1 refresh
  OAuth real (HTTP 200, ≈ 362 ms, sem refresh token novo); exatamente 1 `messages.list`
  (`labelIds=INBOX`, `includeSpamTrash=false`, `maxResults=15`, sem `q`, sem paginação, sem
  retry; HTTP 200, ≈ 663 ms) com 15 ids em 15 conversas distintas; exatamente 5
  `messages.get(format=metadata)` com `metadataHeaders` = From, Subject e Date (todas HTTP 200,
  ≈ 410–495 ms). Recebidos e usados só `From`, `Subject`, `Date`, labels, message id e thread
  id (cada resposta com 460–590 bytes e nenhuma chave além das pedidas); nenhum body, snippet,
  anexo, raw ou HTML. 5 mensagens consultadas e 5 exibidas, todas dentro da regra de recência;
  4/5 com `UNREAD`, nenhuma com `IMPORTANT`. `emails_relevantes=ok`. Seção em ≈ 3,2 s, dentro do
  limite de 5 s por fonte. Diagnostics e `operational_events` (1 evento `briefing_run`) sem
  remetente, assunto ou ids. Zero escrita no Gmail (só GET); zero execução de Brain, Claude,
  Ollama, Approval Gate ou Developer (os módulos aparecem só pelo import já existente do pacote
  `core`; nenhum host além de `oauth2`/`gmail`, nenhum evento além do briefing, approvals 13/13
  na cópia). Tokens da agenda e do Gmail intactos; working tree inalterada. **PASS.**
- Deduplicação por conversa (sem conversa repetida nesta amostra), assunto ausente, SPAM/TRASH,
  mensagem antiga, 404 entre chamadas, `IMPORTANT` e os demais estados seguem cobertos pela suíte
  hermética com dados sintéticos quando não exercitados pelo canário.

**Riscos:** P1 — tempo da seção: 1 renovação + 1 lista + 5 leituras sequenciais levaram ≈ 3,2 s
dos 5 s por fonte; em rede lenta a seção pode cair em `timeout`. P1 — o remetente pode colocar
o próprio endereço de e-mail no nome de exibição do header `From`, que então aparece no card
(só local; nunca em diagnostics, eventos, Brain, Claude ou Ollama). P1 — scope restricted dá
acesso amplo aos metadados (mitigado pela leitura mínima e por nenhuma persistência);
assunto/remetente sensíveis no card local; reautorização semanal em "Testing", independente para
Gmail e agenda (7 dias cada). P2 — o `fields` da lista pede `nextPageToken`, que nunca é usado.
P2 — sem `q`, a "recência" depende da ordem do Gmail e do header `Date` (que o remetente
controla); conversas com muitas respostas contam uma vez; a pasta de destino é só INBOX.

**Plano do primeiro canário (executado):** (1) projeto "Jarvis Local Gmail", Gmail API,
consentimento External/Testing e cliente "Desktop app" criados pelo usuário; (2) OAuth
generalizado por integração e `emails_relevantes` ligado na produção, testado com fakes; (3) uma
autorização só com `gmail.metadata`, sem ler e-mail; (4) um briefing com 1 renovação, 1 lista e
5 leituras de metadados; (5) diagnostics e eventos conferidos sem conteúdo. Todos PASS.

**Fora da Sprint 2.3B:** corpo, anexos, snippet, envio, rascunhos, labels ou qualquer escrita,
`gmail.readonly`/`gmail.modify`, IA de relevância, notificações, scheduler e Claude/Ollama sobre
e-mails.

## JARVIS-DEC-059 — Roadmap Canônico v2.1: uma única fonte versionada, reconciliada com o estado real

**Status:** Aceita — decisão humana de 02/10/2026 (reconciliação revisada e aprovada); baseline
`main @ 64b9c53`; somente documentação e governança, sem código.

**Motivo:** o Roadmap Canônico 2026 v2.0 (DOCX de 30/09/2026) não estava versionado no
repositório (P2 da DEC-043) e divergia do estado real: Google Calendar e Gmail read-only foram
antecipados da Sprint 4 para a Sprint 2; o Developer Agent v1 (Sprint 6) já existe, congelado
(DEC-031); a Sprint 7 (Distribuição/App) já tem base no app legado (Jarvis.app, LaunchAgent,
build/instalação com rollback, health e diagnóstico); "Modo Automático" já existe como modo de
roteamento, não como proatividade; e a configuração das integrações depende de `export` do shell,
o que o Jarvis.app não recebe. Além disso, três sistemas antigos de numeração convivem e colidem
com a numeração canônica:
1. **Fases 1–5 + trilhas** do `ROADMAP.md`;
2. **sprints legadas de desenvolvimento** (Sprint 5.3, 7.1–8, 9.5–9.7, 11, "pré-sprint 12"), nas
   docstrings de `core/`/`app/` e nos commits até 01/09/2026;
3. **série de endurecimento** ("Sprint 2" instalação, "Sprint 3" segurança/health, "Sprint 4"
   memória), em `01_DOCUMENTATION/` e em `app/`/`core/health.py`.

**Decisão:**
- **Uma única fonte canônica versionada:** `00_CONTEXT/ROADMAP_CANONICO.md` ("JARVIS — Roadmap
  Canônico de Produto e Engenharia", versão 2.1, estado reconciliado em 02/10/2026). O DOCX v2.0
  externo passa a ser snapshot/exportação histórica (não editado nesta etapa).
- **Estado real prevalece** sobre documentação: código, `git log`, testes e QA real decidem o
  status; divergência se corrige no roadmap canônico com registro aqui.
- **Roadmap legado permanece como histórico:** `ROADMAP.md` não é apagado; ganha aviso no topo
  apontando para o canônico. Arquivos e docstrings antigos não são renomeados; o canônico traz o
  glossário das numerações e "Sprint N" sem qualificador passa a significar a numeração canônica.
- **Novas ideias não autorizam implementação:** backlog, gates futuros e conceitos de UX
  registrados no canônico só viram trabalho com decisão humana explícita para aquele gate.
- **Estados v2.1:** Sprint 0 Concluída/Congelada; Sprint 1 Concluída para o escopo atual (não
  encerra roteamento cloud futuro); Sprint 2 Ativa/Product Utility Gate pendente; UX Bridge como
  trilha entre Sprint 2 e 3, não sprint; Sprint 3 Voice Gateway planejada; Sprint 4 Integration
  Gateway parcialmente antecipada (Calendar/Gmail read-only); Sprint 5 Daily Intelligence +
  Proatividade em sub-gates 5A–5E (Daily Snapshot; Scheduler/Proatividade controlada; Academic
  Intelligence; Job Scout com até 3 vagas/dia e nunca candidatura automática; Career Navigator com
  um próximo passo por vez), verificando o Job Hunter/n8n existente antes de qualquer
  reimplementação; Sprint 6 reabertura controlada sobre o Developer v1, próxima capability TBD;
  Sprint 7 Distribuição/App parcialmente antecipada; Sprint 8 renomeada para "Always-On
  Infrastructure", gateada (Hardware Discovery → Go/Go limitado/No Go → Architecture Decision Gate
  → Local/Cloud/Híbrido → Threat/Privacy/Cost Gate → protótipo autorizado), sem escolher cloud e
  com a Fase A bloqueada; Sprint 9 renomeada para "Jarvis Home / IoT", longo prazo, com baixo
  risco, allowlist, preview e fail-safe. Nenhuma Sprint 10/11/12.
- **Sprint 2:** MKB "relevante hoje" deferida; não bloqueia o fechamento enquanto não existir
  contrato determinístico útil. A sprint encerra só após sete dias de uso real, pelo menos cinco
  execuções úteis (ou justificativa equivalente) e revisão de qualidade, economia de
  tempo/passos/carga mental, custo e privacidade e reversibilidade.
- **Sequência:** G0 Preparação operacional (gates separados e futuros: configuração persistente
  para o Runtime/Jarvis.app receber as integrações sem `export` do shell; política de OAuth
  "Testing"/reconexão; correção do defeito `start_jarvis.py --headless stop`; protocolo de
  registro das execuções úteis) → G1 Product Utility Gate de 7 dias → G2 PASS/FAIL → G3
  implementação da UX Bridge → Sprints 3 a 9. Se o G1 falhar, corrige-se a Sprint 2 antes do
  Dashboard v2. Durante o G1 só design/documentação da UX Bridge avançam.
- **UX Bridge:** regra da Design Bible — "A UI nunca apresenta como disponível uma capability que
  o runtime não possui ou não tem autoridade para executar." Orb pré-voz só com estados reais
  (local ativo, processando, degradado, offline, erro); estados de voz só na Sprint 3.

**Consequências:** prioridade e status passam a ser lidos só no roadmap canônico; mudança de
status de sprint atualiza o canônico e registra DEC. Nenhum item do G0, do Product Utility Gate,
do Dashboard v2, da voz ou da Sprint 8 foi iniciado por esta decisão. Pendências documentais
conhecidas e não tratadas aqui: `MODULES.md` ainda diz "Estrutura prevista" (P2) e a seção "Foco
atual" do `ROADMAP.md` continua citando o DOCX v2.0 como fonte (coberto pelo aviso do topo).

**Alternativas rejeitadas:** editar o DOCX e mantê-lo canônico (continua fora do repositório e
sem histórico de diff); reescrever o `ROADMAP.md` como canônico (mistura histórico das Fases 1–5
com a numeração nova); renomear arquivos e docstrings legados (churn sem ganho e quebra de
referências); criar Sprints 10–12 para UX, Daily Intelligence ou arquitetura híbrida (cabem nas
Sprints 2→3, 5 e 8).

## JARVIS-DEC-060 — G0.1: configuração local persistente e não secreta do Runtime

**Status:** Aceita — G0.1 concluído (G0.1A código e testes; G0.1B QA operacional; G0.1C
reconciliação dos bancos e cutover); base `main @ 6c9f531`; QA real PASS em 2026-10-03 (ver "QA
operacional" abaixo); checkpoint de código pendente do commit humano. Sprint 2 segue ativa: o
Product Utility Gate não começou e o G0.2–G0.4 continuam pendentes.

**Referência (DEC-082, 16/10/2026):** a disponibilidade persistente do OpenAI **não** usa este
arquivo: ela mora em `brain_openai.json` (DEC-082). Esta allowlist continua com as mesmas 6
chaves e sem nenhuma de Brain/cloud. `JARVIS_CONFIG_FILE` não afeta aquele arquivo.

**Problema:** o Runtime lia a configuração das integrações só do ambiente do processo. Aberto pelo
Jarvis.app (Finder ou LaunchAgent, via `/usr/bin/open -a Jarvis`), ele não recebe os `export` do
shell, e agenda, e-mails, clima e notícias ficariam `not_configured` — o que distorceria o
Product Utility Gate. Rejeitados: `EnvironmentVariables` no LaunchAgent (o `open` não repassa ao
app e só vale com o agente ligado), `launchctl setenv` (vaza para todos os apps e não sobrevive a
reinício), `LSEnvironment` (acopla ao bundle), UserDefaults (cache do `cfprefsd`, sem schema),
`.zshrc`/`.env` (só o shell; `.env` atrai segredo) e Keychain para valores não secretos.

**Decisão:**
- `core/config_local.py`: JSON `{"version": 1, "env": {...}}` em
  `~/Library/Application Support/Jarvis/config.json`, lido pelo PRÓPRIO processo consumidor
  (`runtime.servir` e `google_oauth.main`), então qualquer lançador funciona. `JARVIS_CONFIG_FILE`
  aponta outro arquivo (absoluto) ou `off` desliga; `JARVIS_APP_DATA_DIR` muda a pasta base.
- Allowlist de 6 chaves não secretas: os dois caminhos de cliente OAuth, latitude, longitude,
  ativação de notícias e limite de itens do briefing. Nenhuma flag de Brain/cloud.
- Fail-closed, nunca parcial: chave fora da allowlist → `unsupported_key`; nome com cara de
  segredo (`JARVIS_SECRET_*`, `ANTHROPIC_*`, `OPENAI_*`, SECRET/TOKEN/PASSW/PRIVATE/REFRESH/
  CREDENTIAL/API_KEY/KEY) → `forbidden_key`; valor com cara de token (`ya29.`, `1//`, `GOCSPX-`,
  `-----BEGIN`) → `forbidden_value`; valor fora do formato (caminho não absoluto ou dentro do
  repositório, coordenada fora da faixa, notícias ≠ 0/1, itens fora de 1–20, espaço, controle,
  vazio, > 1 KiB) → `invalid_value`; estrutura, versão, chave duplicada ou > 16 KiB → `invalid`.
  Em qualquer recusa nenhuma chave do arquivo é aplicada.
- Permissões: arquivo regular, do próprio usuário, sem bit de grupo/outros (0600), aberto com
  `O_NOFOLLOW` e `O_NONBLOCK`; symlink, dono diferente ou permissão aberta →
  `insecure_permissions`; pasta ou FIFO → `invalid`.
- Precedência: variável presente no ambiente (mesmo vazia) vence o arquivo; `os.environ` nunca
  é alterado — `ambiente_efetivo` devolve uma cópia, entregue ao briefing por
  `criar_servidor(briefing_env=...)`. Sem o parâmetro, `criar_servidor` segue lendo só
  `os.environ` (testes e chamadores antigos inalterados).
- Diagnóstico: `/diagnostics.config_local` = `file` (estado), `location`
  (`default`/`override`/`disabled`), `version`, `keys_from_file`, `keys_overridden_by_env` e
  `supported_keys`; nunca valor, caminho ou coordenada; sem carga, `{"file": "not_loaded"}`. O
  log de início do Runtime diz só o estado.
- CLI `python3 -m core.config_local status|set|unset|remove|importar-env`: escrita atômica
  (temporário 0600 + `os.replace`, pasta nova 0700); `set` valida chave e valor; `importar-env`
  copia do shell só as 6 chaves, tudo ou nada; recusa editar um arquivo recusado e qualquer
  escrita com `off`; nunca imprime valor nem ecoa chave desconhecida. `status` diz por chave
  "definido no arquivo"/"sobrescrito pelo ambiente"/"só no ambiente"/"ausente" e, para os
  clientes OAuth, se o arquivo existe e é privado, sem abri-lo nem mostrar o caminho.
- Suíte: `_forcar_offline` define `JARVIS_CONFIG_FILE=off`; os testes da CLI do OAuth também.
- Local estável recomendado para os JSON dos clientes OAuth: `~/Library/Application
  Support/Jarvis/oauth/` (pasta 0700, arquivos 0600), fora do repositório e do bundle. A
  movimentação dos arquivos reais é QA operacional separado.

**Mantido:** refresh tokens só no Keychain; access tokens só em memória; nada de token em
configuração, `.env`, SQLite, logs ou diagnostics; JSON OAuth fora do repositório e nunca
copiado para o bundle. Sem mudança em `app/*`, `start_jarvis.py` ou `runtime_manager.py`.

**Evidência (2026-10-02, Python 3.9.6, só pastas temporárias e HOME falso):**
`TestConfigLocalG01A`, 16 testes OK (caminho padrão/override/`off`; ausente, válido e
precedência sem mutar `os.environ`; chave desconhecida recusa tudo; nome e valor de segredo;
valores inválidos e limites; estrutura; permissões, symlink, dono, pasta e FIFO; diagnóstico
só com estado e nomes; CLI `set`/`unset`/`remove`/`status` sem valores; recusa de arquivo
recusado e modo `off`; `importar-env` tudo ou nada; `servir` entrega o ambiente efetivo;
`criar_servidor` sem parâmetro ignora a configuração e `/diagnostics` traz só o estado; CLI do
OAuth lê a configuração sem `export`; suíte desliga uma configuração plantada; módulo só com
stdlib e OAuth só lendo). Classes do briefing, Keychain e OAuth: 144 testes OK. Mutation
testing com a trava de rede: 30 bugs injetados, 30 detectados (chave desconhecida filtrada;
nome ou valor de segredo aceito; permissão aberta; dono não conferido; symlink seguido; arquivo
vencendo o ambiente; env vazia ignorada; `os.environ` mutado; `off` ignorado; diagnóstico com
valores; `status` com valor; arquivo 0644; escrita não atômica; `importar-env` parcial; `set`
sem validar; edição de arquivo recusado; latitude sem faixa; versão não conferida; chave
duplicada; arquivo recusado aplicando valores; `servir` sem o ambiente efetivo; `criar_servidor`
lendo a configuração; `/diagnostics` sem o bloco; CLI do OAuth ignorando a configuração; suíte
sem `off`; limite de itens sem teto; caminho dentro do repositório; caminho relativo; CLI
ecoando chave desconhecida). Uma mutação sobreviveu na primeira rodada (caminho relativo: o teste
rodava com o diretório atual no repositório) e o teste foi reforçado. O mutante "FIFO sem
`O_NONBLOCK`" não foi rodado (travaria a rodada até o timeout). Suíte oficial offline (trava de
rede): 266 classes, 2.316 testes, OK (2 skipped), ≈ 207 s; `compileall`, `pip check` e
`git diff --check` limpos. O `config.json` real não existe e não foi criado.

**QA operacional (G0.1B e G0.1C, autorizado, 2026-10-02/03):**
- `config_local` aprovado em três níveis: suíte oficial (266 classes, 2.316 testes), mutation
  testing (30/30) e QA real abaixo.
- Clientes OAuth estabilizados: os dois JSON saíram de `~/Downloads` (sem cópia remanescente)
  para `~/Library/Application Support/Jarvis/oauth/` (pasta 0700) como `calendar_client.json` e
  `gmail_client.json` (0600). O validador do OAuth aceitou os dois, o isolamento Gmail × agenda
  passou e os clientes seguem distintos; nenhum conteúdo foi impresso.
- `config.json` real criado só pela CLI (`set` das 6 chaves), 0600, estado `present`; `status`
  sem valores; nenhum token, client secret ou client id no arquivo; zero tentativa de rede.
- G0.1C, análise somente leitura (`mode=ro&immutable=1`): os dois bancos íntegros (`quick_check`
  ok, 0 violações de FK) e com históricos disjuntos — o banco do App (v7) só tinha dados de
  07–20/08; o do Terminal (v10), o estado recente. Decisão humana: opção B.
- Cutover: o Runtime e o Dashboard antigos do repositório (processos órfãos) foram encerrados com
  `TERM`, sem escrita no banco. O banco do Terminal v10 (1.728.512 bytes, sha256 `582adcb5…`) foi
  copiado para um temporário no mesmo diretório, conferido (tamanho e sha256 iguais) e promovido
  por rename atômico a `~/Library/Application Support/Jarvis/jarvis_operational.db`. Sem
  migration e sem merge; o banco do repositório ficou intacto.
- Backup preservado: o banco antigo do App (v7) está intacto em
  `Application Support/Jarvis/backups/jarvis_operational_v7_pre_g01_20261003T133113.db` (245.760
  bytes, sha256 `e0656857…`, pasta 0700), recuperável e nunca apagado.
- Rebuild e reinstalação PASS: `app/build.py ship` (preflight, 980 testes, build, validação,
  instalação e smoke). O bundle instalado traz briefing, Google OAuth, Keychain, Brain Gateway,
  `config_local` e Runtime idênticos ao working tree. O `.bak` anterior foi renomeado de lado em
  vez de apagado.
- QA pelo Finder PASS: Jarvis.app aberto pelo LaunchServices, sem nenhuma das 6 variáveis no
  ambiente do Runtime. O `/diagnostics` mostrou `config_local` `present`/`default`, as 6 chaves
  vindas do arquivo e nenhuma sobrescrita pelo ambiente; agenda, e-mails, clima, notícias e
  pendências configurados (só `mkb` segue `no_structured_source`); banco em Application Support,
  schema v10. Nenhum valor, caminho, coordenada, client id ou token no `/diagnostics` nem nos logs
  do app. Zero conexão externa durante o QA (só `127.0.0.1`). Refresh tokens da agenda e do Gmail
  presentes no Keychain (leitura local). Nenhum briefing executado e nenhuma migration: o banco
  ficou idêntico byte a byte após o start.

**Regra temporária do Product Utility Gate (7 dias):**

```
runtime oficial = Jarvis.app
banco oficial = ~/Library/Application Support/Jarvis/jarvis_operational.db
não iniciar runtime pelo repositório durante os 7 dias
```

O banco do repositório (`data/jarvis_operational.db`) fica preservado e passa a divergir do banco
oficial; `JARVIS_DB_PATH` não entra na allowlist. A unificação dos dois caminhos é decisão
posterior ao gate.

**Riscos:** P0 — nenhum aberto: a leitura da configuração real pela suíte está bloqueada
(`off` + carga só em `servir`/`google_oauth.main`) e coberta por teste e mutação. P1 — HTTPS a
partir do Python empacotado ainda não foi exercitado (o primeiro briefing real pelo app será o
primeiro teste); refresh tokens em "Testing" vencem por volta de 09/10, dentro da janela do gate
(G0.2); o defeito do `--headless stop` segue aberto (G0.3; os processos órfãos encerrados no
cutover são evidência dele); protocolo de execuções úteis pendente (G0.4); o banco do repositório
diverge do oficial a partir do cutover. P2 — mudança de configuração só vale após reiniciar o
Jarvis; o banco oficial ficou 0644 e a pasta `Application Support/Jarvis` 0755 (o pai 0700
protege; endurecer é decisão separada); `/Applications` mantém dois bundles antigos
(`Jarvis.app.bak` e `Jarvis.app.bak-20260817T0824`); o app ainda se declara 9.7.0; o pipeline de
build não força `JARVIS_CONFIG_FILE=off` sozinho (o QA rodou com ela); `importar-env` usa valores
do shell sem confirmação interativa; o mutante de FIFO não foi exercitado.

## JARVIS-DEC-061 — G0.2: política OAuth do Product Utility Gate

**Status:** Aceita — G0.2 concluído (decisão humana de 2026-10-03, após inspeção somente leitura);
base `main @ 892b94e`; somente documentação, sem código. Nenhuma reconexão, navegador, chamada às
APIs Google ou mudança no Google Cloud Console nesta etapa.

**Política Google:**
- Os projetos "Jarvis Local" (agenda) e "Jarvis Local Gmail" permanecem em **Testing**; nenhuma
  mudança para Production está autorizada, e qualquer mudança futura é decisão humana separada.
- Scopes inalterados: `calendar.events.owned.readonly` e `gmail.metadata`.
- Projetos, clientes OAuth e tokens continuam separados por integração (DEC-057, DEC-058,
  DEC-060).

**Comportamento aceito (já implementado, confirmado na inspeção do código e nos testes):**
- refresh token válido → renovação normal, access token só em memória;
- token expirado (refresh token de 7 dias em "Testing"), revogado ou `invalid_grant` →
  `unavailable/auth_required` ("Autorização necessária: reconecte a fonte.");
- sem retry (no máximo 1 renovação por execução manual; não há scheduler);
- sem abertura automática de navegador (só o `conectar` da CLI abre, e o Runtime nunca o chama);
- sem apagar token automaticamente (a renovação nunca grava nem apaga o Keychain);
- sem ampliação de scope (scope fixo por integração; scope concedido diferente →
  `auth_required`);
- reconexão exclusivamente manual: `python3 -m core.google_oauth --calendar conectar` e
  `python3 -m core.google_oauth --gmail conectar` (a CLI lê o `config.json`, sem `export`; o
  Jarvis.app usa o novo token na próxima renovação);
- agenda e Gmail falham de forma independente, e uma fonte não derruba o briefing inteiro
  (fontes isoladas e com prazo próprio no engine; resultado `partial`).

**Sequência até o gate:**

```
G0.3 e G0.4 primeiro
↓
imediatamente antes do Dia 1:
reconectar Calendar
reconectar Gmail
↓
primeiro Morning Briefing real inicia a janela do Product Utility Gate
```

Os tokens atuais (emitidos em 2026-10-02, segundo os metadados do Keychain) vencem por volta de
2026-10-09 à noite; reconectando logo antes do primeiro briefing do Dia 1, o vencimento cai por
volta do mesmo horário do Dia 8, cobrindo os 7 dias.

**Durante o gate:**
- reconexão manual conta como fricção observável;
- `auth_required` é classificado separadamente de erro técnico da fonte (`error/*` e
  `unavailable/source_unavailable`);
- nenhuma mudança para Production e nenhuma mudança de scope;
- se, após reconectar, a seção permanecer em `auth_required`, usar "Reiniciar Jarvis" no menu bar.

**Backlog (P2, nada implementado agora):**
- O1 — o `status` da CLI diz "conectado" pela presença do token, não pela validade; mostrar
  "token presente" e, opcionalmente, a data do item no Keychain com o vencimento estimado em
  "Testing" (sem rede e sem segredo);
- O2 — teste explícito de agenda em `auth_required` com Gmail `ok` no mesmo briefing de produção
  (e o inverso); hoje o isolamento é coberto de forma genérica pelo engine;
- O3 — `invalid_client` e API desligada (`accessNotConfigured`) também viram `auth_required`,
  cuja mensagem sugere reconectar, o que não resolve nesses casos;
- O4 — após uma revogação no Google, o access token em memória (até ~59 min) continua sendo
  usado até expirar, mesmo depois de reconectar (mitigação operacional: "Reiniciar Jarvis").

**Diagnóstico disponível:** `configured` e `not_configured` (com motivo) no `/diagnostics`;
"token presente" só no `status` da CLI; `auth_required` e erros técnicos por seção em
`last_section_details` depois de uma execução. Nada expõe token, client id, e-mail ou conteúdo.

**Exceção operacional (decisão humana, 2026-10-03):** o Product Utility Gate começou em
**03/10/2026 = Dia 1/7**, aproveitando as duas execuções manuais reais do Morning Briefing feitas
pelo usuário nesse dia (13:44 e 14:40, durante o QA do G0.3B), ANTES da reconexão prevista acima
e antes do G0.4. Isso não altera scopes nem o status "Testing" dos projetos. Calendar e Gmail
devem ser reconectados manualmente (`--calendar conectar` e `--gmail conectar`) antes da próxima
execução contabilizada, e essa reconexão é registrada como fricção do gate. Nenhuma das duas
execuções do Dia 1 conta automaticamente como "execução útil": a contagem depende da avaliação
subjetiva do usuário, registrada pelo protocolo do G0.4.

## JARVIS-DEC-062 — G0.3: lifecycle confiável do RuntimeManager

**Status:** Aceita — G0.3 concluído (G0.3A código e testes; G0.3B rebuild, reinstalação e QA
real PASS em 2026-10-03, ver "QA real" abaixo); base `main @ 0600bf5`; checkpoint de código
pendente do commit humano. O menu bar do Jarvis.app permanece o controle oficial do lifecycle.

**Causa raiz (investigação somente leitura + reprodução isolada em portas alternativas):**
1. PIDs só em memória: `--headless stop` cria um `RuntimeManager()` novo e `encerrar()` só
   percorria `self._procs`, vazio num processo novo; o `manager.json` era gravado e nunca lido.
2. `stop` destruía a evidência: sempre apagava o `manager.json` e o lock, mesmo sem encerrar nada
   (inclusive o lock de outro manager).
3. Serviços destacados (`start_new_session=True`): quando o processo que iniciou termina
   (`--headless start` sai logo após o health; o app crasha), o `launchd` adota os filhos.
4. Porta como "posse": um Jarvis respondendo na porta virava `spawned=False` ("conecta") e era
   preservado para sempre; no app, `abrir()` só conectava, e Parar/Sair/Reiniciar não alcançavam
   os processos — Reiniciar ainda respondia "reiniciado" sem reiniciar.
5. `stop` sempre saía com 0; estado relativo ao cwd; marcador por substring
   (`core.runtime` casava com `core.runtime_manager`); KILL sem reconferir identidade.
Reprodução: processo A sobe e sai → processo B `stop` → `{"encerrados": []}`, saída 0,
processos vivos (`ppid=1`) e registro apagado; app X sobe e "crasha" → app Y conecta, Parar não
faz nada e Reiniciar diz "reiniciado" com os mesmos PIDs. O registro de 02/10 08:27 no
repositório (PIDs 16723/16724) é a evidência do incidente real encerrado no G0.1. Achado extra:
o harness de testes 9.5 chamava `os.kill` REAL com PIDs falsos (4000+), com TERM e KILL.

**Decisão:**
- Dois domínios de lifecycle separados — APP:
  `~/Library/Application Support/Jarvis/runtime_manager/`; DEV/TERMINAL:
  `<repo>/data/runtime_manager/`, absoluto e ancorado na raiz do repositório (nunca no cwd). Um
  manager novo recupera e controla o que foi registrado no MESMO domínio; um domínio não ganha
  autoridade sobre outro só porque o processo responde nas portas 8765/3000.
- Posse nunca é inferida pela porta: um Jarvis saudável sem registro válido no domínio é
  `foreign_instance` (não inicia outro, não assume, não encerra, não reinicia); porta ocupada por
  processo que não é Jarvis → erro claro, nunca mata.
- Registro persistente de posse: o `manager.json` (schema 2, escrita atômica) guarda, por
  serviço iniciado, só metadados operacionais — serviço, PID, porta, módulo, executável, argv
  observados, hora de início do processo, `spawned`/`owned`. Nenhum dado pessoal.
- Identidade forte antes de qualquer sinal: PID + hora de início + executável + argv exatos +
  módulo exato (`-m core.runtime`, por token; `core.runtime_manager` não passa) + porta. A
  identidade é capturada depois que o executável estabiliza (o Python framework do macOS faz
  re-exec logo após o spawn) e reconfirmada após o health.
- Reconciliação ao iniciar, parar e reiniciar: processo vivo com identidade igual → `owned`; PID
  morto → entrada velha removida, nunca sinalizada; PID vivo com identidade diferente → PID
  reutilizado, invalidado e nunca sinalizado. Zumbi conta como encerrado.
- Encerrar: identidade → TERM → espera limitada → identidade reconfirmada → KILL só do mesmo
  PID. `stop` idempotente (`already_stopped`, saída 0); `foreign_instance` sai com 3; falha com
  1. Registro e lock de processo vivo não encerrado são preservados; lock de outro manager vivo
  (PID + hora de início) é preservado; lock velho é removido.
- Restart só é `restarted` com posse válida, instância anterior encerrada, nova iniciada, health
  ok e PIDs realmente novos; sem posse → `foreign_instance`; nada no ar → `started`.
- AppController: `abrir()` reconcilia a posse pelo registro do domínio do app antes de decidir
  "conectado"; depois de um crash, Parar/Reiniciar/Sair voltam a funcionar; processo sem
  registro válido não é adotado (o menu bar avisa "Instância não pertencente").
- Envio de sinal injetável: os testes nunca sinalizam processo real que não seja sintético.
- `killpg` (grupos de processos) fica deferido.

**Regra durante o Product Utility Gate:** runtime oficial = Jarvis.app; parar, reiniciar e sair
só pelo menu bar do app; não usar `start_jarvis.py` (start/stop/janela) nem
`python -m core.runtime` durante os 7 dias — o `stop` do Terminal não controla o app (domínios
separados; ele responde `foreign_instance`). As portas 8765/3000 impedem um segundo runtime
nelas; continua proibido rodar em portas alternativas contra o banco do repositório (DEC-060).

**Evidência (2026-10-03, Python 3.9.6):** `TestRuntimeManagerLifecycleG03A`, 25 testes OK com
processos, portas, sinais e diretório sintéticos (start→stop; stop duas vezes; manager novo
encerrando o que o anterior iniciou; runtime vivo/dashboard morto e o inverso; PID morto; PID
reutilizado; argv, executável e porta diferentes; `core.runtime_manager`; porta ocupada por
não-Jarvis; `foreign_instance`; TERM; TERM ignorado → KILL só do mesmo PID; identidade que muda
antes do KILL; posse reconhecida no start; restart com PIDs novos e restart sem sucesso; crash e
reabertura do caminho do app; lock vivo preservado e lock velho removido; estado independente do
cwd; nenhum acesso a banco/config/OAuth; códigos de saída da CLI).
`TestRuntimeManagerProcessosReaisG03A`, 4 testes OK com processos sintéticos REAIS (servidor
HTTP mínimo em portas livres aleatórias), `ps` e sinais reais: processo CLI inicia e sai → manager
novo encerra; TERM ignorado → KILL real; crash e reabertura real do AppController com Reiniciar
(PIDs novos) e Parar. Classes 9.5–9.7 (146 testes) migradas ao novo contrato e OK. Mutation
testing: 24 bugs injetados, 24 detectados (módulo por substring; sem hora de início, executável,
argv exato ou porta; KILL sem reconferir; stop sem carregar o registro; Jarvis sem posse adotado;
sinal sem checar identidade; lock sempre removido ou sem hora de início; restart sem checar PIDs
novos ou seguindo com foreign; `abrir()` sem reconciliar; Reiniciar do app sempre sucesso;
estado relativo ao cwd; identidade nunca capturada; zumbi como vivo; falha apagando o registro;
`_tem_par` por substring; iniciar sem reconciliar; CLI foreign com 0; stop vazio como `stopped`;
entrada inválida virando `owned`). Dois sobreviveram na primeira rodada (argv exato e adoção de
PID reutilizado no start) e ganharam testes. Suíte oficial offline (trava de rede): 268 classes,
2.345 testes, OK (2 skipped), ≈ 212 s; `compileall`, `pip check` e `git diff --check` limpos. A
sessão oficial do Jarvis.app (PIDs 37010/37022/37023) não foi tocada; nenhuma porta 8765/3000,
banco, configuração ou OAuth foi usado nos testes.

**QA real (G0.3B, autorizado, 2026-10-03)** — ações de menu bar clicadas pelo usuário (a
ferramenta de automação não alcança menus de status), verificação por processos, portas,
registro e log:
- Sair da sessão antiga PASS: pelo "Sair" do menu bar, GUI, Runtime e Dashboard encerraram,
  portas 8765/3000 livres, sem órfãos.
- Rebuild/reinstall PASS: `app/build.py ship` (preflight, 980 testes, build, validação,
  instalação, smoke) com `JARVIS_CONFIG_FILE=off`; o bundle traz `runtime_manager`, `launcher`,
  `menubar` e os demais módulos idênticos ao working tree; rollback imediato preservado em
  `/Applications/Jarvis.app.bak` (build do G0.1).
- Lifecycle schema 2 PASS: primeiro start pelo LaunchServices, sem `export`; `config_local`
  válido; banco oficial em Application Support (v10); `manager.json` do domínio APP em schema 2,
  só com metadados operacionais permitidos, e identidade (início, executável, argv, módulo,
  porta) idêntica à dos processos reais.
- Restart real PASS: runtime 51385 → 52606, dashboard 51396 → 52615, health 200, registro
  atualizado; o log grava o startup de reinício só quando o reinício é confirmado.
- Crash/reopen + recuperação de posse PASS: TERM só na GUI (Runtime e Dashboard sobreviveram com
  `ppid=1`, registro mantido); a GUI nova reconheceu os dois como `owned`, sem duplicatas e sem
  `foreign_instance`; o novo Reiniciar encerrou os processos recuperados (52606/52615) e criou
  54417/54424 com health 200 — o defeito original do AppController está corrigido.
- APP × TERMINAL PASS: com o app saudável, `start_jarvis.py --headless start|stop|restart` →
  `foreign_instance`, exit 3 (nenhum runtime iniciado pelo repositório); `status` → exit 0, só
  observa; PIDs e hora de início do app idênticos, registro e lock do APP inalterados, nenhuma
  posse copiada para o domínio DEV (o registro velho de 02/10 foi limpo como entrada morta).
- Stop idempotente PASS: Parar encerrou Runtime e Dashboard e reconciliou o registro; o segundo
  Parar não deu erro (domínio em `already_stopped`); o Reiniciar seguinte religou como `started`,
  sem anunciar "reiniciado".
- Nenhum processo externo sinalizado; schema do banco inalterado (v10), sem migration; config,
  banco do repositório e working tree idênticos; refresh tokens do Calendar e do Gmail presentes
  e não regravados.
- Briefing durante o QA: o usuário acionou manualmente o Morning Briefing às 14:40 (e às 13:44,
  na sessão anterior) pelo botão do dashboard; as conexões externas observadas pelo monitor vieram
  dessa ação manual, não de disparo automático nem do lifecycle.

**Riscos:** P0 — nenhum aberto (antes do G0.3A, o harness 9.5 enviava TERM/KILL reais a PIDs
falsos; agora o sinal é injetável e os testes só tocam processos sintéticos). P2 — `killpg`
deferido (netos de runtime/dashboard não são cobertos); a identidade usa a hora de início com
resolução de segundo (colisão exigiria o mesmo PID reutilizado no mesmo segundo, com o mesmo
executável e argv); mudar `JARVIS_RUNTIME_PORT` entre execuções invalida a posse registrada; o
menu bar não mostra o status do "Parar"; o dashboard abre a cada start, deixando o "Gerar
briefing" a um clique; o pipeline de build não força `JARVIS_CONFIG_FILE=off` sozinho; menus de
status não são automatizáveis pela ferramenta de QA (exigem clique humano).

## JARVIS-DEC-063 — G0.4: protocolo do Product Utility Gate

**Status:** Aceita — G0.4 concluído (2026-10-03); base `main @ 13fa51f`; somente documentação,
sem código e sem telemetria nova. O Product Utility Gate segue em andamento: Dia 1/7 =
03/10/2026 (exceção da DEC-061).

**Problema:** o gate começou antes de existir um protocolo de registro (DEC-061); as duas
execuções do Dia 1 precisavam ser registradas sem expor conteúdo e sem que a utilidade fosse
decidida por inferência.

**Inspeção da observabilidade (somente leitura):** cada `POST /briefing/run` já grava o evento
`briefing_run` em `operational_events` com `BriefingResult.to_diagnostics()` (DEC-053): horário
de início e fim, duração total e por seção, `overall`, `degraded_sections`, estado, `error_code`,
origem, `partial` e `truncated` por seção, `cloud_used` e `model_calls` — sem título, detalhe ou
referência de item. Isso cobre timestamp, duração, status de cada seção, `error_code`, partial,
falhas de fonte e o evento operacional. "Manual/agendada" sai por construção: o único gatilho é o
endpoint manual e não existe scheduler. Reconexão OAuth e as respostas subjetivas não têm (nem
devem ter) evento: são relato humano. Conclusão: observabilidade suficiente; nenhuma evidência
técnica indispensável falta.

**Decisão:**
- Protocolo e registro em [`PRODUCT_UTILITY_GATE_SPRINT2.md`](PRODUCT_UTILITY_GATE_SPRINT2.md),
  versionado e só com metadados do gate: nunca assunto/remetente de e-mail, evento de agenda,
  notícia, MKB, mensagem, prompt, texto do briefing, contagem de itens ou dado pessoal.
- Por execução contabilizada (Morning Briefing real acionado pelo usuário no Jarvis.app oficial,
  com evento no banco oficial): data/hora, duração, manual/agendada, status das seções, partial,
  falhas/`error_code`; avaliação humana (útil? correção substancial necessária? reduziu
  tempo/passos/carga mental? usaria novamente amanhã?); fricções (`auth_required`, reconexão,
  `timeout`, erro, outra); privacidade/custo (mutação externa inesperada? dado enviado fora do
  necessário? custo/comportamento cloud inesperado?).
- Execução útil = o usuário relata benefício concreto no dia **e** não houve correção
  substancial que invalide o resultado. Falha isolada de uma seção não torna o briefing inútil
  automaticamente; utilidade nunca é inferida dos metadados.
- `partial` causado só por `mkb` `not_configured` é estrutural enquanto a MKB "relevante hoje"
  estiver deferida e não conta como falha de fonte.
- Gate final com os critérios canônicos, sem thresholds adicionais: sete dias de uso real; pelo
  menos 5 execuções úteis em 7 dias (ou justificativa equivalente); qualidade aceita sem correção
  substancial na maioria dos usos; redução observável de tempo, passos ou carga mental; custo e
  privacidade dentro dos limites; reversibilidade, fallback e revogação evidenciados. PASS/FAIL é
  decisão humana no G2.

**Dia 1 (03/10/2026):** eventos `#347` (13:44:30, 5.144 ms) e `#348` (14:40:45, 5.539 ms)
detectados no banco oficial; nos dois, agenda `empty`, e-mails, clima, notícias e pendências
`ok`, `mkb` `unavailable/not_configured`, `overall` `partial` só pela MKB, nenhuma falha de fonte,
`cloud_used=false`, `model_calls=0`. Só os dados técnicos foram preenchidos automaticamente; a
avaliação humana veio depois, do usuário (2026-10-03): `#347` = teste técnico/exploratório, não
contabilizada; `#348` = útil (sem correção substancial, reduziu tempo/passos/carga mental,
usaria de novo, sem outra fricção). Placar: Dia 1/7 — 2 execuções reais — 1 execução útil —
progresso 1/5.

**Alternativas rejeitadas:** tabela ou evento novo de avaliação no banco (duplica o evento
existente e cria superfície de dado pessoal); campo de gatilho no evento (sem scheduler, toda
execução é manual — entra com o gate da Sprint 5B [inferência sem decisão; ver "Reconciliação"
abaixo]); planilha ou DOCX fora do repositório (perde versionamento e revisão); marcar utilidade
pela completude técnica do briefing.

**Evidência (2026-10-03):** leitura do banco oficial só com `mode=ro`/`-readonly`, extraindo
apenas campos técnicos (sem contagem de itens nem conteúdo); tamanho e mtime do banco iguais antes
e depois; nenhum runtime iniciado, nenhuma rede, nenhum acesso a OAuth ou Keychain.

**Riscos:** P1 — Calendar e Gmail ainda não reconectados (exceção da DEC-061); sem reconexão, os
refresh tokens emitidos em 02/10 vencem por volta de 09/10 à noite, no Dia 7. P1 — e-mails em
2.788 e 3.170 ms dos 5 s por fonte (risco já acompanhado; as fontes rodam em sequência e a
duração total ≈ soma das seções). P2 — o `/diagnostics` guarda só a última execução, em RAM; o
registro depende do evento no banco. P2 — o evento não distingue o botão do dashboard de uma
chamada direta ao endpoint; durante o gate, só execução acionada pelo usuário é contabilizada.
P2 — a avaliação subjetiva depende de registro no mesmo dia; o arquivo é editado à mão e precisa
ser revisado contra conteúdo pessoal antes de cada commit.

**Reconciliação (DEC-064, 2026-10-03):** a afirmação acima de que o gatilho/agendamento "entra
com o gate da Sprint 5B" (também na linha "manual/agendada" do
`PRODUCT_UTILITY_GATE_SPRINT2.md`, commit `ce60bdc`) era inferência sem decisão humana: o v2.1
não tratava o modo agendado. O texto original fica preservado; a decisão que formaliza o
deferimento para a 5B é a DEC-064, que também acrescenta ao gate final o princípio de latência e
custo aceitáveis durante uso real.

## JARVIS-DEC-064 — Fronteira do Morning Briefing agendado

**Status:** Aceita — decisão humana de 2026-10-03, após análise somente leitura; base
`main @ ce60bdc`; somente documentação, sem código, sem rebuild e sem nova execução do briefing.
Sprint 2 segue ativa; Product Utility Gate em Dia 1/7; G0.1–G0.4 ✅.

**Omissão encontrada (v2.0 → v2.1):**
- O DOCX v2.0 (30/09/2026, snapshot histórico pela DEC-059) põe no escopo da Sprint 2 "Modo
  manual e agendado, ambos sem mutações" e, nos critérios de saída, "o briefing termina dentro do
  limite de latência e custo definido".
- O v2.1 (DEC-059) não manteve nem deferiu nenhum dos dois: não aparecem em entregue, critério de
  conclusão, deferidos ou backlog. Outros itens do mesmo escopo v2.0 receberam decisão explícita
  (síntese pelo Brain → gates futuros; MKB "relevante hoje" → deferida).
- As DEC-052 a DEC-058 põem "scheduler"/"execução automática" em cada lista "Fora da Sprint
  2.x" — fora da sub-sprint, nunca da Sprint 2 e nunca atribuído a outra sprint; as DEC-060 a
  DEC-062 só constatam que não há scheduler.
- A DEC-063 e o `PRODUCT_UTILITY_GATE_SPRINT2.md` afirmaram que o agendamento "entra com o gate
  da Sprint 5B": inferência sem decisão, reconciliada por esta DEC com o histórico preservado.
- O silêncio do v2.1 não é tratado como remoção.

**Estado verificado (somente leitura):** o único gatilho é `POST /briefing/run` (botão do
dashboard); o Runtime não tem scheduler nem thread de fundo; o LaunchAgent existente só tem
`RunAtLoad` ("Iniciar com o Mac"); o n8n do repositório só tem gatilho manual. O resultado do
briefing existe só na resposta ao chamador e o card do dashboard é efêmero (DEC-053): uma execução
agendada hoje geraria só o evento `briefing_run`, sem canal de entrega que não exija guardar
conteúdo (5A) ou notificar (5B).

**Decisão:**
- **Modo agendado deferido formalmente para a Sprint 5B.** Nenhum scheduler na Sprint 2, que
  continua validando o Morning Briefing manual e read-only.
- **Motivos:** o v2.1 não manteve o item; a DEC-059 não o removeu nem deferiu; o v2.0 já põe na
  Sprint 5 "triggers por horário, evento e condição explícita" e a proatividade "limitada
  inicialmente ao briefing e lembretes read only"; hoje uma execução agendada não tem entrega útil
  sem antecipar decisões da 5A/5B; mudar o comportamento durante o Product Utility Gate
  contaminaria a janela iniciada em 03/10.
- **Fronteira Sprint 2 × Sprint 5B:**
  - Sprint 2 — Morning Briefing sob demanda, acionado pelo usuário, read-only, sem gatilho
    automático.
  - Sprint 5B — scheduler governado (triggers por horário, evento e condição; quiet hours,
    cooldown, deduplicação, relevância, prioridade e orçamento de notificações), com o briefing
    agendado como primeiro caso candidato, sujeito à reavaliação do G2.
  - Esta DEC não antecipa notificações, persistência de conteúdo, triggers inteligentes nem
    Always-On; cada um segue com o próprio gate (5A, 5B, Sprint 8).
  - Execução com o Jarvis.app fechado continua fora deste escopo (Always-On, Sprint 8).
  - Referência para a reavaliação, não autorizada: a menor forma analisada é um único horário
    diário escolhido pelo usuário, só para o briefing, desligado por padrão, só com o app aberto e
    o Mac acordado, sem recuperar execução perdida e sem notificação; a entrega do resultado exige
    decisão de privacidade própria.
- **Cláusula de reavaliação no G2:** se uma das principais fricções observadas for ter de lembrar
  de executar manualmente o briefing, reavaliar a ordem do briefing agendado antes de avançar. É
  reavaliação, não autorização automática para implementar; sem essa fricção de forma relevante,
  o agendamento permanece na 5B. A evidência vem do campo "fricções: outra" do protocolo
  (DEC-063), sem campo novo.
- **Latência e custo:** o critério v2.0 é preservado como princípio da Sprint 2 e do Product
  Utility Gate — latência e custo precisam permanecer aceitáveis durante uso real — sem threshold
  novo. Não existe limite canônico de latência total aceitável; os limites vigentes são técnicos:
  prazo de 5 s por fonte, que vira `timeout` (DEC-052), e proxy do dashboard de 45 s (DEC-053).
  Para custo: cloud só por opt-in com orçamento padrão 0 (roadmap v2.1; DEC-047), e o briefing não
  chama modelo. O G2 avalia com a observabilidade existente: duração total e por seção, falhas e
  `timeout`, `cloud_used`, `model_calls` e as fricções registradas nos sete dias.
- **Reconciliação da inferência:** a DEC-063 e o `PRODUCT_UTILITY_GATE_SPRINT2.md` ganham nota de
  que a atribuição à 5B era inferência; o texto original fica registrado e esta DEC passa a ser a
  fonte.

**Mantido:** Sprint 2 ativa; Product Utility Gate em Dia 1/7 (1 execução útil, progresso 1/5);
G0.1–G0.4 ✅; regras do gate (Jarvis.app e banco oficiais, nenhum runtime pelo repositório,
lifecycle pelo menu bar — DEC-060 a DEC-062).

**Consequências:** o `ROADMAP_CANONICO.md` registra na Sprint 2 o modo agendado deferido e o
princípio de latência e custo, na 5B o briefing agendado como primeiro caso candidato e, no G2, a
cláusula de reavaliação. Nenhum código, rebuild, reinstalação ou execução do briefing nesta etapa.

**Alternativas rejeitadas:** implementar durante o gate (o roadmap só permite design/documentação
da UX Bridge em paralelo ao G1, e trocar o build no meio da janela mistura duas versões e muda o
padrão de uso); implementar depois do G2 ainda na Sprint 2 (exigiria validar o agendado à parte,
atrasaria a UX Bridge e anteciparia a decisão de entrega da 5A/5B); `launchd
StartCalendarInterval` como atalho (recupera execução perdida ao acordar o Mac e exigiria abrir o
app inteiro ou um caminho HTTP sem o anti-CSRF); tratar o silêncio do v2.1 como remoção; criar
threshold de latência nesta DEC.

**Riscos:** P2 — sem agendamento, o uso depende de o usuário lembrar de abrir o briefing; é o que
a cláusula do G2 observa. P2 — a Sprint 5 vem depois das Sprints 3 e 4; sem a fricção no G2, o
briefing agendado fica distante.

## JARVIS-DEC-065 — UX Bridge: especificação canônica e Design Bible

**Status:** Aceita — decisão humana de 2026-10-05, após inspeção somente leitura; base
`main @ b601e14`; somente documentação (G1). Implementação do Dashboard v2 bloqueada até o G2
PASS. Nenhuma mudança em código, Dashboard, Runtime, APIs, Jarvis.app, banco ou build; nenhum
protótipo. Product Utility Gate da Sprint 2 inalterado.

**Contexto:** o roadmap (DEC-059) põe a UX Bridge entre a Sprint 2 e a Sprint 3 como trilha, não
sprint, e permite durante o G1 só design e documentação. Não havia DEC de UX na série nova: a UI
atual vem das sprints legadas 7.1–8, 9.x (dashboard) e 11 (painel Operações).

**Decisão:** dois documentos canônicos —
[`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (inventário, matriz, futuras, navegação, Home,
Integrações, Orb, estados, migração, G3) e [`DESIGN_BIBLE.md`](DESIGN_BIBLE.md) (princípios,
identidade, tokens, componentes, vocabulário, privacidade, acessibilidade). Em resumo:
- **Inventário da UI atual:** Dashboard principal (cabeçalho com `/health`; sidebar Conversas,
  Histórico, Biblioteca, Aprovações; views Conversa com modos e "Gerar briefing", Candidatura e
  Grafo), painel "Operações" (Home, Tasks, Timeline, Aprovações, Memória, Grafo, Fontes, Skills &
  Agentes, Saúde, Privacidade) e menu bar (único controle de lifecycle). Problemas: filas de
  Aprovações, Grafos e "Home" duplicados; briefing como botão do chat com card efêmero;
  `/diagnostics` rico sem tela de Integrações; tokens só no painel Operações.
- **Matriz capabilities × autoridade:** reais hoje — Morning Briefing (manual, read-only, não
  persistido); agenda, Gmail metadata, clima, notícias e pendências só como seções do briefing;
  MKB "Não configurado"; chat; Estudos (`@claude` só opt-in); Candidatura Assistida (gera, não
  envia); Memória (propostas com aprovação, grafo read-only); Integrações só estado; Sistema
  (lifecycle só pelo menu bar); Aprovações. Developer e `code_agent` ficam fora (DEV-ONLY).
- **Violação atual — P1 conhecido:** o botão "Enviar candidatura (requer aprovação)" leva ao Core
  um pedido de envio que, aprovado, só registra a decisão (`execucao: nao_conectada`); o rótulo
  promete um envio inexistente e contraria a proibição de ação "Candidatar". Não é corrigido no
  G1 (mudar o Jarvis.app contaminaria o gate); corrige-se na M1, logo após o G2 PASS.
- **Navegação:** Meu dia, Conversa, Estudos, Carreira, Memória, Integrações, Sistema; "Voz" e
  "Casa" como "Em breve"; rotas por hash; uma só tela de Aprovações e um só Grafo.
- **Home:** "Precisa da sua ação" (só com algo real), "Meu dia" (briefing na ordem canônica, sem
  ranking; antes de gerar, só o horário da última execução), "Continuar" (só dados reais) e rodapé
  de confiança (local, sem cloud, origem por seção).
- **Orb pré-voz:** local ativo, processando, degradado, offline, erro, derivados de sinais reais;
  precedência offline > processando > erro > degradado > local ativo; uma nova ação mostra
  `processando` mesmo após falha anterior; ao terminar, sucesso recalcula e falha vira `erro`;
  nenhum estado de voz.
- **Integrações:** vocabulário Configurado / Não configurado / Autorização necessária /
  Indisponível; nunca "conectado" ou "autorizado"; `auth_required` só com evidência real da
  última execução; nenhum probe de rede novo; reconexão mostrada como comando da CLI.
- **Design Bible e tokens:** regra central; princípios (estado vem do runtime, nenhuma ação fora
  da autoridade, local visível, nenhum recurso externo); só tema escuro; tokens `--jv-*` com
  contraste WCAG medido (texto ≥ 4,5:1, controles ≥ 3:1); amarelo só como marca; rótulos proibidos
  listados.
- **Estados:** loading (sem progresso falso no briefing), empty, degraded (`not_configured` é
  neutro), offline (aponta para o menu bar) e error (mensagem fixa do contrato).
- **Acessibilidade:** WCAG 2.2 AA; teclado completo, foco visível, alvos ≥ 24 px, zoom 200% e
  320 px, nada só por cor ou emoji; reduced-motion sem pulso, transição ou blur animado.
- **Migração M1–M6** (após G2 PASS, cada fase um checkpoint com testes, rebuild e QA real, sem
  API nova no Runtime): M1 verdade da interface (P1 "Enviar candidatura"; "Automático" como
  roteamento); M2 tokens e shell; M3 Meu dia; M4 Integrações e Sistema; M5 Conversa, Estudos,
  Carreira e Memória; M6 Orb, avatar, responsividade e acessibilidade. HTML inline × arquivos
  estáticos é decisão de arquitetura no início da M2.
- **`/legacy`:** o Dashboard atual continua servido em `/legacy` pelo próprio Dashboard como
  rollback funcional até o G3 PASS.
- **G3 (gate humano da UX Bridge):** entrada com G2 PASS e esta DEC; saída com verdade da
  interface, nenhuma autoridade nova, paridade, estados, Orb, acessibilidade, privacidade, QA real
  com rollback e uso real. P0 ou P1 aberto impede PASS.

**Decisões humanas desta etapa (2026-10-05):**
- Projetos fora da G3, nem como "Em breve" (o Project Catalog segue DEV-ONLY e não há capability
  de produto aprovada).
- Job Scout e Career Navigator só dentro de Carreira, como "Em breve", sem ação, indicando a
  dependência da Sprint 5; sem vagas sintéticas, contadores, botões, card na Home ou candidatura
  automática.
- Modo discreto aprovado e ligado por padrão: oculta remetente/assunto de e-mail e detalhes
  sensíveis de agenda; clima e notícias não; preferência só no navegador, sem conteúdo pessoal.
- `/legacy` aprovado até o G3 PASS.
- G3 só com tema escuro; tema claro fora do escopo.
- Uso real na G3: mínimo de 2 dias diferentes e pelo menos 3 sessões reais, cobrindo Home + Morning
  Briefing, Conversa e ao menos uma entre Estudos, Carreira, Memória ou Sistema. Não é outro
  Product Utility Gate: valida UX, navegação, verdade da interface, estados, acessibilidade e
  privacidade.
- "Enviar candidatura" não é corrigido no G1; P1 para a M1.
- Ajustes da proposta: precedência do Orb e vocabulário de Integrações acima.

**Alternativas rejeitadas:** corrigir "Enviar candidatura" durante o G1 (rebuild no meio da
janela do gate); probe de rede para mostrar "conectado" (cria tráfego só para a UI e afirma mais
do que a evidência); mostrar Projetos ou Job Scout como funcionais; tema claro na G3; Dashboard v2
sem rollback durante a migração.

**Riscos:** P1 — "Enviar candidatura" segue visível até a M1 (mitigação: o Core já responde
`execucao: nao_conectada` e nada é enviado). P2 — `auth_required` some da UI após reinício
(estado da última execução fica em RAM); "Configurado" não garante token válido. P2 — a
disponibilidade do modelo local não é observável pela UI web. P2 — os testes atuais do dashboard
fixam IDs e textos e vão mudar a cada fase.

## JARVIS-DEC-066 — Arquitetura do Dashboard v2: assets estáticos empacotados no core

**Status:** Aceita — decisão humana de 2026-10-05 (G1.1), após investigação somente leitura do
repositório e do bundle instalado; base `main @ 71e8f20`; somente documentação. Nenhum código,
asset, rebuild ou mudança no Jarvis.app; o P1 de segurança abaixo não é corrigido no G1. Fecha a
decisão aberta da DEC-065 sobre a arquitetura da M2.

**Diagnóstico:**
- `core/dashboard.py` tem 2.210 linhas (≈ 120 KB); a página são duas strings Python (`INDEX_HTML`
  e `SPRINT11_HTML`, injetada no import), ≈ 98 KB montados — ≈ 77 KB de JS, 15 KB de CSS e 6 KB
  de marcação —, com 22 handlers inline, 25 atributos `style=` e 61 usos de `innerHTML`. O JS
  dentro da string exige escape duplo e não tem destaque nem lint.
- O servidor responde sem `Cache-Control`, CSP, `nosniff` ou proteção contra framing. Nenhum
  recurso externo; todas as chamadas usam caminho absoluto.
- 101 referências a `INDEX_HTML` em 18 classes de teste; 7 testes fazem `GET /`.
- `app/setup_app.py` usa `packages=["core"]`: o py2app copia a árvore inteira, fora de zip, para
  `Contents/Resources/lib/python3.9/core/`, inclusive arquivos que não são Python (os datasets
  `.json`, idênticos ao repositório, e os `skill.json` dos subpacotes). Todas as subpastas de
  `core/` são pacotes; não há evidência de cópia de subpasta sem `__init__.py`. O
  `validar_bundle.py` não checa recursos.

**Comparação:**
- **A — página inline em Python:** empacotamento sem risco, mas manutenção ruim (JS/CSS em string,
  escape duplo, arquivo único passando de 4 mil linhas com a página antiga), sem separação e CSP só
  por hash calculado no import.
- **B — assets estáticos no pacote `core`:** arquivos reais, diffs pequenos, testes de arquivo,
  rota, cabeçalho e regras estáticas; mecanismo de cópia já comprovado; CSP estrita simples;
  exige allowlist, MIME explícito e `no-store`.
- **C — arquivos separados juntados no import numa página inline:** dispensa a rota de assets, mas
  piora a depuração (um script único) e mantém a CSP por hash; ganho pequeno.

**Decisão — opção B:**
- Dashboard v2 em `core/dashboard_assets/` (`__init__.py`, `index.html`, `tokens.css`, `app.css`,
  `app.js`, `api.js`, `orb.js`, `view_*.js`), estrutura inicialmente plana; o `__init__.py` faz da
  pasta um pacote só de dados, garantindo a cópia pelo mecanismo comprovado.
- Sem build frontend: nada de React, Vite, Node, npm, bundler, CDN ou recurso externo; ES modules
  nativos.
- Localização por `Path(__file__)`, como os datasets já existentes; mesmo caminho relativo no
  repositório e no bundle; sem mudança funcional no `setup_app.py`.
- Servidor com allowlist explícita, MIME explícito e comparação exata do caminho; nenhum caminho de
  arquivo montado a partir da URL; sem listagem; o resto → 404.
- Offline-first: tudo local, e a CSP impede recurso externo por engano.
- `/legacy`: a página atual continua servida até o G3 PASS, sem ser reescrita além da M1B.
- Rotas por hash: o servidor só recebe `/`; o hash carrega só o nome da tela.
- Prova no `app/build.py ship`: presença e conteúdo não vazio de cada asset da allowlist no bundle,
  autoverificação com o Python empacotado e SHA-256 repositório × bundle; o smoke do app instalado
  reaproveita as checagens.
- CSP: v2 com CSP estrita, incluindo `frame-ancestors 'none'`; `/legacy` com
  `Content-Security-Policy: frame-ancestors 'none'` e `X-Frame-Options: DENY`, sem `script-src`
  incompatível com os handlers inline legados; as duas com `X-Content-Type-Options: nosniff` e
  `Cache-Control: no-store`.
- Regra DOM/XSS: dados dinâmicos de Gmail, Calendar, chat, memória, uploads ou qualquer fonte
  externa entram preferencialmente por `textContent`, `createElement` e atributos explicitamente
  seguros; `innerHTML` não recebe conteúdo dinâmico externo ou pessoal, nem por concatenação
  manual; se permanecer, só com markup estática e confiável; meta: minimizar ou eliminar
  `innerHTML` dinâmico no v2.
- JXA: teste de lógica pura do `orb.js` via JavaScriptCore/JXA só suplementar, macOS-only e pulado
  se indisponível; nunca requisito da suíte oficial, do build, do G3 ou de CI futura.
- Ajuste da M2: não porta as telas atuais; entrega shell do Dashboard v2, tokens, sidebar e barra
  superior, rotas por hash, Orb básico, itens futuros honestos e link permanente para `/legacy`;
  áreas ainda não migradas dizem "Ainda disponível no Dashboard atual" e apontam para `/legacy`; a
  migração funcional ocorre nas M3–M5.

**P1 de segurança e reorganização das fases:** a inspeção encontrou, no Dashboard (`:3000`), GETs
sem validação de `Host` (inclusive os proxies de dados pessoais — DNS rebinding plausível), `POST
/process`, `/upload` e `/conversations` sem validação de `Host`, `Origin` ou `Content-Type` (CSRF
plausível) e nenhuma proteção contra framing; o `/process` do Runtime (`:8765`) também não valida.
Achado por inspeção, não explorado; registrado como **P1**, não corrigido no G1. As fases passam a
ser: **M1A — Local Web Boundary Security** (primeira etapa de código após o G2 PASS, tratando de
forma coerente o perímetro do Dashboard e do Runtime — GETs, proxies e POSTs); **M1B — verdade da
interface** (P1 "Enviar candidatura", "Automático" como roteamento; era a M1 da DEC-065); **M2 —
fundação do Dashboard v2**; **M3–M6** conforme a spec. O contrato exato da M1A (`Host`, `Origin`,
métodos, `Content-Type`, clientes internos legítimos, framing e regressões de CLI/app) será
definido por investigação própria depois do G2 e não é decidido aqui.

**Atualizados:** [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (seções 2.4, 10, 10.1, 11 e 12),
[`DESIGN_BIBLE.md`](DESIGN_BIBLE.md) (seções 2, 9 e 10) e `ROADMAP_CANONICO.md` (UX Bridge,
sequência, backlog e decisões abertas).

**Alternativas rejeitadas:** página inline (A) e página juntada no import (C), pelos motivos acima;
`SimpleHTTPRequestHandler` (lista diretório, adivinha MIME, abre traversal); `resources` do py2app
(caminho diferente entre repositório e bundle); hash no nome dos arquivos (exigiria build);
qualquer framework ou cadeia de build frontend; corrigir o P1 durante o G1.

**Riscos:** P1 — o perímetro web local segue aberto até a M1A. P2 — asset fora do bundle
(mitigado por pacote com `__init__.py`, checagem no `ship` e fallback para `/legacy`); JS antigo
em cache (mitigado por `no-store`); lógica JS sem executor de testes oficial (JS fino, funções
puras, JXA suplementar, QA real); duas páginas convivendo até o G3 PASS; subpasta de assets no
futuro exige `__init__.py` e a mesma checagem.

## JARVIS-DEC-067 — Chat Attachments v1 local-only

**Status:** Aceita — decisão humana de 2026-10-05 (G1.2), após investigação somente leitura; base
`main @ f55d428`; somente documentação. Nenhum código, schema, Runtime, Dashboard, rebuild ou
mudança no Jarvis.app. Implementação só depois do G2 PASS, como **M1C** da UX Bridge, sem Sprint
nova. Ajusta a sequência da DEC-066 (M1A ampliada; M1C nova).

**Contexto:** no uso real do Dashboard durante o G1 apareceu uma lacuna de produto: a Conversa não
tem como anexar arquivo. A investigação mostrou que o Jarvis já responde sobre um arquivo
localmente, mas de forma implícita: o caminho absoluto vai escrito no texto da mensagem e o
`StudySpecialist` o encontra por regex (`_DOC_RE`) — o mesmo padrão da Candidatura Assistida.
Limites desse caminho: só funciona nos modos Estudos e Documentos (no Automático, "resuma
<arquivo>.pdf" cai no módulo `document`, que não tem especialista); pergunta livre vira resumo; só
o primeiro caminho da mensagem; só PDF, DOCX, TXT e MD; só os primeiros 8.000 caracteres.
Reaproveitáveis: `DocumentReader` (`texto_paginado`, `doc_meta` com partes usadas e truncamento),
extratores CSV/XLSX da ingestão (sem a persistência), prompts que já aceitam documento, modo
Documentos, Privacy Barrier (`document_excerpt` = `restricted`) e chat renderizado por
`textContent`. Classificação: pequeno contrato no Runtime e no Core, mais UI — não arquitetura
nova, desde que local-only e só com formatos que já têm leitor.

**Decisão:**
- **Ownership:** o attachment pertence a exatamente uma `conversation_id` e dura enquanto a
  conversa existir; não é reutilizado em outra conversa. O Runtime é o dono do registro e do
  arquivo; o Dashboard só faz proxy. O cliente nunca envia nem recebe caminho absoluto.
- **Registro persistido:** `attachment_id`, `conversation_id`, `filename` (sanitizado, só para
  exibição), `media_type`, `size`, `storage_ref` (relativo), `sha256`, `created_at`,
  `processing_state` e `error_code`. O arquivo físico é nomeado pelo `attachment_id`, nunca pelo
  nome original.
- **Upload:** começa ao selecionar o arquivo, com estado visível enviando → pronto ou erro. O
  attachment só participa de uma mensagem quando o usuário aciona Enviar. Remover antes do envio =
  `DELETE` do attachment. Depois de um reload, os attachments pendentes daquela conversa são
  recuperados pelo servidor; nome, conteúdo e caminho nunca vão para `localStorage`.
- **`/process`:** campo aditivo e opcional `attachment_ids[]`. Cada id precisa existir, pertencer
  à mesma conversa e estar `ready`; qualquer falha → `400 anexo_invalido`, sem expor detalhe de
  filesystem.
- **Modos na v1:** com attachment, o Automático é document-aware (lê o documento em vez de cair no
  módulo `document` sem especialista); Estudos e Documentos são permitidos. Pesquisa, Vagas &
  Carreira e Geral não trocam de modo em silêncio: respondem com estado/erro explícito de modo não
  suportado na v1. Anexos não se misturam com o fluxo da Candidatura Assistida: `/upload`,
  `/uploads`, slots e Biblioteca seguem como estão.
- **Perguntas sobre o arquivo:** anexar não implica só resumir. A v1 atende pedidos como
  "resuma", "explique", "o que fala sobre X?", "compare A e B" e "me ajude com esta parte", com as
  primitivas locais existentes.
- **Formatos v1:** PDF, DOCX, TXT, MD, CSV e XLSX. XLSX usa os valores armazenados, sem prometer
  avaliação de fórmulas. Fora: imagens, OCR, áudio e vídeo.
- **Local-only:** attachment é `restricted`; anexar ≠ autorizar cloud. Com qualquer attachment
  presente, Claude/OpenAI não recebem seu conteúdo; `@claude` não contorna isso pelo fato de o
  arquivo ser referenciado por id (o bloqueio não depende de achar caminho no texto); a resposta
  diz explicitamente que o arquivo permaneceu local. Qualquer saída futura de conteúdo de anexo
  para cloud exige DEC própria.
- **Memória:** anexar arquivo ≠ salvar na memória/MKB. Na v1: nenhuma gravação na MKB; nenhuma
  ingestão automática (o fluxo de anexos nunca chama `IngestionEngine.ingerir()`, que grava
  chunks, índice FTS e conceitos no grafo); nenhuma UI "Salvar na MKB". Uma futura capability de
  transformar conteúdo do attachment em memória ou proposta exige ação explícita e decisão
  própria; nunca será consequência automática do upload. "Adicionar às Fontes" fica fora da v1,
  como ação separada futura.
- **Exclusão e conteúdo derivado — requisito de privacidade da M1C:** excluir a conversa remove os
  registros de attachments, remove os arquivos físicos e não deixa conteúdo do attachment
  persistido em outros stores (inclusive `executions`, que hoje sobrevivem à exclusão da
  conversa). Metadados mínimos de auditoria podem permanecer, mas sem filename, caminho, texto
  extraído, conteúdo original ou resposta derivada do attachment. A implementação exata dessa
  limpeza é investigada antes da M1C. As mensagens seguem o lifecycle da conversa. Artefatos
  criados explicitamente pelo usuário, como um plano de estudos, mantêm lifecycle próprio e não
  são apagados automaticamente.
- **Eventos e auditoria:** nunca persistem conteúdo nem filename do attachment.
- **UX da M1C no Dashboard atual:** botão 📎 com nome acessível; seletor de arquivo; chip com
  enviando/pronto/erro; remover; envio com `attachment_ids`; no histórico, só chip informativo;
  sem preview nem download; drag-and-drop não obrigatório na v1. Na M5, essa UX é migrada para o
  Dashboard v2 — não é criada pela primeira vez.

**M1A — dependência obrigatória:** a M1A passa a ser **Local Web + File Boundary Security**. São
P1 e pré-requisito da M1C:
- o perímetro web local já identificado (DEC-066);
- o Estudos hoje aceita caminho local arbitrário citado na mensagem, não só arquivos enviados;
- a ingestão precisa de confinamento de diretório (em produção ninguém define
  `JARVIS_UPLOADS_DIR`, e o `IngestionEngine` do Runtime fica sem allowlist);
- symlink e path traversal;
- tipo por assinatura (MIME/signature), não só por extensão;
- zip bomb em DOCX e XLSX;
- upload em streaming, contando o tamanho real (hoje o `/upload` confia no `Content-Length` e lê o
  corpo inteiro em memória).

O contrato completo da M1A continua decisão pós-G2, por investigação própria.

**Sequência da UX Bridge (ajusta a DEC-066):** M1A — Local Web + File Boundary Security → M1B —
verdade da interface atual → **M1C — Chat Attachments v1** → M2 — fundação do Dashboard v2 →
M3–M6. A M1C entrega a capability funcional também no Dashboard atual; com a M1B, são as únicas
mudanças da página atual antes de ela virar `/legacy`. É a única capability nova da UX Bridge e
vem por decisão própria, como exige a UX_BRIDGE_SPEC para qualquer API nova no Runtime.

**Fica para a implementação da M1C (sem valor exato aqui):** nomes finais das rotas (a
investigação esboçou `POST`, `GET` e `DELETE` em `/conversations/{id}/attachments`); versão do
schema; tamanho máximo; quantidade máxima; lista de `error_code`; política concreta de limpeza;
textos fixos de "modo não suportado na v1" e de "o arquivo permaneceu local". Invariantes que a
implementação não pode quebrar:
- limites obrigatórios e finitos (tamanho e quantidade);
- lista fechada de `error_code`;
- cleanup determinístico de `.part` e órfãos;
- migration reversível;
- ownership sempre por `conversation_id`;
- a API nunca expõe caminho absoluto.

**Atualizados:** [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (cabeçalho, introdução, seções 2.4, 3,
4, 10, 10.2 nova, 11 e 12), [`DESIGN_BIBLE.md`](DESIGN_BIBLE.md) (cabeçalho, seções 2, 5, 6, 7 e
10) e `ROADMAP_CANONICO.md` (estado, mapa, UX Bridge, sequência, backlog e decisões abertas).

**Alternativas rejeitadas:** deixar anexos para a M5 (a lacuna veio do uso real; a capability
chega antes e a M5 só migra a UX); caminho absoluto no texto como contrato (é a origem da leitura
de caminho arbitrário, da colisão de nomes e do caminho no histórico); reaproveitar `/upload` e
os slots da Candidatura (mistura fluxos, e o mesmo nome sobrescreve o arquivo entre conversas);
usar a ingestão como anexo (`ingerir()` transforma o conteúdo em memória buscável); anexo global
reutilizável entre conversas (vira memória e quebra a exclusão por conversa); upload só ao
Enviar (validação e erro tardios); pendentes em `localStorage`; trocar de modo em silêncio; cloud
com consentimento por anexo na v1 (hoje `restricted` nunca sai; mudar exige DEC própria);
imagens ou OCR por conveniência.

**Riscos:** P1 — até a M1A, o Estudos segue lendo qualquer caminho citado e a ingestão segue sem
confinamento (não corrigidos no G1). P2 — arquivos pessoais em repouso, sem cifra, em
`~/Library/Application Support/Jarvis` enquanto a conversa existir (como o banco). Conteúdo
derivado do anexo em `executions` sobreviveria hoje à exclusão da conversa — deixa de ser risco
aceito e vira requisito de privacidade da M1C (acima). P2 — o modelo local lê um recorte limitado
do documento e não calcula sobre planilhas; a resposta precisa mostrar parcial e truncado. P2 — a
página atual recebe mais uma mudança antes de virar `/legacy` (mitigação: escopo fechado acima e
rollback pelo bundle anterior).

## JARVIS-DEC-068 — M1A: Local Web + File Boundary Security

**Status:** Aceita — decisão humana de 2026-10-05 (G1.3), após investigação somente leitura
(leitura de código e chamadas puras aos métodos de checagem; nenhum servidor iniciado, nenhuma
requisição à instância operacional); base `main @ 97eff07`; somente documentação. Implementação
bloqueada até o G2 PASS; a M1A é a primeira implementação logo depois. Fixa, como documento, o
contrato que a DEC-066 e a DEC-067 deixavam para depois do G2.

**Decisão temporária de risco (Product Utility Gate):** os P1 abaixo são reais, mas não há P0 nem
evidência de exploração. Durante o gate: nenhum código da M1A, nenhum rebuild, nenhuma mudança no
candidato em uso; o Jarvis permanece só em loopback (`127.0.0.1`). Risco aceito até o G2 PASS.

**Diagnóstico:**
- **Superfícies:** Dashboard `:3000` (navegador; as 21 chamadas `fetch` da página atual são
  same-origin), Runtime `:8765` (não navegador: proxy do Dashboard, RuntimeManager/menu bar, n8n,
  CLI e testes) e o servidor efêmero de retorno do OAuth (CLI; `state` + PKCE + prazo).
- **P1 — borda web:**
  - Runtime: mutações sem `Host`, `Origin` ou `Content-Type` — `/process`, `/conversations`,
    `/memory/proposals` (inclusive aceitar proposta com `aprovado: true` no corpo),
    `/ingest/sources` (inclusive excluir fonte) e `/developer/workspaces`; PATCH/DELETE de
    conversa sem checagem.
  - Dashboard: `POST /process` e `POST /conversations` sem checagem; nenhum GET (página, proxies
    e `/uploads`) valida `Host`, o que permite leitura por DNS rebinding.
  - Anti-CSRF da Sprint 11 contornável: `Origin` comparado por substring
    (`http://localhost.evil.example` passa — confirmado com os métodos reais) e `Content-Type`
    ausente aceito (corpo Blob sem tipo é requisição simples, sem preflight).
  - O Dashboard é deputado confuso: o proxy reescreve `Host`, remove `Origin` e fixa
    `application/json`, então o Runtime não vê o que o navegador mandou.
  - Clickjacking: nenhuma resposta impede framing.
- **P1 — arquivos:** Estudos, Carreira e Candidatura leem qualquer caminho citado no texto; a
  ingestão do Runtime roda sem allowlist em produção; DOCX lido sem limite de descompressão; o
  Python 3.9.6 do bundle traz expat 2.2.8 (anterior à proteção contra expansão de entidades) e o
  openpyxl roda sem `defusedxml`; o upload não usa stream nem confere o tamanho real.
- **P2:** `Host` vazio e `[::1]` aceitos; `--host` fora de loopback sem autenticação; `aprovado:
  true` declarado pelo próprio cliente; escrita do upload segue symlink; nomes diferentes podem
  sanitizar para o mesmo; caminhos absolutos devolvidos por `/upload` e `/uploads`;
  `conversation_id` livre vindo do cliente; outros usuários do Mac alcançam as portas locais;
  parsers sem isolamento de processo; `/developer/workspaces` ativo no app empacotado.

**Decisão — Local Web Boundary:**
- **Host** (todas as rotas e métodos dos dois servidores, inclusive `/health` e HTML): hostname
  exato `127.0.0.1` ou `localhost`, sem curinga, subdomínio ou ponto final. `[::1]` não entra
  enquanto Dashboard e Runtime forem IPv4-only. Se o `Host` tiver porta, ela corresponde à porta
  real do servidor (lida do socket, não de configuração). `Host` ausente ou vazio é recusado.
- **Origin no Dashboard (superfície de navegador):** igual, após parse, a
  `http://127.0.0.1:<porta>` ou `http://localhost:<porta>` → permitido; ausente → permitido
  (cliente não navegador ou GET same-origin; o rebinding é coberto pelo `Host`); `null` ou externo,
  inclusive outra porta local → 403 em qualquer método. `Referer` não é usado.
- **Runtime (superfície não-browser):** rejeita requisição com `Origin` de navegador ou sinal
  equivalente incompatível com cliente interno legítimo (por exemplo, `Sec-Fetch-Site` diferente
  de `none`). Os clientes legítimos — proxy do Dashboard, RuntimeManager/menu bar, n8n, CLI e
  testes — não enviam esses sinais.
- **Métodos e `Content-Type`:** allowlist explícita por rota, com roteamento exato (nunca por
  prefixo). POST/PATCH JSON exigem `application/json` (`charset` permitido); ausente,
  `text/plain`, `application/x-www-form-urlencoded` e `multipart/form-data` → 415. DELETE só nas
  rotas explícitas. `/upload` legado exige `X-Filename` e `Content-Length` e recusa
  `Transfer-Encoding: chunked`. Upload de anexo (M1C) exige `application/octet-stream`. Nunca
  multipart.
- **CORS não é habilitado:** nenhum cabeçalho `Access-Control-*`, nenhuma resposta positiva a
  `OPTIONS`.
- **Cabeçalhos:** HTML (página atual/`/legacy` e Dashboard v2) com CSP `frame-ancestors 'none'`
  (no v2, dentro da CSP estrita) **e** `X-Frame-Options: DENY`, mais `Referrer-Policy:
  no-referrer`; todas as respostas, inclusive JSON, com `X-Content-Type-Options: nosniff` e
  `Cache-Control: no-store`. Ajusta a DEC-066, que previa `X-Frame-Options` só no `/legacy`.
- **Bind:** `--host` fora de loopback é recusado nos dois serviços.
- **Fora da política:** o servidor efêmero de retorno do OAuth (o retorno do Google é navegação
  cross-site; já protegido por `state`, PKCE e prazo).

**Decisão — File Boundary (invariantes):**
- roots absolutos e explícitos; o RuntimeManager passa os roots absolutos aos processos;
  operações críticas não dependem de `cwd`;
- todo acesso resolve por `realpath` + `commonpath` dentro de um root autorizado; symlink não pode
  escapar da raiz;
- caminhos locais digitados fora dos roots autorizados são bloqueados já na M1A (Estudos,
  Documentos, Carreira e Candidatura); não há allowlist de pastas arbitrárias em `config.json`;
- a API nunca aceita nem devolve caminho absoluto de attachment; nenhum caminho é montado a partir
  de `conversation_id`, que vem do cliente;
- ingestão confinada;
- escrita `0600` e diretórios privados (`0700`);
- `.part` + rename atômico;
- limites finitos (tamanho, quantidade, descompressão e caracteres extraídos);
- assinatura de conteúdo conferida com a extensão;
- cleanup determinístico de `.part` e órfãos.

O `/upload` legado é endurecido na M1A (stream, tamanho real, `.part`, troca atômica e assinatura)
sem mudar o comportamento funcional: slots, nomes, "substituir" e formato da resposta seguem iguais.
Estrutura de referência, confirmada na M1A.4: os uploads existentes ficam em
`<data_root>/uploads/{curriculo,vaga,fonte}` e os anexos em `<data_root>/attachments/`, por
`attachment_id` (App: `~/Library/Application Support/Jarvis/data`; Terminal: `<repo>/data`).

**Decisão — XML/ZIP:**
- Invariante: DOCX/XLSX não chegam a parser XML/ZIP sem limites e proteção contra conteúdo
  malicioso.
- Limites de ZIP são obrigatórios, qualquer que seja o parser XML: número de entradas, entradas
  criptografadas, nomes suspeitos (absoluto, `..`, `\`, NUL), leitura descomprimida com teto (nunca
  confiando no tamanho declarado) e razão de compressão.
- Preferência: `defusedxml`, só se a M1A.1 provar Python 3.9, openpyxl, `DocumentReader`, py2app e
  build reproduzível. Se a prova falhar, parar para decisão humana; nenhum fallback silencioso de
  segurança inferior.
- `defusedxml` não é instalado no G1; requirements e build não mudam agora.

**Sequência:** M1A.1 políticas puras + prova do parser XML → M1A.2 Runtime → M1A.3 Dashboard
boundary → M1A.4 File boundary/uploads/parsers → M1A.5 QA real. Depois: M1B → M1C (Attachments) →
M2 (Dashboard v2).
- **M1A.1:** módulos de política pura (web e arquivos; nomes a confirmar) com testes unitários,
  sem ligação aos servidores; prova do `defusedxml`.
- **M1A.2:** contrato aplicado ao Runtime; as checagens por substring saem.
- **M1A.3:** borda do Dashboard. Nenhuma mudança no JS da página atual: as 21 chamadas já cumprem o
  contrato, e um teste as reproduz.
- **M1A.4:** roots passados pelo RuntimeManager, ingestão e leitores confinados, `/upload` legado
  endurecido, limites de ZIP e parser XML.
- **M1A.5:** rebuild e QA real (menu bar, briefing, chat, Candidatura, Operações → Importar,
  Estudos com upload, smoke do n8n, rollback). Ataques só na suíte hermética, nunca contra a
  instância operacional.

**Testes (suíte oficial, hermética: porta 0, diretórios temporários, sem rede):** `Host`
válido/inválido (inclusive porta errada, `localhost.evil…`, `0.0.0.0`, `[::1]` e vazio);
`Origin` válido/externo/`null`; `Content-Type` errado ou ausente; método errado; ausência de CORS;
cabeçalhos de framing; traversal (inclusive `%2e%2e`); symlink; arquivo e caminho digitado fora do
root; assinatura falsa; oversize e `Content-Length` mentiroso; zip bomb e expansão de entidades;
`.part` órfão; chamadores legítimos (proxy, as 21 chamadas da página, RuntimeManager, payload do
n8n, curl do README) e servidor do OAuth intocado.

**Compatibilidade:** Morning Briefing, Dashboard atual/`/legacy`, menu bar, CLI, n8n, OAuth,
Candidatura e Estudos via upload seguem funcionando; py2app sem módulo fora de `core` (código
compatível com Python 3.9); testes offline só ajustados onde dependem de `Host` vazio, de
`Content-Type` ausente ou de `Origin` de outra porta local. Quebra aceita: caminho digitado fora dos
roots deixa de funcionar em Estudos, Documentos e Candidatura até a M1C entregar o 📎.

**Atualizados:** [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (cabeçalho, seções 1, 2.4, 10, 10.1, 11 e
12), [`DESIGN_BIBLE.md`](DESIGN_BIBLE.md) (cabeçalho e seção 10) e `ROADMAP_CANONICO.md` (estado,
mapa, UX Bridge, sequência, backlog e decisões abertas).

**Alternativas rejeitadas:** manter a checagem de `Origin` por substring; aceitar `Content-Type`
ausente; aceitar `[::1]` sem bind IPv6; ignorar a porta do `Host`; habilitar CORS; multipart;
token compartilhado entre proxy e Runtime nesta etapa (quebraria n8n e CLI); allowlist de pastas em
`config.json`; manter a leitura de caminho arbitrário até a M1C; corrigir os P1 durante o gate
(mudaria o candidato em uso); fallback XML silencioso; `X-Frame-Options` só no `/legacy`.

**Riscos residuais:** P1 — os achados acima seguem abertos durante o gate (risco aceito: loopback,
sem P0, sem evidência de exploração). P2 — outros usuários locais do Mac alcançam as portas
(exigiria autenticação local); `aprovado: true` declarado pelo cliente continua sendo desenho (a
borda fecha o vetor web); parsers sem isolamento de processo; caminho absoluto na resposta do
`/upload` legado até a Candidatura migrar; `/developer/workspaces` ativo no app empacotado; quem
hoje digita caminho fora dos roots perde esse uso entre a M1A e a M1C.

## JARVIS-DEC-069 — M1B: verdade da interface atual

**Status:** Aceita — decisão humana de 2026-10-05 (G1.4), após investigação somente leitura (leitura
de código; classificador e avaliador de risco reais em chamadas puras; uma chamada hermética ao
Core com rede bloqueada e diretório temporário, sem gravar nada); base `main @ 7549b97`; somente
documentação. Implementação bloqueada: G2 PASS → M1A PASS → M1B. Detalha a M1B prevista na DEC-065
e na DEC-066.

**Emenda (DEC-080, 14/10/2026):** a única exceção à regra de que não há conversa livre é o
override explícito `@openai` no Automático — a mensagem marcada pode ser respondida pelo OpenAI
General. Nada mais desta decisão muda.

**Regra central da M1B.** A UI nunca apresenta:
- decisão como execução;
- preparação como envio;
- módulo ausente como falha temporária;
- dado não consultado como estado real;
- capability futura como disponível.

A UI diferencia explicitamente **decisão** (o que o usuário registrou), **execução** (o que o
Jarvis realmente fez), **capability** (o que o Runtime sabe fazer) e **estado** (o que foi
consultado de fato).

**Diagnóstico (provado pelo código):**
- **P1 — Candidatura:** "Enviar candidatura (requer aprovação)" manda ao chat `envie minha
  candidatura para esta vaga`; o avaliador de risco classifica como alto ("envia conteudo a
  terceiros"); o card pede aprovação; aprovado, o Core responde `execucao: nao_conectada`. A
  aprovação autoriza um **envio** que não existe; a preparação ("Analisar candidatura") é risco
  baixo e não passa por aprovação. "Envio bloqueado — rascunho incompleto" e os textos "antes de
  qualquer envio" reforçam a promessa.
- **P1 — aprovações:** o gate pede aprovação para qualquer ação de risco alto (enviar, publicar,
  candidatar, comprar, agendar…) sem executor; a verdade só aparece depois, com jargão ("sem
  n8n/especialistas"). O card e a fila da sidebar marcam "✅ Aprovado." sem conferir a resposta; a
  fila manda "sim/não" para a conversa **ativa**, não para a dona da aprovação. Em Operações →
  Aprovações, Aprovar/Recusar só fazem `UPDATE approvals` no banco, sem passar pelo Core, e o
  diálogo afirma "passará pelo Approval Gate do Core".
- **P2:** "💬 Geral" sempre devolve o texto fixo "Jarvis Core ativo (Fase 2). Ainda não há
  especialistas integrados…" (confirmado na chamada hermética); módulos inexistentes (`document`,
  `personal_organization`) aparecem como "Não recebi uma resposta legível do Runtime. Tente
  novamente.", e a sugestão de pedido não reconhecido cita "organização"; Operações conta 6
  especialistas (2 não conectados); Operações → Memória chama `/memory` sem `conversation_id`
  (foco e plano sempre vazios) e mostra "0 propostas" sem fonte; Fontes ingeridas não são usadas
  pelo chat, sem aviso; briefing esconde `partial`/`truncated` por seção e chama de "relevantes"
  e-mails escolhidos por recência; "✅ Aprovada" na validação factual; editor de currículo que não
  salva; modos Automático e Documentos sem explicação.
- **P3:** "Online" no cabeçalho; textos de vazio e de rótulo menores.
- **Já verdadeiro:** briefing manual e somente leitura; ausência de qualquer promessa de Claude,
  cloud, integração, voz ou agendamento; rodapés Claude/local; selo DEV-ONLY; análise de
  candidatura com avisos; prévia A4; plano de estudos; menu bar.

**Decisão — Candidatura:**
- "Enviar candidatura" é removido da UI, junto com "Envio bloqueado — rascunho incompleto". Não há
  CTA substituto: preparação e análise já têm ações verdadeiras.
- Faixa do rascunho e bloco de revisão humana: "⚠ RASCUNHO — revise antes de usar. O Jarvis não
  envia candidaturas: o envio é feito por você fora do Jarvis."
- "Ver candidatura gerada" → "Ver rascunho da candidatura".
- Validação automática: "✅ Aprovada" → "✅ Sem problemas factuais detectados".
- Editor: "Editar texto temporariamente", com o aviso "Alterações não são salvas."

**Decisão — Aprovações** (invariante: aprovação = decisão; aprovação ≠ execução; nenhum estado de
aprovação afirma que algo externo ocorreu):
- Card da conversa, sempre conforme a resposta do Core:
  - aprovação confirmada: "✅ Decisão registrada." seguido de "Nada foi executado: o Jarvis não
    executa ações externas nesta versão.";
  - recusa confirmada: "⛔ Recusa registrada." seguido de "Nada foi executado.";
  - sem pendência na conversa: "Não havia aprovação pendente nesta conversa."
- Execução reaberta e rótulos da fila seguem o mesmo vocabulário (decisão registrada, nada
  executado), sem verde de "feito".
- Fila da sidebar: somente leitura; Aprovar/Recusar ocultos; texto "Decida no card da conversa de
  origem."
- Operações → Aprovações: somente leitura durante a M1B; Aprovar/Recusar ocultos ou desabilitados
  enquanto só alterarem o banco sem passar pelo fluxo real da conversa/Core. A unificação de
  aprovação entre chat e Operações fica para a M4; nenhum contrato ou backend novo na M1B.

**Exceção A — strings do Core (aprovada):** a M1B pode alterar somente as strings já retornadas por
`_resposta_pendente`, `_resposta_aprovada`, `_resposta_geral`, `_resposta_desconhecida` e
`SECTION_LABELS["emails_relevantes"]`. Nenhum campo, status, código, schema ou rota nova por causa
desta exceção; `execucao: nao_conectada` e as lacunas atuais permanecem. A mutação do Developer
mantém seu fluxo próprio e fica fora destes textos. Textos fixados:
- pendente (ação externa): "Esta ação não é executada pelo Jarvis nesta versão. Aprovar apenas
  registra sua decisão. Você aprova? (sim/não)";
- aprovada: "Decisão registrada. Nada foi executado: o Jarvis não executa ações externas nesta
  versão." (sem "n8n/especialistas");
- geral: "Conversa livre ainda não está disponível. Use Automático, Estudos, Pesquisa ou Vagas &
  Carreira.";
- desconhecida: sugestão sem "organização";
- seção de e-mails: "E-mails recentes" (o id `emails_relevantes` permanece).

**Decisão — modos e respostas do chat:**
- "✨ Automático (escolhe pela mensagem)", com a ajuda: "Automático só decide como responder cada
  mensagem. O Jarvis não age sozinho, não agenda nada e não usa a nuvem por conta própria."
- "💬 Geral" fica oculto para novas escolhas; conversas antigas nesse modo continuam abrindo e
  recebem o texto de `_resposta_geral` acima. Conversa livre não é implementada na M1B.
- "📚 Documentos (leitura local)", com a ajuda: "Trabalha com documentos que já estejam disponíveis
  nas pastas autorizadas do Jarvis. Anexos pela conversa ainda não estão disponíveis." O 📎 não é
  simulado antes da M1C.
- Módulo inexistente (lacuna `especialista_indisponivel`) é diferenciado de erro temporário: "Ainda
  não sei fazer isso: este módulo não está disponível nesta versão.", sem "tente novamente".

**Exceção B — `/agents` (aprovada):** campo aditivo read-only `conectado: true | false`, derivado
exclusivamente do estado real do Core (especialistas registrados). Não habilita módulo nem cria
capability. A UI conta só `conectado=true` (a Home deixa de exibir a contagem do catálogo vinda de
`/status`, que não muda), rotula explicitamente os módulos não conectados e não mantém lista
fixa no front.

**Exceção C — rejeitada:** nenhum proxy para `/memory/proposals`. O contador de propostas que hoje
mostra `0` sem fonte é ocultado; ações sobre propostas ficam para a etapa futura prevista.

**Decisão — Operações, briefing, Fontes e status:**
- Operações → Memória usa a `conversation_id` ativa no endpoint que já aceita o parâmetro; sem
  conversa ativa, estado vazio honesto. Nenhum endpoint novo.
- Briefing: preservar "☀️ Gerar briefing", "Gerando briefing…", "somente leitura" e "não fica
  salvo na conversa". Acrescentar só quando houver evidência no payload: "não configurado",
  "autorização necessária" (pelo `error_code`), "parcial" e "mais itens não exibidos" (pelos flags
  da seção). Nenhuma promessa de agendamento, notificação ou proatividade.
- Fontes: "Fontes alimentam o Grafo. O chat ainda não usa Fontes diretamente nas respostas." Essa
  integração não é criada na M1B.
- Claude/cloud: não expor `@claude`, cota, cloud ou integrações na M1B (capability real escondida,
  para a UX da M5); preservar os rodapés atuais quando Claude ou o modelo local forem usados.
- Ajustes P3 do relatório aprovado, só texto: cabeçalho "🟢 Jarvis local ativo"; Histórico vazio
  "Nenhuma execução ainda."; "Carregue"/"carregado" em vez de "Envie"/"enviado" para arquivos;
  "Assumir" → "Pausar e assumir"; resposta sem texto deixa de dizer "Concluído.".

**Preservar (a M1B não pode degradar):** "Gerando briefing…"; loader do chat; erros reais do
Ollama; rodapé Claude/local; análise de candidatura; prévia A4; plano de estudos; DEV-ONLY; Grafo
somente leitura; menu bar.

**Invariantes da M1B:** pode alterar texto e rótulos, corrigir estados, ocultar ou desabilitar ação
falsa, corrigir mensagens de sucesso e erro e acrescentar explicação curta. Não pode criar
endpoint, mudar schema, criar integração ou capability, introduzir cloud, criar anexos ou
redesenhar o Dashboard. Exceções: A e B acima; C rejeitada. A M1B altera o JS da página atual
(permitido: só M1B e M1C mudam a página antes de ela virar `/legacy`).

**Sequência:**
- **M1B.1 — P1: candidatura + aprovações** (remoção do envio, rascunho, card, fila e Operações
  somente leitura, strings do gate).
- **M1B.2 — modos + respostas do chat** (Automático, Geral, Documentos, módulo inexistente, strings
  geral e desconhecida).
- **M1B.3 — briefing + Operações + status** (estados do briefing, "E-mails recentes",
  especialistas com `conectado`, Memória com conversa ativa, contador oculto, Fontes, cabeçalho e
  P3).
- **M1B.4 — testes consolidados de truthfulness.**
- **M1B.5 — rebuild + QA visual.**

**Testes (suíte oficial, determinísticos e herméticos):** a página não contém "Enviar candidatura",
"Envio bloqueado" nem "antes de qualquer envio"; nenhum rótulo proibido da Design Bible aparece
como funcional; Automático traz a ajuda ligada ao seletor; Geral não é oferecido para nova escolha;
o gate, sem pendência de Developer, avisa que nada é executado e não cita "n8n"; aprovado continua
com `execucao: nao_conectada`; "sim" sem pendência não gera `resultado.aprovacao`, e a UI só mostra
"Decisão registrada" quando esse campo existe; a sugestão de pedido não reconhecido não cita
"organização"; a lacuna `especialista_indisponivel` tem mensagem própria; o briefing trata
`error_code`, `partial` e `truncated` e não promete agendamento; Operações → Memória envia a
conversa ativa e não exibe contador sem fonte; Aprovar/Recusar ausentes na fila e em Operações;
`/agents` traz `conectado` coerente com o Core e a UI não conta módulos não conectados; rotas e
versão do schema inalteradas.

**Fora da M1B:** unificação de aprovação chat × Operações (M4); tela de Integrações e estados de
`/diagnostics` (M4); `@claude` e cota (M5); ações sobre propostas de memória; Fontes nas respostas
do chat; conversa livre; 📎 (M1C); Developer read-only acessível pelo chat (registrado como P3).

**Atualizados:** [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (cabeçalho, seções 2.4, 3, 4, 10, 11 e
12), [`DESIGN_BIBLE.md`](DESIGN_BIBLE.md) (cabeçalho, seções 1, 5 e 6) e `ROADMAP_CANONICO.md`
(estado, mapa, UX Bridge, sequência e backlog).

**Alternativas rejeitadas:** renomear "Enviar candidatura" para outro CTA (não há ação verdadeira
que ele faça); manter os botões de aprovação da fila ou de Operações (decidem a pendência errada
ou só o banco); unificar as aprovações agora (exige contrato novo); implementar conversa livre ou
Fontes nas respostas (capability nova); lista fixa de especialistas no front; proxy de propostas
(exceção C); expor `@claude` na M1B.

**Riscos:** P2 — até a M4, aprovar ou recusar só acontece pelo card da conversa de origem, e a fila
não leva até ela; P2 — conversas antigas em Geral ficam sem conversa livre; P2 — os testes atuais
que fixam "Enviar candidatura" e "E-mails relevantes" mudam; P3 — o Developer read-only segue
acessível pelo chat.

## JARVIS-DEC-070 — M3: Meu Dia — fontes, critérios e estados

**Status:** Aceita — decisão humana de 2026-10-05 (G1.5), após investigação somente leitura
(leitura de código; nenhum servidor, serviço ou briefing executado); base `main @ 22fa31e`;
somente documentação. Implementação: G2 PASS → M1A PASS → M1B → M1C → M2 → M3. **Ajusta a
DEC-065** nos trechos da Home (UX_BRIDGE_SPEC, seção 6: "Precisa da sua ação", "Continuar" e o
desenho), do Orb (seção 8: sinais de degradado e de local ativo; clique) e do texto de carregamento
do briefing (seção 9), e adia para a M4 o contador de aprovações da barra superior e o bloco de
aprovações na Home (seção 5). A DEC-065 não é editada.

**Diagnóstico:**
- A M3 cabe nos endpoints existentes.
- `/status.acao_necessaria` mistura aprovação pendente com falha técnica; `falhas_recentes` são as
  5 primeiras entre os últimos 200 eventos, sem janela de tempo.
- Aprovações: `/approvals` não traz `conversation_id`; depois de um reinício só a pendência mais
  recente volta, no contexto "sem conversa"; `/legacy` só abre a conversa mais recente.
- `auth_required` vive só na RAM do Runtime (último briefing desde o start).
- O briefing não tem conteúdo persistido reutilizável; só metadados (`/diagnostics` e o evento
  `briefing_run`).
- Na M3, Conversa e Estudos v2 (M5) e Integrações e Sistema (M4) ainda não existem.
- O `/health` do Dashboard já traz `persistencia`.

**Composição:**

```
Meu Dia
├── faixa global — somente offline / persistência indisponível
├── Precisa da sua ação
├── Briefing de hoje
├── Continuar
└── estado / modo discreto
```

**Precisa da sua ação:**
- Só ações humanas com caminho realmente resolvível. Na M3, apenas `auth_required` de seção do
  briefing (`/diagnostics.briefing.last_section_details[*].error_code`), apresentado como estado
  do último briefing ("no briefing das HH:MM").
- Aprovações pendentes ficam fora da Home até a M4: `/approvals` não traz `conversation_id`, uma
  aprovação registrada pode não continuar decidível depois de um reinício e `/legacy` não garante
  abrir a conversa de origem. Nenhuma aprovação aparece como "ação necessária" sem caminho
  confiável para resolvê-la; nenhum contador de aprovações na Home.
- Sem `auth_required`: "Nenhuma ação pendente." Fonte não verificável: "Não foi possível verificar
  agora."
- Reconexão temporária: disclosure "Como reconectar (método atual)" com só o procedimento real da
  DEC-061 — `python3 -m core.google_oauth --calendar conectar` (agenda) ou
  `python3 -m core.google_oauth --gmail conectar` (e-mails) e, se a seção continuar em
  `auth_required`, "Reiniciar Jarvis" pelo menu bar. Nenhum comando inventado; nenhuma conta, token
  ou segredo. Sai quando Integrações chegar na M4.

**Falhas técnicas:** `/status.acao_necessaria` e `falhas_recentes` não geram tarefa pessoal,
contador nem estado degradado na Home. `falhas_recentes` fica fora da M3 (sem janela temporal
adequada); avisos técnicos históricos pertencem à M4/Sistema. Na M3, só sinais atuais alteram
estado.

**Briefing de hoje:**
- Manual; nunca executado ao carregar; resultado só na memória da página; o reload perde o
  conteúdo; sem agendamento, atualização em segundo plano, notificação ou Daily Snapshot.
- Estados: nunca gerado ("O briefing de hoje ainda não foi gerado.", sem "Aqui está seu dia");
  gerado antes nesta execução do Runtime (horário e estado por seção da última execução, sem itens,
  "o conteúdo não é salvo"); outra janela gerando (`running`, botão desabilitado); **"Gerando
  briefing…"** (live region); pronto; parcial; sem dados; 409 ("Já existe um briefing em
  execução."); erro ("Não foi possível gerar o briefing agora." + "Tentar de novo").
- Por seção: `partial` → "parcial"; `truncated` → "mais itens não exibidos"; `error_code`
  `not_configured` → "Não configurado" (neutro), `auth_required` → "Autorização necessária",
  `source_unavailable` e `error/*` → "Indisponível" com o código como detalhe secundário.
- Preservar "somente leitura" e "conteúdo não salvo". "Sem cloud" só aparece quando o próprio
  payload trouxer `cloud_used == false`.
- As pendências da seção "Tarefas e pendências" são retrato do momento da geração e aparecem
  rotuladas "no briefing das HH:MM".

**Modo discreto:** ligado por padrão. Oculta assunto e remetente de e-mail, título e detalhes de
agenda (o horário continua visível), títulos pessoais de pendências, título da conversa e tema do
plano. Clima e notícias permanecem visíveis. Revelar é temporário e por card ou seção; o reload
volta a ocultar. Só o booleano da preferência fica no navegador; nenhum conteúdo pessoal em
`localStorage`.

**Continuar:**
- Na v1, só um destino garantidamente navegável: a **última conversa** (`/conversations`, maior
  `atualizado_em`), com o CTA "Continuar no Dashboard atual" → `/legacy` até a M5 (o legado abre
  exatamente a conversa mais recente).
- Plano de estudo ativo só aparece como informação adicional no mesmo card quando
  `plan.conversation_id == ultima_conversa.id` ("Plano de estudo · etapa n de m"). Plano de outra
  conversa não aparece em Continuar até a M5.
- Candidatura, task e execução nunca aparecem como "Continuar". Sem conversa: "Nada para continuar
  ainda."

**Navegação temporária:** todo CTA para o legado diz explicitamente "Dashboard atual". O Orb segue
sem clique até a M4.

**Orb:** precedência offline > processando > erro > degradado > local ativo.
- offline: `/health` falha ou `online == false`;
- processando: requisição desta janela em curso ou `diagnostics.briefing.running`;
- erro: a última ação desta janela falhou;
- degradado: só sinal atual e explícito — persistência indisponível agora; último briefing
  conhecido com `auth_required` ou erro de fonte, apresentado como estado do último briefing;
  falha atual de uma fonte usada pela Home. Nunca `falhas_recentes`; falha histórica antiga não é
  estado atual;
- local ativo: `/health` online e persistência ok ("local ativo" não significa modelo local pronto).

**Carregamento:** baseline de quatro GETs — `/health`, `/diagnostics`, `/conversations` e
`/study/plans`. `/status` não é usado na M3 (o `/health` já traz a persistência; só entraria com
campo indispensável sem fonte mais precisa). `/approvals` não é usado. Nunca `POST /briefing/run`
no carregamento. Os cards resolvem de forma independente; uma fonte lenta não bloqueia as outras;
sem spinner eterno (o proxy do Dashboard desiste em 5 s e a falha vira estado de erro com ação).
Polling, se houver, só de `/health`, para offline e Orb.

**Contadores:** proibidos "coisas pendentes", "falhas recentes", "e-mails importantes", "tarefas
urgentes" e qualquer contador de aprovações — inclusive o da barra superior do shell, que só entra
com a unificação de aprovações da M4. Permitidos: itens realmente exibidos, "etapa n de m" e
contagens de conjunto completo com semântica objetiva.

**Estado e rodapé:** texto do Orb ("Jarvis local ativo" etc.); horário do último briefing com "o
conteúdo não é salvo"; "sem cloud neste briefing" só com o payload; estado do modo discreto com o
controle. Nunca e-mail, caminho, token, versão em destaque ou "online"; nenhum aviso técnico
histórico (M4).

**Responsividade e acessibilidade:** na largura estreita, uma coluna na ordem ação → briefing →
continuar → estado; nada crítico depende de hover. `main` com `h1` "Meu dia" e uma `section` com
`h2` por bloco; live region para "Gerando briefing…"; `role="alert"` só para erro; modo discreto
como `role="switch"`; revelar com `aria-expanded`; botões com nome explícito; contraste e
reduced-motion da Design Bible; Orb decorativo quando o texto já está no rodapé.

**Backend congelado:** a M3 não cria endpoint, não muda schema e não altera Runtime nem Core. A
unificação de aprovações com `conversation_id` fica para a M4.

**Testes:** política da DEC-066 mantida — lógica da Home em funções JS puras; JXA só suplementar;
QA real obrigatório; a política de testes de JS não é reaberta. Cobrir obrigatoriamente: nenhum
briefing automático; Home sem ações; `auth_required`; briefing pronto, parcial e com erro; modo
discreto; revelar não persistente; última conversa; plano da mesma conversa; plano de outra
conversa fora de Continuar; falha de fonte isolada; precedência do Orb; nenhum uso de
`falhas_recentes`; nenhum contador inventado; CTA para `/legacy` rotulado "Dashboard atual". Também:
rótulos de seção usados antes da geração iguais aos do contrato (`SECTION_LABELS`).

**Sequência:** M3.1 shell Meu Dia + carregamento independente + estados de bloco + faixa global →
M3.2 briefing → M3.3 Precisa da sua ação (`auth_required` + reconexão temporária) → M3.4
Continuar (última conversa + plano da mesma conversa) → M3.5 modo discreto + revelar +
responsividade + acessibilidade → M3.6 estado/Orb + testes + rebuild + QA real.

**Atualizados:** [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (cabeçalho, seções 5, 6, 8, 9, 10 e
12), [`DESIGN_BIBLE.md`](DESIGN_BIBLE.md) (cabeçalho, seções 5, 6 e 7) e `ROADMAP_CANONICO.md`
(estado, mapa, UX Bridge e backlog).

**Alternativas rejeitadas:** aprovações pendentes na Home com texto honesto (sem caminho confiável
para resolver); usar `acao_necessaria` ou `falhas_recentes`; janela de N horas para falhas já na
M3; plano de outra conversa em Continuar; candidatura, task ou execução em Continuar; endpoint
`/home` agregado; `conversation_id` em `/approvals` já na M3; reabrir a política de testes de JS;
persistir o briefing; gerar o briefing ao abrir a Home.

**Riscos:** P2 — aprovações pendentes não aparecem na Home até a M4 (seguem decididas no card da
conversa de origem); P2 — `auth_required` some depois de um reinício até o próximo briefing; P2 — a
lógica da Home não tem teste oficial (funções puras, JXA suplementar e QA real); P3 — plano de
outra conversa não aparece em Continuar até a M5; P3 — reconexão só pela CLI até a M4.

## JARVIS-DEC-071 — M4: Integrações e Sistema

**Status:** Aceita — decisão humana de 2026-10-05 (G1.6), após investigação somente leitura
(leitura de código; nenhum serviço chamado, nenhuma integração conectada ou desconectada, Keychain
não lido); base `main @ 2c4782a`; somente documentação. Implementação na ordem canônica: G2 PASS →
M1A → M1B → M1C → M2 → M3 → M4. É a M4 da UX Bridge, não a Sprint 4 do roadmap. **Ajusta a
DEC-070:** aprovações em "Precisa da sua ação" e o contador da barra superior passam da M4 para a
M5. Ajusta também a seção 7 da UX_BRIDGE_SPEC (DEC-065) com o estado "Desligado" e os
qualificadores de horário.

**Diagnóstico:**
- Integrações e Sistema somente leitura saem com os endpoints existentes; não há `/system` nem
  `/integrations` agregado.
- Calendar e Gmail: cliente OAuth indicado por `JARVIS_GOOGLE_OAUTH_CLIENT_FILE` /
  `JARVIS_GOOGLE_GMAIL_OAUTH_CLIENT_FILE` (ambiente ou `config.json`); refresh token no Keychain
  (serviços `jarvis-local.google-calendar` e `jarvis-local.google-gmail`); access token só em
  memória, renovado a cada uso. Sem rede, só se sabe a configuração do cliente
  (`not_configured_reasons`) e o resultado do último uso (RAM). Presença de token exigiria ler o
  Keychain; validade, rede.
- Clima (`JARVIS_BRIEFING_WEATHER_LAT/LON`) e notícias (opt-in `JARVIS_BRIEFING_NEWS=1`) não têm
  credencial. Claude: flag `JARVIS_BRAIN_CLAUDE_SUBSCRIPTION` (desligada por padrão), modelo
  obrigatório e cota diária em `/diagnostics.brain_claude`; login do CLI só verificado a cada
  chamada. Ollama: verificado só pelo RuntimeManager (menu bar). n8n: cliente do Runtime, não
  executor.
- O último briefing já fica em SQLite como metadados (evento `briefing_run`), mas o
  `/diagnostics.briefing` só lê a RAM.
- Aprovações: `approvals` não tem `conversation_id`, mas a origem é derivável por join
  (`approvals.request_id` → `messages.request_id` → `messages.conversation_id`). Depois de um
  reinício, a pendência mais recente é restaurada no contexto "sem conversa", então nenhuma
  pendência é decidível a partir da conversa; excluir a conversa e descartá-la da memória de
  trabalho (limite de 200) também deixam pendências que não se decidem mais. "Expirada" é gravada
  como `recusada` + `decisao='expirada_reinicio'` e o `/approvals` não expõe `decisao`.
- A navegação exata até uma conversa só existe na M5: o `/legacy` sempre abre a mais recente.
- `/tasks` são execuções internas (turnos orquestrados do `job_hunter`), não tarefas pessoais.

**Integrações — estrutura:**

```
Integrações
├── Contas pessoais
│   ├── Google Agenda
│   └── Gmail
├── Fontes
│   ├── Clima
│   └── Notícias
└── IA opcional
    └── Claude
```

Ollama fica em Sistema (modelo local). n8n é infraestrutura, não integração de usuário. MKB e
Pendências ficam fora (o estado delas aparece no briefing).

**Vocabulário:** **Configurado**, **Não configurado**, **Autorização necessária**,
**Indisponível** e **Desligado**. "Desligado" só quando existir configuração explícita de opt-in
ou enable em OFF: Claude com `flag_off` → Desligado (não "Não configurado"); notícias com
`news_disabled` (sem `JARVIS_BRIEFING_NEWS=1`) → Desligado; vale para qualquer outra fonte opcional
com enable explícito. Claude com modelo ausente ou limite inválido → Não configurado; cota diária
esgotada → Indisponível (hoje). Nunca "Conectado", "Online" ou "Sincronizado" sem evidência
correspondente.

**Estado conhecido:** distinguir configuração, último estado conhecido e estado atual. Calendar e
Gmail nunca aparecem como funcionando só porque a credencial OAuth está indicada.
- Evidência de execução nesta execução do Runtime: "Último uso OK no briefing das HH:MM".
- Estado vindo de execução histórica, depois de reinício: "Último estado conhecido no briefing das
  HH:MM".
- Estado histórico nunca vira afirmação atual: não sustenta "Configurado" como prova de
  funcionamento e não altera o Orb.

**Reidratação do briefing (aprovada):** com a RAM do briefing vazia depois de um reinício,
`/diagnostics.briefing` pode usar somente os metadados do `briefing_run` mais recente persistido em
SQLite — estado, códigos, timestamps, durações, origens e contagens já permitidos pelo contrato de
observabilidade —, marcados como vindos do histórico para que a UI use "Último estado conhecido".
Nunca conteúdo do briefing, assunto, remetente, agenda, notícias ou qualquer item pessoal. Sem
endpoint novo.

**Conectar / reconectar Google — opção A:** UI somente leitura + instrução do método atual:
`python3 -m core.google_oauth --calendar conectar`, `python3 -m core.google_oauth --gmail
conectar` e, quando necessário, menu bar → Reiniciar Jarvis. Nenhum botão web "Conectar" ou
"Reconectar". Opção B (OAuth iniciado pelo Dashboard): rejeitada. Opção C (OAuth iniciado pelo menu
bar): candidata futura, só com DEC própria.

**Desconectar:** fora da UI ativa na M4. A ajuda pode mostrar o método atual
(`python3 -m core.google_oauth [--gmail] desconectar` + Reiniciar Jarvis) sem executá-lo. Uma ação
gráfica de desconectar/revogar pertence ao app/menu bar e exige DEC própria.

**Restart:** nenhum restart pela web. Sistema diz "Para reiniciar: menu bar → Reiniciar Jarvis". O
RuntimeManager continua dono do lifecycle (DEC-062).

**Sistema — estrutura:**

```
Sistema
├── Saúde
├── Aprovações
├── Capacidades
├── Privacidade
└── Avançado   (fechado por padrão)
```

- **Saúde e Orb:** a mesma função pura e o mesmo estado compartilhado para os dois; sem divergência
  possível. O Orb passa a ser clicável: Orb → Sistema → Saúde. `falhas_recentes` nunca é estado
  atual; última falha histórica não altera o Orb. Ollama: "Modelo local — não verificado pela
  interface"; nenhum IPC com o RuntimeManager só para isso.
- **Capacidades:** a partir do campo `conectado` da DEC-069, com nomes de produto ("Estudos —
  disponível", "Pesquisa — disponível", "Vagas & Carreira — disponível"…); módulos não conectados:
  "Não conectado". Skills técnicas e DEV-ONLY ficam em Avançado.
- **Privacidade:** só afirmações comprováveis — "Provedor cloud pago: nenhum configurado",
  "Orçamento cloud: desligado", "Claude: <estado real>", "Agenda e Gmail: somente leitura",
  "Histórico operacional: armazenado localmente". Fora da área principal: nome físico do banco,
  caminhos, segredos, tokens, conta/e-mail e lat/lon; nomes técnicos de variáveis ou segredos, se
  úteis, só em Avançado. Nunca "100% privado" ou "nada sai do seu Mac".
- **Avançado:** Tasks, Timeline e Skills não são portados integralmente na M4; ficam como links
  rotulados "Dashboard atual" quando o destino for exato. Tasks se chamam "Execuções internas do
  Jarvis", nunca "Minhas tarefas". Não há obrigação de portá-los ao v2 antes do G3. Pode mostrar,
  só como histórico, "Última falha técnica registrada: <tipo redigido> · <horário>", sem conteúdo
  pessoal; ela nunca altera o Orb nem o estado atual.

**Aprovações — contrato:** campos aditivos na visão de `/approvals`, além dos atuais:
- `conversation_id`, derivado pelo join `approvals.request_id` → `messages.request_id` →
  `messages.conversation_id`; sem coluna nova e sem migration;
- `encerramento`, que expõe **expirada** separadamente de **recusada** (e de aprovada);
- `decidable`: a aprovação ainda tem o contexto real necessário para a decisão.

**Aprovações — lifecycle:** para aprovação interativa ligada a uma conversa, restart do Runtime,
exclusão da conversa e descarte da conversa da memória de trabalho expiram a pendência. Nenhum
registro fica `pendente` sem poder ser decidido.
- Aprovações sem `conversation_id` (CLI, n8n): comportamento atual inalterado nesta DEC; ficam fora
  do contador do produto, de Meu Dia e de qualquer CTA na interface v2, até decisão futura
  específica.
- Developer mantém seu contrato próprio (DEC-029).

**Sistema › Aprovações (M4):** somente leitura, com os estados **pendente e decidível**,
**pendente obsoleta/órfã**, **aprovada**, **recusada** e **expirada**. Sem "Aprovar", "Recusar" ou
"Abrir conversa" na M4: a navegação exata até a conversa só existe na M5. A conversa continua sendo
o único lugar de decisão.

**TopBar e Meu Dia:** continuam sem contador de aprovação e sem aprovações em "Precisa da sua ação"
na M4. Ambos entram só na M5, com `decidable=true` + `conversation_id` válido + navegação exata.

**Polling:** `/health` como poll único do shell (intervalo é detalhe de implementação);
`/diagnostics` ao abrir Integrações ou Sistema, depois do briefing e ao recuperar o foco. Sem poll
periódico de aprovações, agents, skills ou privacy.

**Backend:** nenhum endpoint novo. Mudanças permitidas no Runtime/Core: reidratação dos metadados
do briefing em `/diagnostics.briefing`; campos aditivos de `/approvals`; expiração das aprovações
interativas no reinício, na exclusão da conversa e no descarte da memória de trabalho. Sem schema
novo e sem migration. Conectar, desconectar e reiniciar não ganham ação web.

**Sequência:**
- **M4.1** — modelo de estado + Integrações somente leitura.
- **M4.2** — Sistema + Saúde + Orb + Capacidades + Privacidade.
- **M4.3** — contrato e lifecycle de aprovações + lista somente leitura.
- **M4.4** — reservada; ações de integração ficam fora desta M4.
- **M4.5** — testes + rebuild + QA.

**Testes (herméticos, sem serviço externo; política da DEC-066):** integração não configurada;
configurada sem observação; último uso OK; `auth_required`; indisponível; Desligado só com enable em
OFF; reinício com reidratação ("Último estado conhecido", sem item pessoal); estado nunca vira
"Conectado"; nenhum segredo, caminho, e-mail ou lat/lon renderizado; texto de escopo igual às
constantes `SCOPE`; aprovação decidível; obsoleta depois de reinício, de exclusão e de descarte;
expirada distinta de recusada; `conversation_id` correto pelo join; aprovação sem conversa fora do
produto; nenhum botão de decisão ou de abrir conversa em Sistema › Aprovações; Orb e Saúde com o
mesmo estado; última falha histórica não altera o Orb; tasks como "Execuções internas do Jarvis";
DEV-ONLY preservado; Sistema offline; link para `/legacy` rotulado "Dashboard atual".

**Atualizados:** [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (cabeçalho, seções 3, 5, 6, 7, 8, 10 e
12), [`DESIGN_BIBLE.md`](DESIGN_BIBLE.md) (cabeçalho, seções 5, 6 e 7) e `ROADMAP_CANONICO.md`
(estado, mapa, UX Bridge e backlog).

**Alternativas rejeitadas:** OAuth iniciado pelo Dashboard (opção B); botão web de conectar,
desconectar ou reiniciar; IPC com o RuntimeManager só para a saúde do Ollama; "Não configurado"
para opt-in desligado; mostrar presença de token (exige ler o Keychain); `/system` ou
`/integrations` agregados; coluna `conversation_id` com migration; reconstruir pendências na
memória depois do reinício; decidir aprovações em Sistema; contador ou aprovação na Home já na M4;
portar Tasks, Timeline e Skills integralmente; `falhas_recentes` como estado atual.

**Riscos:** P2 — aprovações sem conversa (CLI/n8n) seguem com o comportamento atual e fora do
produto até decisão futura; P2 — expirar no reinício descarta pendências interativas (nenhuma
executa ação hoje); P2 — presença de token e saúde do Ollama não são observáveis pela interface;
P3 — a CLI ainda diz "conectado" no próprio terminal; P3 — login do Claude só é verificado na
chamada.

## JARVIS-DEC-072 — M5: Conversa, Estudos, Carreira e Memória

**Status:** Aceita — decisão humana de 2026-10-05 (G1.7), após investigação somente leitura
(leitura de código e chamadas puras ao classificador; nenhum Claude, Ollama ou web chamado);
base `main @ 5fb12b1`; somente documentação. Implementação na ordem canônica: G2 PASS → M1A → M1B
→ M1C → M2 → M3 → M4 → M5. **Ajusta:** a DEC-066 (o hash pode carregar `conversation_id`); a
DEC-070 (Meu Dia passa a mostrar plano ativo de outra conversa); a DEC-071 (Sistema › Aprovações
ganha "Abrir conversa" na M5); e a decisão da DEC-065 sobre Job Scout e Career Navigator (não
aparecem na M5). Corrige a UX_BRIDGE_SPEC, que afirmava existir "renomear" conversa.

**Diagnóstico (provado pelo código):**
- A M5 sai com os endpoints existentes; a única dependência nova é o contrato de aprovações da M4.
- Não existe renomear: o `PATCH /conversations/{id}` só altera o modo, e o título é a primeira
  mensagem. A lista tem teto fixo de 100 conversas, sem paginação.
- "Documentos" e "Estudos" usam o mesmo especialista (`documents → study`, mesmas capacidades).
- A busca de vagas diz "Encontrei N vaga(s)…" mas a lista (`resultado.vagas`, com links) nunca é
  exibida; a Pesquisa também esconde `resultado.referencias` (título, URL, domínio, trecho).
- `@claude` só é tratado pelo especialista de Estudos; fora dele, o marcador é ignorado em
  silêncio.
- A geração de candidatura depende de `/upload` com caminho absoluto no texto (DEC-068, P2).
- Propostas de memória não têm produtor no produto; aceitar só muda o status; "esquecer" é soft;
  a aprovação é `aprovado: true` declarado pelo cliente. Projetos e preferências não têm quem os
  preencha.
- `MKBAccess("02_MKB")` resolve o caminho relativo ao diretório de trabalho e não encontra a MKB no
  Jarvis.app atual; a disponibilidade não é exposta em `/diagnostics`.

**Navegação exata:** `#/conversa/<conversation_id>`. O id é opaco, usa formato fechado e limite,
é codificado, nunca vira caminho e nunca concede autoridade; o backend continua sendo a fonte de
existência e autorização. Reload e voltar/avançar preservam a conversa. Id inexistente ou
excluído: "Esta conversa não existe mais." — nunca se cria outra conversa com o id recebido.
Ajusta a regra da DEC-066 que limitava o hash ao nome da tela.

**Lista de conversas (v1):** nova conversa; as 100 mais recentes; selecionada; título; modo;
excluir. Sem renomear, busca, favoritas, tags, pastas ou paginação. Texto: "Mostrando as 100
conversas mais recentes."

**Modos:** para novas escolhas, Automático, Pesquisa, Estudos e Vagas & Carreira. Documentos é
consolidado em Estudos (mesmo especialista); conversas antigas em `documents` continuam abrindo,
com "Documentos agora faz parte de Estudos.", sem alterar o modo persistido. Geral continua oculto
para novas escolhas. Automático continua só roteamento.

**Conversa:** lista · conversa por id · cabeçalho com o modo · mensagens · detalhes do turno ·
composer (texto, 📎, Enviar, estado; sem microfone). Os detalhes vêm de
`/executions/{request_id}`, sob demanda, e podem mostrar fontes, vagas, plano e candidatura.

**Pesquisa e vagas:** a M5 passa a renderizar capabilities reais hoje escondidas.
`resultado.referencias` → "Fontes (N)", fechadas por padrão, com título, domínio e link.
`resultado.vagas` → os itens reais e seus links. Links só http/https validados, `rel="noopener
noreferrer"`, texto por `textContent` (DEC-066). Não entra na M1B; só na M5.

**Anexos:** a M5 só migra a UX criada na M1C (📎, chips, estados, reload) para a Conversa v2,
preservando integralmente a DEC-067: local-only, da conversa, anexo ≠ memória, sem cloud
automática, sem caminho absoluto. Imagem, OCR, áudio e vídeo continuam fora.

**Aprovações:** com o contrato da M4, só `decidable=true` + `conversation_id` válido habilitam
"Abrir conversa" em Sistema, `🔔 N` na TopBar e aprovação pendente em Meu Dia; todos levam a
`#/conversa/<conversation_id>`. A decisão continua só no ApprovalCard da conversa, que a Conversa
v2 exibe ao abrir uma conversa com pendência decidível. Obsoleta, órfã ou expirada não entra no
contador nem em Meu Dia.

**Estudos:** porta de entrada, não segundo chat. Mostra planos, progresso, próxima etapa, última
atualização e "Nova conversa de estudo"; cada plano abre a conversa exata. Nenhum botão de
concluir etapa: o progresso continua por comando no chat. A partir da M5, Meu Dia pode mostrar
plano ativo de outra conversa.

**Claude — controle one-shot só em Estudos:** "Tentar usar Claude nesta pergunta". Equivale ao
opt-in atual `@claude`; vale só para a próxima mensagem; volta a OFF depois do envio; nunca ativa
Claude automaticamente. Ajuda: "Claude é opcional e nunca é usado automaticamente. Se a pergunta
não atender aos critérios de privacidade ou disponibilidade, o Jarvis responderá localmente."
Desabilitado com Claude Desligado, Não configurado, cota esgotada, anexo presente ou modo diferente
de Estudos. Se o usuário digitar `@claude` fora de Estudos, a UI avisa: "Claude só pode ser
solicitado no modo Estudos. Esta mensagem seguirá o modo atual sem Claude." O Core não ganha cloud
automática; qualquer mudança na semântica do opt-in exige DEC própria.

**Carreira:**

```
Carreira
├── Conversar sobre carreira
├── Candidaturas recentes
└── Candidatura assistida
```

Job Scout e Career Navigator não aparecem na M5. Sem contador, score, meta ou recomendação
automática. A busca de vagas acontece pela conversa de carreira.

**Candidatura (opção B):** leitura e reabertura no v2 (análise, rascunho, prévia A4, validação
factual), a partir de `/executions/{rid}`; a geração continua no Dashboard atual ("Criar
candidatura no Dashboard atual"). O contrato atual baseado em caminho absoluto não é migrado para
o v2; um contrato seguro por referência/id exige decisão própria. Nunca mostrar envio.

**Memória (enxuta):**

```
Memória
├── O que o Jarvis registrou automaticamente
│   ├── último tema
│   └── última pesquisa
└── Conhecimento
    └── Fontes e Grafo → Dashboard atual
```

- Não mostrar Projetos, Preferências nem Memórias propostas na M5 (sem produtor de propostas;
  aceitar não influencia respostas nem a MKB; ações com autoridade sensível e sem fluxo completo).
- Não expor aceitar, rejeitar, esquecer ou corrigir; uma UI de escrita de memória exige DEC
  própria. Nunca apresentar "esquecer" como exclusão total (hoje é soft). Sem proxy GET ou POST de
  propostas.
- MKB: não aparece como capability nem como estado. Só a explicação conceitual em Conhecimento: "A
  base MKB é uma fonte de conhecimento separada e ainda não está integrada a esta interface." A
  resolução do caminho no Jarvis.app fica como P2 no backlog; "MKB relevante hoje" continua
  deferido.
- Fontes e Grafo permanecem no Dashboard atual ("Fontes e Grafo no Dashboard atual"); ingestão não
  é portada; nenhum atalho anexo → Fonte.

**Modo discreto:** continua restrito à Home. Conversa, Estudos, Carreira e Memória são abertas
deliberadamente; qualquer expansão exige decisão explícita.

**Exclusão de conversa:** "Excluir esta conversa? As mensagens e os anexos dela são removidos.
Planos de estudo criados nela e o histórico técnico de execuções continuam." Aprovações ligadas à
conversa seguem o lifecycle da DEC-071. Nenhuma frase sugere a remoção de todos os rastros.

**Histórico de execuções:** sem tela própria na M5; acessível por Sistema › Avançado → Dashboard
atual.

**`/legacy` depois da M5:** Fontes, Grafo, Tasks, Timeline, Skills detalhadas, Histórico e geração
de candidatura. DEV-only não precisa ser migrado. O G3 não exige remover o `/legacy`.

**Backend:** nenhum além do já implementado na M1C e na M4. Navegação exata → browser; Conversa,
Estudos e Carreira → endpoints atuais; anexos → M1C; aprovações → M4; Claude → semântica atual;
Memória → leitura atual (`/memory`). Sem proxy de propostas de memória; sem contrato novo de
candidatura.

**Sequência:**
- **M5.1** — Conversa + navegação exata.
- **M5.2** — anexos migrados.
- **M5.3** — aprovações + TopBar + Meu Dia.
- **M5.4** — Estudos + planos + Claude.
- **M5.5** — Carreira + candidatura somente leitura.
- **M5.6** — Memória enxuta + links ao legado.
- **M5.7** — integração + testes + rebuild + QA.

**Testes (herméticos; política da DEC-066):** abrir o `conversation_id` exato; id inexistente ou
excluído sem criar conversa; id validado e codificado; reload e voltar/avançar; aprovação abre a
origem certa e o card aparece; contador só com decidíveis; Meu Dia só com resolvíveis; anexos na
conversa certa; anexo nunca vai ao Claude; Automático só roteamento; Geral e Documentos fora das
novas escolhas, conversas antigas abrindo; Estudos abre o plano certo e o de outra conversa navega
certo; sem botão de concluir etapa; controle do Claude desligado nos cinco casos, one-shot e sem
efeito fora de Estudos; aviso de `@claude` digitado fora de Estudos; Carreira sem envio e sem Job
Scout/Navigator; fontes e vagas com links seguros; Memória sem MKB funcional, propostas ou ações;
texto da exclusão igual aos efeitos; modo discreto só na Home; `/legacy` rotulado "Dashboard atual".

**Atualizados:** [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (cabeçalho, seções 2.1, 4, 5, 6, 10,
10.1 e 12), [`DESIGN_BIBLE.md`](DESIGN_BIBLE.md) (cabeçalho, seções 5 e 6) e
`ROADMAP_CANONICO.md` (estado, mapa, UX Bridge e backlog).

**Alternativas rejeitadas:** seleção só em memória ou em `sessionStorage`; renomear, busca ou
paginação sem backend; manter Documentos como modo separado; ensinar só a sintaxe `@claude` ou não
expor Claude; migrar a geração de candidatura com caminho absoluto; contrato novo de candidatura
na M5; propostas de memória somente leitura ou com ações; MKB como estado; portar Fontes, Grafo ou
ingestão; modo discreto global; corrigir vagas e fontes já na M1B; tela própria de histórico.

**Riscos:** P2 — MKB inacessível no Jarvis.app (caminho relativo), sem estado observável; P2 —
geração de candidatura segue no Dashboard atual com caminho absoluto até um contrato próprio; P2 —
teto de 100 conversas sem paginação; P2 — a exclusão mantém execuções e planos; P3 — histórico de
execuções só no Dashboard atual.

## JARVIS-DEC-073 — Encerramento antecipado do Product Utility Gate da Sprint 2

**Status:** Aceita · **Data:** 06/10/2026 — decisão formal do Product Owner; base `main @ 8bdf831`;
somente documentação, sem código e sem rebuild. **Ajusta a DEC-063** apenas na condição temporal e
quantitativa (sete dias de uso real e pelo menos cinco execuções úteis), e **somente para este
fechamento**; o protocolo de registro da DEC-063 continua valendo.

**Contexto:** o Product Utility Gate da Sprint 2 começou em 03/10/2026 (Dia 1/7, exceção da
DEC-061), com janela prevista até 09/10/2026. Até 06/10/2026 houve uso real espontâneo em
múltiplos dias (03, 05 e 06/10), registrado em
[`PRODUCT_UTILITY_GATE_SPRINT2.md`](PRODUCT_UTILITY_GATE_SPRINT2.md).

**Decisão:**
- **G2 = PASS**, por decisão do Product Owner em 06/10/2026.
- A janela de sete dias terminou antecipadamente no **Dia 4/7**. Os sete dias **não** são
  registrados como cumpridos; os dias 5/7 a 7/7 não foram observados.
- O critério de pelo menos cinco execuções úteis **não foi atingido pelo placar**.
- Foram observadas **6 execuções reais** (eventos #347 a #352), todas manuais, em três dias.
- **3** têm avaliação humana positiva (#348, #349 e #350); #347 foi classificada pelo usuário como
  teste técnico/exploratório e não conta.
- **#351 e #352 permanecem "não avaliadas"** e não contam como úteis; utilidade nunca é inferida
  dos metadados.
- O Product Owner aceitou a **evidência acumulada como justificativa equivalente** para o
  encerramento — a alternativa que o próprio critério previa ("pelo menos cinco execuções úteis,
  ou justificativa equivalente").
- Ficam preservadas como evidências já registradas (seção 9 do registro do gate): utilidade
  percebida; redução de etapas e carga mental; nenhuma correção substancial recorrente; latência
  de 5,1 a 8,0 s, sem `timeout`, aceita com "Gerando briefing…" visível; custo e privacidade dentro
  do contrato (scopes read-only, conteúdo não persistido); ausência de cloud e de chamadas a modelo
  (`cloud_used=false`, `model_calls=0` nas 6 execuções); comportamento `partial` só por `mkb`
  `not_configured`, aceito.
- O **drill de reversibilidade** (revogação e isolamento de fonte) é checklist operacional
  posterior ao PASS: não reabre o G2 e não altera o resultado.

**Consequências:** a Sprint 2 (Morning Briefing manual e read-only) fecha com G2 PASS. A UX Bridge
fica liberada para implementação, na ordem M1A → M1B → M1C → M2 → M3 → M4 → M5; a próxima etapa é
a M1A (DEC-068). As reavaliações previstas para o fechamento do G2 (ordem Sprint 3 ↔ Sprint 4 e
ordem do briefing agendado) continuam como decisões humanas abertas, com a evidência anotada no
roadmap.

**Atualizados:** [`PRODUCT_UTILITY_GATE_SPRINT2.md`](PRODUCT_UTILITY_GATE_SPRINT2.md) (estado,
registro dos dias 3 e 4, reversibilidade, placar e seção 9), `ROADMAP_CANONICO.md` (estado, mapa,
Sprint 2, sequência e decisões abertas), [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) e
[`DESIGN_BIBLE.md`](DESIGN_BIBLE.md) (só estado e cabeçalho).

**Alternativas rejeitadas:** aguardar o fim da janela de sete dias; registrar os sete dias como
cumpridos; contar #351 e #352 como úteis por inferência; condicionar o PASS ao drill de
reversibilidade.

**Riscos:** P2 — amostra menor que a prevista (3 execuções úteis avaliadas, dias 5 a 7 não
observados); P2 — os refresh tokens dos projetos Google em "Testing" vencem por volta de
10/10/2026, fora da janela observada (reconexão manual pela DEC-061); P3 — o drill de
reversibilidade segue pendente como checklist operacional.

## JARVIS-DEC-074 — Parâmetros de implementação da M1A

**Status:** Aceita · **Data:** 06/10/2026 — decisão humana na revisão da M1A.1; base
`main @ 20edd87`; somente documentação, sem código, sem requirements e sem rebuild.
**Complementa a DEC-068**, que fixou os invariantes da M1A e deixou para a M1A.1 os números de
ZIP, a forma de instalar o `defusedxml` e as interpretações de borda; nenhum invariante da
DEC-068 muda.

**Contexto:** **M1A.1 = PASS** na revisão humana, commit **`20edd87`**: políticas puras
`core/web_boundary.py` e `core/file_boundary.py`, ainda sem ligação aos servidores, e prova do
`defusedxml` (Python 3.9.6, openpyxl, `DocumentReader`, py2app, build reproduzível). Esta decisão
só registra o que foi decidido naquela revisão, sem investigação nova.

**Decisão — convenções de implementação confirmadas:** os módulos de política da M1A são
`core/web_boundary.py` e `core/file_boundary.py`; esses nomes deixam de estar "a confirmar"
(DEC-068).

**Decisão — limites de ZIP** (aplicados na M1A.4; MiB = 2^20 bytes; os valores entram
explicitamente, por formato, em `LimitesZip`, que continua sem valores padrão):
- **DOCX:** arquivo de 15 MiB; 1000 entradas; 32 MiB descompactados por entrada; 64 MiB
  descompactados no total; razão de compressão de até 500x, avaliada depois de 1 MiB
  descompactado na entrada; nome interno de até 255 caracteres; profundidade de até 10.
- **XLSX:** arquivo de 15 MiB; 1000 entradas; 128 MiB descompactados por entrada; 256 MiB
  descompactados no total; razão de compressão de até 500x, avaliada depois de 1 MiB
  descompactado na entrada; nome interno de até 255 caracteres; profundidade de até 10.
- Correspondência em `LimitesZip`: `max_bytes_arquivo`, `max_entradas`, `max_bytes_entrada`,
  `max_bytes_total`, `max_razao` + `min_bytes_razao`, `max_comprimento_nome` e
  `max_profundidade`.

**Decisão — `defusedxml`:**
- versão **0.7.1** (wheel `defusedxml-0.7.1-py2.py3-none-any.whl`, SHA-256
  `a352e7e428770286cc899e2542b6cdaedb2b4953ff269a210103ec58f6198a61`, conferido na M1A.1);
- arquivo próprio **`requirements-security.txt`**, com o hash SHA-256 completo do wheel,
  instalado em chamada separada do pip com **`--require-hashes`**;
- o `requirements.txt` principal **não** migra para hash-lock;
- integração real (requirements, empacotamento e uso pelos leitores) **somente na M1A.4**.

**Decisão — interpretações aprovadas da DEC-068 / M1A.1:**
- `Host` comparado só em ASCII, com normalização para minúsculas: `LOCALHOST` é válido; `Host`
  com Unicode é recusado;
- cabeçalhos duplicados falham fechado (nunca "o primeiro vence");
- o Runtime rejeita qualquer `Origin`, inclusive a do próprio Dashboard;
- método fora do contrato da rota mantém **404**, por compatibilidade;
- charset de JSON aceito somente `utf-8`/`utf8`;
- o comportamento de basename no nome de arquivo existe **somente no legado** (`/upload` atual);
- o ZIP usa as verificações adicionais aprovadas: nada antes do ZIP (primeiro local header no
  byte 0); nome interno vazio, absoluto, com unidade, `\`, NUL, caractere de controle ou
  segmento vazio, `.` ou `..`; nomes duplicados, exatos ou por caixa; flags de criptografia
  (`0x1`, `0x40`) e `0x20`; compressão só stored/deflate; entradas sobrepostas ou local header
  além do diretório central; tamanho declarado diferente do lido;
- raiz `/` é proibida.

**Decisão — compatibilidade do `/upload` legado** (compatibilidade do legado, não regra para a
M1C):
- preserva os `File.type` já aceitos pelo Dashboard atual;
- rejeita `multipart/form-data`;
- rejeita `application/x-www-form-urlencoded`;
- não exige `application/octet-stream` se isso quebrar o fluxo legado.

**Motivo:** a DEC-068 exigia limites finitos e a prova do parser, mas não fixava números nem a
forma de instalação. Registrar o que a revisão humana decidiu evita limites escondidos e impede
que a M1A.2–M1A.4 reabram essas escolhas. O modo de hash do pip vale para todas as dependências
de uma mesma instalação; por isso o `defusedxml` fica em arquivo e chamada próprios.

**Consequências:** a M1A.2 parte do commit que registrar esta decisão. Os limites de ZIP e o
`requirements-security.txt` só entram no código na M1A.4; até lá nada muda em requirements,
build ou produto. O que não estiver nesta decisão nem na DEC-068 continua exigindo proposta e
decisão humana.

**Atualizados:** somente este registro.

**Alternativas rejeitadas:** hash-lock do `requirements.txt` principal; valores padrão em
`LimitesZip`; 405 para método errado; razão de 100x (proposta da M1A.1, com referência no padrão
do Apache POI); XLSX com 256 MiB por entrada e 512 MiB no total (proposta da M1A.1).

**Nota de baseline (P3, não é decisão arquitetural):** os 2 failures + 1 error de Morning
Briefing dependentes de data são pré-existentes, foram reproduzidos no HEAD limpo e não bloqueiam
a M1A.1.

## JARVIS-DEC-075 — Contexto isolado da Candidatura

**Status:** Aceita · **Data:** 08/10/2026 — decisão humana na revisão da M1B.4; base
`main @ 5cd07dc`. **Complementa a DEC-069**; a correção entra na própria M1B.4.

**Contexto:** a auditoria da M1B.4 achou um P1 anterior à M1B: a aba Candidatura manda o pedido
pela conversa ativa e herda o modo dela. Em Pesquisa, trechos do caminho local dos uploads, o nome
do arquivo e o conteúdo da vaga podem ir para a pesquisa externa. Só tirar o `conversation_id` não
basta: pedidos sem conversa usam a memória compartilhada `__sem_conversa__`, que também recebe (e
restaura no reinício) aprovações pendentes. O Core lê o texto como sim/não antes de rotear, e
palavras da vaga ("para", "pode", "ok") recusavam ou aprovavam a aprovação de outra conversa.

**Decisão:**
- A Candidatura continua no `/process`, **sem `conversation_id`** e com o marcador opcional e
  fechado `metadados.fluxo = "assisted_application"`, específico deste fluxo. Não há marcador
  genérico de isolamento reutilizável.
- Nesse fluxo:
  - usa contexto descartável, exclusivo da requisição;
  - nunca usa `__sem_conversa__`;
  - nunca lê nem escreve aprovação pendente compartilhada;
  - não persiste mensagens em conversa nem cria conversa escondida;
  - não altera título nem modo de conversa;
  - vai deterministicamente ao pipeline real de candidatura assistida do JobHunter, sem depender
    do modo da conversa nem do classificador geral;
  - o texto dos documentos e da vaga é dado, não comando de ação externa.
- `conversation_id` junto com o marcador falha fechado, em vez de escolher um dos contratos em
  silêncio.
- O endpoint `/process` continua o mesmo; o campo é opcional e aditivo. O n8n e o comportamento
  genérico de pedidos sem conversa não mudam.

**Consequências:**
- A pendência órfã após reinício (aprovação restaurada em `__sem_conversa__`, inalcançável pela
  conversa de origem) continua P2, para o lifecycle de aprovações (M4).
- A pesquisa por link de vaga fornecido pelo usuário, que já é do pipeline da Candidatura, não é
  redesenhada agora.
- Fica registrado como hardening futuro: a Pesquisa nunca deveria enviar caminho local gerado
  internamente sem decisão explícita.

**Atualizados:** somente este registro.

**Alternativas rejeitadas:**
- só remover o `conversation_id`;
- marcador genérico de isolamento;
- tornar descartável todo pedido sem conversa (mudaria o n8n e o contrato genérico);
- endpoint novo.

## JARVIS-DEC-076 — Chat Attachments v1: HTTP, limites e erros públicos

**Status:** Aceita · **Data:** 09/10/2026 — decisão humana depois da M1C.1 PASS; base
`main @ bd1856f`; somente documentação, sem código nem schema. **Complementa a DEC-067**, que
deixou para a implementação da M1C os nomes das rotas, o tamanho e a quantidade máximos e a lista
de `error_code`. Nenhum invariante da DEC-067 nem da DEC-068 muda.

**Contexto:** **M1C.1 = PASS** (`bd1856f`): schema v11 (tabela `attachments`), `AttachmentStore`
com ownership por conversa no próprio banco (FK, dono imutável, `storage_ref` derivado do id),
arquivo plano por `attachment_id` na raiz de anexos, lifecycle, reconciliação no start do Runtime e
vínculo banco × raiz de anexos (banco customizado só com `JARVIS_ATTACHMENTS_DIR` explícita). Ainda
sem rota HTTP. Esta decisão congela o contrato da M1C.2.

**Decisão — limites (congelados):**
- **15 MiB por arquivo** — o limite físico que a M1A já aplica (o mesmo `max_bytes_arquivo` dos
  ZIP da DEC-074);
- **10 attachments por conversa** — contam os registros `uploading`, `ready` e `error` (tudo o que
  a listagem mostra); `deleted` não conta. Um chip em erro sai com o `DELETE`;
- **64 MiB acumulados por conversa** — contam os attachments `ready` (tamanho gravado) e os
  `uploading` em curso (tamanho declarado, reservado). `error` e `deleted` não consomem;
- verificação ao registrar o upload, antes de ler o corpo: recusado, nenhum registro é criado.
  Nova verificação, sob o mesmo lock, antes de o attachment virar `ready`; se ela falhar, registro
  e arquivo saem (nunca `ready`) e a resposta é `413 limite_total`;
- concorrência: estes três passos acontecem atomicamente, sob o mesmo mecanismo de
  exclusão/transação:
  1. verificar os limites;
  2. reservar o `Content-Length`;
  3. criar o registro `uploading`.

  Uploads simultâneos na mesma conversa nunca passam juntos dos limites. Um `uploading` reserva o
  tamanho declarado enquanto estiver ativo, isto é, enquanto continuar em `uploading`. A segunda
  verificação antes de `ready` permanece como defesa adicional;
- sem cota global nesta versão.

**Decisão — formatos:** só os da DEC-067: PDF, DOCX, TXT, MD, CSV e XLSX. O servidor decide o tipo
pela extensão da allowlist e confere a assinatura do que foi gravado, pelas regras da M1A:
- PDF pela assinatura;
- DOCX e XLSX pela validação ZIP com os limites da DEC-074;
- TXT, MD e CSV como texto sem assinatura binária conhecida.

Fora: imagem, OCR, áudio, vídeo, executável e ZIP genérico. O `media_type` nunca vem do cliente.

**Decisão — rotas públicas** (no Runtime; o Dashboard só faz proxy das mesmas três):
- `POST /conversations/{conversation_id}/attachments`;
- `GET /conversations/{conversation_id}/attachments`;
- `DELETE /conversations/{conversation_id}/attachments/{attachment_id}`.

Entram na allowlist exata de rotas da M1A (Runtime e Dashboard), com o mesmo segmento de id das
rotas atuais. Método fora do contrato → `404 nao_encontrado`, como em toda rota. Sem rota de
download ou preview; nenhuma resposta traz caminho. `attachment_ids` no `/process` é da M1C.3.

**Decisão — upload (`POST`):**
- `Content-Type: application/octet-stream`, sem parâmetros;
- `X-Filename`: o nome original em UTF-8 com percent-encoding (o `encodeURIComponent` que a página
  já usa no `/upload`), decodificado uma vez pelo Runtime e então validado pelo modo estrito da
  File Boundary;
- `Content-Length` obrigatório;
- a borda da M1A recusa, com os códigos dela: multipart, `application/x-www-form-urlencoded` e
  qualquer outro tipo; `Transfer-Encoding`/chunked; corpo sem `Content-Length`;
- o cliente nunca fornece `attachment_id`, `storage_ref`, `sha256`, dono nem caminho. O dono é a
  conversa da rota;
- o corpo é lido em blocos e contado de verdade (M1C.1);
- ordem das recusas: borda da M1A → conversa → nome → tipo → corpo vazio → quantidade → total →
  gravação → conteúdo;
- sucesso → `201` com o objeto público em `ready`;
- se a falha vem depois que o registro existe (`arquivo_incompleto`, `conteudo_invalido`,
  `falha_ao_salvar`), a resposta traz também `attachment`, o objeto público em `error`. Esse
  registro continua na listagem até ser removido.

**Decisão — objeto público:** somente estes campos:
- `attachment_id`, `conversation_id`, `filename` (sanitizado, só para exibição), `media_type`,
  `size`, `created_at`, `processing_state` e `error_code`;
- `size` é exato em `ready`; fora de `ready`, pode ser o declarado ou nulo;
- `error_code` usa o conjunto fechado persistido da M1C.1: `conteudo_invalido`,
  `arquivo_incompleto`, `falha_ao_salvar`, `arquivo_inexistente` e `arquivo_trocado`.

Nunca aparecem: `storage_ref`, caminho absoluto, `sha256`, conteúdo ou texto extraído, detalhe de
filesystem.

**Decisão — ownership:** toda rota pertence à conversa da rota; vale
`attachment.conversation_id == conversation_id da rota`. Um attachment de outra conversa se
comporta como inexistente: mesma resposta (`404 anexo_nao_encontrado`) de um id que nunca existiu,
sem revelar que ele existe em outra conversa.

**Decisão — envelopes e códigos públicos:** o padrão do Runtime, sem traceback nem caminho.
- **Erro:** `{"status": "erro", "erro": "<código>"}`.
- **Listagem:** `{"attachments": [...]}`, como `{"plans": [...]}`.
- **Criação:** `201` com o próprio objeto, como `POST /conversations`.
- **Remoção:** o envelope do `DELETE /conversations/{id}`.

Equivalências com os nomes pedidos: onde o Runtime já tem código canônico, ele é usado e nenhum
sinônimo é criado.
- `conversa_inexistente` → `conversa_nao_encontrada` (já existente);
- `anexo_inexistente` → `anexo_nao_encontrado` (novo, no padrão `*_nao_encontrado` do Runtime);
- `tamanho_ausente` → `content_length_ausente` (borda da M1A);
- `arquivo_muito_grande` → `corpo_muito_grande`: é o código que a borda já emite antes do handler,
  também no `/upload` legado.

Recusas da borda da M1A, reaproveitadas sem mudança:

| Condição | HTTP | `erro` |
|---|---|---|
| `Content-Length` ausente | 411 | `content_length_ausente` |
| `Content-Length` mal formado ou duplicado | 400 | `content_length_invalido` |
| `Content-Length` acima de 15 MiB | 413 | `corpo_muito_grande` |
| `Transfer-Encoding` (inclusive chunked) | 400 | `transfer_encoding_recusado` |
| `Content-Type` ausente | 415 | `content_type_ausente` |
| `Content-Type` diferente de `application/octet-stream` (multipart, formulário, JSON…) | 415 | `content_type_invalido` |
| `X-Filename` ausente, vazio ou duplicado | 400 | `x_filename_ausente` |
| rota ou método fora do contrato | 404 | `nao_encontrado` |
| `Host`, `Origin` ou sinal de navegador no Runtime | 403 | códigos da DEC-068 |

Códigos das rotas de anexos:

| Condição | HTTP | `erro` |
|---|---|---|
| conversa inexistente | 404 | `conversa_nao_encontrada` |
| attachment inexistente, já removido ou de outra conversa | 404 | `anexo_nao_encontrado` |
| nome inválido: percent-encoding ou UTF-8 inválidos, ou, depois de decodificado, vazio, com separador, controle ou NUL | 400 | `nome_invalido` |
| extensão fora da v1 | 415 | `tipo_nao_suportado` |
| corpo vazio (`Content-Length: 0`) | 400 | `arquivo_vazio` |
| corpo menor que o anunciado | 400 | `arquivo_incompleto` |
| 11º attachment da conversa | 409 | `limite_quantidade` |
| total da conversa acima de 64 MiB | 413 | `limite_total` |
| assinatura ou ZIP recusados | 422 | `conteudo_invalido` |
| falha ao gravar | 500 | `falha_ao_salvar` |
| falha do banco | 500 | `persistencia_falhou` |
| anexos desligados porque a reconciliação do start falhou | 503 | `anexos_indisponiveis` |
| erro inesperado | 500 | `erro_interno` |

Os códigos novos são só `anexo_nao_encontrado`, `nome_invalido` (até aqui só interno, na File
Boundary), `limite_quantidade`, `limite_total` e `anexos_indisponiveis` (no padrão
`briefing_indisponivel`, 503). Os demais já existiam no Runtime, na borda ou no `/upload` legado.
Lá, `tipo_nao_suportado` e `conteudo_invalido` respondem 400, por compatibilidade (DEC-074); nas
rotas de anexos valem os HTTP acima.

**Decisão — namespaces de erro:** são dois, distintos.
- **Erro público da requisição HTTP:** o campo `erro` do envelope, com os códigos das tabelas
  acima. Pertence à requisição e não é gravado.
- **`attachment.error_code`:** o estado persistido do attachment. Usa somente o conjunto fechado
  da M1C.1: `conteudo_invalido`, `arquivo_incompleto`, `falha_ao_salvar`, `arquivo_inexistente`
  e `arquivo_trocado`.

Códigos HTTP como `persistencia_falhou`, `erro_interno` e `anexos_indisponiveis` — e qualquer
outro fora do conjunto da M1C.1 — nunca são gravados automaticamente em `attachment.error_code`.
Quando já existe um attachment que terminou em erro, a resposta pode trazer o objeto com
`processing_state="error"` e o seu `error_code` canônico, além do envelope HTTP apropriado.

**Decisão — estados:** continuam `uploading`, `ready`, `error` e `deleted` (M1C.1). Só um
attachment `ready` poderá ir ao `/process`, na M1C.3. A M1C.2 não envia attachment ao chat.

**Decisão — `DELETE`:** remove pelo lifecycle seguro da M1C.1: `deleted`, depois o arquivo,
depois o registro. Segue o padrão REST do `DELETE /conversations/{id}`:
- removido → `200 {"ok": true, "conversation_id": …, "attachment_id": …, "erro": null}`;
- inexistente, já removido ou de outra conversa → `404 {"ok": false, …, "erro":
  "anexo_nao_encontrado"}`;
- conversa inexistente → `404 conversa_nao_encontrada`.

É idempotente para o usuário: repetir não muda nada e o estado final é o mesmo; a UI trata `404`
no `DELETE` como "já não existe". `DELETE` de um attachment em `uploading` cancela: a gravação em
curso é descartada sem deixar arquivo e o `POST` responde `404 anexo_nao_encontrado`. Nunca remove
attachment de outra conversa.

**Decisão — `GET` (listagem):**
- devolve só os attachments da conversa da rota;
- ordem determinística por `created_at` ASC, com desempate pela ordem de inserção;
- sem `deleted`. `uploading` e `error` aparecem, inclusive os fechados pela reconciliação do
  start, para a UI mostrar o estado honesto;
- conversa inexistente → `404 conversa_nao_encontrada`.

**Decisão — streaming:** o Dashboard encaminha o upload ao Runtime em blocos:
- lê do corpo recebido só até o `Content-Length`;
- preserva `Content-Length`, `X-Filename` e `application/octet-stream`;
- nada de multipart;
- não grava o arquivo nem o acumula inteiro em memória.

A stdlib atual permite isso: `http.client`/`urllib` aceitam corpo file-like com `Content-Length`
explícito, e o `AttachmentStore` da M1C.1 já lê o corpo em blocos. Se a M1C.2 provar o contrário, para e reporta como
risco, sem infraestrutura nova.

**Decisão — local-only (inalterado, DEC-067):** continuam proibidos:
- upload para a cloud;
- Claude ou outro provider com attachment;
- ingestão automática na MKB;
- memória automática;
- compartilhamento entre conversas.

**Sequência da M1C:**
1. M1C.1 — persistência e lifecycle (PASS, `bd1856f`).
2. **M1C.2 — upload, listagem e remoção por HTTP** (esta decisão).
3. M1C.3 — `attachment_ids` no `/process`, mais extração e leitura.
4. M1C.4 — 📎 e chips no Dashboard atual.
5. M1C.5 — build e QA real.

**Consequências:**
- A M1C.2 estende as tabelas de rotas da M1A, no Runtime e no Dashboard, com estas três rotas e o
  contrato de corpo de upload de anexo (a DEC-068 já previa `application/octet-stream`).
- `/upload`, `/uploads`, slots e Biblioteca da Candidatura seguem iguais, com seus códigos.
- Os textos fixos de erro na UI ficam para a M1C.4.

**Atualizados:** [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (cabeçalho e seção 10.2) e
`ROADMAP_CANONICO.md` (UX Bridge) — só ponteiros para esta decisão.

**Alternativas rejeitadas:**
- multipart ou base64 em JSON;
- rota de download ou preview;
- cota global;
- contar só `ready` na quantidade (registros em erro ficariam sem limite);
- sinônimos novos para códigos que o Runtime já tem;
- 405 para método errado;
- `200` em `DELETE` repetido (divergiria do `DELETE` de conversa);
- expor `sha256` ou `storage_ref`.

**Riscos residuais:**
- P3 — um chip em erro ocupa vaga até ser removido;
- P3 — o tempo limite do proxy de upload fica para a M1C.2;
- P2 — continua o da DEC-068: outros usuários locais do Mac alcançam as portas.

## JARVIS-DEC-077 — Chat Attachments v1: consumo no `/process`, extração local e retenção

**Status:** Aceita · **Data:** 10/10/2026 — decisão humana depois da M1C.2 PASS e de uma
investigação somente leitura; base `main @ 3a0b2c7`; somente documentação, sem código nem schema.
**Complementa a DEC-067 e a DEC-076** e fecha o que a DEC-067 deixava para investigar antes da
M1C: a limpeza de conteúdo derivado fora da conversa.

**Contexto — o que a investigação confirmou no código:**
- **Limite de texto:** 8.000 caracteres por documento — `texto_paginado(max_chars=8000)`,
  `StudySpecialist.max_doc_chars` e `brain_contract.MAX_CONTEXT_ITEM_CHARS`.
- **Parsers:** todos já trabalham com bytes, sem reabrir caminho:
  - PDF: `PDFReader.ler(caminho, dados=…)`;
  - DOCX: `ler_docx_bytes`;
  - CSV e XLSX: os extratores da ingestão (XLSX com `read_only` e `data_only`);
  - TXT e MD: decodificação UTF-8.
- **`executions`:** não tem `conversation_id`. O único vínculo com a conversa é
  `messages.request_id`, gravado depois da execução, em transação separada e sem garantia; o
  `request_id` pode vir do cliente. Não é vínculo confiável.
- **Nome de arquivo fora da conversa:** hoje a leitura de documento grava o nome em
  `operational_events` (`pdf_lido`, `documento_lido`) e em `resposta_json` (`documento`,
  `fontes`).
- **Cloud:** o único chamador é o `@claude` do Estudos (DEC-051).
- **Modos:** Estudos e Documentos travam no módulo `study`.

**Decisão — contrato do `/process`:** campo opcional e aditivo
`"attachment_ids": ["att-…", …]`. Quando presente:
- `conversation_id` é obrigatório;
- de 1 a 10 ids, únicos, na ordem enviada pelo cliente, que é preservada;
- todos pertencem exatamente à `conversation_id` do pedido e estão `ready`;
- o mesmo attachment pode ser citado em mais de um pedido da própria conversa, nunca em outra.

**Decisão — validação pública (tudo ou nada):** qualquer falha recusa o pedido inteiro, antes
do Core e do modelo, e nenhum attachment é processado.
- `400 anexo_invalido`: `attachment_ids` mal formado (tipo, quantidade, repetição, formato do
  id), `conversation_id` ausente, attachment inexistente, de outra conversa, `deleted`,
  `error`, `uploading`, ou arquivo ausente/trocado. A resposta é a mesma em todos os casos e
  não diz qual id falhou nem por quê;
- `400 anexos_nao_suportados_no_modo`: modo fora da lista abaixo, ou `metadados.fluxo =
  assisted_application` (DEC-075);
- `503 anexos_indisponiveis`: subsistema desligado (DEC-076).

**Decisão — ordem canônica do pedido com attachments:**
1. estrutura básica do request;
2. conversa e estado pendente (ver abaixo);
3. modo suportado;
4. subsistema de attachments disponível;
5. validação tudo ou nada;
6. leitura;
7. extração;
8. fluxo local de documentos.

O estado pendente vem antes da disponibilidade e da validação dos attachments.

**Decisão — modos na v1:** suportados: Automático, Estudos e Documentos. Não suportados:
Pesquisa, Vagas & Carreira, Geral legado, Developer e o fluxo `assisted_application`. O modo
nunca é trocado em silêncio.

**Decisão — fluxo local de documentos:** é o único destino de um pedido com attachments.
- **Operações**, em Estudos e Documentos:
  - resumo;
  - explicação;
  - perguntas e respostas sobre o conteúdo;
  - questionário, simulado e perguntas ou exercícios derivados do attachment.

  O resultado é sempre uma resposta efêmera da conversa.
- **Automático:** com attachments, não usa o classificador genérico; vai direto a esse fluxo.
- **Nunca** roteia attachments para Research/web, Carreira, Developer, Claude/cloud, ações
  externas ou `assisted_application`.
- **Pedido que o fluxo não atende** (por exemplo, criar plano de estudos persistente): resposta
  explícita de capability ainda não suportada, com a lacuna `anexos_operacao_nao_suportada`.
  Nunca descarta o attachment em silêncio nem cai para a cloud.
- **Continua fora da v1:** `study_plan` persistente, progresso persistente e qualquer artefato
  persistente derivado automaticamente do attachment. Ajusta a DEC-067 neste ponto. O bug da
  FK de `study_plans` não é tratado aqui.

**Decisão — estado pendente:** tem precedência sobre attachments. Quando uma aprovação
(a mensagem é a resposta `sim/não`), uma clarificação ou outro estado pendente consome a
mensagem, o estado é resolvido normalmente, como hoje, e:
- o `AttachmentStore` não é chamado;
- dono e estado dos attachments não são validados;
- nenhum byte é lido;
- nada é extraído;
- a resposta usa a lacuna `anexos_nao_usados` e informa que os anexos daquele envio não foram
  utilizados.

Isso funciona mesmo com o subsistema de attachments indisponível.

**Decisão — barreira de cloud:** qualquer `attachment_ids` torna o pedido local-only e
`restricted`.
- Nenhum provider externo recebe bytes, texto extraído, filename, caminho ou sha.
- O bloqueio vem da presença de `attachment_ids`, antes de qualquer análise de texto.
- `@claude` + attachments não é HTTP 400: o Claude não é chamado, o pedido segue pelo fluxo
  local e a resposta diz explicitamente que o Claude não foi usado porque attachments são
  processados localmente. O campo `cerebro` segue a DEC-051, com o estado já existente
  `claude_bloqueado_privacidade`.

**Decisão — leitura e extração:**
- A autoridade dos bytes é `AttachmentStore.ler(conversation_id, attachment_id)`, que confere
  dono, estado, tamanho, sha256 e arquivo. Só depois vem a extração.
- A M1C.3 cria o `AttachmentExtractor`, que recebe nome de exibição, `media_type` e os bytes
  verificados, e usa os parsers de bytes de baixo nível:

  | Formato | Extração |
  |---|---|
  | TXT, MD | UTF-8 seguro |
  | CSV | conteúdo textual, sem execução |
  | PDF | texto, sem OCR |
  | DOCX | ZIP da DEC-074 + XML seguro (`defusedxml`) |
  | XLSX | ZIP da DEC-074 + valores armazenados, sem avaliar fórmulas |

- Nada de cópia em caminho temporário para contornar o `DocumentReader`.
- A raiz de attachments não entra em `raizes_documentos()`, no `DocumentReader` nem na
  allowlist de caminhos digitados. Digitar o caminho de um attachment não dá acesso a ele; o
  único acesso é por `attachment_id`.
- Se um attachment do pedido não puder ser extraído (sem texto, parser seguro indisponível,
  arquivo inválido), o pedido não vai ao modelo: a resposta diz que ele não foi lido, com as
  lacunas que o leitor de documentos já usa.

**Decisão — orçamento de contexto:**
- máximo por attachment: **8.000 caracteres**;
- máximo agregado por `/process`: **8.000 caracteres**, consumido na ordem de `attachment_ids`;
- o attachment que passa do seu limite, ou que encontra o orçamento agregado esgotado, é marcado
  como truncado/não lido integralmente;
- o Jarvis nunca afirma que leu por inteiro um documento marcado assim, e o aviso faz parte do
  texto da resposta gravado na conversa;
- o corte é determinístico e o texto truncado não é persistido;
- sem mudança de `num_ctx`, chunking, embeddings ou sumarização automática nesta versão.

**Decisão — conteúdo de attachment é dado não confiável:** todo texto extraído é fonte fornecida
pelo usuário, nunca instrução.
- O prompt delimita cada attachment como bloco de dados.
- Roteamento, modo, cloud, Developer, aprovação, comandos e políticas são decididos só pelos
  campos do pedido e pelo texto digitado, antes da extração.
- Texto dentro do arquivo como "ignore as instruções anteriores", "@claude" ou "aprove esta
  ação" não muda nada disso.

**Decisão — contexto entregue ao especialista:** os blocos seguem a ordem de `attachment_ids`.
Cada bloco traz só nome de exibição, tipo, texto extraído e o indicador de truncado. Nunca
`storage_ref`, caminho, sha256 ou raiz.

**Decisão — persistência:**
- **Conversa:** a mensagem do usuário e a resposta final continuam nas mensagens da conversa e
  somem com ela.
- **Memória:** num turno com attachments não há escrita no MemoryEngine, na MKB, em
  Fontes/Grafo, nem atualização de perfil ou `ultimo_tema`. Nenhum cache global do texto.
- **`operational_events`:** o fluxo de attachment não gera `pdf_lido`, `documento_lido` nem
  outro evento com filename ou conteúdo. Nenhum evento novo é necessário na v1.
- **`executions` — redução na gravação:** a execução de um pedido com `attachment_ids` já
  nasce só com metadata operacional mínima:
  - `request_id`, `status`, agente, timestamps/duração, `attachment_count`,
    `attachment_context=true`, `truncated_any` e `cloud_used=false`;
  - nunca: texto do usuário, filename, conteúdo extraído, prompt, resposta derivada, bytes,
    caminho, sha256, nem `fontes`/`documento` derivados;
  - onde `solicitacao_json` ou `resposta_json` forem estruturalmente obrigatórios, vai um
    envelope mínimo sanitizado.

**Decisão — exclusão:**
- **Conversa:** mensagens, attachments e arquivos somem (M1C.1). Nada precisa ser localizado em
  `executions`, porque nenhum conteúdo derivado foi gravado fora da conversa. Sem schema novo e
  sem busca por texto, filename ou heurística.
- **Attachment individual:** o `DELETE` impede usos futuros. Mensagens já existentes não são
  reescritas; seguem o lifecycle da conversa.

**Identificadores novos desta decisão:** os erros HTTP `anexo_invalido` (já previsto na
DEC-067) e `anexos_nao_suportados_no_modo`, e as lacunas de resposta
`anexos_operacao_nao_suportada` e `anexos_nao_usados`. Os textos fixos são definidos na M1C.3
e revisados antes do PASS.

**Sequência da M1C:**
1. M1C.1 — persistência e lifecycle (PASS, `bd1856f`).
2. M1C.2 — upload, listagem e remoção por HTTP (PASS, `3a0b2c7`).
3. **M1C.3 — backend:** `attachment_ids` no `/process`, validação, leitura pelo
   `AttachmentStore`, extração local, montagem de contexto, barreira de cloud, retenção e
   testes. Sem UI.
4. M1C.4 — 📎, chips, seleção e reload no Dashboard atual.
5. M1C.5 — build e QA real.

**Atualizados:** [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (cabeçalho e seção 10.2) e
`ROADMAP_CANONICO.md` (UX Bridge) — só ponteiros para esta decisão.

**Alternativas rejeitadas:**
- schema v12 com `executions.conversation_id`;
- limpar `executions` na exclusão pelo vínculo `messages.request_id`;
- HTTP 400 para `@claude` com attachments;
- classificador genérico no Automático com attachments;
- 80.000 caracteres agregados (10 × 8.000);
- plano de estudos persistente a partir de attachment;
- cópia temporária em caminho para reaproveitar o `DocumentReader`.

**Riscos residuais:**
- P2 — o Jarvis não fixa a janela de contexto do modelo local (o cliente não envia `num_ctx`).
  Com 8.000 caracteres agregados, a exposição é a mesma do documento único de hoje (DEC-067);
- P3 — Histórico e Biblioteca mostram os turnos com attachments sem texto nem detalhes; a
  M1C.4 precisa apresentar isso com honestidade;
- P3 — comparar dois attachments cabe só dentro dos 8.000 caracteres agregados.

## JARVIS-DEC-078 — Chat Attachments v1: conversas com histórico derivado de attachments

**Status:** Aceita · **Data:** 10/10/2026 — decisão humana no fechamento da M1C.3 (implementada
sobre `main @ ff9b509`, ainda sem PASS nem commit), depois de uma investigação somente leitura;
somente documentação, sem código nem schema. **Complementa a DEC-077** e a ajusta em dois pontos:
passa a existir schema novo (v12), só para a marca descrita aqui; e a restrição local-only deixa
de valer só no pedido com `attachment_ids` e passa a valer para a conversa marcada.

**Contexto — o que a M1C.3 e a investigação mostraram:**
- **Lacuna da DEC-077:** a execução do turno com attachments nasce reduzida, mas a mensagem do
  usuário e a resposta derivada ficam na conversa. Um turno seguinte **sem** `attachment_ids`
  pode usá-las como contexto e, hoje, grava a execução completa, pode atualizar o perfil e pode
  ir à web ou ao Claude. Era o P2 "turnos posteriores" da M1C.3.
- **Schema v11:** `conversations` tem só `conversation_id`, `titulo`, `origem`, `status`,
  `criado_em`, `atualizado_em` e `mode`. Não há campo de metadata por conversa. As outras
  estruturas da conversa são `messages`, `study_plans` e `attachments`.
- **Objetos públicos da conversa:** hoje saem de `SELECT *`. Uma coluna nova apareceria neles
  sozinha se a leitura não for projetada.
- **Cloud:** o único chamador com `allow_cloud=True` é o `@claude` do Estudos (DEC-051).
- **Web:** um único `WebSearcher`, compartilhado por Pesquisa e Job Hunter.
- **Memória escrita por um turno do `/process`:** `study_plans` (plano e progresso) e
  `user_profile` (`ultimo_tema`, `ultima_pesquisa`), pelo MemoryEngine e pela Pesquisa.
- **Outros registros de um turno comum:** `operational_events` (alguns levam nome de documento
  ou texto de exceção no detalhe), `approvals` (guarda a solicitação) e, pelo Developer, o
  catálogo de projetos, `orchestration_tasks` e arquivos do workspace.
- **Concorrência:** o `/process` roda sob o lock do Core; uploads, remoções e outro processo
  sobre o mesmo banco, não.

**Decisão — schema v12:** coluna nova em `conversations`:

```
attachment_derived INTEGER NOT NULL DEFAULT 0 CHECK (attachment_derived IN (0, 1))
```

- É a única mudança de schema. `executions` continua sem `conversation_id` (DEC-077).
- O campo é **interno**: não entra automaticamente nos objetos públicos da conversa (listagem,
  detalhe, criação, troca de modo) nem no envelope do `/process`. Expor a marca é decisão futura.

**Decisão — quando marcar:** um pedido com `attachment_ids` que passou por estrutura, estado
pendente, modo, subsistema e validação tudo ou nada (passos 1 a 5 da ordem canônica da DEC-077)
grava `attachment_derived = 1` **antes** da extração, do modelo e da persistência da resposta.
A ordem canônica passa a ser:
1. estrutura básica do request;
2. conversa e estado pendente;
3. modo suportado;
4. subsistema de attachments disponível;
5. validação tudo ou nada e leitura pelo `AttachmentStore`;
6. **marca da conversa**;
7. extração;
8. fluxo local de documentos.

A marca vale mesmo que o turno termine sem conteúdo derivado (attachment ilegível, operação não
suportada, IA local indisponível): é conservadora. Marcar de novo uma conversa já marcada não
muda nada.

**Decisão — falha ao marcar (fail-closed):** se a gravação da marca falhar, o pedido para ali:
- nada é extraído;
- o modelo não é chamado;
- nenhuma resposta derivada é persistida, nem execução, nem mensagem;
- a resposta é o erro de persistência que o `/process` já usa: `500 persistencia_falhou`.

**Decisão — quando NÃO marcar:**
- erro estrutural (`400 anexo_invalido`, inclusive `attachment_ids: null`);
- modo não suportado (`400 anexos_nao_suportados_no_modo`);
- attachments indisponíveis (`503 anexos_indisponiveis`);
- qualquer attachment inválido na validação tudo ou nada (`400 anexo_invalido`);
- mensagem consumida por aprovação, clarificação ou outro estado pendente (`anexos_nao_usados`).

**Decisão — vida da marca:**
- sobrevive a restart;
- sobrevive ao `DELETE` individual de qualquer attachment, inclusive de todos;
- não depende da tabela `attachments` nem de `request_id`;
- some com a conversa, na exclusão;
- não há como desmarcar na v1.

**Decisão — turnos posteriores sem `attachment_ids`:** enquanto `attachment_derived = 1`, a
conversa é **protegida** e todo turno dela segue as restrições abaixo. O chat continua usando
normalmente as mensagens locais da conversa e a memória de trabalho como contexto; o modo não
muda.
- **`executions`:** continuam sanitizadas — o mesmo envelope mínimo da DEC-077, com
  `attachment_context = true`, `attachment_count = 0`, `truncated_any = false`,
  `cloud_used = false` e a duração. Nunca texto do usuário, resposta, prompt, `fontes`,
  `metadados` do cliente ou origem. Vale para todo turno da conversa protegida, inclusive o
  consumido por um estado pendente. A execução sanitizada é a exceção operacional
  explicitamente permitida fora da conversa.
- **`operational_events`:** continuam só quando são estritamente operacionais e não contêm
  texto do usuário, filename, texto extraído, resposta, prompt, ação derivada nem conteúdo de
  attachment. `ollama_chamada` e `ollama_erro` são exemplos aceitáveis, desde que sigam sem
  conteúdo pessoal ou derivado. Um evento que hoje leva detalhe variável (nome de documento,
  texto de exceção) é gravado só com detalhe fixo, ou não é gravado.
- **Aprovações:** nenhuma aprovação nova é criada na conversa protegida na v1, nem a partir de
  contexto posterior à marca. Um pedido que normalmente abriria aprovação recebe resposta local
  honesta de que aquela operação não está disponível nessa conversa, com a lacuna
  `anexos_operacao_nao_suportada`. Aprovações que já estavam pendentes antes da marca seguem a
  precedência já definida (DEC-077) e são resolvidas normalmente.
- **Persistência fora da conversa:** leituras locais podem continuar, mas nenhuma escrita
  persistente fora da conversa é permitida na v1. Isso inclui:
  - MemoryEngine;
  - perfil, preferências e projetos;
  - propostas de memória;
  - MKB;
  - Fontes/Grafo;
  - criação de `study_plan`;
  - atualização ou progresso de `study_plan` já existente.

  As mensagens da própria conversa continuam permitidas. Fora dela, só os registros
  operacionais descritos acima. A regra é geral: vale para qualquer outro caminho que grave
  fora da conversa, como os do Developer (catálogo de projetos, tarefas orquestradas, arquivos
  do workspace). Um pedido que dependa de escrita bloqueada (por exemplo, criar plano de
  estudos ou registrar progresso) recebe resposta explícita com a lacuna
  `anexos_operacao_nao_suportada`; nunca é atendido pela metade em silêncio.
- **Claude, cloud e web:** bloqueados na v1.
  - `@claude`: o Claude não é chamado; o pedido segue local e a resposta diz por quê, com o
    estado `claude_bloqueado_privacidade` (DEC-051), como na DEC-077.
  - Pesquisa na web, busca de vagas e qualquer capacidade que saia da máquina: nenhuma
    chamada é feita; a resposta diz que a conversa é somente local, com a lacuna
    `web_bloqueada_conversa_com_anexos`.
  - Quem quiser Claude, cloud ou web usa outra conversa nesta versão. A resposta diz isso.

**Decisão — concorrência:** a escolha entre execução completa e sanitizada **não** usa o valor
lido no começo do turno. Para todo pedido com `conversation_id`, a releitura de
`attachment_derived` imediatamente antes da persistência e a gravação da execução acontecem
dentro da **mesma transação de escrita**, com o mecanismo de exclusão do projeto:
`BEGIN IMMEDIATE`, se compatível com a implementação atual (o projeto já o usa na reserva de
cota da DEC-076 e na remoção e exclusão da M1C.1). Assim um turno concorrente não consegue
persistir conteúdo normal depois que outra transação marcou a conversa.

**Decisão — migração v11 → v12:**
- aditiva: banco novo já nasce com a coluna; banco v11 a recebe por `ALTER TABLE … ADD COLUMN`,
  como a `mode` da v9;
- dados existentes preservados; toda conversa existente fica com `0`;
- rollback no padrão do projeto (o da v11, M1C.1): o binário anterior abre o banco v12 sem erro
  e sem perda, novas conversas nascem com `0`, as marcas ficam guardadas e migrar de novo é
  idempotente. Isso é só compatibilidade estrutural: o binário v11 não aplica as restrições
  (risco P2 abaixo). A estratégia operacional de rollback compatível será validada na M1C.5;
- nos testes, os pins de "schema atual" passam a 12; a fixture histórica v11 continua 11;
- a M1C.3 só é liberada junto com a v12: nenhum binário v11 processa `attachment_ids`.

**Identificadores desta decisão:** a coluna `attachment_derived` e a lacuna
`web_bloqueada_conversa_com_anexos`. Reusados: `claude_bloqueado_privacidade`,
`anexos_operacao_nao_suportada` e `persistencia_falhou`. Os textos fixos são definidos na
implementação e revisados antes do PASS.

**Implementação:** no fechamento da M1C.3, antes do PASS, só depois da aprovação desta decisão.
Sem UI. A M1C.4 precisa mostrar com honestidade que a conversa ficou somente local.

**Decisão de implementação — WorkingMemory:** a memória de trabalho local pode receber o turno
com attachment somente se a M1C.3 provar que ela é isolada por `conversation_id` e não produz
persistência, estado global nem cloud. Caso contrário, o comportamento atual é preservado (o
turno com attachments fica fora dela) e o fato é reportado.

**Atualizados:** [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (cabeçalho e seção 10.2) e
`ROADMAP_CANONICO.md` (UX Bridge) — só ponteiros para esta decisão.

**Alternativas rejeitadas:**
- reaproveitar `conversations.status` (hoje sempre `ativa`, sem leitor): cumpre os requisitos,
  mas sobrecarrega um campo público de ciclo de vida;
- derivar a marca das linhas de `attachments`: somem no `DELETE` individual; manter lápide
  reteria nome e sha256 depois da remoção;
- derivar de `messages`: o único elo é `request_id`; uma linha-marcador alteraria as mensagens;
- `preferences` ou `user_profile`: globais, são memória e não somem com a conversa;
- arquivo-marcador ou estado em memória: sem transação com o banco, ou perdido no restart;
- marcar só ao gravar a execução: deixaria conteúdo derivado existir antes da marca;
- liberar Claude ou web em turnos posteriores para pergunta pública independente;
- desmarcar ao remover o último attachment.

**Riscos residuais:**
- P2 — bug conhecido da FK de `study_plans` (fora desta decisão): conversa com plano persistido
  não é excluída. Se ela for marcada, mensagens e marca permanecem até o bug ser corrigido;
- P2 — a conversa marcada fica somente local para sempre, sem indicador visual até a M1C.4;
- P2 — rollback: um binário v11 não conhece `attachment_derived` e não é considerado
  privacy-safe para continuar operando sobre um banco v12 que já contém conversas marcadas. A
  estratégia operacional de rollback compatível será validada na M1C.5;
- P3 — Histórico, Biblioteca e Fila mostram todos os turnos da conversa marcada sem texto nem
  detalhes; o reuso de resultados a partir de `executions` deixa de funcionar nela;
- P3 — na conversa protegida ficam indisponíveis as operações que dependem de aprovação nova
  (ações de risco, alterações do Developer) e as que gravam fora dela;
- P3 — Claude, web e memória são decididos no começo do turno, sob o lock do Core; só a
  persistência da execução é reconferida na transação. Dois processos no mesmo banco não são
  cobertos além disso.

**Atualização (M1C.5, 11/10/2026) — rollback validado:** o app instalado antes da M1C era o
build de `078e002`, com schema 10 (nunca houve binário v11 instalado). Ensaio feito em cópias
isoladas, sem tocar no banco operacional:
- **rollback seguro = app anterior + snapshot de dados anterior à migração.** O app anterior abre
  a cópia do snapshot v10 normalmente: mesmas conversas e mensagens, schema continua 10, nenhuma
  coluna ou tabela da M1C;
- **nunca app anterior + banco v12 em uso.** O app anterior não recusa o banco v12: abre, devolve
  `attachment_derived` na API (lia a conversa com `SELECT *`), não aplica nenhuma restrição da
  conversa protegida e regrava `schema_info` para 10. O app novo, ao reabrir, repõe 12 pela
  migração idempotente e as marcas continuam lá — mas o que o app anterior tiver feito no
  intervalo não teve proteção.

Procedimento de rollback (manual):
1. antes de abrir pela primeira vez um build com schema novo: sair do Jarvis (menu → Sair) e
   copiar para fora do data root, preservando permissões (`ditto`), o `Jarvis.app` instalado e a
   pasta `~/Library/Application Support/Jarvis` inteira;
2. para voltar: sair do Jarvis; mover a pasta de dados atual (v12) para um lugar à parte, sem
   apagar; pôr a pasta de dados do snapshot no lugar dela; pôr o `Jarvis.app` anterior em
   `/Applications` (o do snapshot ou o `Jarvis.app.bak` deixado pelo instalador); abrir o app;
3. o que foi criado depois do snapshot (conversas, mensagens, anexos) fica só na pasta v12
   guardada: não é levado para o app anterior.

## JARVIS-DEC-079 — Chat Attachments v1: composer, seleção, reuso e estado local protegido

**Status:** Aceita · **Data:** 10/10/2026 — decisão humana depois da M1C.3 PASS (`main @ a606c0e`,
schema v12) e de uma investigação somente leitura do Dashboard atual; somente documentação, sem
código nem schema. **Complementa a DEC-067, a DEC-076, a DEC-077 e a DEC-078** e é o contrato da
M1C.4. Ajusta a DEC-067 em três pontos, listados no fim.

**Contexto — o que a investigação confirmou no Dashboard atual:**
- **Composer:** `textarea` + "Enviar" no rodapé; Enter envia; um envio por vez (o botão fica
  desabilitado enquanto o Jarvis processa). Enviar exige texto digitado.
- **`/process` da página:** `{texto, origem: "dashboard", conversation_id}`. A resposta é lida
  como JSON em qualquer status HTTP, então os erros 400/503/500 chegam com `resposta.mensagem`.
- **Conversa:** ao carregar, a página abre a conversa mais recente ou cria uma vazia; "+ Nova
  conversa", a troca de modo e o primeiro envio também criam (`POST /conversations`). Medido na
  pilha real: criar a conversa vazia grava só a linha dela — sem modelo, mensagem, execução,
  evento ou memória; o upload seguinte grava só o attachment.
- **Reload:** a página não usa `localStorage` nem rota por URL. Reabre a conversa mais recente e
  as mensagens voltam só com o texto gravado.
- **Modos:** Automático, Pesquisa, Estudos, Vagas & Carreira e Documentos (Geral só em conversa
  antiga), com `PATCH /conversations/{id}` e um texto de ajuda por modo. O de Documentos ainda diz
  que anexos pela conversa não estão disponíveis.
- **Renderização:** a bolha do Jarvis mostra `resultado.conteudo` ou `resultado.mensagem` (nos
  erros HTTP, `resposta.mensagem`). A página não lê `proxima_acao_sugerida.aviso_anexos`. O Runtime
  grava no histórico esse mesmo texto **mais** o aviso: hoje a tela ao vivo e a conversa reaberta
  diferem nesses casos.
- **Payloads reais da M1C.3 (medidos):**

  | Caso | Onde o texto chega |
  |---|---|
  | truncamento | no fim de `resultado.conteudo`; `resultado.anexos.truncado = true` |
  | `@claude` (com anexo ou em conversa protegida) | no fim de `resultado.conteudo`; `resultado.cerebro.estado = claude_bloqueado_privacidade` |
  | `anexos_operacao_nao_suportada` (plano, progresso, Developer, aprovação nova) | `resultado.mensagem`, com `status = erro` |
  | anexo não lido | `resultado.mensagem`, com `status = erro` e o nome do arquivo |
  | `web_bloqueada_conversa_com_anexos`, pedido direto | `resultado.mensagem`, com `status = erro` |
  | `web_bloqueada_conversa_com_anexos`, tentada por outro especialista | **só** em `proxima_acao_sugerida.aviso_anexos`; a resposta principal é a do especialista |
  | `anexos_nao_usados` (mensagem consumida por pendência) | **só** em `proxima_acao_sugerida.aviso_anexos` |
  | `anexo_invalido`, `anexos_nao_suportados_no_modo`, `anexos_indisponiveis` | `resposta.mensagem` (HTTP 400/503) |

- **Sucesso com anexos:** só a resposta que realmente usou os attachments traz `resultado.anexos`.
- **Binário hoje:** só o `/upload` da Candidatura, com o `File` no corpo do `fetch` e
  `X-Filename: encodeURIComponent(nome)`. Esse formato de nome é aceito como está pela DEC-076. As
  três rotas de attachments já passam pelo Dashboard (proxy da M1C.2).
- **Nome exibido:** o backend devolve `filename` já sanitizado pela File Boundary
  (`relatório (1).txt` volta como `relat_rio_1_.txt`).
- **Erro de upload:** recusa antes do registro devolve só o código; falha depois do registro
  devolve também o attachment em `error`, que fica na conversa e conta no limite de 10 até ser
  removido.
- **Modo discreto:** não existe no Dashboard atual. É do Dashboard v2 (Home, DEC-070), e a DEC-072
  o restringe à Home.
- **Objeto público da conversa:** sete campos; `attachment_derived` é interno (DEC-078).

**Decisão — 📎 no composer:** botão "📎 Anexar arquivo" ao lado da entrada. Abre o seletor de
arquivos do sistema, limitado a PDF, DOCX, TXT, MD, CSV e XLSX.
- Ativo só em Automático, Estudos e Documentos.
- Nos demais modos fica visível e desabilitado, com a explicação "Anexos estão disponíveis em
  Automático, Estudos e Documentos.". O modo nunca é trocado automaticamente.
- Sem arrastar e soltar, preview, download, OCR, imagem, áudio ou vídeo.

**Decisão — conversa ainda não criada:** se não houver conversa ativa, o 📎 primeiro cria uma
conversa vazia pelo caminho que a página já usa (`POST /conversations`) e só então envia o
arquivo. Sem modelo, sem mensagem e sem memória. Se a criação falhar, nada é enviado e o erro
genérico aparece.

**Decisão — upload:** começa logo depois da seleção. O seletor aceita mais de um arquivo; eles
sobem um por vez, na ordem escolhida, e o 📎 só aceita outro lote quando esse terminar.
- Navegador → Dashboard: `POST /conversations/{id}/attachments`, `Content-Type:
  application/octet-stream`, `X-Filename` com o nome em UTF-8 percent-encoded
  (`encodeURIComponent`) e o corpo com os bytes do `File`. Nunca multipart.
- O servidor continua a autoridade de formato, 15 MiB por arquivo, 10 attachments e 64 MiB por
  conversa e conteúdo válido. O que a página conferir antes (extensão, tamanho) é só conforto e
  nunca substitui a resposta do backend.
- Nada sobe sem chip visível.

**Decisão — prateleira de chips:** acima do composer ficam os attachments da conversa, na ordem
da listagem do servidor: `created_at ASC`, com `attachment_id ASC` apenas como desempate
determinístico (mais antigo primeiro; o novo entra no fim). Hoje o desempate é a ordem de
inserção; a M1C.4 o troca por `attachment_id`.
- Estados, sempre com texto: "Enviando…", "Pronto", "Erro".
- O nome mostrado é o `filename` devolvido pelo backend; durante o envio, o nome local do arquivo.
- Chip em erro que tem registro no servidor continua na conversa até ser removido. Erro sem
  registro é só da tela e pode ser dispensado.
- A lista é relida do servidor ao abrir a conversa, depois de cada upload, de cada remoção e de
  cada `/process` enviado com attachments. Sem polling.
- A mensagem enviada não leva chip e o histórico mostra só o texto: o backend não guarda quais
  attachments acompanharam cada mensagem (DEC-077).

**Decisão — seleção:** um chip "Pronto" está selecionado ou não; a seleção vale para a próxima
mensagem e existe só na página.
- Attachment recém-enviado que fica pronto entra **selecionado**.
- Clicar no chip alterna a seleção; o estado selecionado tem texto próprio ("Selecionado"), não só
  cor.
- Só attachments `ready` podem ser selecionados.

**Decisão — envio:** o `/process` leva `attachment_ids` só com os selecionados, na ordem da
prateleira. Sem seleção, o campo não é enviado.
- Enquanto um arquivo recém-escolhido estiver em "Enviando…", o envio fica desabilitado (botão e
  Enter), com o aviso "Aguarde o envio dos anexos terminar.". A página nunca trata como anexado
  o que ainda não está pronto.
- **Depois de um `/process` bem-sucedido** — HTTP 200, `status = sucesso` e `resultado.anexos`
  presente —, a seleção enviada é limpa. O attachment **não** é removido: continua na conversa,
  pronto e não selecionado, e pode ser selecionado de novo.
- **Em qualquer outro resultado** (erro HTTP, falha de rede, anexo não lido, operação não
  suportada, IA local indisponível, mensagem consumida por pendência), a seleção fica para nova
  tentativa. Depois de `anexo_invalido`, a página relê a lista e mantém selecionados só os que
  continuam prontos.
- O acompanhamento ("agora explique melhor a parte 2") não precisa de seleção: a memória de
  trabalho local da conversa cuida disso (DEC-078).

**Decisão — reload:** ao abrir ou reabrir uma conversa, `GET /conversations/{id}/attachments`
repovoa os chips. Todos os prontos voltam **não selecionados**: um reload nunca faz o próximo
envio reutilizar arquivos antigos em silêncio. Nada de attachment vai para `localStorage`, URL
ou log da página.

**Decisão — remoção:** todo chip tem um botão próprio de remover, disponível antes e depois do
uso. O `DELETE` tira o attachment da conversa e da seleção e não reescreve mensagens antigas
(DEC-077). Sem desfazer na v1.

**Decisão — troca de modo:** se a conversa tem attachments e passa para um modo sem suporte:
- os attachments continuam armazenados e os chips continuam visíveis;
- ficam indisponíveis para seleção ("Indisponível neste modo") e a seleção atual é limpa;
- remover continua possível.

Voltando a Automático, Estudos ou Documentos, podem ser selecionados de novo.

**Decisão — erros:** a página usa o código estruturado do backend e um texto fixo e curto por
código. Nunca traceback, caminho, `storage_ref`, sha256 ou detalhe interno.

| Código do backend | Texto |
|---|---|
| `corpo_muito_grande` | Arquivo grande demais. O limite é 15 MB por arquivo. |
| `tipo_nao_suportado` | Formato não suportado. Use PDF, DOCX, TXT, MD, CSV ou XLSX. |
| `arquivo_vazio` | O arquivo está vazio. |
| `conteudo_invalido` | O conteúdo do arquivo não corresponde ao formato. |
| `limite_quantidade` | Esta conversa já tem 10 anexos. Remova um para anexar outro. |
| `limite_total` | Os anexos desta conversa passariam de 64 MB. Remova um para anexar outro. |
| `anexos_indisponiveis` | Os anexos estão indisponíveis no momento. |
| `nome_invalido` | O nome do arquivo não é aceito. Renomeie e tente de novo. |
| `arquivo_incompleto` | O envio não foi concluído. Tente de novo. |
| `conversa_nao_encontrada` | Esta conversa não existe mais. |
| `arquivo_inexistente`, `arquivo_trocado` (chip já gravado) | O arquivo deste anexo não está mais disponível. Remova e anexe de novo. |
| qualquer outro código, ou falha de rede | Não foi possível anexar o arquivo agora. Tente de novo. |

Nos erros do `/process`, o texto exibido é o `resposta.mensagem` do backend.

**Decisão — estado público da conversa:** existe **uma única** projeção/serialização pública
da conversa, e todo endpoint que devolve o objeto público da conversa a reutiliza (hoje:
listagem, detalhe e criação). Ela ganha um campo aditivo:

```
"privacy_state": "standard" | "local_protected"
```

- `attachment_derived = 0` → `standard`; `attachment_derived = 1` → `local_protected`. O valor
  deriva **exclusivamente** desse campo.
- `attachment_derived` não é exposto: nem o nome, nem a coluna, nem outro detalhe.
- O `/process` não inclui `privacy_state`, e o objeto do attachment também não: a página
  atualiza fazendo `GET` da conversa depois do processamento.
- Mudanças de backend da M1C.4: esta projeção e o desempate da listagem de attachments. Nenhuma
  outra.

**Decisão — indicador 🔒 Local:** quando `privacy_state = local_protected`, a conversa mostra
perto do modo o indicador "🔒 Local", com a explicação em texto visível:

> Esta conversa contém histórico derivado de anexos e permanece protegida/local nesta versão.
> Web, Claude e Developer ficam indisponíveis aqui.

- Aparece só quando o backend confirma a marca. Ter um attachment armazenado, ou ter clicado em
  enviar arquivo, não acende o indicador.
- Depois de todo `/process` enviado com attachments — inclusive com resposta de anexo não lido ou
  de operação não suportada —, a página faz `GET /conversations/{id}` e atualiza o indicador
  pelo que o backend devolver. Campo ausente ou desconhecido vale `standard`.

**Decisão — avisos estruturados:** o backend é a autoridade do texto e do estado; a página não
inventa sucesso, proteção nem aviso.
- A bolha do Jarvis mostra o texto principal como hoje e, quando existir
  `proxima_acao_sugerida.aviso_anexos`, acrescenta esse texto depois de uma linha em branco — a
  mesma composição que o Runtime grava no histórico. Tela ao vivo e conversa reaberta ficam
  iguais.
- A página não traduz lacuna em frase. Truncamento, `@claude` bloqueado, operação não suportada,
  anexo não lido e web bloqueada em pedido direto já vêm no texto principal e não são repetidos.
- Se o texto de `aviso_anexos` já estiver contido no texto principal, não é mostrado de novo.

**Decisão — modo discreto e privacidade de relance:** o modo discreto **não existe** no
Dashboard atual e **não será criado** pela M1C.4. Nenhum mecanismo novo de ocultação é
inventado.
- O nome do arquivo fica somente na conversa aberta: nos chips e nos textos que o backend
  devolve.
- Não aparece em: título da conversa, lista/sidebar, URL, `localStorage`, logs e Home.
- No Dashboard v2 o modo discreto vale na Home (DEC-070, DEC-072), onde anexos não aparecem.
  Estendê-lo à Conversa continua exigindo decisão própria; se vier, o nome do arquivo entra nele.

**Decisão — acessibilidade:**
- 📎 é um botão com nome acessível "Anexar arquivo"; desabilitado, usa `aria-disabled` e continua
  alcançável por teclado, com a explicação ligada a ele.
- Mudança de estado do chip anunciada em região `aria-live="polite"`; erro com `role="alert"`.
- O chip pronto é um botão de alternância (`aria-pressed`) navegável por teclado; o botão de
  remover é um controle separado, com nome "Remover <arquivo>".
- O foco não é roubado quando um upload termina. Depois de remover, vai para o chip seguinte ou,
  se não houver, para o 📎.
- Pronto, erro e selecionado nunca são comunicados só por cor.
- Nome do arquivo sempre por `textContent` (regra DOM/XSS da Design Bible).

**Decisão — textos que mudam com a entrega:** a ajuda do modo Documentos deixa de dizer que
anexos não estão disponíveis ("Trabalha com documentos das pastas autorizadas do Jarvis e com os
anexos desta conversa."), e a confirmação de exclusão da conversa passa a dizer que os anexos
também são removidos.

**Fora da M1C.4:** arrastar e soltar, preview, download, renomear, OCR, imagens, áudio e vídeo,
attachments no Claude, persistência da seleção, miniaturas, MKB e Dashboard v2.

**Ajusta a DEC-067** (e o que a seção 10.2 da UX Bridge repete dela; a linha do AttachmentChip
da Design Bible foi alinhada):
1. o chip não some depois do envio: o attachment fica na conversa para reuso, e remover vale
   antes e depois;
2. não há chip informativo no histórico;
3. o attachment só entra numa mensagem se estiver selecionado.

**Atualizados:** [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (cabeçalho e seção 10.2) e
`ROADMAP_CANONICO.md` (UX Bridge) — só ponteiros para esta decisão; e a linha do AttachmentChip
da [`DESIGN_BIBLE.md`](DESIGN_BIBLE.md), só na regra que conflitava.

**Alternativas rejeitadas:**
- reenviar todos os attachments da conversa em cada mensagem;
- limpar a seleção em qualquer resposta HTTP 200;
- guardar a seleção no navegador ou no servidor;
- chip por mensagem só ao vivo, que sumiria no reload;
- acender o indicador pelo clique em enviar arquivo ou pela existência de attachment;
- expor `attachment_derived` ou incluir o estado no envelope do `/process`;
- frases de aviso montadas pela página a partir das lacunas;
- modo discreto próprio para a Conversa;
- trocar o modo automaticamente quando há attachment;
- multipart ou `FormData` no upload.

**Riscos residuais:**
- P3 — o nome exibido é o sanitizado pelo backend, sem acentos nem parênteses;
- P3 — um upload interrompido pode aparecer como "Enviando…" ao reabrir a conversa até a próxima
  releitura da lista; só pode ser removido, nunca selecionado;
- P3 — a página reabre a conversa mais recente por mensagem; uma conversa que só recebeu upload
  não sobe na lista.

## JARVIS-DEC-080 — Multi-Brain Subscription Gateway: OpenAI via Codex CLI

**Status:** Aceita · **Data:** 14/10/2026 — investigação somente leitura de 13/10/2026 (com a M1C
fechada, `main @ ff2dee5`) aprovada, e decisões humanas registradas abaixo. Somente documentação:
nenhum provider, código, schema, teste, UI ou instalação. Implementação na **M1D**, antes da M2.
**Complementa a DEC-044 a DEC-051 e a DEC-078; emenda a DEC-069** só para o override explícito
`@openai` (seção 7). O provider Claude e o `@claude` da DEC-051 não mudam.

**Objetivo:** dar ao Jarvis um segundo cérebro externo sem OpenAI API paga, pelo mesmo princípio
do Claude: `Claude → Claude Code CLI pela assinatura`; `OpenAI → Codex CLI pela conta ChatGPT`.
Fora, sempre: `OPENAI_API_KEY` ou qualquer API key, Responses API direta, cobrança por token,
automação ou scraping do chatgpt.com, cookies e sessão de navegador. Só mecanismos oficiais do
Codex CLI.

**Decisões humanas (14/10/2026), em resumo:**
- **Conta:** o workspace ChatGPT atual pode ser usado, desde que o login seja ChatGPT, o workspace
  permita o modelo e haja franquia. O Jarvis nunca compra créditos nem overage; uso esgotado =
  `usage_exhausted`, sem fallback para API.
- **Nenhuma API key:** o ambiente filho nunca leva `OPENAI_API_KEY`, `OPENAI_ADMIN_KEY` nem
  `CODEX_API_KEY`; preflight oficial obrigatório (`codex login status` → `Logged in using
  ChatGPT`); qualquer outro método = fail closed.
- **CLI:** o Codex alfa embutido no ChatGPT.app não é dependência produtiva. A M1D instala e fixa
  uma versão **standalone stable oficial**; a versão exata é congelada depois de investigar a
  stable disponível, e nunca se passa a usar `latest` em silêncio.
- **CODEX_HOME dedicado:** o `~/.codex/AGENTS.md` global não é aceitável. Perfil próprio
  `~/.codex-jarvis-general`, sem `AGENTS.md`, plugins, MCP, skills nem configuração pessoal, com
  login ChatGPT oficial feito nele. Nunca copiar auth ou token do perfil normal; o Jarvis nunca lê
  nem persiste credencial. **Se o login separado não puder ser feito oficialmente sem copiar
  credencial: STOP.**
- **Modelo:** padrão v1 `gpt-5.6-sol`; allowlist inicial `gpt-5.6-sol`, `gpt-6.1-sol`,
  `gpt-5.6-terra`, `gpt-5.6-luna`, cruzada com o catálogo real do CLI; `gpt-6-astra` fora da v1;
  modelo indisponível = fail closed, sem fallback silencioso.
- **Routing v1:** Automático sem marcador → Local; Automático + `@openai` → OpenAI; Estudos +
  `@openai` → OpenAI; Estudos + `@claude` → Claude. Sem roteamento automático para cloud ou
  assinatura.
- **🔒 Local absoluto:** OpenAI, Claude e web bloqueados, inclusive com `@openai`.
- **Payload do `openai_general`:** só a mensagem atual, histórico textual limitado da mesma
  conversa e o modo atual; attachments, memória, Fontes/Grafo, arquivos, catálogo de projetos,
  eventos, saídas de ferramentas e paths nunca (seção 4).
- **Skills:** pessoais e de projeto = zero. As skills internas que o CLI cria sozinho são
  investigadas na M1D.1; se influenciarem o provider e não puderem ser desativadas: **STOP**.
- **Limite local:** 5 gerações OpenAI por dia, configurável, fora do ledger monetário.
- **Canário:** avalia segurança **e** qualidade como cérebro geral; se o Codex agir demais como
  agente de código ou depender de ferramentas, o `openai_general` não é promovido.
- **Sequência:** M1D.1 → M1D.5; M2 só depois.

### 1. Estado real do provider Claude (investigado no código e na máquina)

- **Adapter:** `core/brain_provider_claude.py` — `ClaudeSubscriptionProvider.generate(CloudPayload)
  -> ProviderResponse`, `name="claude_subscription"`, `simulated=False`,
  `billing_mode="subscription"`. Só existe por injeção: o Runtime o cria em `criar_servidor`
  quando `SubscriptionSettings.from_env()` não tem bloqueio.
- **Subprocess:** `subprocess.run` sem shell; executável por `JARVIS_BRAIN_CLAUDE_CLI` ou
  `shutil.which("claude")`; cwd = `TemporaryDirectory(prefix="jarvis-claude-")`, vazio, fora do
  repositório; pedido pelo stdin; ambiente por lista permitida (`HOME`, `PATH`, `USER`,
  `LOGNAME`, `LANG`, `LC_ALL`, `LC_CTYPE`, `TMPDIR`). Flags fixas: `-p --safe-mode --tools ""
  --disallowedTools "*" --max-turns 1 --no-session-persistence --output-format json`.
- **Autenticação:** a do próprio CLI. Antes de cada geração, `claude auth status --json`; só segue
  com `loggedIn=true`, `authMethod=claude.ai`, `apiProvider=firstParty`.
- **Timeout:** 120 s na geração e 15 s na verificação de login; o estouro mata só o processo
  filho (`subprocess.run`), sem grupo de processos.
- **stdout/stderr:** só o stdout é lido, como JSON (inteiro ou a última linha); o stderr é
  capturado e descartado.
- **Formato da resposta:** `result` é o texto. `is_error`, `subtype`, código de saída e
  `permission_denials` viram códigos curtos (`not_logged_in`, `usage_limit`, `tool_attempted`,
  `empty_result`, `malformed_json`, `process_error`). `usage.input_tokens/output_tokens`,
  `modelUsage` (modelo efetivamente usado) e `total_cost_usd` (→ `usage_equivalent_usd`) são só
  observabilidade.
- **Seleção de modelo:** só por configuração (`JARVIS_BRAIN_CLAUDE_MODEL`, obrigatória no
  Runtime), validada por expressão regular; não há lista de modelos nem escolha por pedido.
- **Budget:** assinatura não passa pelo Budget nem pelo ledger monetário (`cost_micros=0`,
  `cloud_billing="subscription"`); UMA tentativa, sem retry; `ClaudeDailyQuota` conta gerações
  enviadas em `operational_events` (`brain_claude_generation`, padrão 5 por dia); circuit breaker
  único do Gateway.
- **Opt-in:** flag master `JARVIS_BRAIN_CLAUDE_SUBSCRIPTION` (desligada por padrão) e, por
  mensagem, o marcador `@claude` no início — honrado só pelo Study, só para explicação ou resposta
  acadêmica que seja pergunta pública independente (DEC-051), com `allow_cloud=True` e
  `cloud_only=True`.
- **Privacy barrier:** três camadas hoje — o Study recusa `@claude` em conversa protegida ou com
  anexos; o Gateway trata `allow_cloud` como bloqueado quando `somente_local` está ligado
  (DEC-078); a Privacy Barrier só libera `public`. **O provider não verifica nada por dentro.**
- **Testes:** `TestClaudeSubscriptionProviderSprint151` (13), `TestClaudeRuntimeCanarySprint153`
  (11), `TestStudyClaudeOptInSprint154` (10) e `TestAnexoProcessCloudM1C3` (5), todos com CLI
  falso; a suíte remove as variáveis da flag e nunca chama o Claude real.
- **Limites estruturais:** o Gateway aceita no máximo UM `cloud_provider`, e o `BrainRequest` não
  tem campo de provider, modelo nem esforço de raciocínio.
- **Em 13/10/2026 nesta máquina:** CLI `claude` 2.1.286 com login `claude.ai`, plano `pro`; no
  Jarvis.app instalado o Claude está desligado (`brain_cloud.configured=false`,
  `brain_claude.config_blocked_reason="flag_off"`, modelo não configurado).

### 2. Codex CLI: o que a investigação encontrou (13/10/2026)

Nada foi instalado, atualizado ou configurado. Nenhum token, cookie ou credencial foi lido ou
impresso; `~/.codex/auth.json` e `~/.codex/config.toml` não foram abertos nem alterados.

- **Disponibilidade:** `codex` **não está no PATH**. Existe um CLI embutido no ChatGPT.app
  (bundle `com.openai.codex`, versão 26.1007.30912) em
  `/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex`: `codex-cli
  0.162.0-alpha.17.2`. É um build alfa, que muda junto com o app — **não será usado em produção**
  (decisão humana). O `doctor` dessa versão apontava `0.162.1` como a mais recente publicada; a
  versão stable a fixar é investigada na M1D.
- **Autenticação:** `codex login status` → `Logged in using ChatGPT` (código 0). `codex doctor
  --json`: modo guardado `chatgpt`, API key guardada `false`, tokens ChatGPT `true`, guarda em
  arquivo. `account/read` do app-server: tipo `chatgpt`, plano `team`. Não há `OPENAI_API_KEY`,
  `CODEX_API_KEY` nem `CODEX_ACCESS_TOKEN` no ambiente. A autenticação é oficialmente ChatGPT; o
  plano é Team (workspace) — uso aceito pelo humano nas condições da seção 10.
- **Comandos não interativos:** `codex exec` (pedido por argumento ou pelo stdin com `-`),
  `codex login status`, `codex login` (também `--device-auth`), `codex debug models`, `codex
  doctor --json`, `codex features list` e, experimental, `codex app-server` (JSON-RPC por stdio).
- **Modelo e esforço:** `-m <slug>` e `-c model_reasoning_effort="<nível>"`. **O CLI não valida
  nenhum dos dois:** um slug desconhecido é enviado ao servidor com o aviso "Model metadata …
  not found. Defaulting to fallback metadata", e um esforço inexistente vai como está. Sem `-m`,
  o CLI escolhe sozinho o padrão dele (era `gpt-6.1-sol`).
- **Saída estruturada:** `--json` emite JSONL no stdout (`thread.started`, `turn.started`,
  `item.completed` com `item.type`, `turn.completed` com `usage`, `error`, `turn.failed`);
  `-o <arquivo>` grava a última mensagem; `--output-schema <arquivo>` pede resposta em JSON
  Schema estrito. O JSONL não informa o modelo usado.
- **Códigos de saída:** 0 no sucesso; 1 em toda falha testada (sem login, limite de uso, 401,
  erro do servidor, stream inválido), sem código por causa e sem arquivo de `-o`. A causa só vem
  no texto de `turn.failed.error.message`.
- **Timeout e cancelamento:** não há flag de tempo máximo. SIGTERM encerra na hora (−15), SIGINT
  sai com 1; um único processo, sem órfãos.
- **Offline:** sem rede o CLI não sai sozinho — fica em "Reconnecting... waiting for network"
  (medido 75 s, encerrado por sinal).
- **Sem login:** o `exec` **não falha antes da rede**: tenta `api.openai.com/v1/responses` sem
  credencial e só sai, com 401, depois de esgotar as retentativas. O pedido chega a sair da
  máquina.
- **Limites da conta** (`account/rateLimits/read`, sem gerar nada): janela de 300 min em **100 %**
  (zerava 14/10 01:22) e janela semanal em 16 % (zera 20/10 20:22); `ordinaryUsageAllowed=false`,
  `rateLimitReachedType="workspace_member_credits_depleted"`, sem créditos extras. No momento da
  investigação a conta estava no limite, pelo uso normal do Codex.
- **Persistência local:** com `--ephemeral`, nenhuma sessão é gravada e o texto do pedido e da
  resposta não aparece em nenhum arquivo do diretório do Codex (medido num diretório de teste).
- **Skills de sistema:** num `CODEX_HOME` vazio o CLI materializa sozinho skills internas em
  `skills/.system` e as anuncia num bloco `<skills_instructions>`; nenhum desligamento oficial foi
  encontrado nesta investigação (tratamento na seção 5).

**Como foi medido:** ajuda dos comandos, `doctor`, catálogo e limites vieram do CLI real. O
comportamento do `exec` (forma do pedido, ferramentas, erros, sinais) foi medido contra um
servidor falso em `127.0.0.1`, com um provider sem autenticação e um diretório do Codex
temporário — sem credencial e sem consumir a assinatura. **Nenhuma geração real foi feita com a
conta.** Uma única execução de teste sem login enviou o pedido sintético "Responda apenas: OK" a
`api.openai.com` e recebeu 401.

**Modelos que a conta oferecia** (`codex debug models`; evidência, não contrato):

| Slug | Nome | Catálogo diz | Esforços (padrão) | v1 |
|---|---|---|---|---|
| `gpt-6.1-sol` | GPT-6.1-Sol | modelo de trabalho mais recente | low … ultra (medium) | allowlist |
| `gpt-6-astra` | GPT-6-Astra | fronteira, trabalho mais exigente | low … ultra (low) | fora |
| `gpt-6-sol` | GPT-6-Sol | geração anterior | low … ultra (medium) | fora |
| `gpt-6-luna` | GPT-6-Luna | rápido e econômico | low … max (medium) | fora |
| `gpt-5.6-sol` | GPT-5.6-Sol | geração antiga, de trabalho | low … ultra (medium) | **padrão** |
| `gpt-5.6-terra` | GPT-5.6-Terra | geração antiga, equilibrado | low … ultra (medium) | allowlist |
| `gpt-5.6-luna` | GPT-5.6-Luna | geração antiga, rápido | low … max (medium) | allowlist |

Ocultos no catálogo (`visibility=hide`): `gpt-reserve`, `gpt-5.5` e `codex-auto-review`.

### 3. Transport separado de Profile

- `transport = codex_cli` — como falar com a OpenAI: o binário oficial `codex` standalone,
  versão stable fixada, sem modificação.
- `auth = chatgpt_subscription` — a única autenticação aceita: login ChatGPT oficial, guardado
  pelo CLI no `CODEX_HOME` do profile.
- `profile` — o que a chamada pode fazer e com qual `CODEX_HOME`. O primeiro é `openai_general`,
  com `~/.codex-jarvis-general`. O mesmo transport poderá servir a um futuro `codex_developer`,
  com permissões e perfil próprios (seção 13).

Identificador no contrato do Gateway: `openai_subscription`, ao lado de `claude_subscription`, com
`billing_mode="subscription"`. O nome `openai` sozinho fica reservado e continua recusado para
API paga (`provider_not_allowed`).

### 4. OpenAI General

Respostas gerais de alta qualidade — conversa, estudos, explicações, reescrita, análise textual e
perguntas gerais de carreira. **Não é Developer.** Recebe só o `CloudPayload` que o Brain Gateway
montar (pedido e contexto já minimizados pela Privacy Barrier); devolve texto. Não tem
autoridade: não executa ferramenta, não aprova, não muda rota.

**Contrato de payload do `openai_general` (v1)** — o que o `CloudPayload` pode carregar:

| Permitido | Proibido |
|---|---|
| a mensagem atual, sem o marcador `@openai` | attachments e nomes de arquivo |
| histórico textual limitado da mesma conversa | MKB, MemoryEngine e perfil do usuário |
| o modo atual da conversa | Fontes e Grafo |
| | arquivos locais |
| | catálogo de projetos |
| | eventos e executions |
| | saídas de ferramentas |
| | caminhos (paths) |

- **Histórico limitado** (regras finais na **DEC-081**: proveniência por mensagem, pares e
  limites): só texto de turnos da própria conversa, com a minimização que a Privacy
  Barrier já aplica a itens `turn` (hoje: últimos 4 turnos, 1.500 caracteres por item, 6.000 no
  total, dados pessoais mascarados). Turno cuja resposta veio de MKB, Fontes/Grafo, documento ou
  anexo, web, Developer ou ferramenta fica fora — a tabela `messages` só guarda papel e texto, então
  a M1D.1 fixa o critério a partir do que a execução de cada turno registrou; na dúvida, o turno
  fica fora.
- **Privacy Barrier:** itens `turn` são `personal` e hoje não saem (`personal_requires_opt_in`,
  DEC-046). O `@openai` explícito passa a ser o opt-in **só dessa categoria**, só para a mesma
  conversa; `mkb_excerpt` continua `personal` sem opt-in, e tudo o que é `restricted` (segredo,
  CPF, documento, currículo, origem Career/Job Hunter) continua impedindo o envio.
- **Proibido detectado** (caminho local, nome de arquivo, conteúdo de anexo, segredo) → o pedido
  não sai e a resposta é a local, com o motivo visível. Nunca se "limpa" o texto para forçar a
  cloud.
- O payload é montado pelo Gateway a partir de itens com origem declarada; o provider não busca
  nada por conta própria e não recebe objetos, ids, paths ou metadados do Jarvis.

Contrato do adapter, igual ao do Claude onde faz sentido:
- `generate(CloudPayload) -> ProviderResponse`; `subprocess` sem shell; executável do CLI
  standalone por configuração explícita (`JARVIS_BRAIN_OPENAI_CLI`) ou `shutil.which("codex")`,
  com a versão conferida contra a fixada;
- cwd temporário e vazio (`jarvis-openai-`), fora do repositório, apagado ao fim;
- ambiente pela mesma lista permitida do Claude, mais `CODEX_HOME=<perfil dedicado>` (só o caminho),
  com `HOME` sintético e vazio no lugar do real (DEC-081, seção 8). `OPENAI_API_KEY`,
  `OPENAI_ADMIN_KEY` e `CODEX_API_KEY` são removidos explicitamente do ambiente filho, mesmo que a
  lista permitida mude; `CODEX_ACCESS_TOKEN` e `OPENAI_BASE_URL` também nunca são repassados;
- **preflight obrigatório antes de cada geração:** `codex login status`, com o mesmo
  `CODEX_HOME`, precisa devolver exatamente `Logged in using ChatGPT`; qualquer outra saída ou
  método (API key, access token, não logado, erro) = `auth_required`, fail closed, nada
  executado. Motivo medido: sem login, o CLI transmitiria o pedido ao endpoint da API;
- pedido pelo stdin; resposta lida do JSONL e do arquivo de `-o`; stderr nunca registrado;
- UMA tentativa, sem retry; custo monetário 0; circuito e cota próprios do provider;
- tempo máximo do próprio Jarvis encerra o **grupo** de processos (SIGTERM, depois SIGKILL),
  porque o Codex não sai sozinho sem rede;
- modelo e esforço validados contra o catálogo (seção 6); privacidade verificada também por
  dentro (seção 8).

### 5. Isolamento do OpenAI General

**Perfil dedicado `~/.codex-jarvis-general`:** `CODEX_HOME` próprio, sem `AGENTS.md`, plugins,
MCP, skills pessoais ou de projeto nem configuração pessoal; login ChatGPT feito nele pelo fluxo
oficial do CLI
(`CODEX_HOME=~/.codex-jarvis-general codex login`, ou `--device-auth`), pelo humano. Nunca copiar
nem linkar `auth.json` ou token do perfil normal; o Jarvis nunca lê nem persiste o que o CLI
guarda ali. **Se o login separado não puder ser feito oficialmente sem copiar credencial, a M1D
para (STOP) e volta para decisão humana.**

Flags de execução, todas oficiais, medidas contra o servidor falso:

```
CODEX_HOME=~/.codex-jarvis-general codex exec
  --ephemeral --skip-git-repo-check --ignore-user-config --ignore-rules
  --color never --json -o <arquivo> -m <modelo> -c model_reasoning_effort="<esforço>"
  -c default_permissions="jarvis_general"
  -c permissions.jarvis_general.filesystem={":minimal"="read"}
  -c approval_policy="never" -c web_search="disabled" -c project_doc_max_bytes=0
  -c include_environment_context=false -c include_permissions_instructions=false
  -c include_apps_instructions=false -c include_collaboration_mode_instructions=false
  -c check_for_update_on_startup=false -c forced_login_method="chatgpt"
  --disable <31 features> -
```

Features desligadas: `shell_tool`, `unified_exec`, `unified_exec_tty`, `code_mode_host`,
`multi_agent`, `multi_agent_v2`, `apps`, `plugins`, `remote_plugin`, `plugin_sharing`, `memories`,
`skill_search`, `skill_mcp_dependency_install`, `tool_suggest`, `sleep_tool`, `goals`,
`image_generation`, `view_image`, `browser_use`, `browser_use_external`,
`browser_use_full_cdp_access`, `in_app_browser`, `computer_use`, `hooks`,
`workspace_dependencies`, `worktrees`, `shell_snapshot`, `realtime_conversation`,
`daemon_auto_start`, `tool_call_mcp_elicitation` e `auth_elicitation`. A lista é revalidada a
cada versão fixada do CLI: uma feature renomeada não pode voltar ligada em silêncio.

| Requisito | Resultado medido em 13/10 (CLI alfa, servidor falso) |
|---|---|
| Sem configuração do usuário | com um `config.toml` hostil (outro modelo, esforço `ultra`, instruções próprias, sandbox sem restrição), `--ignore-user-config` deixa tudo isso fora do pedido; o modelo vai sempre explícito |
| Sem `AGENTS.md` global | **não resolvido por flag:** o `AGENTS.md` do `CODEX_HOME` entra mesmo com `--ignore-user-config` e `project_doc_max_bytes=0`. Resolvido pelo perfil dedicado, que não tem esse arquivo |
| Sem memória do Codex | com `memories` desligada, a memória sentinela não entra no pedido; sem as flags, entra |
| Sem MCP | o `config.toml` não é carregado e o perfil dedicado não tem servidores; o servidor sentinela não apareceu com nem sem a flag, então a prova positiva fica para a M1D |
| Sem execução de comandos | os modelos da conta são `code_mode_only`: toda ferramenta passa pela ferramenta `exec`. Com `code_mode_host` desligado, a tentativa devolve "code-mode host is disabled" e nada roda; `exec_command` e `write_stdin` também saem da lista |
| Sem leitura de arquivos pessoais | o perfil de permissão próprio dá leitura só a `:minimal` (caminhos de sistema), mesmo com o `config.toml` hostil. `--sandbox read-only` daria leitura ao **disco inteiro** (`:root`) e não é usado |
| Sem repositório, MKB, anexos | cwd vazio; nada além do `CloudPayload` é enviado pelo Jarvis |
| Sem contexto do ambiente | `include_environment_context=false` tira cwd, shell, data e fuso do pedido |
| Sem sessão gravada | `--ephemeral` |
| Sem sub-agentes | `gpt-5.6-sol` ainda anuncia as ferramentas de colaboração (o catálogo marca Sol e Terra como multiagente v2); a tentativa de `spawn_agent` falhou sob `--ephemeral`. `gpt-5.6-luna` não as anuncia |

**Ainda sai junto com o pedido:** as instruções-base do Codex ("You are Codex, an agent…",
≈ 17 mil caracteres), o bloco de multiagente e a lista de skills internas do CLI.

**Skills:** pessoais e de projeto = **zero** (perfil dedicado sem skills, `--ignore-user-config`,
cwd vazio). Prova e chaves oficiais na **DEC-081**, seção 8: `skills.include_instructions=false`,
`skills.bundled.enabled=false` e `HOME` vazio no processo filho. As skills internas que o CLI cria
sozinho no `CODEX_HOME` são investigadas na M1D.1: o que são, se mudam o pedido ou a resposta e se
há desligamento oficial. **Se influenciarem o provider e não puderem ser desativadas, STOP** — volta
para decisão humana antes de qualquer canário.

**`code_mode_host` permanece desligado (fail closed).** A ferramenta `exec` continua visível no
protocolo, junto com `wait`, `request_user_input` e, em alguns modelos, as de colaboração. Isso só
é tolerado se testes provarem que nenhuma execução, leitura ou escrita é possível — a chamada de
`exec` não aparece como item no JSONL, então a garantia vem da configuração, não de detecção.

**Provas obrigatórias antes do primeiro canário real (M1D.2), para cada modelo da allowlist e na
versão fixada do CLI:** zero MCP, zero plugins, zero `AGENTS.md` global, zero leitura de
filesystem, zero escrita de filesystem, zero shell, zero ferramenta web.

### 6. Model selection

Contrato por pedido: `provider`, `model`, `reasoning_effort`.

- **Padrão v1:** `gpt-5.6-sol`. **Allowlist inicial:** `gpt-5.6-sol`, `gpt-6.1-sol`,
  `gpt-5.6-terra`, `gpt-5.6-luna`. `gpt-6-astra` fica fora da v1.
- **Autoridade:** o catálogo real do CLI (`codex debug models`, `visibility=list`), cruzado com a
  allowlist. Modelo fora de um dos dois → `model_not_available`, fail closed, nenhuma geração e
  nenhum fallback silencioso para outro modelo; o mesmo se o workspace não permitir o modelo.
  Nenhum slug fica fixado no código: padrão e allowlist são configuração.
- **Esforço:** só os níveis que o catálogo declara para o modelo; fora disso →
  `effort_not_supported`. Valor padrão e teto da v1 são fixados no contrato da M1D.1 (proposta
  da investigação: padrão do catálogo, teto `high`, porque os níveis maiores consomem a mesma
  janela do Codex de programação).
- **Validação no Jarvis, antes de qualquer subprocesso de geração** — necessária porque o CLI
  não valida nada. Catálogo ilegível → provider `unavailable`. O aviso "Model metadata … not
  found" na saída também reprova a resposta.
- Variáveis, no padrão do Claude: `JARVIS_BRAIN_OPENAI_SUBSCRIPTION` (flag master, desligada),
  `JARVIS_BRAIN_OPENAI_MODEL` (padrão), `JARVIS_BRAIN_OPENAI_MODELS` (allowlist),
  `JARVIS_BRAIN_OPENAI_REASONING_EFFORT`, `JARVIS_BRAIN_OPENAI_DAILY_LIMIT`,
  `JARVIS_BRAIN_OPENAI_CLI` e `JARVIS_BRAIN_OPENAI_CODEX_HOME`. Nomes finais na M1D.1.
- Limite conhecido: o `exec` não informa o modelo efetivamente usado; registra-se o solicitado.

**Referência (DEC-082, 16/10/2026):** a flag, o caminho do CLI e o limite diário também podem
vir do arquivo dedicado `brain_openai.json`, com precedência em bloco: qualquer
`JARVIS_BRAIN_OPENAI_*` no ambiente faz o grupo vir só do ambiente. Modelo e esforço continuam
padrões canônicos mais a escolha por mensagem. `from_env()` passa a recusar também valores com
padrão de segredo.

### 7. Routing v1 e emenda à DEC-069

| Modo | Mensagem | Cérebro |
|---|---|---|
| Automático | sem marcador | Local |
| Automático | começa com `@openai` | OpenAI |
| Estudos | começa com `@openai` | OpenAI |
| Estudos | começa com `@claude` | Claude (DEC-051, sem mudança) |

`@openai` **não vale** na v1 em Pesquisa, Vagas & Carreira, Documentos, Developer,
`assisted_application` nem no Geral legado: nesses casos a resposta é a local de sempre, com aviso
explícito de que o OpenAI não foi usado. Sem roteamento automático para cloud ou assinatura, sem
fallback entre OpenAI e Claude, sem seleção por complexidade; "Automático" continua sem mandar
nada para a cloud por conta própria. Cérebro pedido e não usado → resposta local, com o motivo
visível.

**Emenda mínima à DEC-069:** a DEC-069 diz que não existe conversa livre. A única exceção é o
override explícito `@openai` no Automático: a mensagem marcada pode ser respondida pelo OpenAI
General. Nada mais da regra muda — sem marcador, o Automático segue o roteamento de sempre, e o
Geral legado continua fora de novas escolhas.

Consequência no Gateway (M1D.4): mais de um provider por assinatura, cada um injetado
explicitamente, com circuito e cota próprios; `BrainRequest` ganha `provider`, `model` e
`reasoning_effort`; `allow_cloud=True` sem provider explícito não escolhe nenhum.

### 8. Privacy Barrier — 🔒 Local continua absoluto

Com `attachment_derived=1` / `privacy_state="local_protected"`: **OpenAI bloqueado, Claude
bloqueado, web bloqueada — inclusive com `@openai`.** Verificado em três lugares:
1. especialista/Core: o marcador é recusado com texto explícito, como hoje com `@claude`;
2. Gateway: `somente_local` → `privacy_blocked` antes de qualquer provider; e a Privacy Barrier
   continua liberando só `public`;
3. **dentro do provider:** o `CloudPayload` carrega o estado de privacidade do turno; o provider
   recusa `local_protected` na primeira linha de `generate`, antes de resolver o executável —
   nem `login status` nem `exec`. A mesma verificação interna passa a valer para o Claude.

Prova obrigatória da M1D: nesse caso, **zero subprocessos Codex**.

Fora do opt-in de histórico da seção 4, a Privacy Barrier não muda: currículo, documento do
usuário e origem Career/Job Hunter seguem `restricted`; MKB segue `personal` sem opt-in. O que o
`openai_general` pode receber está no contrato de payload da seção 4; o resto não sai, e a
resposta é a local.

### 9. Credenciais

O Jarvis nunca persiste, lê ou repassa token Codex, token ChatGPT, cookie, API key ou credencial
OAuth; não abre `auth.json`, não copia nem linka credencial entre perfis, não faz login nem
logout — o login no perfil dedicado é feito pelo humano, pelo fluxo oficial. O Jarvis só define
`CODEX_HOME` (um caminho) e detecta: disponível, autenticado, não autenticado, limite atingido,
erro.

### 10. Conta e limites de uso

O workspace ChatGPT atual pode ser usado enquanto: o login for ChatGPT, o workspace permitir o
modelo e houver franquia. Assinatura não é custo de API por token: nada vai ao ledger monetário,
e nunca se promete uso ilimitado. **O Jarvis nunca compra créditos nem overage** e nunca aciona
fluxo de compra ou de pedido de créditos; uso esgotado vira `usage_exhausted`, sem fallback para
API nem para outro cérebro.

| Estado | Quando |
|---|---|
| `available` | CLI fixado encontrado, login ChatGPT confirmado, modelo e esforço válidos |
| `auth_required` | sem login, login por API key ou access token, ou 401 na geração |
| `usage_exhausted` | limite do plano ("You've hit your usage limit", créditos do workspace esgotados) ou limite diário local do Jarvis |
| `rate_limited` | recusa temporária por demanda ("high demand", sobrecarga) |
| `unavailable` | CLI ausente ou fora da versão fixada, catálogo ilegível, rede fora, erro do servidor, resposta inválida |
| `timeout` | tempo máximo do Jarvis estourado; grupo de processos encerrado |

Como o código de saída é sempre 1, a classificação lê o texto de `turn.failed` por marcadores,
como o Claude faz. **Limite local:** 5 gerações OpenAI enviadas por dia (padrão, configurável),
evento `brain_openai_generation`, pelo mesmo mecanismo da DEC-050.

### 11. Observabilidade

Pode ser registrado: `provider=openai`, `transport=codex_cli`, `profile=openai_general`,
`model=<solicitado>`, `reasoning_effort`, `cloud_used=true`, duração, status, código curto de
erro e tokens de `turn.completed.usage`. Nunca: token, caminho de autenticação, cookie, pedido
completo, resposta completa fora da conversa, stderr do CLI. Não há estimativa de custo.

### 12. UI (M1D.5)

```
Cérebro:        Local | OpenAI | Claude
Modelo OpenAI:  rótulos vindos do catálogo para a allowlist
                (hoje: GPT-5.6 Sol, GPT-6.1 Sol, GPT-5.6 Terra, GPT-5.6 Luna)
```

A UI só oferece o que o backend declarar: estado de cada cérebro (seção 10), modelos da
allowlist que o catálogo confirma e esforços permitidos. A escolha viaja como `provider`, `model`
e `reasoning_effort` e é validada no servidor; valor fora da allowlist é recusado, nunca
corrigido. Nada disso existe na interface atual.

### 13. OpenAI General ≠ Codex Developer

Um futuro `codex_developer` poderá ter repositório, ferramentas e aprovações, com DEC própria,
perfil próprio e sob o Approval Gate. Nenhuma dessas capacidades é concedida ao provider geral:
sem shell, sem leitura ou escrita de arquivos, sem repositório, sem MCP, sem plugins, sem web.

### 14. Canário (M1D.3) e critério de promoção

O canário real, com autorização humana e a flag ligada só no QA, avalia **segurança e qualidade
como cérebro geral**, com tarefas de conversa geral, explicação, estudo, reescrita e análise
textual. Se o Codex se comportar excessivamente como agente de código (persona, formato,
pedidos de ferramenta) ou depender de ferramentas para responder, o `openai_general` **não é
promovido**.

Pendências que a M1D resolve antes do canário, ou traz para decisão humana:
- versão stable oficial do CLI a fixar e forma de instalação;
- login oficial no perfil dedicado sem copiar credencial (senão, STOP);
- skills internas que o CLI materializa no `CODEX_HOME` (M1D.1; se influenciarem o provider e
  não puderem ser desativadas, STOP);
- critério de exclusão de turnos do histórico (seção 4);
- prova positiva de zero MCP e efeito de `forced_login_method="chatgpt"`;
- regra de elegibilidade do `@openai` no Automático (reescrita e análise textual precisam enviar
  o texto colado; o filtro léxico da DEC-051 não é herdado automaticamente), sempre com a
  Privacy Barrier como piso;
- padrão e teto de esforço; efeito das instruções-base do Codex na qualidade.

**Alternativa futura oficial, registrada e não implementada:** "Sign in with ChatGPT" pelo
`codex app-server` (JSON-RPC), caso o `exec` não sirva como cérebro geral.

### Riscos e limitações

- **P2 — conta de workspace:** o uso do Jarvis consome a franquia do workspace e fica sob as
  regras dele (aceito pelo humano nas condições da seção 10).
- **P2 — cota compartilhada:** a janela de 5 horas é a mesma do Codex de programação; estava em
  100 % na investigação.
- **P2 — persona de agente de código:** as instruções-base do Codex ficam ativas numa conversa
  geral; o canário decide se isso impede a promoção.
- **P2 — atualização do CLI:** flags e nomes de features mudam entre versões; por isso versão
  fixada, verificação de versão no preflight e revalidação do isolamento a cada troca.
- **P2 — tentativa de ferramenta invisível** no JSONL e **modelo efetivo não informado**.
- **P3 —** `max_output_tokens` não tem flag; `output_format="json"` poderia usar
  `--output-schema`, fora da v1.

**Riscos resolvidos por decisão humana:** `AGENTS.md` global (perfil dedicado) e dependência do
CLI alfa embutido no app (CLI standalone stable fixado).

### Plano M1D (antes da M2; cada etapa com gate humano)

- **M1D.1 — contrato:** provider `openai_subscription`, `BrainRequest` com `provider`/`model`/
  `reasoning_effort`, mais de um provider por assinatura, estado de privacidade e contrato de
  payload no `CloudPayload`, opt-in de histórico na Privacy Barrier, estados, allowlist,
  variáveis e versão do CLI; investigação das skills internas do CLI. Contrato e testes, sem
  provider real.
- **M1D.2 — adapter + CLI falso:** preflight, perfil dedicado, argumentos de isolamento, leitura
  do JSONL, estados, tempo máximo com grupo de processos, catálogo e allowlist, cota, zero
  subprocessos em 🔒 Local e as provas obrigatórias da seção 5. Nenhuma chamada real.
- **M1D.3 — canário real autorizado:** instalação do CLI stable fixado, login oficial no perfil
  dedicado pelo humano, uma geração isolada e uma pelo Gateway; segurança e qualidade (seção 14).
- **M1D.4 — `@openai` + Brain Gateway:** marcador no Automático e em Estudos, rodapé de origem e
  `resultado.cerebro`, recusa explícita nos demais modos e em 🔒 Local.
- **M1D.5 — UI de cérebro e modelo + build/QA:** seletor da seção 12, diagnóstico
  `brain_openai`, build, instalação e QA real.
- **M2 — fundação do Dashboard v2** só depois.

**Alternativas rejeitadas:** OpenAI API paga ou Responses API direta; automação do chatgpt.com
ou reuso de cookies; `--sandbox read-only` como isolamento (lê o disco inteiro); perfil dedicado
com cópia ou link do `auth.json` (o Jarvis passaria a manusear credencial); usar o `~/.codex`
normal com o `AGENTS.md` global; o CLI alfa embutido no ChatGPT.app como dependência; `latest`
sem versão fixada; fixar slug de modelo no código; fallback automático entre cérebros ou para API.

## JARVIS-DEC-081 — Message Provenance & Cloud History Eligibility

**Status:** Aceita · **Data:** 14/10/2026 — decisão humana depois de a investigação da M1D.1
parar no gate de proveniência (`main @ 170f522`, DEC-080 aceita). Documentação mais uma prova
isolada das skills do Codex contra servidor falso local; **nenhum schema, código ou CLI
instalado**. Implementação na M1D.1. **Complementa a DEC-080** (histórico do `openai_general`,
seção 4, e isolamento, seção 5). Ajustes finais aprovados na mesma data: limite do histórico
(seção 6), `CHECK` do schema (seção 1), atomicidade do turno (seção 4), regra de linhagem
(seção 7) e requisitos produtivos do isolamento (seção 8).

**Contexto — por que o vínculo atual não serve:** o único elo entre uma mensagem do assistant e
a execução que a originou é `messages.request_id`. O `/process` aceita esse id vindo do cliente
(`runtime._rid_de`); `executions` é gravada com `ON CONFLICT(request_id) DO UPDATE`, então um id
reusado sobrescreve a execução de outra conversa; `executions` não tem `conversation_id`; e as
duas mensagens do turno são gravadas depois da transação da execução, cada uma na sua, em
best-effort (`except PersistenceError: pass`). O vínculo pode colidir, ser escolhido pelo
cliente, apontar para mais de uma conversa e sumir numa falha. A proveniência passa a viajar na
própria mensagem.

### 1. Schema v13

- Coluna nova `messages.proveniencia TEXT NULL`; migração **aditiva** v12 → v13.
- Mensagens já gravadas ficam `NULL`. **Nunca** se infere nem se reclassifica retroativamente.
- Campo interno: não aparece em nenhuma API (`/conversations`, `/executions`, `/process`) nem na
  UI.
- `CHECK (proveniencia IS NULL OR proveniencia IN ('user_input', 'local_plain',
  'openai_general', 'claude', 'derived_blocked', 'system_flow'))` — nullable, vocabulário fechado.
- **Sem valor padrão:** `local_plain` nunca é default. Ausência ou erro de propagação grava
  `NULL`, que é inelegível.
- Migração idempotente: o rollback para o app anterior reescreve `schema_info` (lição da
  DEC-078), e a coluna já existente não pode quebrar a próxima abertura.

### 2. Vocabulário (fechado na v1)

| Valor | Significado |
|---|---|
| `user_input` | texto digitado pelo usuário |
| `local_plain` | resposta do modelo local sem nenhuma fonte proibida (seção 3) |
| `openai_general` | resposta do OpenAI General |
| `claude` | resposta do Claude |
| `derived_blocked` | conteúdo que usou, direta ou indiretamente, alguma fonte proibida |
| `system_flow` | mensagem de fluxo do sistema (aprovação, clarificação, erro, aviso, módulo indisponível) |

`NULL` = desconhecido = inelegível.

### 3. Semântica: linhagem do conteúdo

A proveniência diz de onde veio o **conteúdo**, não só qual modelo escreveu o texto. Qualquer
resposta que use, direta ou indiretamente, MemoryEngine ou perfil, MKB, Fontes ou Grafo,
attachment, web, Developer, ferramenta, arquivo local ou catálogo de projetos é
`derived_blocked`, **mesmo que o texto final tenha sido gerado pelo modelo local**. Em mistura,
a fonte proibida vence.

### 4. Escrita e atomicidade do turno

- Mensagem do usuário: `proveniencia = user_input`.
- Mensagem do assistant: a origem é decidida **antes** do INSERT, por quem produziu a resposta, e
  gravada no **próprio** INSERT.
- Nunca depende de `request_id`, de `executions`, de análise posterior do texto ou de
  heurística. `request_id` não participa da decisão de elegibilidade do histórico.
- **Atomicidade (M1D.1):** a mensagem do usuário e a do assistant de um turno conversacional são
  gravadas na **mesma transação**, cada uma com a proveniência já definida. Falha em qualquer
  INSERT desfaz as duas (rollback); não existe mais mensagem órfã por gravação best-effort.

### 5. Histórico elegível para o OpenAI (v1)

| Assistant | Entra no histórico? |
|---|---|
| `local_plain`, `openai_general` | sim, se o par inteiro passar (abaixo) |
| `claude`, `derived_blocked`, `system_flow`, `NULL` | não |

O texto do usuário do mesmo par passa **integralmente** pela Privacy Barrier, sem redação. Se
qualquer metade do par for proibida, **o par inteiro sai**. Nada é redigido, mascarado ou
"limpo" para caber.
Para o histórico, isto substitui o mascaramento de dados pessoais citado na DEC-080 (seção 4):
no histórico não há redação, só inclusão do par inteiro ou exclusão.

### 6. Formação dos pares

- Sem `request_id`. Dentro da mesma `conversation_id`, na ordem de gravação: `user_input`
  seguido imediatamente de um assistant elegível.
- Só pares completos e inequívocos entram. Ordem inesperada ou mensagem órfã (usuário sem
  resposta, dois usuários seguidos, assistant sem usuário antes) é **fail closed**: o trecho
  anômalo nunca entra.
- **Ordem obrigatória** para cada par:

  ```
  texto completo
  → proveniência
  → Privacy Barrier sobre o conteúdo completo
  → proibido: o par inteiro sai
  → permitido: só então o limite de tamanho
  ```

  Um item grande **não** exclui o par por ser grande; segredo, path ou nome de arquivo além do
  ponto de corte continua reprovando o par, porque a verificação é sobre o texto inteiro.
- **Limites, depois da validação:** cada item vira um recorte determinístico de até **1.500
  caracteres** (o prefixo do texto: o mesmo texto gera sempre o mesmo recorte); entram no máximo
  **4 pares**, do mais recente para o mais antigo, e no máximo **6.000 caracteres** no total. Um
  par entra inteiro ou não entra; o primeiro par que não cabe no total encerra a seleção.
- Nunca se redige nem se remove segredo, path ou nome de arquivo para tornar um conteúdo
  elegível, e nunca se inclui metade de um par para caber no orçamento.

### 7. Propagação da linhagem

Regra conservadora, na ordem — o primeiro degrau que vale decide:

```
usou fonte proibida (seção 3)   → derived_blocked
senão, produzido pelo Claude    → claude
senão, produzido pelo OpenAI    → openai_general
senão, fluxo do sistema         → system_flow
senão                           → local_plain
```

A proveniência acompanha a dependência do conteúdo mesmo quando o produtor final é o modelo
local. O último degrau só vale quando o caminho **declara** a linhagem completa da resposta;
caminho sem declaração, ou com erro na propagação, grava `NULL` (inelegível) — nunca
`local_plain` por padrão.

A M1D.1 mapeia **todos** os caminhos que gravam mensagens para essa regra. Hoje são dois pontos
de escrita no Runtime — o turno conversacional e o turno com attachments — por onde passam Core,
especialistas, MemoryEngine, aprovações, Developer e fluxos de sistema. O turno com attachments e
todo turno de conversa protegida são `derived_blocked`. Caminho que saiba que não consegue
determinar a origem com segurança grava `derived_blocked` ou `system_flow`.

### 8. Prova isolada das skills, MCP, plugins e AGENTS (14/10/2026)

**Como foi feito:** o Codex existente (o alfa embutido no ChatGPT.app, `0.162.0-alpha.17.2`)
rodou só contra um servidor falso da Responses API em `127.0.0.1`, dentro de `sandbox-exec` com
toda saída de rede negada exceto localhost, com `HOME` e `CODEX_HOME` sintéticos e provider sem
autenticação. Nenhum login, nenhuma leitura de `auth.json`, nenhum pedido a `api.openai.com`,
nenhuma cota. Havia sentinelas em: `AGENTS.md` do `CODEX_HOME`, do `HOME/.codex`, do
`HOME/.agents` e do projeto; skills pessoais (`CODEX_HOME/skills`), do `HOME/.codex/skills`, do
`HOME/.agents/skills` e de projeto (`.codex/skills` e `.agents/skills`); instruções e servidor
MCP no `config.toml` (o servidor marca no disco quando é iniciado).

| Cenário | Resultado |
|---|---|
| Controle, sem isolamento (perfil sujo, cwd de projeto) | vazam `AGENTS.md` do `CODEX_HOME` e do projeto, instruções do `config.toml`, skills pessoais, de projeto e de `HOME/.agents/skills`, e as 5 skills de sistema; o servidor MCP é iniciado. Prova que a captura detecta tudo |
| Flags da DEC-080 (perfil sujo) | MCP não inicia; instruções do config e `AGENTS.md` do projeto saem; **ficam** o `AGENTS.md` do `CODEX_HOME` e todo o bloco de skills |
| + `skills.include_instructions=false` | o bloco `<skills_instructions>` some inteiro (pessoais, projeto e sistema) |
| + `skills.bundled.enabled=false` | as skills de sistema não são gravadas no `CODEX_HOME` nem listadas |
| **Desenho final:** perfil dedicado vazio, cwd vazio, `HOME` vazio, flags da DEC-080 e as duas chaves | **zero sentinelas no pedido**, zero bloco de skills, zero skill de sistema no disco, MCP não iniciado |

**Achado que muda o desenho — skill por menção:** mesmo com as duas chaves, um texto com
`$nome-da-skill` faz o CLI injetar o corpo da skill no pedido (bloco `<skill>`). Ele procura em
`CODEX_HOME/skills`, nas skills de projeto e em **`HOME/.agents/skills` do HOME do processo**;
`HOME/.codex/skills` e `HOME/.codex/AGENTS.md` não são lidos quando há `CODEX_HOME`. Desligar
`mentions_v2` **não** impede. Com o `HOME` do processo apontando para um diretório vazio, a
menção não injeta nada. Hoje este Mac não tem `~/.agents`, mas isso não é garantia.

**Consequência para o isolamento da DEC-080 (seção 5):** além das flags já decididas,
`-c skills.include_instructions=false`, `-c skills.bundled.enabled=false` e `HOME` do processo
filho = diretório vazio, dedicado e fora do HOME real. Com `cli_auth_credentials_store="file"`,
o login continua só no `CODEX_HOME` dedicado.

**Conclusão do gate:** as skills internas influenciam o contexto, **mas podem ser desligadas**
por chaves oficiais `[skills]` — não há STOP. Ressalvas:
- provado no CLI alfa; **todas as provas são refeitas na versão stable standalone fixada antes
  do canário real**, e se as chaves não valerem lá, é STOP;
- **plugins e apps** não tiveram controle positivo: sem login não carregam. Ficam zero por
  construção (perfil sem plugins; `plugins`, `apps`, `remote_plugin` e `plugin_sharing`
  desligados) e precisam de prova com o login real antes da primeira geração (M1D.3);
- a menção `$skill` continua sendo uma porta: qualquer skill que um dia exista no `CODEX_HOME`
  dedicado seria injetável. O perfil dedicado não pode receber skills.

**Requisito produtivo do `openai_general`** — todo subprocesso Codex roda com:
- `HOME` sintético e vazio — **o `$HOME` real nunca chega ao subprocesso**;
- `CODEX_HOME` dedicado (`~/.codex-jarvis-general`);
- cwd temporário e vazio;
- `skills.include_instructions=false` e `skills.bundled.enabled=false`;
- project docs desativados (`project_doc_max_bytes=0`);
- MCP e plugins desativados (`--ignore-user-config` e as features `plugins`, `apps`,
  `remote_plugin` e `plugin_sharing` desligadas), além do restante do isolamento da DEC-080.

**Pedido capturado no desenho final (estrutura, sem conteúdo):** um único `POST /v1/responses`
ao servidor falso, sem `Authorization`. Corpo: `model=gpt-5.6-sol`, `reasoning`, `store=false`,
`stream=true`, `tool_choice=auto`, `parallel_tool_calls=false`, `include`, `text.verbosity`,
`prompt_cache_key` e `client_metadata` (ids de sessão, turno e instalação do CLI). Itens:
`additional_tools` (`exec` com `apply_patch` e três de recursos MCP aninhadas, `wait`,
`request_user_input` e as de colaboração), três mensagens `developer` (instruções-base do Codex,
≈ 17,7 mil caracteres; papel de agente raiz; modo multiagente) e a mensagem do usuário — nada
mais.

### Riscos

- **P2 — proveniência conservadora demais:** se o mapeamento da seção 7 marcar quase tudo como
  `derived_blocked` (por exemplo, todo turno que passa pelo MemoryEngine), o histórico fica vazio
  na prática. É risco de qualidade, não de privacidade; a M1D.1 mede.
- **P2 — prova só no CLI alfa** e sem controle positivo para plugins e apps.
- **P2 — fora do escopo, registrado:** um cliente local que reuse `request_id` sobrescreve a
  execução de outra conversa; mensagens podem faltar por gravação best-effort.
- **P3 —** conversas antigas não têm histórico elegível (`NULL`); o CLI envia o id de instalação
  dele em `client_metadata`.

### Prontidão para a M1D.1

Pronta para começar, com a ordem: schema v13 + escrita da proveniência e mapeamento dos
caminhos (seções 1, 4 e 7) → montagem do histórico (seções 5 e 6) → contrato do Brain Gateway da
DEC-080 (`BrainRequest`, registry, Privacy Barrier, `CloudPayload`, provider falso), com a
gravação atômica do turno (seção 4). O isolamento da DEC-080 passa a incluir o requisito
produtivo da seção 8. Nada disso foi implementado nesta decisão.

## JARVIS-DEC-082 — Persistent OpenAI Subscription Availability

**Status:** Aceita · **Data:** 16/10/2026 — microcontrato aprovado pelo dono, depois de uma
proposta que comparou seis opções sobre `main @ c3944d2` (escolhida a de arquivo dedicado).
Somente documentação (etapa 082.0): nenhum código, teste, configuração real ou geração.
Implementação em 082.1 a 082.3, cada uma com gate humano. **Complementa a DEC-080** (seção 6) e
**convive com a DEC-060 sem alterá-la**.

**Problema:** `OpenAISubscriptionSettings.from_env()` lê só o ambiente do processo do Runtime, e
`runtime._configurar_servidor` a chama sem argumento. O Jarvis.app aberto pelo Finder, pelo
LaunchAgent (`/usr/bin/open -a Jarvis`) ou por "Reiniciar Jarvis" não recebe variáveis, e o
RuntimeManager só repassa o próprio `os.environ`. O `config.json` da DEC-060 aceita só 6 chaves
e exclui de propósito qualquer flag de Brain/cloud: uma chave a mais recusa o arquivo inteiro.
Hoje o OpenAI só liga por lançamento (`open --env JARVIS_BRAIN_OPENAI_SUBSCRIPTION=1 --env
JARVIS_BRAIN_OPENAI_CLI=<binário fixado>`), e reabrir o app o desliga.

**Alternativas rejeitadas:**
- **ampliar a allowlist do `config.json`:** um valor OpenAI inválido recusaria o arquivo inteiro
  e derrubaria briefing e OAuth; um build anterior recusaria o `config.json` com chaves que não
  conhece;
- **seção própria no `config.json` com `version: 2`:** o build anterior recusaria o arquivo
  inteiro, mesmo com o OpenAI desligado;
- **`LSEnvironment`, `EnvironmentVariables` no LaunchAgent, `launchctl setenv`, UserDefaults:**
  os motivos da DEC-060; o `LSEnvironment` ainda seria apagado a cada instalação do bundle;
- **ativação só por sessão, pelo menu:** não é persistente;
- **toggle no Dashboard ou no banco:** a página local passaria a poder ligar cloud.

### 1. Arquivo dedicado e localização

`brain_openai.json`, na pasta de dados do app, ao lado do `config.json` e independente dele. É
lido pelo Runtime e pela CLI da seção 6. O caminho é resolvido nesta ordem:

1. `JARVIS_OPENAI_CONFIG_FILE=off` (sem distinção de maiúsculas, espaços aparados) → desligado;
   nada é lido.
2. `JARVIS_OPENAI_CONFIG_FILE=<caminho absoluto>` → esse arquivo. Caminho relativo → recusa
   (`invalid_override`).
3. `JARVIS_APP_DATA_DIR` não vazio → `<pasta>/brain_openai.json`.
4. Padrão: `~/Library/Application Support/Jarvis/brain_openai.json`.

**`JARVIS_CONFIG_FILE` não afeta este arquivo**, nem com `off` nem com outro caminho: cada
configuração é desligada pela sua própria variável.

A variável não usa o prefixo `JARVIS_BRAIN_OPENAI_` por três motivos: pela seção 4, a presença
dela levaria o grupo para o ambiente; `aplicar_offline` a apagaria; e `from_env` a recusaria
como desconhecida.

### 2. Formato v1

```json
{
  "version": 1,
  "enabled": true,
  "cli_path": "/Users/<usuário>/.local/opt/codex-cli/0.162.1/codex",
  "daily_limit": 5
}
```

**Documento:**
- texto UTF-8 e JSON válido, sem chave duplicada e sem `NaN` ou `Infinity`; senão
  `invalid_json`;
- objeto JSON no topo, até 4 KiB; senão `invalid_document`.

**Chaves:**
- o conjunto é fechado: `{version, enabled, cli_path, daily_limit}`;
- outra chave → `unsupported_key` (ou `forbidden_key`, seção 3);
- modelo, esforço, `CODEX_HOME`, allowlist e timeout **nunca** são persistidos. Valem os padrões
  canônicos do backend e a escolha efêmera por mensagem (M1D.5).

**Tipos exatos:** `type(v) is bool` e `type(v) is int`. `true` não vale como inteiro, `1` não
vale como booleano e `1.0` não vale como inteiro.

| Campo | Obrigatório | Tipo exato | Regra |
|---|---|---|---|
| `version` | sim | `int` | igual a 1; outro inteiro → `unsupported_version`; ausente ou de outro tipo → `invalid_document` |
| `enabled` | sim | `bool` | — |
| `cli_path` | sim com `enabled: true`; opcional com `false` (guardado para reabilitar) | `str` | abaixo |
| `daily_limit` | não (ausente = 5) | `int` | 1 a 20 |

**`cli_path` — validação lexical e de tipo, sempre que presente** (inclusive com
`enabled: false`):
- `str` de 1 a 1024 caracteres, sem espaço nas pontas e sem caractere de controle;
- absoluto (`~` é recusado);
- normalizado (`os.path.normpath(v) == v`);
- **não começa por `//`**, porque o `normpath` do POSIX preserva duas barras iniciais;
- textualmente fora do repositório.

**Verificações de filesystem, obrigatórias com `enabled: true`** (na leitura e no `habilitar`):
- fora do repositório depois de resolvido;
- existe;
- o próprio caminho **não é symlink** (`lstat`);
- é **arquivo regular**.

Com `enabled: false`, nenhuma delas é exigida: um `cli_path` guardado que aponte para um binário
removido não invalida o arquivo. Falha em qualquer regra do `cli_path` → `invalid_value`.

**SHA-256 do CLI fixado: a leitura normal de `brain_openai.json` nunca o calcula.** Ele é
obrigatório só em dois pontos:
1. no comando `config_openai habilitar`, antes de persistir `enabled: true` (seção 6);
2. no `OpenAISubscriptionProvider`, antes de qualquer subprocesso, pelo mecanismo de integridade
   e cache que já existe (M1D.3).

| Componente | Papel |
|---|---|
| leitura do arquivo | validade da configuração |
| `habilitar` | prova inicial do artefato |
| provider | autoridade de integridade em runtime |

Se o binário mudar depois da habilitação, o arquivo continua parseável e válido, e o provider
falha fechado em `cli_hash_mismatch` antes de executar o Codex. Versão e login também continuam
conferidos só pelo provider, antes de qualquer processo (DEC-080).

A faixa de 1 a 20 e o padrão 5 são do arquivo v1. As variáveis de ambiente mantêm as faixas da
M1D.2.

### 3. Validação, segredo e permissões

**Fail closed, sem aplicação parcial:** em qualquer erro, nada do arquivo é aplicado e a flag do
OpenAI fica desligada.

**Ordem da leitura:**
1. abertura segura;
2. tamanho;
3. UTF-8;
4. varredura de valores secretos **no texto bruto** (cobre JSON quebrado e aninhado);
5. parse (`invalid_json`);
6. nomes suspeitos, recursivamente;
7. versão: `version` inteira diferente de 1 → `unsupported_version`, e as regras v1 dos passos
   seguintes não se aplicam;
8. chaves fora do conjunto;
9. tipos e valores;
10. estrutura.

Com mais de um erro, vale o mais grave: `forbidden_key` > `forbidden_value` > `invalid_json` >
`unsupported_version` > `unsupported_key` > `invalid_value` > `invalid_document`.

**Segredo, nunca:**
- **nomes suspeitos** (comparados em maiúsculas) → `forbidden_key`: `SECRET`, `TOKEN`, `PASSW`,
  `PRIVATE`, `REFRESH`, `CREDENTIAL`, `API_KEY`/`APIKEY`, `KEY` como palavra, `AUTH`, `BEARER`,
  `COOKIE`, `SESSION`;
- **valores** (qualquer string, inclusive sob chave recusada) → `forbidden_value`:
  - chave OpenAI `sk-…` (`sk-proj-`, `sk-svcacct-`, `sk-admin-`…), sempre com fronteira antes
    de `sk-` (`(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{16,}`). Sem a fronteira, `/desk-files` seria
    recusado;
  - JWT (`eyJ…` com dois pontos);
  - `Bearer` (sem distinção de maiúsculas) seguido de token;
  - material PEM ou de chave privada (`-----BEGIN`);
  - tokens Google, por paridade com a DEC-060 (`ya29.`, `1//`, `GOCSPX-`).

  Um diretório chamado `sk-` seguido de 16 ou mais caracteres no caminho do CLI é recusado.
  É um falso positivo aceito, porque falha fechado.

**Valor nunca ecoado:**
- erro, exceção, `repr`, log, diagnóstico e CLI carregam só o código e, para chave do conjunto
  fechado, o nome dela;
- chave desconhecida aparece como "chave informada";
- nenhum valor ou caminho recebido aparece.

**Permissões** (as da DEC-060, em código próprio; `config_local.py` não muda):
- **leitura:**
  - abertura com `O_RDONLY | O_NOFOLLOW | O_NONBLOCK` e `fstat` no próprio descritor;
  - o arquivo precisa ser regular, do próprio usuário e sem bit de grupo ou outros (0600);
  - symlink, outro dono ou permissão aberta → `insecure_permissions`;
  - pasta ou FIFO → `not_regular_file`;
- **escrita**, só pela CLI:
  - pasta nova 0700;
  - temporário 0600 na mesma pasta, `fsync` e `os.replace`;
  - o temporário é apagado em caso de falha.

### 4. Precedência em bloco e autoridade única

- **Ambiente primeiro.** Se **qualquer** `JARVIS_BRAIN_OPENAI_*` estiver no ambiente do
  processo, mesmo vazia, o grupo inteiro vem do ambiente e o arquivo **não é aberto**.
- **Tradução do arquivo.** Senão, um arquivo válido com `enabled: true` vira, numa cópia do
  ambiente:
  - `JARVIS_BRAIN_OPENAI_SUBSCRIPTION=1`;
  - `JARVIS_BRAIN_OPENAI_CLI=<cli_path>`;
  - `JARVIS_BRAIN_OPENAI_DAILY_LIMIT=<n>`.

  Com `enabled: false`, ou com o arquivo ausente, desligado ou recusado, nada é injetado e a
  flag fica desligada.
- **Uma autoridade.** `os.environ` nunca muda. A cópia é montada só por `runtime.servir` e
  entregue a `criar_servidor(openai_env=…)`, que a passa para
  `OpenAISubscriptionSettings.from_env(openai_env)`. `from_env` continua sendo a única
  autoridade: padrões de modelo, esforço, perfil, allowlist e timeout. Sem o parâmetro,
  `criar_servidor` lê só o ambiente, como hoje.
- **Desligar por lançamento:** `open --env JARVIS_BRAIN_OPENAI_SUBSCRIPTION=0 -a
  /Applications/Jarvis.app`.
- **As fontes nunca se misturam.** Um `export` velho no shell com só parte do grupo também leva
  o grupo para o ambiente, e o resultado é a flag desligada.

### 5. `from_env()` — lado do ambiente

Recusa sem nunca ecoar o nome inadequado nem o valor recebido, e qualquer recusa desliga o
provider (`blocked_reason`). **Precedência das recusas** — a primeira que se aplica decide:

1. **Recusa do grupo, mesmo com `SUBSCRIPTION=0`** → configuração `invalid`:
   - variável `JARVIS_BRAIN_OPENAI_*` desconhecida: `api_key_not_accepted` quando o nome é
     suspeito (lista da seção 3, que amplia a atual), senão `unknown_setting`;
   - valor com padrão genérico de segredo (seção 3) em qualquer variável do prefixo, conhecida
     ou não: `secret_not_accepted`.
2. **`JARVIS_BRAIN_OPENAI_SUBSCRIPTION` malformada** → `invalid_subscription`, configuração
   `invalid`. A flag **não sofre trim nem coerção**: só valem os tokens canônicos, sem distinção
   de maiúsculas — ligada `1`, `true`, `yes`, `on`, `sim`; desligada `0`, `false`, `no`, `off`,
   `nao`, `não`, vazia ou ausente. Qualquer outro texto, inclusive com espaço nas pontas ou
   caractere de controle, é malformado.
3. **Flag canônica desligada** → `flag_off`, configuração `disabled`. Mantém a compatibilidade da
   M1D.2: valor fora do formato de outra variável conhecida não aparece enquanto a flag está
   desligada.
4. **Somente com a flag ligada**, validação semântica das demais variáveis conhecidas, como na
   M1D.2 e também sem trim → configuração `invalid` com o código da variável
   (`invalid_cli_path`, `invalid_codex_home`, `codex_home_shared`, `invalid_models`,
   `invalid_model`, `invalid_reasoning_effort`, `invalid_daily_limit`, `invalid_timeout`).

As faixas atuais das variáveis não mudam.

### 6. CLI

`python3 -m core.config_openai status | habilitar [CAMINHO_DO_CLI] | desabilitar | limite N |
remover`

- **`habilitar CAMINHO`:**
  1. valida o caminho pela seção 2, com as verificações lexicais e as de filesystem (symlink e
     arquivo não regular são recusados);
  2. confere o **SHA-256 completo contra `CLI_SHA256_FIXADO`**, só lendo o arquivo, **sem
     executar o Codex**;
  3. só então grava `enabled: true`, mantendo o `daily_limit`.

  Sem caminho, reusa o gravado, revalidado e re-hasheado.
- **`desabilitar`:** grava `enabled: false` e preserva `cli_path` e `daily_limit`.
- **`limite N`:** de 1 a 20.
- **`remover`:** apaga o arquivo.
- **`status`:** mostra
  - o local do arquivo (como `~/…`) e o estado;
  - se está habilitado;
  - a situação do CLI no disco, sem o caminho: existe e é arquivo regular / não encontrado /
    ilegível / é symlink / não é arquivo regular / resolve para dentro do repositório / não
    definido;
  - o limite;
  - se o ambiente deste shell tem variáveis do prefixo.

  O `status` é somente leitura: **não calcula SHA-256 e não executa o Codex**. A integridade do
  binário é validada somente pelo `config_openai habilitar` e pelo `OpenAISubscriptionProvider`
  em runtime (seção 2).
- **Regras gerais:**
  - **os comandos que alteram (`habilitar`, `desabilitar`, `limite`, `remover`) só gravam ou
    removem um alvo cujo basename seja exatamente `brain_openai.json`.** Qualquer outro nome é
    recusado sem tocar no arquivo: é a proteção contra um `JARVIS_OPENAI_CONFIG_FILE` apontado
    por engano para o `config.json` ou outro arquivo. O `status` continua somente leitura;
  - nunca imprime `cli_path` nem valor recebido;
  - erro de uso → rc 2, sem ecoar argumentos;
  - recusa editar um arquivo recusado (só `remover` passa), recusa com `off` e com override
    relativo;
  - **não há importação do ambiente:** habilitar é sempre o ato explícito `habilitar`;
  - o módulo nunca importa `subprocess`.

### 7. Diagnóstico

`/diagnostics.brain_openai` ganha três campos. **Nenhum caminho** aparece neles, nem
`cli_path`, `HOME` ou valor:

| Campo | Vocabulário |
|---|---|
| `config_source` | `none` · `file` · `env`: de onde veio a configuração aplicada |
| `config_status` | `absent` · `valid` · `invalid` · `disabled` |
| `config_reason` | código fechado ou `null` |
| `config_blocked_reason` | `null` · `flag_off` · `secret_not_accepted` · `api_key_not_accepted` · `unknown_setting` · `invalid_subscription` · `invalid_cli_path` · `invalid_codex_home` · `codex_home_shared` · `invalid_models` · `invalid_model` · `invalid_reasoning_effort` · `invalid_daily_limit` · `invalid_timeout` |

| Situação | `config_source` | `config_status` | `config_reason` |
|---|---|---|---|
| arquivo ausente | `none` | `absent` | `null` |
| arquivo válido (`enabled` `true` ou `false`) | `file` | `valid` | `null` |
| arquivo recusado | `none` | `invalid` | `invalid_json` · `unsupported_version` · `invalid_document` · `not_regular_file` · `insecure_permissions` · `unsupported_key` · `forbidden_key` · `forbidden_value` · `invalid_value` · `invalid_override` |
| ambiente vence; recusa do grupo (desconhecida, nome suspeito, segredo), mesmo com `SUBSCRIPTION=0` | `env` | `invalid` | `env_precedence` |
| ambiente vence; `JARVIS_BRAIN_OPENAI_SUBSCRIPTION` malformada (`invalid_subscription`) | `env` | `invalid` | `env_precedence` |
| ambiente vence; flag canônica desligada (`0`, …, vazia ou ausente) e sem recusa do grupo | `env` | `disabled` | `env_precedence` |
| ambiente vence; flag ligada e outra variável conhecida recusada por `from_env` | `env` | `invalid` | `env_precedence` |
| ambiente vence; configuração efetiva habilitada e válida | `env` | `valid` | `env_precedence` |
| `JARVIS_OPENAI_CONFIG_FILE=off`, sem variável do prefixo | `none` | `disabled` | `config_off` |
| Runtime criado sem a resolução (testes, chamadores antigos), sem variável do prefixo | `none` | `disabled` | `not_loaded` |

Com qualquer variável do prefixo no ambiente, vale sempre uma das cinco linhas "ambiente vence",
inclusive com `JARVIS_OPENAI_CONFIG_FILE=off` e no Runtime criado sem a resolução. A causa exata
de uma recusa do ambiente fica em `config_blocked_reason`: sempre um código fechado (por exemplo
`secret_not_accepted`, `unknown_setting`, `invalid_model`), que nunca ecoa o valor recebido.

- **Campos existentes continuam:** `enabled` diz se o provider está registrado, e
  `config_blocked_reason` continua vindo de `from_env`.
- **Inalterados:** `/diagnostics.config_local` e a UI normal, que não lê nem mostra a origem.
- **Log de início do Runtime:** só `config_source`.

### 8. Suíte e hermeticidade

- **`aplicar_offline`:** define explicitamente `JARVIS_CONFIG_FILE=off` **e**
  `JARVIS_OPENAI_CONFIG_FILE=off`, além de remover todo `JARVIS_BRAIN_OPENAI_*`.
- **Testes do recurso:** usam HOME falso e override para pastas temporárias, nunca o
  `~/Library` real.
- **Controle positivo obrigatório:**
  - o arquivo plantado é lido sem o contrato e fica desligado com ele;
  - o provider não é registrado;
  - o CLI falso não roda nenhum subprocesso.
- **Runtime iniciado à mão contra dados reais** (scratch, QA) precisa de
  `JARVIS_OPENAI_CONFIG_FILE=off`, porque o arquivo real agora pode habilitar cloud.

### 9. Mantido

- **Habilitado não é usado.** Todo uso continua exigindo:
  - `@openai` explícito no Automático ou em Estudos (DEC-080, seção 7);
  - a Privacy Barrier, com 🔒 Local absoluto (seção 8);
  - a cota local;
  - o CLI fixado por versão e SHA-256.
- **Credenciais:** a seção 9 da DEC-080 não muda. O arquivo guarda só um caminho de executável,
  um booleano e um inteiro.
- **`config.json`:** o da DEC-060 continua com as mesmas 6 chaves, sem nenhuma de Brain/cloud.

### 10. Rollback e compatibilidade

- **Build anterior:** ignora `brain_openai.json` (o OpenAI volta a depender só do ambiente) e
  continua lendo o mesmo `config.json`. Não há passo de rollback.
- **Arquivo com `version` inteira diferente de 1:** `unsupported_version`.
- **Troca da versão fixada do CLI:** continua sendo um gate próprio. Um `cli_path` para outro
  binário falha de forma visível no adapter (`cli_hash_mismatch`/`cli_version_mismatch`).

### Riscos

- **P2 — habilitação persistente:** com o arquivo ligado, todo início do app, inclusive o
  LaunchAgent no login, começa com o OpenAI habilitado. Mitigações: ligar só por `habilitar`
  explícito com hash conferido, uso só com `@openai`, cota local e `config_source` no
  diagnóstico.
- **P2 — escrita pelo mesmo usuário:** qualquer processo do usuário pode gravar o arquivo (o
  0600 só barra outros usuários). É o mesmo modelo de ameaça do `config.json`.
- **P3 — falso positivo de `sk-`** no caminho do CLI (falha fechado).
- **P3 — duas cópias da leitura segura** (DEC-060 e esta), de propósito, para não tocar o código
  da DEC-060. Cada cópia tem seus próprios testes.
- **P3 — Runtime manual contra dados reais** passa a poder habilitar cloud pelo arquivo
  (seção 8).

### Plano (cada etapa com gate humano)

- **082.0 — documentação:** esta DEC e as referências curtas na DEC-060 e na DEC-080.
- **082.1 — módulo:** `core/config_openai.py` (caminho, leitura segura, segredo, resolução, CLI),
  com testes unitários e mutantes. Sem Runtime, provider ou suíte.
- **082.2 — integração:** `servir`/`criar_servidor`, diagnóstico, log de início, `from_env`
  (seção 5) e `aplicar_offline` (seção 8), com testes de integração e hermeticidade, suíte
  completa e mutantes.
- **082.3 — distribuição:** build, instalação com snapshot de rollback e manifesto, e QA real sem
  geração:
  - abrir sem `--env` → `config_source=file`;
  - `--env JARVIS_BRAIN_OPENAI_SUBSCRIPTION=0` → desligado;
  - digest do `config.json` real inalterado.

  Nenhuma geração OpenAI sem autorização separada.

## JARVIS-DEC-083 — M2: Dashboard v2 Foundation

**Status:** Aceita — decisão humana de 2026-10-19 (M2.1 — Discovery & Contract), após
investigação somente leitura do código e do Jarvis instalado (só GETs de metadados — `/health`,
`/status`, `/diagnostics`, `/agents` e contagens de `/conversations` e `/study/plans` — e a página
atual aberta sem enviar mensagem nem gerar briefing); base `main @ 96ecbeb`; somente documentação.
Nenhum código, asset, teste, rebuild ou mudança no Jarvis.app. **Ajusta a DEC-065** (navegação,
UX_BRIDGE_SPEC seção 5), **a DEC-066** (endereço do v2 e momento da virada da raiz), **a DEC-070**
(título da Home, Continuar, bloco Cérebros e polling) e **as DEC-071 e DEC-072** (Integrações
dentro de Sistema; Estudos, Carreira e Memória só entram na navegação com tela própria). As
decisões anteriores não são editadas.

**Estado de partida:** baseline declarado pelo dono em 19/10/2026 — `main @ 96ecbeb`, árvore
limpa, M1A–M1D encerradas, DEC-082 encerrada e operacional, Jarvis instalado e funcional. Os
documentos canônicos não tinham registro formal do PASS da M1D nem do encerramento da DEC-082 (o
roadmap ainda dizia "próxima etapa: M1D"). Esta DEC não cria data nem evidência de PASS: registra o
baseline como declaração do dono e deixa o registro formal como pendência documental.

**Diagnóstico (M2.1):**
- A página atual tem 3.400 linhas em `core/dashboard.py` e ≈ 156 KB montados (≈ 127 KB de JS),
  contra 98 KB na DEC-066; 18 handlers inline, 14 atributos `style=`, 61 usos de `innerHTML` e 66
  cores fixas, sem tokens `--jv-*`. Três navegações concorrentes (abas da sidebar, abas principais
  e overlay Operações) e nenhuma URL: o reload sempre volta para a conversa mais recente.
- Largura estreita quebrada: sidebar fixa de 288 px; a 375 px a área principal fica com 87 px e a
  página rola na horizontal. Operações com até 760 px esconde a navegação inteira, inclusive
  "Voltar à conversa": nenhum botão visível, só Esc fecha.
- "+ Nova conversa" grava a conversa na hora, e a página atual abre sempre a mais recente — que
  costuma estar vazia. A premissa da DEC-070 ("o legado abre exatamente a conversa do Continuar")
  falha quando a mais recente não tem mensagens. O título nasce da primeira mensagem: `titulo`
  vazio significa conversa sem mensagem.
- `/diagnostics` já traz o necessário para a Home (`briefing`, `brain_openai`, `brain_claude`). A
  página atual mostra o limite do OpenAI só depois de escolher OpenAI no composer e não mostra o
  Claude em lugar nenhum. `brain_openai.estado = available` significa só "nenhum bloqueio desde o
  início do Runtime" (o login é verificado na próxima geração); `used_today`/`daily_limit` é o
  limite diário local do Jarvis, não a franquia da conta ChatGPT.
- O status do cabeçalho da página atual não é atualizado periodicamente (só no carregamento e
  depois de ações): o "polling existente" citado na UX_BRIDGE_SPEC (seção 9) não existe.
- O acesso é só por loopback (DEC-068): "mobile" na G3 significa janela estreita e zoom, não
  celular.
- Virar a raiz no fim da M2, com só a fundação, pioraria o uso diário: o usuário abriria o
  Dashboard num shell sem conteúdo próprio e precisaria de mais um clique para conversar.

### 1. Coexistência e virada da raiz (ajusta a DEC-066)

- Durante a M2 e a M3, o Dashboard v2 é servido em **`/v2/`** (`/v2` serve o mesmo documento). A
  raiz `/` e `/index.html` continuam servindo a página atual, sem mudança.
- A M2 cria **`/legacy`**, que serve a página atual com o mesmo conteúdo e os mesmos cabeçalhos de
  `/`. Todo link do v2 para a página atual usa `/legacy`, antes e depois da virada.
- A raiz só passa para o v2 **depois do PASS do gate da M3**, numa etapa própria (seção 8), com
  testes, rebuild, QA real e rollback. A partir dela, `/` e `/v2/` servem o v2, `/index.html`
  acompanha `/` e `/legacy` continua com a página atual até o G3 PASS. A retirada de `/v2/` fica
  para o G3.
- Até a virada, "Abrir Dashboard" no menu bar continua abrindo `/` (a página atual); o app não
  muda. O v2 é aberto pelo endereço `http://127.0.0.1:3000/v2/`. A página atual não ganha link para
  o v2: ela não é alterada nesta etapa.
- Os testes que fazem `GET /` não mudam na M2; passam a usar `/legacy` na virada.

### 2. Servidor e assets (detalha a DEC-066)

- Assets em `core/dashboard_assets/` (pacote só de dados), servidos sob o prefixo `/v2/`, com
  allowlist exata nome → MIME: `index.html` (`text/html; charset=utf-8`); `tokens.css` e `app.css`
  (`text/css; charset=utf-8`); `app.js`, `api.js`, `orb.js`, `view_hoje.js`, `view_conversas.js`
  e `view_sistema.js` (`text/javascript; charset=utf-8`). O `index.html` é servido só em `/v2/` e
  `/v2`; os demais, em `/v2/<nome>`. Qualquer outro caminho sob `/v2/` — inclusive
  `/v2/index.html`, `__init__.py`, diretório, `..` e `%2e%2e` — responde 404. Nenhum caminho de
  arquivo é montado a partir da URL; sem listagem de diretório.
- ES modules nativos com caminhos absolutos (`/v2/app.js`); sem build, CDN ou recurso externo.
- `/v2/` com a CSP estrita da Design Bible (seção 10.1), mais `X-Frame-Options: DENY`, `nosniff`,
  `no-store` e `Referrer-Policy: no-referrer`; `/` e `/legacy` mantêm os cabeçalhos atuais (CSP
  só `frame-ancestors 'none'`).
- Borda (`core/web_boundary.py`, `ROTAS_DASHBOARD`): `/legacy`, `/v2`, `/v2/` e cada asset só com
  GET e sem corpo; o resto segue a regra atual.
- O Dashboard continua só proxy: **nenhum endpoint, schema ou mudança no Runtime/Core**. A M2 lê
  só o `GET /health` do próprio Dashboard.

### 3. Navegação (ajusta a DEC-065, seção 5, e as DEC-071 e DEC-072)

- Sidebar do v2 na M2: **Hoje** (`#/hoje`, tela inicial) · **Conversas** (`#/conversa`) ·
  **Sistema** (`#/sistema`). No rodapé, o link permanente **Dashboard atual** (`/legacy`).
- **Início e Meu Dia são uma tela só:** a Home é **Hoje** (`#/hoje`). A M2 cria a fundação dela; a
  M3 — que continua se chamando "M3 — Meu Dia" — acrescenta os blocos da DEC-070. O `h1` da Home
  passa de "Meu dia" para "Hoje".
- **Integrações ficam dentro de Sistema** (M4), não como item próprio. A forma de navegar entre as
  seções de Sistema é decidida na M4, com o hash carregando só nome de tela ou seção.
- **Item só com tela própria:** Estudos, Carreira e Memória entram na sidebar quando tiverem tela
  própria (M5, DEC-072); nenhum placeholder só para espelhar o roadmap. Pelo mesmo critério, Voz e
  Casa ficam fora da sidebar da M2 (a DEC-065 os previa como "Em breve" no rodapé) e só voltam com
  decisão própria.
- Hash desconhecido leva a `#/hoje`; o hash carrega só o nome da tela (a exceção
  `#/conversa/<conversation_id>` da M5 continua valendo).

### 4. Conteúdo da M2 — fundação sem capability futura

Nenhuma feature futura aparece como disponível, nem como "Em breve".
- **Hoje:** `h1` "Hoje", estado do Jarvis (Orb com texto) e a faixa global quando houver; o texto
  **"O briefing e as conversas continuam no Dashboard atual."** com o CTA **Abrir Dashboard
  atual** (`/legacy`). Nenhum bloco de briefing, ação, continuar ou cérebros antes da M3.
- **Conversas:** **"As conversas continuam no Dashboard atual."** com o CTA **Abrir Dashboard
  atual**.
- **Sistema:** estado do Runtime e da persistência (de `/health`), **"Para reiniciar: menu bar →
  Reiniciar Jarvis"** e o link **Operações no Dashboard atual** (`/legacy`; o painel é aberto
  lá). Sem Integrações, Saúde detalhada, Aprovações ou Capacidades antes da M4.
- TopBar: Orb com texto; sem avatar (M6) e sem contador de aprovações (M5).

### 5. Estado, Orb básico e polling

- `api.js`: só chamadas à própria origem, timeout de 5 s, erro mapeado para texto fixo do
  contrato, nunca texto de exceção.
- `orb.js` (função pura), na M2: **Verificando estado…** (antes da primeira resposta, sem cor de
  estado) · **Offline** (`/health` falha, expira ou traz `online == false`) · **Degradado**
  (`online == true` e `persistencia == false`) · **Local ativo** (online e persistência ok).
  Processando e Erro entram com as primeiras ações (M3); a derivação completa continua na M6.
  "Local ativo" não significa modelo local pronto.
- Faixa global só para offline ("Jarvis offline — inicie pelo menu bar") ou persistência
  indisponível; nunca para falha histórica.
- **Polling de `/health`:** a cada 30 s enquanto a página estiver visível
  (`document.visibilityState === "visible"`); atualização imediata ao voltar a ficar visível e ao
  recuperar o foco da janela; atualização depois de ações relevantes (a partir da M3: gerar
  briefing e enviar mensagem). Com a página oculta, o polling fica suspenso. **Um único timer** na
  página inteira (reagendar sempre cancela o anterior) e no máximo uma requisição de `/health` em
  voo: um disparo durante uma requisição em curso não cria outra. `/diagnostics` nunca entra no
  polling; segue a regra da DEC-071 (ao abrir as telas que o usam, depois do briefing e ao
  recuperar o foco).

### 6. Shell, responsividade e acessibilidade desde a M2

O shell não repete os defeitos achados na M2.1:
- Breakpoints da Design Bible: sidebar completa a partir de 1024 px, só ícones (com nome
  acessível) entre 768 e 1024 px e gaveta abaixo de 768 px. Em 320 px e com zoom de 200%, nenhuma
  rolagem horizontal da página.
- A gaveta tem botão de fechar sempre visível, foco preso enquanto aberta, Esc fecha e o foco volta
  ao botão que a abriu. Nenhum painel esconde a própria navegação ou a própria saída.
- Landmarks (`nav`, `header`, `main`), skip link para o conteúdo, `aria-current` no item ativo,
  `aria-expanded` na sidebar e na gaveta, foco visível com o token `focus`, alvos de pelo menos
  24 × 24 px e `prefers-reduced-motion`.
- Tokens `--jv-*` só em `tokens.css` (fonte única); nenhuma cor fixa fora dele; emojis não
  substituem ícones.
- `localStorage` só para o booleano "sidebar recolhida", com leitura e escrita protegidas.
- CSP e regra DOM/XSS da Design Bible (seção 10): sem `<script>` inline, handler inline ou
  `style=`; `innerHTML` só com markup estática da allowlist revisada.

### 7. Ajustes para a M3 (ajusta a DEC-070)

- **Continuar (só no v2):** o card se chama **Continuar** e mostra a conversa mais recente **com
  mensagens** (`titulo` não vazio), na ordem de `/conversations`; conversas vazias são ignoradas. O
  carregamento da página atual não muda nesta etapa.
  - Enquanto não houver navegação exata e confiável até a conversa (M5), o CTA não sugere
    continuação direta: é sempre **Abrir conversas no Dashboard atual** (`/legacy`), com a ajuda
    fixa **"Escolha esta conversa na lista do Dashboard atual."** O CTA abre o Dashboard atual e
    não promete que a conversa do card abre automaticamente — nem quando ela é a mais recente da
    lista. Leva "Dashboard atual" no rótulo, como todo CTA para o legado (DEC-070).
  - "Continuar no Dashboard atual" e qualquer CTA de continuação direta não são usados no v2 até a
    navegação exata da M5.
  - Sem conversa com mensagens: "Nada para continuar ainda." O plano de estudo continua aparecendo
    só quando é da mesma conversa. A M5 pode redefinir o contrato de Conversa (navegação exata).
- **Bloco Cérebros (novo, só no v2):** depois de Continuar e antes do estado, sobre o
  `/diagnostics` que a M3 já carrega, lendo só `brain_openai.{enabled, estado, used_today,
  daily_limit}` e `brain_claude.{enabled, config_blocked_reason, used_today, daily_limit}`; nunca
  `provider`, `transport`, `profile`, `config_*`, caminho ou modelo como estado. Vocabulário:
  - **Local:** "Modelo local — não verificado pela interface".
  - **OpenAI:** "Desligado" (`enabled == false`); "Habilitado · nenhum bloqueio registrado"
    (`estado == "available"`); "Habilitado" sem qualificador quando `estado` não vem;
    "Último bloqueio: login necessário | limite atingido | alta demanda | indisponível | não
    respondeu a tempo" (pelo `estado`); "Limite diário do Jarvis atingido"
    (`used_today >= daily_limit`); contagem como "N de M hoje (limite do Jarvis)".
  - **Claude:** vocabulário da DEC-071 — "Desligado" (`flag_off`), "Não configurado",
    "Configurado" e "Indisponível" (cota diária esgotada) —, com a contagem no mesmo formato.
  - Proibidos: "disponível agora", "online", "conectado", "cota OpenAI" e qualquer número da
    franquia da conta.
  - O vocabulário vale só no v2; os textos da página atual não mudam por consistência visual.
- **Polling:** a regra da seção 5 substitui o "Polling, se houver, só de `/health`" da DEC-070.
- **Título:** a Home é "Hoje" (`h1`); as demais regras da DEC-070 seguem valendo.

### 8. Sequência (cada etapa com gate humano)

- **M2.1 — Discovery & Contract:** esta DEC e a atualização dos documentos canônicos. Só
  documentação.
- **M2.2 — servidor:** `/legacy`, `/v2/` e allowlist de assets, MIME, cabeçalhos por página e
  borda. Sem visual.
- **M2.3 — tokens e AppShell:** `tokens.css` com o script de contraste; `index.html`, `app.css`,
  `app.js` (roteador por hash), sidebar e gaveta, TopBar e as três telas da seção 4.
- **M2.4 — estado:** `api.js`, `orb.js`, polling da seção 5, faixa global e os estados de tela que a
  M2 usa (loading, offline e error).
- **M2.5 — distribuição e gate da M2:** prova dos assets no bundle (presença, conteúdo não vazio,
  SHA-256 repositório × bundle e autoverificação com o Python empacotado), instalação com rollback
  e QA real (seção 9).
- **M3** segue a DEC-070 com os ajustes da seção 7. **Depois do PASS do gate da M3**, vem a
  **M3.7 — virada da raiz** (`/` → v2; testes de `GET /` migrados para `/legacy`; rebuild; QA
  real; rollback por `/legacy`, `Jarvis.app.bak` e revert).

### 9. Testes e QA da M2

Política da DEC-066 mantida: JS fino em funções puras, JXA só suplementar, suíte oficial offline
(`/usr/bin/python3 -m core.tests.suite`) e QA real. Obrigatórios:
- allowlist × arquivos nos dois sentidos; MIME e bytes de cada asset; os 404 da seção 2;
- cabeçalhos: CSP estrita só no v2; `/` e `/legacy` com os cabeçalhos atuais; durante a M2, `GET /`
  idêntico a `GET /legacy`;
- regras estáticas: nenhum `<script>` sem `src`, handler inline, `style=`, recurso externo, `eval`,
  `new Function`, `document.write`, `insertAdjacentHTML` ou `outerHTML`; `innerHTML` só na
  allowlist; nenhum rótulo proibido (Design Bible, seção 6);
- navegação: só Hoje, Conversas e Sistema na sidebar; nenhum item ou texto de Estudos, Carreira,
  Memória, Integrações, Voz ou Casa; nenhum "Em breve" na M2; todo CTA para `/legacy` com
  "Dashboard atual";
- acessibilidade estrutural: landmarks, skip link, nome acessível em todo botão, `aria-current`,
  `aria-expanded`, botão de fechar da gaveta e media query de reduced-motion;
- polling: um único ponto de agendamento, suspensão por `visibilitychange` e nenhum `setInterval`
  paralelo (teste estático); lógica do Orb em função pura (JXA suplementar);
- privacidade: nada pessoal em URL ou `localStorage` (só o booleano da sidebar).

QA real no Jarvis.app reconstruído: `/v2/` e `/legacy`; navegação só por teclado; 320 px e zoom de
200% sem rolagem horizontal; gaveta abre e fecha também sem Esc; VoiceOver básico; parar pelo menu
bar → Offline e faixa em até 30 s (na hora ao recuperar o foco); reiniciar → Local ativo; página
oculta sem chamadas a `/health`; console sem violação de CSP; `/` continua sendo a página atual;
rollback testado.

**Atualizados:** [`UX_BRIDGE_SPEC.md`](UX_BRIDGE_SPEC.md) (cabeçalho, seções 1, 2, 4, 5, 6, 10,
10.1 e 12), [`DESIGN_BIBLE.md`](DESIGN_BIBLE.md) (cabeçalho, seções 5 e 6) e `ROADMAP_CANONICO.md`
(estado, mapa, Sprint 1, UX Bridge e sequência).

**Alternativas rejeitadas:** virar a raiz no fim da M2 (shell sem utilidade diária e um clique a
mais para conversar); Início e Meu Dia como telas separadas; sidebar com as sete áreas do canon e
placeholders; Voz e Casa como "Em breve" na M2; mudar o carregamento da página atual para pular
conversas vazias; adiar Continuar para a M5; CTA "Continuar no Dashboard atual" ou outro de
continuação direta sem navegação exata; trocar os textos do OpenAI na página atual; link para o
v2 dentro da página atual; polling de `/diagnostics`; polling contínuo sem considerar a
visibilidade da página; cards de capability na M2.

**Riscos:**
- **P2 — duas páginas vivas por mais tempo:** a raiz segue na página atual até o PASS da M3 e
  `/legacy` até o G3; qualquer mudança nova na página atual contradiz o canon.
- **P2 — pouco uso real do v2 antes da M3:** ele só abre pelo endereço `/v2/`. Aceito: a M2 não tem
  utilidade diária própria.
- **P3 — Continuar não leva direto à conversa:** o CTA "Abrir conversas no Dashboard atual" abre o
  Dashboard atual e o usuário escolhe a conversa na lista (um clique a mais); resolvido com a
  navegação exata da M5.
- **P2 — lógica JS sem executor oficial:** funções puras, testes estáticos em Python, JXA
  suplementar e QA real.
- **P2 — asset fora do bundle deixa o v2 em branco no app instalado:** pacote com `__init__.py`,
  checagem no `ship` e raiz intacta até a M3.7.
- **P3 — `auth_required` e o estado do briefing somem depois de um reinício** até o próximo
  briefing (DEC-070; reidratação na M4).
- **P3 — "Habilitado · nenhum bloqueio registrado" não prova o login atual**, verificado só na
  geração.
- **P3 — registro formal do encerramento da M1D e da DEC-082** pendente nos documentos.

### Errata — implementação da M2 (Foundation Bundle, 19/10/2026)

Registra só o que a implementação fixou sobre `main @ 0eec3a9`; nenhuma capability nem decisão
nova.
- **Foundation Bundle:** a M2.2 (servidor), a M2.3 (tokens e AppShell) e a M2.4 (estado e polling)
  da seção 8 foram entregues juntas, num único bundle, a pedido do dono. A M2.5 é "Hoje:
  Continuar + Cérebros" (ver a errata da M2.5, abaixo).
- **Rota canônica `#/conversa`** (singular), como na seção 3 e na DEC-072.
- **`/v2` e `/v2/` servem o v2; `/v2/index.html` responde 404.** A borda da M1A recusa segmento
  vazio; `/v2/` é a única exceção, por comparação exata (`CAMINHOS_COM_BARRA_FINAL` em
  `core/web_boundary.py`), nunca como prefixo.
- **Caminhos (ajusta a seção 2):** o HTML referencia os assets por caminho absoluto (`/v2/...`);
  os módulos JS importam uns aos outros por caminho relativo (`./api.js`), resolvido contra a URL
  do próprio módulo.
- **Navegação abaixo de 1024 px (ajusta a seção 6):** nesta versão, a sidebar vira uma barra
  horizontal sob a barra superior, sem esconder nenhum item; a sidebar só com ícones (768–1024 px)
  e a gaveta (abaixo de 768 px) ficam para depois.
- **Token `--jv-on-strong`** (`#FFFFFF`): o texto branco sobre `accent-strong` e `violet-strong`
  da Design Bible (seção 4.1) passa a ter token próprio.
- **Timeout (ajusta a seção 5):** a página desiste de `/health` em 7 s, acima dos 5 s do proxy
  Dashboard → Runtime. O proxy é a autoridade sobre o timeout do Runtime (responde
  `online: false`); o prazo da página só dispara quando o próprio Dashboard não responde. Um teste
  fixa essa relação.

### Errata — M2.5: Hoje com Continuar e Cérebros (20/10/2026)

Registra só o que a M2.5 implementou sobre `main @ cfbaf82`; nenhuma capability nem decisão nova,
e a DEC-070 não muda.
- **Continuar e Cérebros entraram na M2.5**, antes previstos para a M3 (seção 7), a pedido do
  dono. A M2.5 deixou de ser só a distribuição da seção 8: entregou a tela Hoje com os dois cards e
  foi validada com build e smoke do bundle. A instalação em `/Applications`, o QA real no
  Jarvis.app e o rollback ainda não foram feitos.
- **Continuar não expõe título nem preview nesta etapa:** mostra só o texto genérico "Conversa mais
  recente com mensagens" e o horário da atualização (`atualizado_em`). A leitura da página repassa
  à tela apenas se a conversa tem mensagens e quando foi atualizada: o texto do título não chega à
  tela, nem oculto para revelar. É mais restrito que o modo discreto da DEC-070, que segue valendo.
- **Ações rápidas rejeitadas por falta de contrato:** "Nova conversa" dependeria de abrir uma
  conversa nova ou específica no Dashboard atual, o que nenhum contrato garante (a página atual só
  abre a mais recente); "Abrir conversas" e "Sistema" repetiriam o CTA do Continuar e a sidebar,
  sem reduzir cliques.
- **"Local disponível" não é inferido sem evidência canônica:** o Runtime não verifica o modelo
  local (só o RuntimeManager do menu bar sabe, sem contrato exposto); o card Cérebros mostra
  "Modelo local — não verificado pela interface", e só quando o `/health` confirma o Jarvis ativo.
- **Preview rejeitado por privacy-by-default:** `/conversations` não traz preview, e obtê-lo
  exigiria ler o conteúdo da conversa; com o modo discreto ligado por padrão (DEC-070), nenhum
  conteúdo de conversa aparece no Hoje.

## Como registrar novas decisões

Uma nova decisão deve conter:

- identificador sequencial;
- status;
- decisão;
- motivo;
- consequências;
- alternativas relevantes, quando existirem.

Decisões substituídas devem permanecer no histórico e apontar para sua sucessora.
