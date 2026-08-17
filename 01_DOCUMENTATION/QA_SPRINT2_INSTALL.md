# QA — Instalação local repetível (Sprint 2)

Checklist reproduzível para o Jarvis.app: build → validate → install → smoke, preservação de
dados e rollback. Executar **no Mac**, com a `.venv-build39` (Python 3.9). Não cobre
assinatura/notarização/distribuição pública (fora de escopo).

## Pipeline local único

```
.venv-build39/bin/python app/build.py ship
```

`ship` = **preflight → test → clean → build → validate → install → smoke**. O `preflight`
roda **antes** do `clean`: se o ambiente de build estiver incompleto, nada é apagado e o
bundle instalado atual é preservado. (`all` continua sendo só `preflight→test→clean→build→
validate`, sem instalar.)

Ações avulsas: `preflight`, `test`, `clean`, `build`, `validate`, `install`, `smoke`, `diag`.

## Critério de aceite 1 — duas reconstruções limpas consecutivas

Rodar **duas vezes a partir de estado limpo** e confirmar app funcional nas duas:

```
rm -rf build dist
.venv-build39/bin/python app/build.py ship          # ciclo 1
rm -rf build dist
.venv-build39/bin/python app/build.py ship          # ciclo 2
```

Cada ciclo deve terminar com:

```
✓ python_link
✓ import_chain
[install] reinstalado → /Applications/Jarvis.app (backup: /Applications/Jarvis.app.bak)
[smoke] OK — app instalado íntegro.
[ship] OK — build, validado, instalado e smoke aprovado.
```

Depois de cada ciclo, QA manual proporcional: abrir `/Applications/Jarvis.app`, iniciar/parar/
reiniciar Runtime, abrir Dashboard, Sair. (O `smoke` automatizado NÃO sobe a GUI — é
verificação estrutural do app instalado.)

## Critério de aceite 2 — reinstalação preserva dados externos

O `install` **nunca** toca em `~/Library/Application Support/Jarvis`. Verificação manual:

```
ls -la "$HOME/Library/Application Support/Jarvis"        # antes: db, app_logs/, runtime_manager/
.venv-build39/bin/python app/build.py ship               # reinstala
ls -la "$HOME/Library/Application Support/Jarvis"        # depois: idênticos (mtime/tamanho)
```

O teste automatizado `TestSprint2Reinstalacao` já prova, com dados sintéticos, que duas
instalações consecutivas preservam banco/logs/estado e substituem o bundle (sem órfãos).

### Matriz de dados

| Dado | Caminho | Sobrevive à reinstalação? | Revertido no rollback? |
|---|---|---|---|
| Banco SQLite | `~/Library/Application Support/Jarvis/jarvis_operational.db` | **Sim** | Não (sempre preservado) |
| Logs do app | `~/Library/Application Support/Jarvis/app_logs/` | **Sim** | Não |
| Estado do manager | `~/Library/Application Support/Jarvis/runtime_manager/` | **Sim** | Não |
| LaunchAgent ("Iniciar com o Mac") | `~/Library/LaunchAgents/com.jarvislocal.app.plist` | **Sim** | Não |
| Bundle do app | `/Applications/Jarvis.app` | Substituído | Sim (via `.bak`) |
| Backup do bundle | `/Applications/Jarvis.app.bak` | Criado a cada reinstalação | — |
| `build/`, `dist/` | no repo | Descartáveis (apagados no `clean`) | — |

## Critério de aceite 3 — falhas conhecidas com mensagem acionável

| Cenário | Comportamento |
|---|---|
| Ambiente de build incompleto | `preflight` reprova, lista o que falta, aponta `bootstrap-build39.sh`; **não apaga** o bundle |
| Bundle a instalar inválido | `install` recusa (`o bundle a instalar está INVÁLIDO…`); instalado atual preservado |
| Jarvis instalado **aberto** | `install` recusa (`o Jarvis instalado está ABERTO… Saia do app`); nada é alterado |
| Falha de cópia (disco/permissão) | `install` aborta e **preserva** o instalado atual |
| Cópia corrompida | verificação pós-cópia falha; **troca abortada**, instalado atual preservado |
| Porta ocupada por processo externo | Runtime reporta `A porta N … ocupada por outro processo que não é o Jarvis` e aborta sem matar nada |
| Runtime já ativo (é Jarvis) | conecta sem re-subir; não duplica |
| Serviço morre no init | `O processo X encerrou inesperadamente…`; traceback completo em `app_logs/servico_<nome>.log` |

## Critério de aceite 4 — shutdown só encerra o que é do Jarvis

Preservado da baseline 9.5/9.6 (inalterado nesta Sprint): `encerrar()` mata **somente**
processos que o manager iniciou (`spawned=True`) **e** cuja identidade ainda confere (a linha
de comando do PID contém `core.runtime`/`core.dashboard`). Nunca usa `pkill` genérico nem
mata por porta; ignora PID reutilizado; preserva serviços apenas "conectados".

## Diagnóstico exportável (sem PII)

```
.venv-build39/bin/python app/build.py diag        # escreve diagnostico_jarvis.json
```

Inclui versões do ambiente, `validate` do app instalado e os últimos eventos do log
(`evento/ts/motivo/erro`). Redige caminhos de home (`/Users/<nome>` → `/Users/<user>`). **Não**
inclui conteúdo do usuário (mensagens, banco). Seguro para compartilhar em depuração.

## Rollback local (manual)

Política: o `install` guarda o bundle anterior como `/Applications/Jarvis.app.bak`. Para voltar
à versão anterior:

```
# Jarvis deve estar fechado
rm -rf /Applications/Jarvis.app
/usr/bin/ditto /Applications/Jarvis.app.bak /Applications/Jarvis.app
```

- **Preservado:** todos os dados em Application Support (banco, logs, config, LaunchAgent) —
  o rollback do bundle não os altera.
- **Revertido:** apenas o bundle do app (`/Applications/Jarvis.app`).
- **NÃO revertido:** dados/estado do usuário, migrações de schema já aplicadas ao banco.

Não há auto-update nem rollback automático (fora de escopo). Só a estratégia manual acima.
