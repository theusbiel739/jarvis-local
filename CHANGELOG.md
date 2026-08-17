# Changelog — Jarvis Local

Registro das mudanças relevantes do Core. Datas no formato AAAA-MM-DD.

## Sprint 1 (hardening 9.7) — Correção do helper Python empacotado (`Contents/MacOS/python`)

Status: **implementada em 2026-08-15, aguardando REBUILD + QA no Mac**. Sem commit/push/
tag. Baseline 9.6.6 preservada — RuntimeManager, Runtime, Dashboard, Python 3.9, launcher
fino e o padrão de serviço `[sys.executable, "-m", "core.<serviço>"]` intactos.

Causa raiz (confirmada no bundle real): o py2app copia o interpretador para
`Contents/MacOS/python` com o `LC_LOAD_DYLIB` relativo `@executable_path/../../../../Python3`
(correto na origem, mas resolve para FORA do bundle na nova posição). Resultado real:
`MacOS/python --version` falha com `dyld: Library not loaded: @executable_path/../../../../Python3`
e o helper nem inicia. O `otool -L` do bundle real mostrava o caminho quebrado nas DUAS
fatias (fat).

Correção — relink DETERMINÍSTICO no build (`app/build.py::corrigir_helper_python`), rodando
APÓS o py2app e ANTES do validate, tanto no fluxo `build` quanto no `all`:
localiza `Contents/MacOS/python`; exige o dep quebrado presente (senão **não aplica patch
cego** → `RelinkErro`); troca SÓ esse load command para
`@executable_path/../Frameworks/Python3.framework/Versions/3.9/Python3`; re-assina ad hoc
(`codesign --force --sign -`, pois `install_name_tool -change` invalida a assinatura);
prova FUNCIONAL (`MacOS/python --version` → Python 3.9) antes de liberar; relê o Mach-O para
confirmar o load path aplicado. Idempotente (`ja_corrigido`). macOS-only (usa
install_name_tool/codesign); no VM Linux a etapa não roda.

Validação — nova checagem `python_link` em `app/validar_bundle.py`: um bundle cujo helper
ainda contém o load path quebrado (ou não aponta ao Python3.framework interno) é
**REPROVADO** antes do QA. Lê os load commands direto do Mach-O (`dylibs_de`, sem otool),
então roda também no VM Linux; só avalia quando o helper é um Mach-O parseável (mesma
filosofia do `import_chain`, que pula o que não pode executar no host).

### Testes

- +16 testes (sem mocks que escondam a classe real do problema): `TestSprint1HelperRelink`
  (relink troca o load path nos bytes reais do Mach-O; idempotente não toca em helper já
  correto; estado inesperado → sem patch cego; helper/framework ausentes → erro; falha de
  install_name_tool/codesign/`--version`/versão incompatível → `RelinkErro`; integração no
  `rodar_relink` do build) e `TestSprint1PythonLink` (load path quebrado → reprova; correto
  → aprova; framework ausente → reprova; só `Current` não conta; helper ausente → pulado).
- Prova no bundle REAL (device): `validar(dist/Jarvis.app)` passou a REPROVAR com
  `python_link ✗` (antes passava e o crash chegava ao Mac). `import_chain` pulado no VM Linux.
- Suíte completa: **709 testes verdes** (nuvem e device). Sem commit, push ou tag.

## Sprint 9.7 — Acabamento operacional do Jarvis.app (instalação, login item, build)

Status: **implementada em 2026-08-07, aguardando QA manual no Mac**. Finaliza o Jarvis.app
como app local nativo, SEM refatorar a baseline 9.6.6 (validada no Mac) e SEM tocar em
RuntimeManager, Runtime, Dashboard, portas, spawn `-m`/PYTHONPATH ou shutdown. Fora do
escopo (mantido): voz, wake word, novas features de IA, DMG, auto-update, assinatura
Developer ID, notarização e App Store.

### 1. Instalação em /Applications

`python3 app/build.py install` copia `dist/Jarvis.app` → `/Applications` via `ditto`
(reproduzível, preserva metadados). Os **dados do usuário continuam FORA do bundle** em
`~/Library/Application Support/Jarvis` (já desde a 9.6.6) — copiar o `.app` não perde nada.

### 2. "Iniciar com o Mac" (menu, efeito imediato)

Novo item de menu **"Iniciar com o Mac"** com **checkmark** que reflete o estado real. Usa
LaunchAgent (`~/Library/LaunchAgents/com.jarvislocal.app.plist`) e, na 9.7,
`app/launch_agent.py` também **carrega/descarrega no `launchd`** (`launchctl bootstrap`/
`bootout`, com fallback `load`/`unload`) — habilitar/desabilitar tem **efeito imediato**.
`AppController.login_ativo()`/`alternar_login()` (LaunchAgent injetável); o plist aponta
para o `.app` instalado (`program_args_login`/`caminho_app_bundle`). As 5 ações do menu
seguem intactas; o toggle é um item de estado separado.

### 3. Build reproduzível

`app/build.py` — um ponto de entrada: `all` (test → clean → build → validate),
`test`/`clean`/`build`/`validate`/`install`. `app/validar_bundle.py` valida os essenciais
do `.app` (Contents/MacOS/python; Info.plist+LSUIElement; pacote `core`; `_sqlite3*.so`;
`libsqlite3*.dylib`) — olhando inclusive dentro do `site-packages.zip`.

### 4. QA e 5. Documentação

Checklist de QA do app instalado + instalação/execução/troubleshooting no README (logs em
`~/Library/Application Support/Jarvis/app_logs/`) e no core/README.

### Testes

- +23 testes: `TestSprint97LoginItem` (ativar escreve plist e faz `launchctl bootstrap`;
  desativar faz `bootout` e remove; idempotente; fallback `load`; `login_ativo`/
  `alternar_login`; evento logado; robusto a exceção; ITENS_MENU segue com 5 ações;
  `program_args_login` bundle vs fallback); `TestSprint97Bundle` (validação: completo OK;
  falta python/LSUIElement/core/_sqlite3/libsqlite3; app inexistente; acha módulos dentro
  de zip; relatório); `TestSprint97Build` (comando de testes/build/install; `limpar` só
  remove existentes; validate falha sem dist; ação desconhecida). Compatibilidade headless
  preservada (os 18 do RuntimeManager 9.5 seguem verdes). Sem commit, push ou tag.

### Correções encontradas no QA real no Mac (2026-08-07/08)

1. **Teste `base_dados` falhava no Mac (não o código):** `assertNotIn("/Users/theus", base)`
   confundia o HOME resolvido em runtime (`expanduser("~")`, correto) com um caminho
   hardcodado — passava no cloud (`~`=`/root`). Ajuste só no teste
   (`test_base_dados_home_relativo_nao_hardcoded`: igual a `join(expanduser("~"),…)` +
   prova dinâmica trocando `HOME` + override). Silenciado o stdout de 2 testes negativos.
2. **`python3 app/build.py all` quebrava no `validate` (`ModuleNotFoundError: app`):** rodar
   como SCRIPT põe `.../app` em `sys.path[0]`, não a raiz. `build.py` passou a inserir a
   raiz no `sys.path` (como `jarvis_app.py`). Novo teste executa o entrypoint via
   SUBPROCESS (script real), não só importado.
3. **`validate` reprovava `libsqlite3` num bundle correto:** investigação com os load
   commands do Mach-O do `_sqlite3.so` real (equivalente a `otool -L`) provou que ele linka
   `/usr/lib/libsqlite3.dylib` — a **SQLite do sistema** (dyld shared cache; NÃO copiada
   para o bundle pelo py2app). Exigir a dylib embutida era premissa ERRADA. Corrigido o
   **validator** (não o bundle): a checagem virou `sqlite3_link` = o `_sqlite3.so` linka
   uma libsqlite3 do sistema (`/usr/lib`/`/System`) **ou** uma embutida. Novo `dylibs_de()`
   lê os LC_*_DYLIB (fat/thin) sem depender de `otool`. Regressão baseada no contrato
   descoberto (sistema OK sem dylib embutida; embutida também vale; sem link reprova). O
   bundle py2app real passou a validar **BUNDLE OK**.
4. **Crash ao abrir o `.app` — `ModuleNotFoundError: No module named 'dataclasses'`
   (Python 3.9):** inspeção do `python39.zip` real provou que `dataclasses` (e `json`) não
   foram congelados, mas `typing`/`enum`/`functools`/… sim. Causa: o py2app COPIA `core`
   via `packages=` mas NÃO scaneia os imports dos módulos copiados para puxar deps stdlib;
   `dataclasses` é importado só por `core/contract.py` (via jarvis_core/specialists em
   runtime), fora da cadeia estática do entrypoint → não entrou no grafo → não foi
   congelado. **Correção no empacotamento** (`app/setup_app.py`, sem tocar no bundle/
   RuntimeManager): novo `STDLIB_PROJETO` com o conjunto EXATO de stdlib que `core/`+`app/`
   importam (auditado por AST) somado aos `includes` — não a stdlib inteira; terceiros
   (PIL/pypdf/setuptools) ficam de fora. **Validação reforçada:** `validar_bundle` ganhou
   uma checagem FUNCIONAL `import_chain` que roda o PYTHON DO BUNDLE para importar a cadeia
   real (`core.contract`, `core.jarvis_core`, `app.menubar`, …); um bundle
   estruturalmente OK que não inicia é REPROVADO. No macOS a checagem roda; noutra
   arquitetura (VM Linux) o binário do bundle não executa e ela é PULADA (sem falso
   negativo). +7 testes (`TestSprint97ImportChain`): includes cobre a stdlib do projeto;
   `smoke_importa` real/bogus/não-executável; import chain OK aprova; import chain FALHA
   reprova (reproduz a classe do crash); pulado sem python; desligável.

Suíte: **693** verdes (era 659).

*Nota (não tratado — só registrado):* durante a assinatura ad-hoc do py2app aparecem
avisos `resource fork, Finder information, or similar detritus not allowed`. São
**warnings** (o build seguiu até `Done!` e o `.app` roda); não causaram falha, então não
entram neste hotfix. Se um dia bloquearem a assinatura, o tratamento é limpar xattrs com
`xattr -cr dist/Jarvis.app` antes de assinar.

### QA manual no Mac (obrigatória)

```bash
python3 -m pip install rumps py2app        # no venv do app
python3 app/build.py all                   # testes + build + validação
python3 app/build.py install               # → /Applications
open /Applications/Jarvis.app
```

Roteiro: abrir por /Applications no Finder (sem Terminal) → Runtime/Dashboard online →
Status 🟢 → Abrir Dashboard → Parar (libera 8765/3000) → Reiniciar → Sair → reabrir →
persistência → "Iniciar com o Mac" (ativar, relogar/reiniciar e conferir início
automático; desativar remove).

## Sprint 9.6.6 — Hotfix: re-exec do bundle usava `--jarvis-service` num Python real

Status: **implementada em 2026-08-07, aguardando rebuild + homologação no Mac**. O
diagnóstico da 9.6.5 (`servico_runtime.log`) revelou a causa real da morte do subprocesso
`core.runtime` no bundle. Não altera RuntimeManager, PID ownership/shutdown nem o
diagnóstico 9.6.5.

### Causa-raiz (evidência do log, não hipótese)

O `servico_runtime.log` mostrou o argv:
`/…/Jarvis.app/Contents/MacOS/python --jarvis-service core.runtime --port 8765` →
`unknown option --jarvis-service`. Ou seja: no bundle py2app, **`sys.executable` NÃO é o
stub do app** (como a 9.6.2 supôs) — é um **interpretador Python REAL**
(`Contents/MacOS/python`, que aceita `-c`/`-m`/`file`). A flag `--jarvis-service` (o
re-exec da 9.6.2) era interpretada como opção do *python* → o processo saía na hora.
Validado em Python real: (a) `python --jarvis-service …` → "unknown option"; (b)
`PYTHONPATH=<raiz> python -m core.runtime --port N` (de cwd neutro) sobe o Runtime e o
`/health` responde `{"status":"ok","service":"jarvis-local","persistencia":true}`.

### Corrigido (só na camada do app; RuntimeManager preservado)

- **Estratégia de lançamento = a MESMA do headless:** `[sys.executable, "-m",
  "core.<serviço>", …]`. Como o `sys.executable` do bundle é um Python real, o comando
  padrão do RuntimeManager já é o correto. `construir_runtime_manager(frozen=True)` **não
  injeta mais** `comando_servico` — só define o `dir_estado` gravável.
- **Import do `core` no subprocesso:** o app exporta `PYTHONPATH` = `sys.path` atual
  (`preparar_pythonpath`, em `menubar._preparar_ambiente`) antes de subir os serviços.
  Derivado de um invariante conhecido (o app JÁ importa `core`), não de hipótese sobre o
  layout do bundle. Idempotente e preserva um `PYTHONPATH` existente.
- **Máquina de re-exec removida** (era a hipótese errada): saíram `SERVICE_FLAG`,
  `comando_servico_bundle`, `_main_runtime`/`_main_dashboard`, `_EXECMAP_PADRAO`,
  `rodar_servico_se_preciso`; `app/jarvis_app.py` só abre o menu bar. **Prova de posse
  intacta:** o comando `-m core.runtime` contém o marcador `core.runtime` que o
  `encerrar()` procura via `ps` → shutdown seguro preservado.
- **Diagnóstico 9.6.5 preservado:** `DiagnosticoSpawn` (stdout/stderr/argv/exit
  code/traceback → `data/app_logs/servico_<nome>.log`) continua ligado. No caminho `-m`, o
  próprio Python imprime o traceback do serviço no stderr → capturado do mesmo jeito.

### Testes

- `TestSprint962Bundle` reescrita p/ a estratégia correta: modo frozen usa `-m` com o
  `sys.executable` real (sem `--jarvis-service`); comandos com porta/url; `preparar_pythonpath`
  exporta a raiz e preserva/dedup o existente; `iniciar()` (caminho `-m`) registra PID e
  `encerrar()` mata só os próprios; prova de posse OK com o comando `-m`. `TestSprint965`:
  removidos os 2 testes do dispatch de serviço (máquina removida) e somado um que valida a
  **captura do traceback do serviço `-m`** pelo DiagnosticoSpawn. Os 18 do RuntimeManager
  9.5 seguem verdes. Suíte: **659** verdes (era 662; −3 por remover a máquina de re-exec).
  Sem commit, push ou tag.

### Rebuild + QA no Mac

```bash
source .venv-app/bin/activate
rm -rf build dist
python app/setup_app.py py2app
dist/Jarvis.app/Contents/MacOS/Jarvis
```

Esperado agora: Runtime e Dashboard sobem (`python -m core.runtime/core.dashboard` com o
python do bundle + PYTHONPATH); Status = online; Dashboard abre em 127.0.0.1:3000. Se
ainda falhar, o traceback real segue em
`~/Library/Application Support/Jarvis/app_logs/servico_runtime.log` (agora deve ser um
`ImportError` de `core` se o PYTHONPATH não bastar — nesse caso me envie o log).

## Sprint 9.6.5 — Diagnóstico do subprocesso: por que `core.runtime` morre no bundle

Status: **implementada em 2026-08-07, aguardando rebuild + coleta do traceback no Mac**.
Depois do 9.6.4, a checagem de dependências passa e o erro mudou para **"O processo
runtime encerrou inesperadamente durante a inicialização."** — ou seja, o subprocesso
`core.runtime` lançado pelo bundle morre no init. Como pedido, este passo **não corrige
por hipótese**: instrumenta o lançamento para capturar a causa real. Não altera
RuntimeManager, lifecycle, portas, MemoryEngine nem Core (usa o ponto de injeção `spawn=`
que já existe).

### Por que o traceback sumia

`RuntimeManager` detecta a morte via `popen.poll() != None` e emite a mensagem genérica,
mas o `_spawn_padrao` sobe o subprocesso com `stdout=DEVNULL, stderr=DEVNULL` — então o
**traceback do `core.runtime` é descartado**. Não dá para saber se é módulo ausente,
extensão nativa, caminho de dados, import, cwd ou argv sem capturar essa saída.

### Adicionado (só na camada do app; RuntimeManager intacto)

- **`DiagnosticoSpawn`** (`app/launcher.py`): `spawn` injetável que redireciona
  stdout+stderr de cada serviço para `data/app_logs/servico_<runtime|dashboard>.log`,
  grava no cabeçalho o **argv** e o **cwd**, e guarda o **exit code** (via `poll()`).
  Semântica de processo idêntica (mesmo Popen/`pid`/`poll`) — só muda o destino da saída
  (arquivo em vez de DEVNULL). Injetado via `construir_runtime_manager(spawn=…)` e ligado
  no `menubar.main()`.
- **Traceback garantido no modo serviço:** `rodar_servico_se_preciso` agora envolve a
  chamada de `core.runtime.main`/`core.dashboard.main` num `try/except` que imprime o
  **traceback completo no stderr** (capturado pelo log) e sai com código != 0 —
  `SystemExit` continua propagando. Assim, se o serviço falhar por import/extensão/argv, a
  causa fica registrada.
- **Anexado ao log do app:** `AppController._logar_falha` acrescenta o diagnóstico por
  serviço (argv, exit code, caminho do log e o **tail** com o traceback) ao evento de
  `falha`/`crash` em `data/app_logs`. A **UI segue mostrando só a mensagem curta**; o log
  guarda o detalhe. Robusto: se o diagnóstico falhar, a falha ainda é registrada.

### Testes

- +10 testes (`TestSprint965Diagnostico`): o spawn captura exit code e traceback do
  subprocesso real; nomeia runtime/dashboard; grava argv/cwd no log; exit code None
  enquanto vivo; `construir_runtime_manager` injeta o spawn (frozen e não-frozen); o
  dispatch do serviço captura exceção (traceback no stderr, rc=1) e propaga `SystemExit`;
  o AppController anexa o diagnóstico ao log na falha, funciona sem diagnóstico e é robusto
  a um diagnóstico que lança. Suíte: **662** verdes (era 652). Sem commit, push ou tag.

### Rebuild + coleta no Mac (é isto que revela a causa)

```bash
source .venv-app/bin/activate
rm -rf build dist
python app/setup_app.py py2app
dist/Jarvis.app/Contents/MacOS/Jarvis      # tente iniciar; vai falhar como antes
# agora o traceback REAL do runtime está em:
cat ~/Library/Application\ Support/Jarvis/app_logs/servico_runtime.log
cat ~/Library/Application\ Support/Jarvis/app_logs/jarvis_app.log   # falha + diagnóstico anexado
```

Me envie o conteúdo de `servico_runtime.log` — com o traceback em mãos, faço o hotfix
mínimo (import, extensão nativa, caminho de dados, cwd ou argv, conforme o que aparecer).

## Sprint 9.6.4 — Hotfix: py2app não empacotava `sqlite3` / extensão nativa `_sqlite3`

Status: **implementada em 2026-08-07, aguardando rebuild + homologação no Mac**. Em teste
limpo (Mac reiniciado, sem Terminal, sem processos antigos), o `Jarvis.app` abre e o menu
bar funciona, mas ao iniciar os serviços aparece a notificação **"Falha ao iniciar —
Dependência obrigatória ausente: sqlite3."**. Corrige **só o empacotamento**
(`app/setup_app.py`). Não altera RuntimeManager, lifecycle, portas, Dashboard nem lógica.

### Causa-raiz (investigada no código/build)

A mensagem vem de `RuntimeManager.verificar_dependencias()` → `import sqlite3` (linha 252,
**import LAZY dentro da função**) → `iniciar()` levanta "Dependência obrigatória ausente:
sqlite3." (linha 314). Dois motivos para o `import` falhar **dentro do bundle**:

1. Como o `import sqlite3` é lazy (não está no topo de nenhum módulo da cadeia do app), o
   modulegraph do py2app **não o vê** e não empacota o pacote. (O comentário da 9.6.1
   assumia erroneamente que "o modulegraph já detecta sqlite3".)
2. `sqlite3` depende da **extensão nativa C `_sqlite3`** (`sqlite3 → dbapi2 → from
   _sqlite3 import *`), que no macOS linka contra `libsqlite3.dylib`. Só incluir o pacote
   Python não basta — a extensão nativa precisa ser declarada para o py2app/macholib
   copiarem o `.so` e a dylib.

### Corrigido (só `app/setup_app.py`)

- `PACKAGES` agora inclui **`sqlite3`** (o pacote Python: `__init__`, `dbapi2`, `dump`).
- Novo grupo `NATIVOS_INCLUDES = ["_sqlite3"]`, adicionado aos `includes` — a extensão
  nativa. Com `_sqlite3` no grafo, o py2app/macholib copiam o `_sqlite3.*.so` e a
  `libsqlite3.dylib` de que ele depende para dentro do bundle.
- Comentário corrigido (sqlite3 **não** é auto-detectado por ser import lazy + C ext).
- `CFBundleShortVersionString` → `9.6.4`.

Nada no RuntimeManager mudou: a checagem `verificar_dependencias()` (import lazy) é
correta e passa a encontrar o `sqlite3` porque agora ele está no bundle.

### Testes

- +7 testes (`TestSprint964Sqlite`): `sqlite3` em `PACKAGES`; `_sqlite3` em `INCLUDES`;
  `_sqlite3` no grupo `NATIVOS_INCLUDES`; `sqlite3` e `_sqlite3` são módulos reais neste
  ambiente; `sqlite3` funcional (`connect(":memory:")` + `select 1`); a checagem
  `verificar_dependencias()["sqlite3"]` (que dispara a mensagem) reporta True;
  `setup_app` segue importável sem disparar o build. Os 6 testes do build 9.6.1 seguem
  verdes. Suíte: **652** verdes (era 645). Sem commit, push ou tag.

### Rebuild + QA no Mac

```bash
source .venv-app/bin/activate
rm -rf build dist
python app/setup_app.py py2app
dist/Jarvis.app/Contents/MacOS/Jarvis
```

Esperado: sem "Dependência obrigatória ausente: sqlite3."; Runtime/Dashboard sobem;
Status = online; Dashboard abre em 127.0.0.1:3000. Conferência opcional de que a dylib foi
copiada: `ls dist/Jarvis.app/Contents/Frameworks | grep -i sqlite` e
`ls dist/Jarvis.app/Contents/Resources/lib/python*/lib-dynload | grep _sqlite3`. Se surgir
outro `ModuleNotFoundError`/dependência, informe o traceback para ajuste incremental.

## Sprint 9.6.3 — Hotfix: Status do menu bar desalinhado da realidade

Status: **implementada em 2026-08-07, aguardando homologação no Mac**. No Mac, com o
Jarvis realmente no ar (Runtime/Dashboard sobem, `Abrir Dashboard` funciona, `health()`
mostra Runtime/Dashboard/SQLite verdes e `porta_status` devolve `jarvis`), o menu
**Status** ainda notificava `erro`. Corrige **só a reconciliação de estado para
exibição** no app/menu bar. Não altera spawn, py2app, Runtime, Dashboard, MemoryEngine,
Core, Approval Gate, portas nem shutdown.

### Causa-raiz

O `AppController.status_texto()` formatava `manager.estado` — um campo interno que pode
ficar **stale** (ex.: `erro`/`offline` de uma tentativa anterior) mesmo depois de os
serviços subirem. Como o menu bar não tem laço periódico (diferente do Tkinter), o
estado interno não era reconciliado com a realidade antes de exibir o Status.

### Corrigido (só `app/launcher.py`)

- **`AppController.estado_efetivo(saude=None)`**: antes de exibir, consulta o health
  real; se os **obrigatórios** (Runtime + Dashboard + SQLite) estão todos verdes,
  devolve `online` — mesmo que `manager.estado` esteja stale/offline/erro. Caso
  contrário, mantém `manager.estado` (erro/offline conforme o contexto). É só leitura:
  **não muta o manager, não faz spawn**; se o `health()` falhar, cai no estado interno
  (nunca derruba o app).
- **`_obrigatorios_verdes(saude)`**: checa apenas `runtime`/`dashboard`/`sqlite`.
  Opcionais (Ollama/n8n) são ignorados de propósito e **nunca** derrubam o estado geral.
- **`status_texto()`** passou a formatar o `estado_efetivo()` (com o mesmo emoji/rótulo e
  a URL do Dashboard quando online). `Abrir Dashboard`, `Reiniciar`, `Parar` e `Sair`
  seguem idênticos (posse/segurança dos PIDs preservadas).

### Testes

- +11 testes (`TestSprint963Status`): `estado="erro"`/`"offline"` stale + obrigatórios
  verdes → Status online; Runtime vermelho → não online; Dashboard vermelho → não online;
  SQLite vermelho → não online; Ollama vermelho + obrigatórios verdes → online; n8n
  vermelho + obrigatórios verdes → online; `estado_efetivo` aceita snapshot pronto (sem
  novo HTTP); `health()` indisponível cai no estado interno; `_obrigatorios_verdes`
  ignora opcionais; `Abrir Dashboard` continua funcionando. Suíte: **645** verdes
  (era 634). Sem commit, push ou tag.

## Sprint 9.6.2 — Hotfix: o Jarvis.app não subia Runtime/Dashboard (sys.executable no bundle)

Status: **implementada em 2026-08-07, aguardando novo build + homologação no Mac**. O
`dist/Jarvis.app` abria (ícone/menu/notificações OK), mas Runtime e Dashboard não subiam
(conexão recusada em 127.0.0.1:3000; Status=erro). Fora do bundle, o mesmo
RuntimeManager/Runtime/Dashboard funcionava e ficava Online. Corrige **como os serviços
são lançados** no bundle, sem quebrar o headless. Não altera Runtime, Dashboard, Core,
MemoryEngine, WebSearcher, Specialists, Approval Gate, contratos HTTP, portas nem a
prova de posse dos PIDs.

### Causa-raiz (confirmada no código, não só na hipótese)

`RuntimeManager.__init__` faz `self.python = python or sys.executable or "python3"` e
`_comando()` monta `[self.python, "-m", "core.runtime"]` / `[..., "-m", "core.dashboard"]`
(linhas 155/171-172). Num app py2app, `sys.executable` é
`.../Jarvis.app/Contents/MacOS/Jarvis` (NÃO um Python), então o spawn viraria
`Jarvis -m core.runtime` — o binário do app não sabe rodar `-m`, e os serviços nunca
sobem.

### Corrigido

- **Estratégia de lançamento INJETÁVEL no RuntimeManager:** novo parâmetro
  `comando_servico` (callable `nome → argv`). Padrão `None` = comportamento 9.5
  (`interpretador + -m core.<serviço>`). Só isso muda no `core/runtime_manager.py`;
  **fora do bundle nada é diferente**.
- **Re-execução do próprio bundle (app):** quando empacotado (`sys.frozen`), o launcher
  injeta um builder que gera `[sys.executable, "--jarvis-service", "core.runtime",
  "--port", 8765]` (e idem dashboard). O `app/jarvis_app.py` intercepta `--jarvis-service`
  **antes** do menu bar e chama `core.runtime.main`/`core.dashboard.main` in-process — o
  bundle sobe os serviços sem `python -m`, sem Terminal e sem depender do `.venv-app`.
- **Prova de posse preservada:** o marcador no comando é o nome do módulo
  (`core.runtime`/`core.dashboard`) — o MESMO string que o `encerrar()` procura via `ps`.
  Logo o shutdown continua matando **só** os processos próprios (nunca externos; sem
  `pkill`).
- **Diretório de dados gravável no bundle:** o `.app` é read-only e pode abrir com
  `cwd=/`, então em modo empacotado o app usa `~/Library/Application Support/Jarvis`
  (sem caminho pessoal hardcodado — `expanduser`; overridável por `JARVIS_APP_DATA_DIR`)
  para o SQLite (`JARVIS_DB_PATH` herdado pelo subprocesso), o `dir_estado` (PID/lock) e
  os logs do app. Fora do bundle, segue em `data/` relativo à raiz.
- **Diagnóstico:** se os serviços não subirem, a causa é registrada em
  `data/app_logs` (`AppController.abrir → logger.falha/crash`) e vira uma notificação
  "Falha ao iniciar" — não some só como Status=erro.

### Testes

- +13 testes (`TestSprint962Bundle`): execução normal segue com `interpretador + -m`;
  manager não-frozen idêntico; default sem `comando_servico`; modo bundle NÃO usa o exe
  do `.app` como `python -m`; manager empacotado gera o re-exec; Runtime/Dashboard
  recebem porta/url corretas; dispatch do modo serviço roteia para o `main` certo; sem
  flag → segue para o menu bar; serviço desconhecido falha claro; `iniciar()` com comando
  de bundle registra PID e `encerrar()` mata só os próprios; prova de posse funciona com o
  comando de bundle; base de dados sem caminho pessoal (+override por env);
  `esta_empacotado()` reflete `sys.frozen`. Os 18 testes do RuntimeManager 9.5 seguem
  verdes (sem regressão). Suíte: **634** verdes (era 621).

### QA no Mac (obrigatória)

```bash
source .venv-app/bin/activate
rm -rf build dist
python app/setup_app.py py2app
dist/Jarvis.app/Contents/MacOS/Jarvis
```

Esperado: menu "J"; Runtime e Dashboard sobem; navegador abre 127.0.0.1:3000; Status =
online; Abrir Dashboard/Reiniciar funcionam; Parar libera 8765/3000; Sair encerra só os
processos próprios. Se surgir outro erro, informe o traceback para ajuste incremental
(não será escondido). Sem commit, sem push, sem tag.

## Sprint 9.6.1 — Hotfix do empacotamento py2app (faltava `html.parser` no bundle)

Status: **implementada em 2026-08-07, aguardando novo build + homologação no Mac**.
O `dist/Jarvis.app` foi gerado com sucesso, mas não iniciava — rodando
`dist/Jarvis.app/Contents/MacOS/Jarvis` o traceback real era
`ModuleNotFoundError: No module named 'html.parser'` (cadeia
`app.menubar → app.launcher → core.runtime_manager → core.jarvis_core →
core.specialists → core.web_search → from html.parser import HTMLParser`). Corrige
**somente** o empacotamento (`app/setup_app.py`) — nenhuma alteração em RuntimeManager,
Runtime, Dashboard, MemoryEngine, WebSearcher, Specialists, JarvisCore ou lógica.

### Causa-raiz

O `modulegraph` do py2app não inclui os `pacote.submódulo` da stdlib cujo `__init__` do
pacote-pai **não os reexporta** — confirmado: `hasattr(html, "parser")`,
`hasattr(http, "server")` e `hasattr(urllib, "request")` são todos `False`. Como
`core/web_search.py` importa `from html.parser import HTMLParser` (linha 23, **antes** do
`urllib`), o bundle quebrava aí. `urllib.*` (mesma cadeia, logo depois) e `http.server`
(usado por `core/runtime.py` e `core/dashboard.py`, que sobem como **subprocessos dentro
do bundle**) têm a **mesma** estrutura e cairiam em seguida.

### Corrigido (só `app/setup_app.py`)

- **Includes explícitos** (o conjunto EXATO de `pacote.submódulo` da stdlib usados pelo
  projeto — não a stdlib inteira):
  `html`, `html.parser`, `http`, `http.server`, `urllib`, `urllib.request`,
  `urllib.parse`, `urllib.error`. Módulos de nível superior (json, os, sqlite3, socket,
  subprocess, threading, uuid, …) o modulegraph já detecta. `rumps` continua em
  `includes` (puxa o PyObjC) e `packages=["core","app"]` empacota o Core e o launcher.
- **Config importável nos testes:** as constantes `INCLUDES`, `STDLIB_INCLUDES`,
  `PACKAGES`, `OPTIONS` viraram nível de módulo e o `setup()` roda só sob
  `if __name__ == "__main__"` — assim o build (`python3 app/setup_app.py py2app`)
  funciona igual e os testes conseguem importar/validar a config sem disparar o build.

### Testes

- +6 testes (`TestSprint961Build`): importar `setup_app` não dispara o build; `html` e
  `html.parser` nos includes; submódulos críticos (`http.server`, `urllib.*`) presentes;
  `core`/`app`/`rumps` presentes; cada submódulo listado é um módulo real (pega typo); a
  correção é cirúrgica (só `html`/`http`/`urllib`). Suíte: **621** verdes (era 615).

### QA no Mac (obrigatória)

```bash
source .venv-app/bin/activate
rm -rf build dist
python app/setup_app.py py2app
dist/Jarvis.app/Contents/MacOS/Jarvis
```

Esperado: sem `ModuleNotFoundError: html.parser`; o app permanece rodando; ícone/menu na
barra do macOS. Se surgir **outro** `ModuleNotFoundError`, informe o módulo faltante para
ajuste incremental (não será escondido). Sem commit, sem push, sem tag.

## Sprint 9.6 — Jarvis.app (launcher nativo de menu bar no macOS)

Status: **implementada em 2026-08-07, aguardando build + homologação manual no Mac**.
Substitui o Tkinter como interface **oficial** por um app de **menu bar** que só
*controla* o RuntimeManager headless (Sprint 9.5). NÃO move nem duplica lógica: o app é
apenas um launcher. **Não altera** MemoryEngine, Runtime, Dashboard, JarvisCore,
Specialists, Persistence, Approval Gate nem o RuntimeManager (headless idêntico). O
Tkinter permanece só como ferramenta de desenvolvimento/diagnóstico (`--ui-debug`).

### Arquitetura

`Jarvis.app → RuntimeManager → Runtime → Dashboard → MemoryEngine → Jarvis Core`. Nova
camada isolada em `app/` (composição, não herança): `AppController` (`app/launcher.py`)
delega **tudo** à API pública 9.5 (`porta_status`, `iniciar`, `encerrar`,
`abrir_dashboard`, `health`, `estado`, `status_texto`). O menu bar real (`rumps`) fica
em `app/menubar.py`, com import **preguiçoso** — o pacote importa sem `rumps`/`pyobjc`
(testes rodam em qualquer lugar); o import real só ocorre ao executar no Mac.

### Funcionalidades

- **Duplo-clique:** se o Jarvis já está ativo, **não** sobe outro — só abre o Dashboard e
  avisa "Jarvis já está em execução"; senão, inicia, espera o health e o Dashboard abre.
- **Menu bar:** Abrir Dashboard · Reiniciar Jarvis · Parar Jarvis · Status · Sair.
- **Shutdown seguro:** Sair/Parar chamam `RuntimeManager.encerrar()` — mesma **prova de
  posse** da 9.5 (só encerra o que o manager subiu; jamais processo externo; sem `pkill`).
- **Logs:** `data/app_logs/jarvis_app.log` (abertura, fechamento, tempo de startup,
  falha, crash) — `app/logs.py`, sem dados sensíveis.
- **LaunchAgent (opcional):** `app/launch_agent.py` só *cria*/*remove* o plist em
  `~/Library/LaunchAgents/com.jarvislocal.app.plist` — **não ativa nada** sozinho.
- **Ícone provisório trocável:** círculo azul com "J" (`app/resources/jarvis.svg`/`.png`/
  `.icns`; `gerar_icone.py`); troca via env `JARVIS_APP_ICON` ou substituindo o arquivo.
- **Empacotamento:** `py2app` (`app/setup_app.py`) — sem Electron; `rumps` é a menor
  dependência para um menu bar nativo. `LSUIElement=True` (sem ícone no Dock).

### Testes

- +16 testes (`TestSprint96App`): app inicia Runtime; Runtime já ativo (não sobe outro,
  abre Dashboard, mensagem); Dashboard abre; LaunchAgent instala/remove (idempotente);
  menu executa as 5 ações (dispatch); item inválido; shutdown seguro delega ao
  `encerrar()`; relatório de posse; logs (abertura/startup/falha, leitura de volta,
  caminho padrão `data/app_logs/`); falha no `iniciar` vira log de falha; **app não altera
  o RuntimeManager** (composição, não reimplementa `iniciar/encerrar/health/porta_status`,
  API 9.5 intacta); status com Dashboard quando Online. Toda a camada é validada com um
  RuntimeManager **fake** que só expõe a API pública — GUI não é aberta nos testes.
- Suíte: **615** testes verdes (era 599).

### Build + homologação manual (obrigatória — Mac)

`rumps`/`pyobjc`/`py2app` são macOS-only; este ambiente (Linux, sem GUI) **não** compila
o `.app` nem roda o menu bar. No Mac:

```bash
python3 -m pip install rumps py2app
python3 app/resources/gerar_icone.py        # (opcional) regenera o ícone
python3 app/setup_app.py py2app             # gera dist/Jarvis.app
open dist/Jarvis.app                         # duplo-clique → Dashboard abre, Jarvis Online
# dev, sem empacotar:  python3 -m app.jarvis_app
```

Conferir: duplo-clique abre o Dashboard sem terminal; ícone "J" no menu bar com os 5
itens; "Reiniciar/Parar" funcionam; abrir com o Jarvis já rodando mostra "já está em
execução"; Sair encerra só os processos próprios; eventos aparecem em
`data/app_logs/`. Sem commit, sem push, sem tag. Não declarar homologado só com os testes.

### Limitações

Build e QA visual do menu bar são manuais no Mac. Ícone é provisório. O `.app`
pressupõe o projeto disponível para o RuntimeManager subir `-m core.runtime` (o launcher
ajusta o diretório de trabalho para a raiz); empacotamento self-contained mais robusto
pode exigir ajuste fino do py2app conforme o ambiente do Mac.

## Sprint 9.5.3 — Hotfix do layout no macOS real (só o botão renderizava)

Status: **implementada em 2026-08-06, aguardando homologação manual no Mac**. Corrige
APENAS a montagem e a visibilidade dos widgets da janela do launcher
(`core/runtime_manager.py`, `LauncherUI`). No macOS real, a janela "Jarvis Local" abria
mas **só o botão "Iniciar Jarvis"** aparecia (canto superior esquerdo); título interno,
indicador Offline/Online, os cinco serviços (Runtime/Dashboard/SQLite/Ollama/n8n), a área
de diagnóstico e o botão "Abrir Dashboard" ficavam invisíveis. Não altera criação de
subprocessos, segurança de PID, portas, health, Runtime, Dashboard, MemoryEngine,
contratos nem o startup/shutdown headless.

### Causa-raiz

A montagem antiga empilhava widgets direto no `root` e representava estado **escondendo
componentes** (`pack_forget` no "Abrir Dashboard"), além de depender do auto-size da
janela. No Tk clássico do macOS (Aqua) esse arranjo colapsa: sem um `main_frame` com
`fill/expand` e sem `geometry` explícita, os irmãos empacotados no `root` não recebem
espaço e ficam com altura ~0 (não desenham), enquanto o botão nativo — que o Aqua desenha
por conta própria — aparece. Os testes com fake-Tk não reproduziam isso porque não
simulavam geometria real. **Nota:** a causa exata em pixels só é observável no Mac; a
correção elimina toda a classe de falhas de colapso/visibilidade e vem com um inspetor de
Tk **real** (`--ui-debug`) para o operador confirmar na máquina.

### Corrigido

- **Estrutura macOS-safe:** `root → main_frame → [titulo, header(dot+status),
  services(5 serviços), diagnóstico, actions(botão + Abrir Dashboard)]`. Só `pack` dentro
  de cada container; **sem `place`, sem `Canvas`, sem frames absolutos**. `main_frame` com
  `pack(fill="both", expand=True)` e padding; todos os sub-frames com `pack(fill="x")`.
- **Geometria determinística:** `geometry("460x420")` + `minsize(420,380)` — não depende
  mais do auto-size.
- **Estado nunca esconde componentes:** o painel de serviços, o diagnóstico e os **dois**
  botões ficam **sempre montados**. O "Abrir Dashboard" deixou de usar `pack_forget`: só
  alterna `state` (`normal` quando Online, `disabled` caso contrário). O estado muda
  apenas texto/cor/`state`, nunca a presença do widget.
- **Cores explícitas com contraste** em todos os labels/botões (fg/bg definidos e
  diferentes), independentes do tema.
- **Inspetor de Tk real** `python3 -m core.runtime_manager --ui-debug`: abre a janela real
  com **borda visível por frame**, imprime a árvore de widgets (classe, manager, `mapped`,
  tamanho, posição via `winfo_*`) e a geometria no terminal, e **NÃO** inicia
  Runtime/Dashboard. Além de `_trazer_para_frente()` (update/deiconify/lift/-topmost) para
  garantir que a janela desenhe e venha à frente no macOS.

### Testes

- +11 testes estruturais (`TestSprint953UILayout`): frames principais montados; quantidade
  mínima de widgets; cinco serviços criados; nenhum uso de `place`; geometry não exagerada
  (460×420); painel de serviços nunca escondido; diagnóstico sempre montado; botão
  principal sempre montado; "Abrir Dashboard" sempre montado (só muda `state`); cores com
  contraste; `refletir()` nunca chama `pack_forget` nos componentes essenciais.
- Testes fake existentes mantidos; 4 asserções de `botao_dash.packed` migradas para
  `state` (o botão agora é sempre empacotado).
- Suíte: **599** testes verdes (era 588).

### Homologação manual (obrigatória — Mac)

Os testes fake **não** substituem o Tk real. No Mac, rodar nesta ordem:

```bash
TK_SILENCE_DEPRECATION=1 python3 -m core.runtime_manager --ui-debug
# conferir: título "Jarvis Local", status Offline, os cinco serviços, diagnóstico e o
# botão "Iniciar Jarvis" TODOS visíveis; a árvore impressa mostra mapped=1 e tamanhos > 0.

TK_SILENCE_DEPRECATION=1 python3 start_jarvis.py
# conferir o ciclo completo com a janela inteira: Offline → Inicializando → Online →
# botão "Encerrar Jarvis" + "Abrir Dashboard" habilitado → Encerrando → Offline.
```

Sem commit, sem push, sem tag. Não declarar homologado com base só nos testes unitários.

## Sprint 9.5.2 — Hotfix da sincronização thread→UI (não refletia "Online")

Status: **implementada em 2026-08-05, aguardando homologação**. Corrige APENAS a
atualização do estado visual após startup/shutdown do launcher (`core/runtime_manager.py`,
`LauncherUI`). O startup headless já funcionava (Runtime/Dashboard subiam, o navegador
abria), mas a janela não passava para "Online" nem trocava o botão para "Encerrar
Jarvis". Não altera criação de subprocessos, segurança de PID, portas, Runtime,
Dashboard, MemoryEngine, contratos nem o startup headless.

### Causa-raiz

O refresh periódico `_tick` chamava `refletir()`, que no estado ONLINE fazia
`manager.health()` — **HTTP bloqueante na thread principal**. Quando essa chamada
levantava/travava, a exceção subia pelo callback do `after` e a linha de
**reagendamento nunca executava** (o `_tick` reagendava só DEPOIS de `refletir()`), então
o loop de refresh **parava silenciosamente** (o Tkinter engole exceções de callbacks
`after`). A UI congelava no estado anterior e nunca refletia "Online".

### Corrigido

- **Sem HTTP na thread principal:** `refletir()` não chama mais `manager.health()`; usa um
  **snapshot em cache** (`_saude_cache`) buscado em **background**. Ao concluir
  `iniciar()`/`encerrar()`, a thread busca o health e agenda `root.after(0, refletir)` na
  thread principal → **transição imediata** para Online (indicador verde, Runtime/
  Dashboard/SQLite verdes, botão "Encerrar Jarvis", "Abrir Dashboard" visível) e para
  Offline no encerramento.
- **`_tick` à prova de exceção:** todo o corpo em `try/finally`; **sempre reagenda** o
  próximo ciclo enquanto a janela existir (`_vivo`), mesmo que um ciclo falhe; erros
  aparecem na área de diagnóstico. Enquanto Online, dispara a atualização de health em
  background (sem bloquear a UI). Ao fechar, `_vivo=False` encerra o loop.
- **Thread safety:** widgets nunca são tocados na thread de background; toda alteração
  visual passa por `root.after(...)` na thread principal.

### Testes

- +8 testes (`TestSprint952SyncUI`): INICIALIZANDO→ONLINE agenda `after(0)`, botão vira
  "Encerrar Jarvis" e Dashboard aparece após o flush, ENCERRANDO→OFFLINE reflete,
  `_tick` reagenda mesmo com exceção, `_tick` para após fechar, `refletir` nunca faz
  HTTP, exceção de startup vira erro na UI, `_tick` atualiza health em background. Suíte
  total: **588 testes verdes** (sem regressões).

## Sprint 9.5.1 — Hotfix da UI do Runtime Manager (renderização no macOS)

Status: **implementada em 2026-08-05, aguardando homologação**. Corrige APENAS a camada
visual Tkinter do Runtime Manager (`core/runtime_manager.py`, função da janela): no
macOS a janela "Jarvis Local" abria em branco/escuro, sem widgets. O RuntimeManager
headless, o Runtime, o Dashboard, o MemoryEngine, o Approval Gate, a persistência e a
segurança de processos **não** foram tocados.

### Causa-raiz

A UI usava **widgets `ttk`** sob o tema Aqua do macOS (sem cores explícitas): o tema
renderizava o conteúdo invisível/escuro. Além disso, o start/stop rodava **no callback
do botão**, bloqueando o `mainloop`, e não havia forçagem do primeiro desenho nem
trazer a janela para frente.

### Corrigido

- **`LauncherUI` (reescrita da janela, classe testável):** widgets **classic `tk`** com
  **cores explícitas** (paleta clara legível — nada de preto sobre preto), **um único
  gerenciador de layout** (`pack`) por container, tamanho mínimo (360×340) e widgets
  visíveis já no estado **Offline**. Indicador de estado por `●` colorido + rótulo
  (Offline/Inicializando/Online/Encerrando/Erro), botão principal contextual, botão
  "Abrir Dashboard" só quando **Online**, área de diagnóstico e painel dos 5 serviços
  (Runtime/Dashboard/SQLite/Ollama/n8n) com ponto colorido (🟢/🟡/🔴).
- **Threading/UI:** `iniciar`/`encerrar` rodam em **thread** (o `mainloop` nunca
  bloqueia); a UI é atualizada pela thread principal via `root.after`; exceções aparecem
  na área de diagnóstico. No arranque força `update()` + traz a janela para frente
  (`lift`/`-topmost`), corrigindo o "não desenha até tocar" do macOS.
- **Testabilidade:** o módulo `tk` e o executor de background são **injetáveis** e a
  lógica de UI é pura (`texto_botao`, `mostrar_dashboard`, `indicador`, `linhas_health`)
  — os testes não abrem janela real.

### Testes

- +15 testes (`TestSprint951LauncherUI`, com `tk` fake): construção e layout dos widgets,
  cores explícitas legíveis, Offline renderizado ao iniciar, botão por estado,
  transições atualizam textos/health, erro no diagnóstico, "Abrir Dashboard" só quando
  Online, botão desabilitado em transição, callbacks chamam o RuntimeManager,
  fechamento encerra só os processos próprios, exceção vira erro na UI, start/stop não
  bloqueiam o mainloop. Suíte total: **580 testes verdes** (sem regressões).

## Sprint 9.5 — Runtime Manager e inicialização com um clique

Status: **implementada em 2026-08-05, aguardando homologação**. Elimina a necessidade
de abrir dois terminais (`python3 -m core.runtime` + `python3 -m core.dashboard`): um
Runtime Manager sobe/derruba os dois serviços como um aplicativo. 100% aditivo — não
altera JarvisCore, MemoryEngine, StudyMemory, ConversationMemory, WebSearcher, Approval
Gate nem o pipeline de candidatura; nenhuma dependência externa. Ainda **não** empacota
`Jarvis.app` (preparação para a 9.6).

### Adicionado

- **`core/runtime_manager.py` (novo):** `RuntimeManager` orquestra os PROCESSOS.
  Verifica dependências (sqlite3 obrigatório) e portas (8765 Runtime, 3000 Dashboard),
  sobe `core.runtime`/`core.dashboard`, aguarda health checks, abre o navegador
  (quando configurado) e encerra com segurança. **Segurança de processos:** registra
  PID + comando, prova a PROPRIEDADE antes de encerrar (o PID ainda executa o módulo
  do Jarvis, via `ps`), encerra **somente** o que ele iniciou, nunca usa `pkill`
  genérico, nunca mata processo externo; porta ocupada por outro processo → erro
  claro; Jarvis já rodando e reconhecido → apenas conecta (não reinicia nem mata).
  Instância única (lock com PID). Toda dependência com efeito colateral (subprocessos,
  HTTP, `ps`, portas, navegador, relógio) é **injetável** — os testes não abrem janela
  nem navegador reais.
- **Health check** individual de Runtime, Dashboard, SQLite (obrigatórios) e Ollama,
  n8n (opcionais): verde=disponível, amarelo=opcional/offline, vermelho=obrigatório com
  falha. O Jarvis sobe mesmo **sem** Ollama e **sem** n8n.
- **Launcher Tkinter** (import lazy; sem dependência externa): título "Jarvis Local",
  indicador de status (🔴 Offline / 🟡 Inicializando / 🟢 Online / 🟡 Encerrando /
  🔴 Erro), botão principal ("Iniciar Jarvis" → "Encerrar Jarvis"; "Abrir Dashboard";
  "Tentar novamente" em erro) e área curta de diagnóstico. Entrypoints:
  `python3 start_jarvis.py` e `python3 -m core.runtime_manager` (com `--headless
  start|stop|status` para scripts, sem janela).
- **Configuração:** reaproveita `JARVIS_DB_PATH`, `JARVIS_UPLOADS_DIR`, `OLLAMA_MODEL`,
  `OLLAMA_TIMEOUT`, `JARVIS_RUNTIME_URL`; adiciona (opcionais) `JARVIS_DASHBOARD_URL`,
  `JARVIS_RUNTIME_PORT`, `JARVIS_DASHBOARD_PORT`, `JARVIS_AUTO_OPEN_BROWSER`.
- **`.gitignore`:** ignora `data/runtime_manager/`, `*.pid`, `*.lock` (PID/lock/logs
  temporários nunca versionados).

### Testes

- +18 testes (`TestSprint95RuntimeManager`, com mocks/injeção): estado offline,
  portas livres/ocupada por externo, início de Runtime/Dashboard, PID registrado e
  estado salvo, classificação do health, timeout, falha de subprocesso, encerramento
  seguro, não matar processo externo, segunda instância bloqueada, conectar a um Jarvis
  já existente sem matar, Ollama e n8n opcionais, SQLite obrigatório, navegador só
  quando configurado, compatibilidade com Runtime/Dashboard existentes. Suíte total:
  **565 testes verdes** (sem regressões).

## Sprint 9.4 — Memory Engine (unificação das memórias)

Status: **implementada em 2026-08-05, aguardando homologação**. Cria uma camada
SUPERIOR, `MemoryEngine`, como **única interface pública de memória**, coordenando o
que já existe — nada foi reescrito. `ConversationMemory` (9.2) e `StudyMemory` (9.3)
continuam idênticas; o engine apenas as orquestra e centraliza o acesso à Persistence.
100% aditivo: contratos HTTP, Runtime, Dashboard, Approval Gate, pipeline de
candidatura, SQLite, WebSearcher, ResearchSpecialist e StudySpecialist preservados.

### Adicionado

- **`core/memory_engine.py` (novo):** `MemoryEngine` — carrega contexto, recupera foco
  (9.2), recupera/atualiza plano ativo (9.3), enriquece consultas e centraliza a
  persistência (nenhum especialista acessa o SQLite direto). Métodos usados pelo
  Runtime: `preparar(conv_id, texto)` (reconstrução conversacional + acompanhamento de
  plano + enriquecimento de pesquisa — comportamento idêntico ao das 9.2/9.3),
  `registrar_apos_core(...)` (persiste/reusa o plano e grava sinais no perfil) e
  `snapshot(...)`.
- **Memórias estruturadas persistentes (sem IA):** `UserProfileMemory` (objetivo
  profissional, stack principal, idioma, último tema estudado, última pesquisa),
  `ProjectMemory` (nome, status, tema, última atividade) e `PreferenceMemory` (idioma,
  formato de resposta, markdown, nível de detalhe — só registra o que o usuário informa).
- **Persistência (esquema v4, aditivo):** três tabelas DEDICADAS — `user_profile`,
  `projects`, `preferences` — reaproveitando `conversations`/`messages`/`study_plans`.
  Migração automática v3→v4 (só cria as tabelas; nada destrutivo).
- **Runtime:** passa a falar **só com o `MemoryEngine`** (deixou de importar
  `ConversationMemory`/`StudyMemory` diretamente); comportamento inalterado. Novo
  endpoint **só-leitura** `GET /memory?conversation_id=` que devolve `{conversation,
  study, profile, projects, preferences}`. Os endpoints antigos seguem idênticos.
- **Especialistas:** parâmetro `memory` **opcional** (default `None` → funcionam sem
  memória; injeção gradual pelo Runtime). O `ResearchSpecialist`, quando o engine está
  presente, registra a última pesquisa (efeito colateral; não altera a resposta). O
  `JarvisCore` continua **agnóstico à persistência**.
- **Dashboard:** proxy de `GET /memory` (preparação para futuras Sprints); nenhuma
  mudança de layout/UI.

### Testes

- +20 testes (`TestSprint94Persistence`, `TestSprint94MemoryEngine`,
  `TestSprint94Runtime`, `TestSprint94Especialistas`): schema v4 e migração v3→v4
  aditiva, perfil/projetos/preferências (upsert parcial, persistência após reinício),
  interface pública do engine, orquestração idêntica (reconstrução, acompanhamento,
  pós-Core), `GET /memory`, última pesquisa no perfil, especialistas com/sem memória,
  Approval Gate e endpoints antigos intactos. Suíte total: **547 testes verdes** (sem
  regressões; os dois testes de schema da 9.3 passaram a referenciar `SCHEMA_VERSION`).

## Sprint 9.3.2 — Integridade temporal da síntese Web

Status: **implementada em 2026-08-05, aguardando homologação**. Corrige um bloqueador
factual na **síntese** gerada pela IA local: o Ollama transformava um fato passado
("o Python 3.14 foi lançado em 7 de outubro de 2025") numa previsão futura ("previsto
para lançamento…"), contradizendo a fonte, o tempo verbal e a data atual. Só a síntese
de pesquisa é afetada — WebSearcher, memória de estudo, schema v3, painel e contratos
permanecem idênticos; nenhuma funcionalidade nova.

### Corrigido

- **Prompt do ResearchSpecialist** reforçado (`build_research_prompt`): preserve datas
  e o tempo verbal das fontes; não transforme fato passado em previsão; distinga
  'lançado', 'anunciado', 'previsto' e 'planejado'; nunca trate como futuro algo cuja
  data já passou; use só afirmações sustentadas pelos trechos.
- **Validação temporal determinística** (sem IA, em `core/specialists.py`):
  `validar_integridade_temporal(resposta, referencias, hoje)` detecta (1) previsão/
  futuro apontando para uma data **já passada** e (2) fonte no **passado** ("foi
  lançado") contra resposta no **futuro** ("será lançado"/"previsto") sobre a mesma
  data/versão. Extrai datas em PT ("7 de outubro de 2025", "outubro de 2025"),
  ISO e numéricas. Se houver inconsistência, a síntese da IA é **descartada**.
- **Fallback ancorado** (`_fallback_temporal`): lista título, domínio, URL e trecho de
  cada fonte, **preservando o sentido temporal** de cada uma (verbatim), sem inventar
  conclusões, e **sinaliza quando as fontes divergem** entre si (umas "lançado", outras
  "previsto"). Contrato preservado (`tipo=pesquisa_web`, `referencias`, `fontes`, status
  `parcial`); síntese **válida** é preservada intacta (status `sucesso`).

### Testes

- +9 testes (`TestSprint932TemporalResearch`): lançamento passado não vira previsão;
  previsão futura permanece previsão; data não é alterada (síntese válida); "foi
  lançado" não vira "será lançado"; data passada com verbo futuro reprova; síntese
  inválida cai no fallback; síntese válida é preservada; fontes divergentes sinalizadas;
  contrato do ResearchSpecialist compatível. Suíte total: **527 testes verdes**.

## Sprint 9.3.1 — Hotfix da pesquisa Web real

Status: **implementada em 2026-08-05, aguardando homologação**. Corrige APENAS a
busca web real (`core/web_search.py`); nada mais é tocado (memória de estudo, schema
v3, painel, Conversation Memory/Interpreter, StudySpecialist, Approval Gate, pipeline
de candidatura e contratos anteriores permanecem idênticos).

### Corrigido

- **Causa-raiz:** o `WebSearcher` fazia **GET** em `html.duckduckgo.com/html/` com um
  User-Agent não usual e parseava só a classe `result__a`/`result__snippet`. O
  DuckDuckGo passou a exigir **POST + User-Agent de navegador** (o GET antigo volta
  vazio), então a extração falhava silenciosamente e `buscar()` devolvia `[]`.
- **Correção:** `buscar()` agora faz **POST** com User-Agent de navegador e tenta dois
  endpoints públicos e estáveis em ordem — `html.duckduckgo.com/html/` e, como
  fallback, `lite.duckduckgo.com/lite/`. O parser reconhece as classes de ambos
  (`result__a`/`result__snippet` e `result-link`/`result-snippet`) e, se o layout
  mudar, cai num **fallback genérico** que extrai qualquer link orgânico
  (redirecionado via `/l/?uddg=`) — sem depender de uma única classe CSS. Inclui
  timeout explícito, tratamento de `HTTPError`/`URLError`/timeout, limite de
  resultados, **deduplicação** por URL, descarte de links internos do DDG e extração
  de título/URL/trecho. Bloqueio/desafio ou falha de rede viram **`WebSearchError`
  com diagnóstico** — nunca uma lista vazia silenciosa. Só stdlib. Contrato
  (`buscar`, `Fonte`, `WebSearchError`) preservado — o `ResearchSpecialist`/`JobHunter`
  não mudam.

### Testes

- +14 testes (`TestSprint931WebSearch`): parser do formato HTML atual, classes
  alternativas (lite), fallback genérico, descarte de links internos, título/URL/trecho,
  deduplicação, limite, vazio legítimo, HTTP 403, timeout, bloqueio → erro estruturado,
  fallback entre endpoints, POST + UA de navegador, contrato do ResearchSpecialist. A
  busca real depende de rede (validada no Mac, fora da suíte unitária). Suíte total:
  **518 testes verdes**.

## Sprint 9.3 — Estudos + Pesquisa Web

Status: **implementada em 2026-08-05, aguardando homologação**. Transforma o Jarvis
num assistente diário de estudos: memória de estudo por conversa, criação e
**acompanhamento** de planos de estudo (progresso por etapa, durável), e pesquisa web
combinada com o contexto da conversa. Somente alterações **aditivas**; `JarvisCore`,
Approval Gate, CandidateFacts, MatchAnalysis e ApplicationPipeline **inalterados**.
Sem RAG, sem embeddings, sem banco vetorial, sem endpoints REST de escrita.

### Adicionado

- **Persistência (esquema v3, aditivo):** tabela `study_plans` (`plan_id`,
  `conversation_id` com FK, `tema`, `cadencia`, `origem`, `status`, `etapas_json`
  com a flag `concluida` por etapa, timestamps) + índice. Migração automática
  **v2→v3**: bases existentes recebem a tabela via `CREATE TABLE IF NOT EXISTS` e a
  versão é elevada — nada destrutivo. CRUD: `criar_plano_estudo` (um plano **ativo**
  por conversa; cria novo arquivando o anterior), `buscar_plano_ativo`, `buscar_plano`,
  `listar_planos`, `atualizar_progresso_plano` (recalcula o status: todas concluídas →
  `concluido`; reabrir → `ativo`), `atualizar_status_plano`.
- **`core/study_memory.py` (novo):** memória de estudo por conversa,
  **determinística** (sem IA). Detecta ações de acompanhamento por linguagem natural
  ("concluí a etapa 2", "qual é meu progresso?", "o que falta estudar?", "arquivar o
  plano") com poucos conjuntos de sinais ortogonais — não há `if` por frase. Persiste
  o plano gerado pelo `StudySpecialist` (reusa o ativo de **mesmo tema** para preservar
  o progresso; tema diferente cria um novo). Ancora continuações ("continue", "e
  depois?") no **tema do plano ativo** (foco estável) e enriquece consultas de pesquisa
  com o tema.
- **Runtime (aditivo):** no `POST /process`, turnos de acompanhamento de um plano ativo
  são resolvidos **sem passar pelo Core**; turnos que geram um `plano_estudos` têm o
  plano persistido e o progresso anexado à resposta; pesquisa num contexto de estudo é
  combinada com o tema. Endpoints **só-leitura**: `GET /study/plans?conversation_id=`
  e `GET /study/plans/{plan_id}`.
- **Dashboard (aditivo):** painel **só-leitura** do plano ativo dentro da conversa —
  tema, status, progresso percentual, etapas concluídas/total, lista de etapas com
  indicador visual, próxima etapa recomendada. Aparece só quando há plano, atualiza
  após mensagens que criam/alteram o plano, reaparece após reinício e orienta o uso por
  linguagem natural (sem botão de edição nesta Sprint). Abas Conversas/Histórico/
  Biblioteca/Aprovações e o fluxo de candidatura intactos.

### Preservado

- Contratos HTTP existentes idênticos (o campo `conversation_id` segue opcional; sem
  ele, comportamento legado). Approval Gate e a resolução `sim/não` intocados. A
  memória conversacional (9.2) e o interpreter continuam compatíveis. Pesquisa web
  usa o `WebSearcher` (DuckDuckGo) já existente; sem IA local, responde de forma
  **ancorada nas fontes** (sem alucinar).

### Testes

- +33 testes (`TestSprint93Persistence`, `TestSprint93StudyMemory`,
  `TestSprint93Runtime`, `TestSprint93Dashboard`): schema v3, migração v2→v3, CRUD e
  progresso, etapa inválida, conclusão total, isolamento por conversa, persistência
  após reinício, detecção de acompanhamento, reuso por tema, próxima etapa, pesquisa
  ancorada em fontes, endpoints GET, painel do Dashboard e atualização após mensagem.
  Suíte total: **504 testes verdes** (sem regressões).

## Sprint 9.2 — Memória Conversacional Inteligente

Status: **implementada em 2026-08-05, aguardando homologação**. Primeira camada de
*memória conversacional inteligente*. A 9.1/9.1.1 já preservava o histórico e o
antepunha (contexto), mas o Runtime apenas **empilhava** as mensagens — preservava
sem **interpretar**. A 9.2 acrescenta uma camada determinística (sem LLM) que
transforma referências implícitas do turno atual numa solicitação **explícita**
antes do Core escolher a intenção. Somente alterações **aditivas**; o `JarvisCore`
continua exatamente igual (recebe uma solicitação melhor contextualizada).

### Adicionado

- **`core/conversation_memory.py` (novo):** `ConversationMemory` +
  `ConversationInterpreter`, o embrião extensível da memória. A "inteligência" está
  em poucos conjuntos de sinais ortogonais (anáforas, operações, interrogativos,
  genéricos de contexto, modificadores, verbos-âncora, intenção forte) — **não** em
  dezenas de `if` por frase. Adicionar um gatilho = acrescentar uma palavra a um
  conjunto.
- **Foco da conversa:** a `ConversationMemory` reconstrói o assunto corrente a
  partir da última **âncora** (o pedido próprio mais recente, sem o verbo de comando)
  + os **refinamentos** posteriores (só a parte nova de cada continuação, deduplicada),
  usando **apenas** o histórico persistido.
- **Reconstrução da intenção:** `ConversationInterpreter.interpretar()` decide se o
  turno é continuação (referência ao foco) ou pedido novo; se for continuação,
  reescreve para o formato explícito (2 templates: pergunta → "Sobre <assunto>, …?";
  imperativo → "<Operação> <assunto>."). Ex.: "continue" → "Continue um plano de
  estudos de Python para 30 minutos por dia."; "quais assuntos devo estudar
  primeiro?" → "Sobre um plano de estudos de Python…, quais assuntos devo estudar
  primeiro?".

### Alterado

- **`core/runtime.py`:** no `POST /process`, quando há `conversation_id`, sem
  aprovação pendente e com histórico, o texto passa pela `ConversationMemory` +
  `ConversationInterpreter` antes do `JarvisCore.processar()`. A **mensagem original**
  continua sendo a persistida — só o processamento recebe o texto reconstruído.
  Substitui o antigo bloco de "contexto empilhado" da 9.1.1 (helpers da 9.1.1
  preservados).

### Preservado

- Approval Gate, pipeline de candidatura, Uploads, Biblioteca, Histórico e Dashboard
  intactos. Comandos de intenção forte (candidatura, envio, documento/URL) e a
  resolução `sim/não` **nunca** são reconstruídos. Contratos HTTP inalterados. Sem
  RAG, embeddings ou banco vetorial.

### Testes

- +14 testes (`TestSprint92Interpreter`, `TestSprint92Runtime`): criação de foco,
  reconstrução da intenção, referências curtas e longas, múltiplas conversas
  independentes, persistência após reinício, Approval Gate dentro da conversa,
  todos os exemplos de aceite. Suíte total: **470 testes verdes** (sem regressões).

## Sprint 9.1.1 — Correção da memória conversacional

Status: **implementada em 2026-08-02, aguardando homologação**. Corrige os 3
bloqueadores da homologação da 9.1, sem novas funcionalidades nem mudança de
arquitetura das sprints anteriores.

### Corrigido

- **FK ausente (Bloqueador 1):** `messages.conversation_id` passou a ter
  `FOREIGN KEY` real para `conversations(conversation_id)` (coluna `NOT NULL`).
  Bancos existentes são migrados automaticamente na inicialização (reconstrução da
  tabela preservando as linhas), mantendo `CREATE TABLE IF NOT EXISTS`.
- **Mensagem virando cópia da execution (Bloqueador 2):** a tabela `messages`
  deixou de guardar `resultado_json` (que armazenava a candidatura/currículo/match
  inteiros). Agora guarda **apenas** o histórico textual: `role`, `texto` exibido
  (resumo curto), `request_id`, `status`, `criado_em`, `conversation_id`. Os
  detalhes de cada turno continuam reconstruíveis pela execution
  (`request_id → GET /executions/{request_id}`); o painel completo segue vindo da
  execution persistida (Biblioteca).
- **Persistência sem memória (Bloqueador 3):** o Runtime passou a usar
  automaticamente uma **memória curta** — quando a mensagem pertence a uma conversa
  e não há aprovação pendente, monta um contexto com as últimas mensagens (limite
  configurável por `JARVIS_CONTEXT_MESSAGES`, padrão 10, ordem cronológica,
  alternando usuário/Jarvis) e o antepõe à mensagem atual antes de
  `JarvisCore.processar()`. Assim "agora adapte", "continue", "explique melhor" e
  "faça menor" passam a ser entendidos. Sem RAG, sem embeddings, sem banco vetorial.
  A mensagem original é a persistida; só o processamento recebe o contexto. Approval
  Gate e pipeline de candidatura preservados (a resolução `sim/não` não recebe
  contexto).

### Testes

- +15 testes (FK, migração, mensagens enxutas, reabertura, painel pela execution,
  continuações, limite/ordem do contexto, Approval Gate, reinício preserva memória).
  Suíte total: **456 testes verdes**.

## Sprint 9.1 — Chat Contínuo + Memória Conversacional

Status: **implementada em 2026-08-02, aguardando homologação**. Início da Fase 2
(Jarvis Assistente Diário). Somente alterações **aditivas**; toda a Sprint 8
(candidatura, Biblioteca, Uploads, Approval Gate, Fila, Histórico) segue igual.

### Adicionado

- Conceito de **conversa**: cada mensagem passa a pertencer a uma conversa
  persistida, reaberta depois — o Dashboard vira um chat contínuo (estilo ChatGPT).
- Persistência (SQLite, esquema v2, aditivo): tabelas `conversations`
  (`conversation_id`, `titulo`, `origem`, `status`, `criado_em`, `atualizado_em`) e
  `messages` (`id`, `conversation_id`, `role`, `texto`, `request_id`, `status`,
  `resultado_json`, `criado_em`). Nenhuma tabela existente foi alterada/removida.
- Runtime — endpoints **aditivos**: `GET /conversations` (lista), `POST
  /conversations` (cria e devolve a conversa), `GET /conversations/{id}` (conversa
  completa com todas as mensagens). O `POST /process` aceita um campo **opcional**
  `conversation_id`; quando presente, persiste o turno (mensagem do usuário +
  resposta do Jarvis) e nomeia a conversa pela primeira mensagem. Sem
  `conversation_id`, o comportamento é idêntico ao anterior.
- Dashboard — aba **Conversas** (padrão) com botão **+ Nova conversa**, lista das
  conversas (mais recente no topo, conversa ativa destacada) e reabertura que mostra
  **todas** as mensagens anteriores, com rolagem automática e título automático a
  partir da primeira mensagem. As abas Histórico, Biblioteca e Aprovações continuam.
- 15 testes (criar/abrir/vazia/persistência/reinício/ordem/múltiplas/isolamento,
  Approval Gate na conversa, compatibilidade da Sprint 8, marcadores). Suíte total:
  **441 testes verdes**.

### Compatibilidade

- Contratos HTTP preservados; nenhum endpoint removido. `conversation_id` é opcional
  no `/process`. As conversas sobrevivem a reinício do Runtime e do Dashboard.

## Hotfix 8.1.2 — Reabertura da candidatura reconstrói o painel completo

Status: **implementado em 2026-08-02, aguardando homologação final da Sprint 8**.
Somente o Dashboard foi alterado.

### Corrigido

- Ao reabrir uma candidatura pela Biblioteca (ou pelo Histórico) após reiniciar os
  serviços, o Dashboard mostrava apenas um resumo ("Rascunho de candidatura
  gerado…"), embora o JSON persistido contivesse todo o conteúdo. Agora
  `abrirExecucao` detecta uma candidatura persistida (`resultado.tipo ==
  "candidatura_assistida"`) e **reconstrói o painel completo a partir do JSON** —
  currículo adaptado (com os níveis originais preservados), mensagem, perguntas,
  recomendações, compatibilidade, tecnologias, fontes, validação factual, avisos e
  revisão humana. A reconstrução usa exclusivamente os dados persistidos: **não**
  chama `POST /process`, **não** chama o Ollama, **não** recalcula o match nem
  reexecuta o pipeline, e **não** altera o JSON gravado.

### Testes

- +7 testes (persistência do pacote, reinício, reabertura, igualdade painel
  original × reaberto, níveis visíveis após reinício, marcadores do renderizador).
  Suíte total: **426 testes verdes**.

## Hotfix 8.1.1 — Preservação de níveis e sincronização de aprovação

Status: **implementado em 2026-08-02, aguardando nova homologação da Sprint 8**.

Correção de dois bugs comprovados em QA, sem novas funcionalidades, arquitetura
ou endpoints.

### Corrigido

- **Níveis oficiais desaparecendo (Bug 1):** o texto original do nível ("Conhecimento
  inicial", "Uso frequente", "Em evolução", ...) era descartado ao ser normalizado
  para `declarado`, e a saída só mostrava o nome da competência. Adicionado o campo
  aditivo `Competencia.nivel_original`, preservado da fonte ao painel; a apresentação
  prioriza `nivel_original` (senão o nível canônico, senão só o nome) e **nunca**
  converte a expressão da fonte. Se um nível explícito da fonte sumir da saída, a
  validação gera violação dura (`nivel_omitido_ou_alterado`) e `validacao.ok = false`.
- **Card e fila fora de sincronia (Bug 2):** decidir pela fila lateral deixava o card
  principal com botões ativos (e vice-versa), permitindo um 2º envio. Introduzido um
  estado central no cliente (`aprovState` por `solicitacao_id`): ao decidir por
  qualquer componente, todos os que representam a mesma aprovação são travados
  imediatamente (atributo `disabled` real, antes da resposta HTTP), o 2º clique/duplo
  clique não reenvia, e um erro de rede reverte para um estado coerente sem envios
  múltiplos. Nenhuma mudança no Core, no Approval Gate ou no SQLite.

### Testes

- +25 testes (13 de níveis, 12 de sincronização). Suíte total: **419 testes verdes**.

## Sprint 8.1 — Correção e Estabilização do Dashboard Operacional

Status: **implementada em 2026-08-02, aguardando nova homologação da Sprint 8**.

Correção dos bloqueadores comprovados na homologação da Sprint 8. Sem novas
funcionalidades, sem nova arquitetura, sem endpoints novos.

### Corrigido

- **Integridade factual (B1) e validação falso-positiva (B2):** a reescrita da IA
  passa a exigir *grounding* — nenhum termo/atividade sem raiz na fonte
  (`atividade_sem_evidencia`); barra transformar conhecimento/estudo em experiência
  (`conhecimento_como_experiencia`, `experiencia_inventada`); a competência e o
  nível oficiais não podem ser omitidos nem alterados (`competencia_omitida`,
  `nivel_omitido_ou_alterado`). Qualquer violação dura mantém `validacao.ok = false`;
  o pacote só é entregue após o *fallback* determinístico, revalidado sobre o
  conteúdo exibido. Os *fallbacks* aplicados entram nas observações do pacote.
- **Fontes e validação na interface (B3):** o painel de candidatura passou a
  mostrar Fontes utilizadas, Validação factual (✅ Aprovada ou ⚠ corrigido por
  *fallback*), Avisos e a necessidade de revisão/aprovação humana.
- **Cargo "[Parte 1]" (B4):** marcadores de paginação (`[Parte N]`/`[Página N]`)
  nunca viram cargo nem requisito; sem título determinável, usa-se "esta
  oportunidade"; o cargo nunca é inventado.
- **Perguntas pressupondo tecnologia ausente (B5):** prompt reforçado + filtro
  determinístico que descarta perguntas que pressupõem projeto/experiência numa
  tecnologia ausente e as substitui por perguntas seguras (aprendizado/transição).
- **Aprovações duplicadas na fila (B6):** a fila lista uma aprovação por
  `solicitacao_id`; execuções auxiliares "sim"/"não" permanecem no histórico, mas
  não duplicam a contagem. Nenhum histórico é reescrito ou removido.
- **Botões de aprovação (B7):** após a decisão os botões recebem o atributo
  `disabled` real e há trava no fluxo (clique repetido/duplo não reenvia); reabrir
  uma aprovação resolvida não recria botões ativos.
- **Privacidade nos testes (B8):** removidos e-mail, telefone e nome reais das
  *fixtures*; apenas dados sintéticos.
- **Configuração:** contrato único `JARVIS_UPLOADS_DIR` (plural), com
  compatibilidade ao antigo `JARVIS_UPLOAD_DIR` (singular). Precedência:
  `--uploads` > `JARVIS_UPLOADS_DIR` > `JARVIS_UPLOAD_DIR` > padrão.

### Testes

- +26 testes (factual, cargo, perguntas, painel/botões, fila, config, privacidade).
  Suíte total: **394 testes verdes**.

## Sprint 8 — Dashboard Operacional Completo

Status: **implementada em 2026-08-02, aguardando homologação**.

Evolução incremental do Dashboard (7.x): permite conduzir quase todo o fluxo de
candidatura sem terminal. O Dashboard continua sendo apenas *proxy* e apresentação
— toda a decisão permanece no Runtime/Core; nenhuma API nova no Runtime.

### Adicionado

- **Upload de documentos** (F1): rotas locais do Dashboard `POST /upload` (grava o
  arquivo em `data/uploads/<slot>/`, aceita PDF/DOCX/TXT/MD, ≤15 MB, nome saneado
  contra *path traversal*) e `GET /uploads`. O binário é gravado **em disco, nunca
  no SQLite**; o pipeline lê pelo **caminho** (via `DocumentReader` existente) — o
  arquivo nunca trafega no `/process`. Permite substituir o currículo/vaga.
- **Análise visual** (F2) e **Gerar candidatura** (F3): consomem o pipeline
  existente via `POST /process`. A análise mostra compatibilidade (%), tecnologias
  encontradas/ausentes, pontos fortes/fracos e recomendações; "Ver candidatura
  gerada" revela currículo adaptado, mensagem e perguntas do mesmo pacote. O
  Approval Gate é respeitado integralmente.
- **Biblioteca** (F4): aba lateral com Currículos e Vagas (de `GET /uploads`) e
  Candidaturas (de `GET /executions`, filtrando o novo campo `tipo`). Abrir,
  revisar e reutilizar; sem edição nem exclusão.
- **Fila de Aprovações** (F5): aba lateral com pendentes/aprovadas/recusadas,
  refletindo o estado real do SQLite (`approval_status`); abrir/aprovar/recusar
  pelo mesmo `POST /process`.
- 15 testes (`TestSprint8Dashboard`). Suíte total: **368 testes verdes**.

### Alterado

- `core/runtime.py`: o resumo de `GET /executions` passou a incluir o campo `tipo`
  (tipo do resultado, ex.: `candidatura_assistida`), usado pela Biblioteca.
  Mudança **aditiva** — nenhum campo removido/renomeado; contrato preservado.

### Limitações

- A geração de **texto** da candidatura (currículo adaptado, mensagem, perguntas)
  depende do Ollama local — é o passo de homologação manual, como nas sprints de
  candidatura anteriores. O restante (upload, leitura, análise determinística,
  persistência e fila) funciona sem IA.
- A Biblioteca de currículos/vagas é baseada no diretório de uploads (sistema de
  arquivos), não no SQLite (decisão de privacidade: binários fora do banco).
- A Fila resolve a aprovação **ativa** do Core (há uma pendência ativa por vez).

## Sprint 7.2 — Histórico de Conversas (MVP)

Status: **implementada em 2026-08-02, aguardando homologação**.

### Adicionado

- Barra lateral de histórico no dashboard (layout de duas colunas): lista as
  execuções persistidas (via `GET /executions`) com texto da solicitação, hora e
  indicador de status (🟢/🟠/🔴). Clicar abre a execução (via
  `GET /executions/{request_id}`) na conversa; a lista se atualiza a cada nova
  mensagem, sem recarregar a página.
- Indicador **🟠 Aprovação pendente** nos itens; ao abrir, o card
  Aprovar/Recusar continua funcionando pelo mesmo `POST /process`.
- `core/dashboard.py` passou a fazer *proxy* de `GET /executions` e
  `GET /executions/{request_id}` para o Runtime (nenhuma API nova).
- 8 testes de histórico (lista, lista vazia, abrir execução, atualização,
  aprovação pendente na lista, execução inexistente, Runtime offline). Suíte
  total: 347 testes verdes.

### Alterado

- `core/runtime.py`: o resumo de `GET /executions` passou a incluir o campo
  `texto` (truncado), necessário para a sidebar. Mudança aditiva — nenhum campo
  removido ou renomeado; contrato preservado.

## Sprint 7.1 — Dashboard Web (MVP)

Status: **implementada em 2026-08-02, aguardando homologação**.

### Adicionado

- `core/dashboard.py` — interface web mínima (tela única, HTML/CSS/JS puro, tema
  escuro) servida em `127.0.0.1:3000`. Faz *proxy* de `GET /health` e
  `POST /process` para o Runtime, então o navegador usa uma única origem (sem
  CORS) e consome exclusivamente o Runtime. Não altera Runtime nem Core; não fala
  com o JarvisCore diretamente.
- Cabeçalho com status do Runtime (Online/Offline), versão e persistência;
  conversa com rolagem automática; entrada com Enter (envia) / Shift+Enter
  (quebra linha); `origem: "dashboard"`.
- Approval Gate na UI: card **⚠ Aprovação necessária** com **Aprovar**/**Recusar**
  que enviam `sim`/`não` pelo mesmo `POST /process`.
- 7 testes de dashboard (interface carrega, runtime online/offline, envio e
  resposta, Approval Gate, aprovar, recusar). Suíte total: 339 testes verdes.

### Como usar

```bash
python3 -m core.runtime &        # Runtime em 127.0.0.1:8765
python3 -m core.dashboard        # Dashboard em 127.0.0.1:3000  → abrir no navegador
```

### Compatibilidade

- Contrato do Runtime e do Core preservados; nenhum endpoint novo no Runtime.

## Sprint 6.3 — Persistência operacional local (SQLite)

Status: **implementada em 2026-08-02, aguardando homologação**.

### Adicionado

- `core/persistence.py` — camada isolada `PersistenceStore` sobre `sqlite3`
  (biblioteca padrão, sem ORM). Só ela conhece SQL; Core, Runtime, Approval Gate,
  Working Memory, Operational History e especialistas não dependem de SQLite.
- Persistência automática no Runtime a cada `POST /process`: execução
  (request/response), eventos do Operational History e estado da aprovação —
  gravados em uma única transação (all-or-nothing).
- Restauração após reinício: ao subir, o Runtime restaura a aprovação pendente
  mais recente para o Approval Gate (via APIs públicas), permitindo que a próxima
  mensagem `sim`/`não` resolva a pendência.
- Endpoints de consulta locais (`127.0.0.1`): `GET /executions`,
  `GET /executions/{request_id}`, `GET /history`.
- Caminho do banco `data/jarvis_operational.db`, sobrescritível por
  `JARVIS_DB_PATH` ou `--db`. `.gitignore` atualizado para `*.db`, `*.sqlite3`,
  auxiliares WAL/SHM e o diretório `data/`.
- 29 testes (store, runtime, reinício, concorrência de leitura, corrupção,
  atomicidade, `.gitignore`). Suíte total: 332 testes verdes.

### Esquema

- `executions(request_id PK, solicitacao_id, origem, texto, metadados_json,
  status, solicitacao_json, resposta_json, criado_em, atualizado_em)`;
- `operational_events(id PK, request_id, solicitacao_id, modulo, evento, detalhe,
  criado_em)`;
- `approvals(solicitacao_id PK, request_id, status, solicitacao_json, motivos_json,
  decisao, criado_em, atualizado_em)`; `schema_info(versao)` = 1.

### Não persistido (por decisão de privacidade)

- Documentos/PDFs/DOCX, CandidateFacts completos, prompts do Ollama, credenciais,
  segredos, tokens, binários e cache de modelos.

### Compatibilidade

- Contratos públicos, CLI, Runtime HTTP, workflow n8n e regras da Sprint 5
  preservados. Falha de banco retorna `persistencia_falhou` sem gravação parcial.

## Sprints 6.1 e 6.2 — Runtime local e cliente n8n

Status: **concluídas e homologadas em 2026-08-02**.

### Adicionado

- `core/runtime.py` — serviço HTTP local em biblioteca padrão, com bind padrão em
  `127.0.0.1:8765`, `GET /health` e `POST /process`.
- Envelope de integração com `request_id`, contratos originais de solicitação e
  resposta, versão do Runtime, origem e duração.
- Validação de JSON, limite de corpo, erros estruturados e serialização do Core
  para preservar o estado da sessão e do Approval Gate.
- `03_N8N/jarvis_process.workflow.json` — cliente n8n com o fluxo mínimo Manual
  Trigger → Set → HTTP Request.
- `03_N8N/smoke_test.py` e testes automatizados do Runtime, contrato n8n, erros e
  Approval Gate.

### Homologação local

- n8n Community Edition `2.32.5`, executado nativamente no Mac e restrito a
  `127.0.0.1:5678`.
- Fluxo comprovado: n8n → `POST /process` → Runtime `6.1` → `JarvisCore` → resposta
  JSON ao n8n.
- Pedido de plano de estudos: HTTP 200, `status=sucesso`, `request_id`,
  `solicitacao`, `resposta` e `runtime.origem=n8n` presentes.
- Pedido sensível: HTTP 200 e `status=pendente_aprovacao`; o n8n não aprovou nem
  executou automaticamente.
- Nenhum túnel público, autenticação externa, serviço pago ou infraestrutura em
  nuvem foi adicionado.

## Sprint 5.3 — Redesenho do Pipeline de Candidatura Assistida (fact-driven)

Status: **concluída e homologada em 2026-08-02**, incluindo as estabilizações
5.3.1, 5.3.2 e 5.3.3.

Substitui o pipeline da Sprint 5.2 (uma única geração longa) por um pipeline
orientado a fatos: o Jarvis é responsável pelos FATOS, a IA apenas redige, e toda
saída passa por validação determinística antes de ser entregue.

### Adicionado
- `core/candidate_facts.py` — inventário factual **imutável** (`CandidateFacts` e
  subtipos), extração determinística (Markdown/rótulos), extração IA-constrita e
  verificada como fallback, normalização de níveis/datas e whitelist de
  tecnologias.
- `core/job_requirements.py` — `JobRequirements` e `Requisito`; extração
  determinística separando **obrigatórios / desejáveis / diferenciais**.
- `core/match_analysis.py` — `MatchAnalysis`, `Aderencia` e **`Gap` estruturado**
  (substitui o antigo `[LACUNA: ...]` em texto); comparação determinística com
  tecnologias comprovadas/ausentes e requisitos sem evidência.
- `core/factual_validation.py` — `ValidationReport`, `Violacao` e validadores
  determinísticos: nível alterado, tecnologia inventada, data alterada,
  experiência omitida, link removido, certificação/projeto omitidos, requisito
  como experiência, seção ausente e truncamento.
- `core/resume_builder.py` — `AdaptedResume`; montagem determinística a partir do
  inventário + reescrita curta por bloco (validada, com fallback ao texto-fonte).
- `core/application_pipeline.py` — orquestrador das 14 etapas + `ApplicationPackage`,
  com limites por etapa, teto de chamadas de IA e retry-uma-vez-menor.

### Alterado
- `core/assisted_application.py` — virou **camada fina**: faz entrada/saída
  (ler currículo, resolver a vaga, reunir fontes) e delega o processamento ao
  `ApplicationPipeline`. Mantém `tipo == "candidatura_assistida"` no contrato de
  saída.
- `core/prompts.py` — removido o prompt monolítico `build_application_prompt` e os
  marcadores `=== SEÇÃO ===`; adicionados prompts **curtos e específicos**
  (extração, resumo, bullets, mensagem, perguntas).
- `core/jarvis_core.py` — fiação do novo pipeline; `num_predict` deixa de ser 2048
  fixo (agora é definido por etapa) e o timeout não depende mais de 600s.
- `core/cli.py` — renderização legível do pacote estruturado de candidatura.
- `core/README.md` — documentação do pipeline orientado a fatos.
- `core/tests/test_core.py` — testes das novas estruturas (CandidateFacts,
  JobRequirements, MatchAnalysis, Gap, ValidationReport, validação factual e
  estrutural) e testes de integração do pipeline; substituídos os testes 5.2 que
  fixavam o desenho de geração única.

### Removido
- Geração única com pacote inteiro em uma só chamada ao Ollama.
- Parser de seções por marcadores `=== ... ===`.
- `[LACUNA: ...]` como texto livre (agora é `Gap` estruturado).

### Proteção factual (garantia estrutural)
Os fatos vêm do inventário congelado; a IA nunca consegue injetar um fato. No pior
caso o texto redigido é descartado e mantém-se a fonte. Se a validação
factual/estrutural falhar, o pacote inteiro é rejeitado — nunca há candidatura
parcialmente válida.

### Estabilizações

- **5.3.1:** score de aderência corrigido para requisitos simples e
  multitecnologia; bloqueio de cargo, experiência e empresa inventados; fallback
  determinístico preserva a entrega quando uma redação da IA é reprovada.
- **5.3.2:** normalização determinística do texto de currículos PDF; parser de
  vagas longas ignora introdução, cultura, benefícios e processo seletivo na
  pontuação, preservando requisitos e responsabilidades reais.
- **5.3.3:** fallback factual validado campo a campo; métricas e resultados
  inventados bloqueados; requisitos multitecnologia geram gaps independentes e
  coerentes; truncamento de currículo/vaga é informado ou bloqueado quando
  remove seção essencial.

### Homologação final

- Suíte completa: **281 testes, OK** com
  `python3 -m unittest discover -s core/tests -p 'test_*.py'`.
- `RESUME_MASTER.md` + vaga do Magalu: pacote entregue, lacunas de React e
  Next.js, nenhuma experiência ou nível inventado, validação factual **OK** e
  `status=sucesso`.
- `Curriculo_Matheus_Silva.pdf` + vaga do Magalu: leitura PDF concluída sem
  `inventario_vazio`, lacunas de React, Next.js e REST, nenhuma experiência,
  cargo ou métrica inventados, validação factual **OK** e `status=sucesso`.

### Backlog

- Melhorar a qualidade das perguntas de entrevista quando os requisitos já
  foram fornecidos, evitando pedir novamente essas informações. Não corrigido
  nesta Sprint por não afetar integridade factual nem conclusão do pacote.
