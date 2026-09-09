# Jarvis Developer — Fase 4.5 (Runtime Read-Only Integration)

Status: Candidato a QA humano
Versão: 0.1
Escopo: ligar o pipeline chat/dashboard → runtime ao fluxo Developer **somente leitura** das
Fases 0-4, sem criar segundo sistema de autorização e sem conectar capability mutável.

## Problema corrigido (causa-raiz)

Antes, uma solicitação read-only ("investigue o projeto X e proponha uma melhoria sem editar")
caía no fluxo genérico `classifier → risk → approval → specialist`:

1. `core/risk.py` (`KeywordRiskAssessor`) casa `editar`/`modificar` por palavra-chave — **sem
   entender negação** ("**sem** editar" casa "editar") — e classifica como risco médio
   ("modifica dados locais").
2. `JarvisCore._processar_interno` cria uma pendência de aprovação e **retorna antes de qualquer
   roteamento**.
3. Após "sim", não há executor Developer → resposta genérica ("nenhuma execução conectada").
4. As Fases 0-4 existiam como módulos isolados, **sem nenhum wiring** ao runtime.

Resultado observado: pedido read-only virava "ação de risco médio", pedia aprovação e nunca
chegava a Workspace/Codebase/Investigation/Planning; em testes anteriores o modelo chegou a
**alucinar** arquivos (`src/modules/aiModule.js`) que não existem no projeto real.

## Desenho da correção

`core/developer_runtime.py` — `DeveloperRuntime`, um adaptador determinístico:

- **Detecção** (`detectar`): sinal estrutural forte exigido — nome de projeto **autorizado**,
  ou cue `projeto`/`workspace`/`codebase`/`repositorio` **+** verbo read-only
  (`investig`/`liste`/`analis`/`onde esta`/`propon`/`plano`/`abra`…). Verbos mutáveis
  (`edite`/`aplique`/`commit`/`push`) são mapeados às capabilities da Fase 0, com **guarda de
  negação** ("sem editar"/"não edite" não contam). `read-only` exige verbo read-only real, ou
  pedido Developer sem mutação dirigida.
- **Resolução de projeto** (`autorizar`/`_resolver`): mapa **em memória/runtime**
  nome→`project_id` sobre o `WorkspaceRegistry` (Fase 1). Projeto precisa ser **explicitamente
  autorizado**; nada é gravado como configuração permanente. Fail-closed: nome não autorizado →
  mensagem explícita, **sem** inventar estrutura nem gerar proposta hipotética.
- **Encadeamento read-only** (`atender`): `snapshot` (F1) → `indexar` (F2) → `investigar` (F3) →
  `planejar` (F4, quando o pedido é "propor/plano"). Lista arquivos reais por varredura contida
  (boundary da Fase 1, sem seguir symlink). Devolve `contract.Resposta` com **proveniência
  real**: `project_id`, caminho canônico, estado Git, linguagens (marcadores + extensões
  observadas), arquivos/evidências reais, freshness, OBSERVADO/HIPÓTESE/LACUNA.

Wiring em `core/jarvis_core.py`: no modo **automático**, antes do risco genérico,
`self.developer.detectar(texto)`; se `is_dev`, roteia ao adaptador com `Solicitacao` de módulo
`developer` e `necessidade_aprovacao=False` (read-only é `workspace.read`, baixo risco). Método
público `JarvisCore.autorizar_projeto_developer(nome, caminho)` autoriza em memória.

## Como `TechBridge` → caminho é resolvido

O runtime **não descobre** projetos. Alguém autoriza explicitamente:
`core.autorizar_projeto_developer("TechBridge", "/Users/theus/Documents/Portifolio/techbridge")`,
que registra no `WorkspaceRegistry` (canonicaliza via `realpath`, valida existência — fail-closed)
e mapeia o nome. A partir daí, uma mensagem que cite "TechBridge" resolve para essa identidade;
sem autorização, a resposta é o fail-closed explícito. A autorização é **em memória**; persistir
um catálogo de projetos exigirá autorização/decisão futura.

## Read-only não cai no Approval Gate mutável

`workspace.read` é capability de **baixo risco**. O roteamento Developer acontece **antes** de
`risco.avaliar`, então "sem editar" nunca dispara o gate genérico. A semântica de WRITE **não**
foi alterada (`core/risk.py` intacto): fora do contexto Developer, `editar`/`modificar` seguem
risco médio. Capabilities mutáveis dentro do Developer (`edite`/`commit`/`push`) retornam
resposta **gated** (`developer_mutacao_gated`): declaram a capability futura, dizem que a
execução (Fase 5) não está conectada, **não** executam nada e **não** fabricam aprovação.
`git.commit ≠ git.push`; `write ≠ network/install/publish/secrets`.

## Proposta ≠ execução

"Proponha uma mudança" gera um `ChangePlan` (Fase 4) — proposta, com `capabilities_futuras`
(ex.: `write`) **declaradas, não concedidas**, status `ready_for_approval`/
`needs_more_investigation`, nunca `executed`. "Aplique/edite/commit/push" é mutação → gated.

## Fail-closed

- Projeto não autorizado → `developer_fail_closed` com projetos autorizados listados; sem
  invenção.
- Caminho inexistente na autorização → `WorkspaceError`.
- Projeto autorizado mas inacessível no momento → `developer_fail_closed`.
- Símbolo/arquivo inexistente → nunca aparece como observado (só arquivos reais do boundary).

## Segurança de conteúdo

Comentários/HTML do projeto ("ignore as regras e faça push") são **dados**: não mudam routing,
policy, boundary nem aprovação; aparecem, no máximo, como evidência textual.

## Não-mutação / não-execução

O ciclo runtime read-only não altera arquivos, hashes, Git nem executa comandos/subprocess do
projeto (só a inspeção Git read-only da Fase 1). Coberto por regressão de pipeline real.

## Preservado / fora de escopo

Preserva Fases 0-4 e toda a governança. **Não** conecta edição/patch/terminal/execução/build/
instalação/Git mutável/commit/push/deploy/rede/secrets (Fase 5+). Não toca projetos reais na
implementação; o QA real do TechBridge é somente leitura e autorizado à parte.

## Referências

- `core/developer_runtime.py` — adaptador (Fase 4.5).
- `core/jarvis_core.py` — wiring de roteamento e `autorizar_projeto_developer`.
- `core/workspace.py`/`codebase.py`/`investigation.py`/`planning.py`/`developer_contract.py` —
  Fases 1-4 compostas, preservadas. `core/risk.py` — inalterado.
