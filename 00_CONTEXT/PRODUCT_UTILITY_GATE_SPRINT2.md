# JARVIS — Product Utility Gate da Sprint 2 (Morning Briefing)

**Protocolo:** G0.4 ([DEC-063](DECISIONS.md)) · **Janela:** Dia 1/7 = 03/10/2026 → Dia 7/7 =
09/10/2026 · **Estado:** Dia 1/7 em andamento — 1 execução útil, progresso 1/5 · Fonte de
prioridade: [ROADMAP_CANONICO.md](ROADMAP_CANONICO.md) (Sprint 2).

Este arquivo registra **somente metadados do gate**. Ele nunca contém assunto ou remetente de
e-mail, evento de calendário, notícia, conteúdo de MKB, mensagem, prompt, texto do briefing,
contagem de itens nem qualquer dado pessoal. Se um desses dados aparecer aqui, o registro está
errado e deve ser removido antes de qualquer commit.

## 1. Regras operacionais (herdadas, não alteradas)

- Runtime oficial = Jarvis.app (lifecycle só pelo menu bar); banco oficial =
  `~/Library/Application Support/Jarvis/jarvis_operational.db`; não iniciar runtime pelo
  repositório durante os 7 dias (DEC-060, DEC-062).
- OAuth em "Testing", scopes inalterados; reconexão só manual e registrada como fricção;
  `auth_required` separado de erro técnico (DEC-061).
- Exceção do Dia 1 (DEC-061): o gate começou antes da reconexão; Calendar e Gmail devem ser
  reconectados manualmente antes da próxima execução contabilizada.

## 2. Evidência técnica: observabilidade existente (sem telemetria nova)

Cada `POST /briefing/run` grava um evento `briefing_run` (módulo `briefing`) em
`operational_events` do banco oficial, com `BriefingResult.to_diagnostics()`: só horários,
duração, estados, códigos, origens e contagens — nunca título, detalhe ou referência de item
(DEC-053). O `/diagnostics` do Runtime (`briefing.last_*`) mostra só a última execução e se perde
ao reiniciar; o evento no banco é a fonte do registro.

| Campo do protocolo | Origem |
|---|---|
| data/hora | `started_at` / `finished_at` (hora local, −03:00) |
| duração | `duration_ms` (total); `sections[].duration_ms` (por seção) |
| manual/agendada | manual por construção: o único gatilho é `POST /briefing/run` (botão do dashboard); não existe scheduler (DEC-053); o modo agendado foi deferido para a Sprint 5B pela DEC-064¹ |
| status das seções | `sections[].status` (`ok`, `empty`, `unavailable`, `error`) |
| partial | `overall` = `partial` e `degraded_sections` |
| falhas / error_codes | `sections[].error_code` (`not_configured`, `auth_required`, `source_unavailable`, `timeout`, `source_error`, `invalid_output`) |
| fricção `auth_required` / `timeout` / erro | `error_code` da seção (erro = `source_error`, `invalid_output` ou `source_unavailable`) |
| fricção reconexão / outra | relato humano (o `conectar` da CLI não gera evento) |
| custo/comportamento cloud | `cloud_used` e `model_calls` do evento; o briefing não chama modelo |
| mutação externa / dado enviado | estrutural (scopes read-only, contrato read-only do engine) + relato humano |

¹ Reconciliação: a primeira versão desta linha (DEC-063, commit `ce60bdc`) dizia "agendamento é
gate da Sprint 5B". Era inferência sem decisão humana — o v2.1 não tratava o modo agendado. A
decisão que formaliza o deferimento para a 5B é a DEC-064 (2026-10-03).

`partial` causado **apenas** por `mkb` `unavailable/not_configured` é estrutural enquanto a MKB
"relevante hoje" estiver deferida (roadmap, Sprint 2) e não é falha de fonte.

Consulta somente leitura dos metadados de um dia (não lê contagem de itens nem conteúdo):

```bash
sqlite3 -readonly -header -column "$HOME/Library/Application Support/Jarvis/jarvis_operational.db" "SELECT e.id, json_extract(e.detalhe,'$.started_at') AS inicio, json_extract(e.detalhe,'$.duration_ms') AS total_ms, json_extract(e.detalhe,'$.overall') AS overall, json_extract(e.detalhe,'$.cloud_used') AS cloud, json_extract(e.detalhe,'$.model_calls') AS modelo, json_extract(s.value,'$.section') AS secao, json_extract(s.value,'$.status') AS status, json_extract(s.value,'$.error_code') AS error_code, json_extract(s.value,'$.duration_ms') AS secao_ms FROM operational_events e, json_each(e.detalhe,'$.sections') s WHERE e.evento='briefing_run' AND json_extract(e.detalhe,'$.day')='2026-10-03' ORDER BY e.id;"
```

## 3. Protocolo por execução

Execução contabilizada = Morning Briefing real acionado pelo usuário no Jarvis.app oficial,
dentro da janela, com evento `briefing_run` no banco oficial. Cada uma tem registro próprio, no
formato:

```
Execução D<dia>-<n> — evento #<id>
data/hora:            <started_at local>
duração:              <duration_ms> ms
execução:             manual | agendada
status das seções:    agenda · emails_relevantes · clima · noticias · tarefas_pendencias · mkb
partial:              sim | não (motivo: seções degradadas)
falhas/error_codes:   <seção: error_code> | nenhuma

avaliação humana:
  útil?                                         sim | não | pendente
  correção substancial necessária?              sim | não | pendente
  reduziu tempo/passos/carga mental?            sim | não | pendente
  usaria novamente amanhã?                      sim | não | pendente

fricções:
  auth_required:  sim | não
  reconexão:      sim | não
  timeout:        sim | não
  erro:           sim | não
  outra:          <descrição sem conteúdo pessoal> | não | pendente

privacidade/custo:
  mutação externa inesperada?                   sim | não
  dado enviado fora do necessário?              sim | não
  custo/comportamento cloud inesperado?         sim | não

conta como útil:  sim | não | pendente
```

Preenchimento: os campos técnicos vêm só do evento (seção 2); os quatro campos da avaliação
humana vêm só da resposta do usuário e ficam `pendente` até ela. Fricção "outra" é descrita em
termos operacionais (por exemplo, "precisei abrir o dashboard"), nunca com o conteúdo do
briefing.

## 4. Definição de execução útil

Uma execução é **útil** quando:

- o usuário relata benefício concreto no dia (`útil? = sim`); **e**
- não houve correção substancial que invalide o resultado (`correção substancial necessária? =
  não`).

`conta como útil = sim` só quando as duas condições acima vêm da resposta do usuário. Falha
isolada de uma seção não torna o briefing automaticamente inútil, e completude técnica não o
torna automaticamente útil: utilidade nunca é inferida dos metadados. As respostas "reduziu
tempo/passos/carga mental?" e "usaria novamente amanhã?" alimentam o critério de redução
observável do gate final.

## 5. Gate final (critérios canônicos, sem thresholds adicionais)

O gate valida o Morning Briefing **manual** e read-only; o modo agendado está fora dele
(DEC-064).

- sete dias de uso real (03/10/2026 a 09/10/2026);
- pelo menos 5 execuções úteis em 7 dias (ou justificativa equivalente, conforme o roadmap);
- qualidade aceita sem correção substancial na maioria dos usos;
- redução observável de tempo, passos ou carga mental;
- custo e privacidade dentro dos limites (briefing sem modelo e sem cloud, scopes read-only,
  nenhum conteúdo persistido);
- latência e custo aceitáveis durante uso real (DEC-064);
- reversibilidade, fallback e revogação evidenciados.

**Latência e custo (DEC-064):** princípio preservado do critério v2.0 "o briefing termina dentro
do limite de latência e custo definido", sem threshold novo. Não existe limite canônico de
latência total aceitável; os limites vigentes são técnicos — prazo de 5 s por fonte, que vira
`timeout` (DEC-052), e proxy do dashboard de 45 s (DEC-053) — e, para custo, cloud só por opt-in
com orçamento padrão 0 (roadmap; DEC-047), com o briefing sem modelo (`cloud_used=false`,
`model_calls=0`). O G2 avalia com os dados reais já registrados: duração total, duração por
seção, falhas e `timeout`, `cloud_used`, `model_calls` e as fricções dos sete dias.

PASS/FAIL é decisão humana no G2. Se G1 falhar, a Sprint 2 é corrigida antes do Dashboard v2; se
a principal fricção for reconexão/expiração, reavaliar a ordem Sprint 3 ↔ Sprint 4 (roadmap).
Se uma das principais fricções for ter de lembrar de executar manualmente o briefing (registrada
em "fricções: outra"), reavaliar a ordem do briefing agendado antes de avançar — reavaliação, não
autorização para implementar; sem essa fricção de forma relevante, o agendamento permanece na
Sprint 5B (DEC-064).

## 6. Registro

### Dia 1/7 — 03/10/2026

Duas execuções manuais pelo botão do dashboard, antes da reconexão OAuth (exceção da DEC-061).
Detectadas nos eventos existentes; dados técnicos preenchidos pelos eventos e avaliação humana
registrada pelo usuário em 03/10/2026.

```
Execução D1-1 — evento #347
data/hora:            03/10/2026 13:44:30 (−03:00) → 13:44:35
duração:              5144 ms
execução:             manual
status das seções:    agenda empty · emails_relevantes ok · clima ok · noticias ok ·
                      tarefas_pendencias ok · mkb unavailable
partial:              sim (só mkb not_configured — estrutural, MKB deferida)
falhas/error_codes:   nenhuma falha de fonte (mkb: not_configured)
latência por seção:   agenda 938 · emails_relevantes 2788 · clima 1012 · noticias 402 ·
                      tarefas_pendencias 4 ms

avaliação humana:
  classificação do usuário: teste técnico/exploratório, não contabilizada como útil
  útil?                                         não se aplica
  correção substancial necessária?              não se aplica
  reduziu tempo/passos/carga mental?            não se aplica
  usaria novamente amanhã?                      não se aplica

fricções:
  auth_required:  não
  reconexão:      não (reconexão ainda não feita; exceção DEC-061)
  timeout:        não
  erro:           não
  outra:          não se aplica

privacidade/custo:
  mutação externa inesperada?                   não observada (scopes read-only)
  dado enviado fora do necessário?              não observado (só as 5 origens configuradas)
  custo/comportamento cloud inesperado?         não (cloud_used=false, model_calls=0)

conta como útil:  não (teste técnico/exploratório, por decisão do usuário)
```

```
Execução D1-2 — evento #348
data/hora:            03/10/2026 14:40:45 (−03:00) → 14:40:50
duração:              5539 ms
execução:             manual
status das seções:    agenda empty · emails_relevantes ok · clima ok · noticias ok ·
                      tarefas_pendencias ok · mkb unavailable
partial:              sim (só mkb not_configured — estrutural, MKB deferida)
falhas/error_codes:   nenhuma falha de fonte (mkb: not_configured)
latência por seção:   agenda 1038 · emails_relevantes 3170 · clima 1067 · noticias 260 ·
                      tarefas_pendencias 3 ms

avaliação humana:
  útil?                                         sim
  correção substancial necessária?              não
  reduziu tempo/passos/carga mental?            sim
  usaria novamente amanhã?                      sim
  justificativa do usuário: abriu inicialmente para testar, mas leu o briefing, gostou da
  apresentação e achou útil ter os e-mails e as demais informações reunidos de forma
  organizada num único briefing.

fricções:
  auth_required:  não
  reconexão:      não (reconexão ainda não feita; exceção DEC-061)
  timeout:        não
  erro:           não
  outra:          nenhuma

privacidade/custo:
  mutação externa inesperada?                   não observada (scopes read-only)
  dado enviado fora do necessário?              não observado (só as 5 origens configuradas)
  custo/comportamento cloud inesperado?         não (cloud_used=false, model_calls=0)

conta como útil:  sim
```

**Antes da próxima execução contabilizada:** reconectar Calendar e Gmail manualmente
(`python3 -m core.google_oauth --calendar conectar` e `--gmail conectar`) e registrar a
reconexão como fricção na execução seguinte.

### Dias 2/7 a 7/7 — 04/10/2026 a 09/10/2026

Sem registro.

## 7. Placar

| Dia | Execução | Evento | partial | Falha de fonte | Útil | Conta |
|---|---|---|---|---|---|---|
| 1 — 03/10 | 13:44 | #347 | sim (mkb) | nenhuma | não se aplica (teste técnico/exploratório) | não |
| 1 — 03/10 | 14:40 | #348 | sim (mkb) | nenhuma | sim | sim |

**Dia 1/7 — 2 execuções reais — 1 execução útil — progresso 1/5**
