# Sprint 5.3 — Redesenho do Pipeline de Candidatura Assistida (Plano Técnico)

Status: **Concluída e homologada em 2026-08-02.**
Escopo: redesenhar a candidatura assistida para reduzir a dependência do
comportamento livre do modelo e garantir preservação factual.

## Encerramento oficial

- **Sprint 5.3:** pipeline orientado a fatos implementado, com inventário factual
  congelado, match determinístico, redações curtas e validação factual/estrutural.
- **Sprint 5.3.1:** estabilização do score de aderência e bloqueio de cargo,
  experiência e empresa inventados, com fallback determinístico fact-only.
- **Sprint 5.3.2:** normalização determinística do texto extraído de PDF e correção
  do parser de vagas longas para não pontuar introdução, cultura ou benefícios.
- **Sprint 5.3.3:** validação campo a campo do fallback factual, bloqueio de
  métricas/resultados inventados, coerência de requisitos multitecnologia e
  sinalização de truncamento.
- **Suíte final:** `python3 -m unittest discover -s core/tests -p 'test_*.py'` —
  **281 testes, OK**.

QA manual concluído com a vaga de Desenvolvedor Front-end Júnior do Magalu:

- `RESUME_MASTER.md`: pacote entregue, lacunas de React e Next.js, nenhuma
  experiência ou nível inventado, validação factual **OK** e `status=sucesso`.
- `Curriculo_Matheus_Silva.pdf`: PDF lido corretamente, sem `inventario_vazio`,
  lacunas de React, Next.js e REST, nenhuma experiência, cargo ou métrica
  inventados, validação factual **OK** e `status=sucesso`.

Backlog (não corrigido nesta Sprint): melhorar as perguntas de entrevista quando
os requisitos da vaga já foram fornecidos, evitando solicitar novamente essas
informações. É uma melhoria de qualidade/UX e não compromete a integridade do
pacote homologado.

---

## 1. Diagnóstico

A Sprint 5.2 falhou na homologação porque o pipeline pede ao modelo, **numa única
geração limitada a 2.048 tokens**, que produza ao mesmo tempo: currículo adaptado
completo, análise, mensagem, perguntas e recomendações. Isso concentra no modelo
duas responsabilidades incompatíveis num LLM local pequeno:

1. **Decidir os fatos** (o que o candidato sabe, em que nível, quais experiências).
2. **Redigir** a partir desses fatos.

Consequências observadas no benchmark (qwen3:8b, qwen2.5:7b, gemma3:4b, llama3.2:3b):

| Sintoma | Causa raiz |
|---|---|
| Timeout (qwen2.5/qwen3) | geração longa + raciocínio; saída grande em um só passo |
| Truncamento | `num_predict=2048` insuficiente para o pacote inteiro |
| Invenção (llama3.2:3b) | modelo livre para "preencher" fatos ausentes |
| Elevação de nível / tecnologia nova | fatos não são congelados; o modelo os reescreve |
| Estrutura incompleta | uma única resposta com muitas seções → o modelo omite alguma |

**Conclusão:** o problema é arquitetural, não de prompt ou de modelo. Nenhum
modelo entregou simultaneamente fidelidade, estrutura, velocidade e ausência de
truncamento/invenção porque o desenho exige demais de uma única chamada livre.

---

## 2. Princípio central

> O modelo **não descobre nem define** os fatos do candidato. O Jarvis **extrai e
> congela** um inventário factual imutável (`CandidateFacts`). O modelo só pode
> **reorganizar e redigir** a partir desse inventário, e toda saída é **validada de
> volta** contra ele por regras determinísticas.

Isto inverte a responsabilidade: fatos são responsabilidade do Jarvis
(determinístico + verificado); redação é responsabilidade do modelo (curta,
específica, validada). Fatos ausentes viram **Gap estruturado**, nunca suposição.

---

## 3. Arquitetura proposta e fluxo completo

Pipeline de 14 etapas. Cada etapa é **DET** (determinística, sem IA) ou **IA**
(chamada curta e específica ao Ollama), sempre seguida de validação determinística.

| # | Etapa | Tipo | Entrada | Saída | Observação |
|---|---|---|---|---|---|
| 1 | Leitura do currículo | DET | caminho | texto bruto por seção | reusa `DocumentReader` |
| 2 | Extração factual | DET (Markdown) / IA-constrita (PDF/DOCX) | texto | `CandidateFacts` cru | ver §5 |
| 3 | Normalização | DET | facts cru | `CandidateFacts` normalizado | níveis canônicos, datas ISO |
| 4 | Validação do inventário | DET | facts | `ValidationReport` (inventário) | cada campo rastreável à fonte |
| 5 | Extração dos requisitos da vaga | IA curta / DET | texto da vaga | `JobRequirements` | schema fixo; dedup |
| 6 | Comparação factual | DET | facts + requisitos | `MatchAnalysis` | match por tecnologia/competência |
| 7 | Aderências | DET | match | lista de aderências (evidência) | subconjunto de facts |
| 8 | Lacunas | DET | match | lista de `Gap` | requisito sem evidência |
| 9 | Currículo adaptado | DET (montagem) + IA curta (reescrita por bloco) | facts + match | `AdaptedResume` | ver §5 e §4 |
| 10 | Mensagem de apresentação | IA curta | facts mínimos + vaga | texto curto | validada |
| 11 | Perguntas de entrevista | IA curta | requisitos + gaps | lista de perguntas | não são fatos do candidato |
| 12 | Validação factual | DET | pacote vs facts | `ValidationReport` | §8 |
| 13 | Validação estrutural | DET | pacote | `ValidationReport` | seções obrigatórias |
| 14 | Montagem do pacote final | DET | tudo acima | `ApplicationPackage` | só se validações OK |

**Regra dura:** se qualquer etapa obrigatória falhar (extração, validação de
inventário, geração de resumo/mensagem/perguntas, validação factual/estrutural), o
pacote **não é concluído** — retorna erro estruturado e registra
`candidatura_assistida_erro`.

Etapas majoritariamente determinísticas (sem IA): 1, 3, 4, 6, 7, 8, 12, 13, 14, e a
**montagem** de 9 (as competências e experiências são selecionadas/ordenadas a
partir do inventário congelado, não "geradas"). Isto reduz a superfície de
invenção ao mínimo: a IA só redige texto curto (resumo, bullets, mensagem,
perguntas), sempre com validação posterior.

---

## 4. Contratos internos (estruturas de dados)

Estruturas versionadas, não texto livre. `Fonte` indica de onde o dado veio
(`curriculo`, `mkb`, `vaga`, `derivado`, `modelo`). `modelo` só é permitido em
campos de **redação**, nunca em campos de **fato**.

### CandidateFacts (imutável após a etapa 4)

| Campo | Tipo | Obrig. | Fonte | Regra de validação |
|---|---|---|---|---|
| contato | dict{nome, email, telefone?, local?} | sim | curriculo/mkb | cada valor deve existir na fonte |
| links | list[str URL] | sim (pode ser vazia) | curriculo/mkb | URLs válidas; imutáveis |
| resumo_oficial | str | não | curriculo | substring/ível verificável na fonte |
| experiencias | list[Experiencia] | sim | curriculo | nenhuma pode ser removida no pacote |
| formacao | list[Formacao] | sim | curriculo | preservada integralmente |
| cursos_certificacoes | list[Curso] | não | curriculo/mkb | preservados |
| projetos | list[Projeto] | não | curriculo | preservados; links intactos |
| competencias | list[Competencia] | sim | curriculo/mkb | conjunto fechado (whitelist) |
| tecnologias | list[str] | sim | curriculo/mkb | conjunto fechado (whitelist) |
| datas | list[str ISO] | sim | curriculo | conjunto fechado; nenhuma alteração |
| resultados | list[Resultado] | não | curriculo | só os comprovados na fonte |
| fonte_hash | str | sim | derivado | hash do texto-fonte (congelamento) |

Sub-tipos:
- **Experiencia**: {id, empresa, cargo, inicio, fim?, descricoes:list[str], evidencia:str}. Regra: `empresa`, `cargo`, datas imutáveis; `descricoes` podem ser **reescritas** (Fonte=modelo) mas sem novos fatos.
- **Formacao**: {id, instituicao, curso, nivel, inicio?, fim?}. Imutável.
- **Competencia**: {id, nome, nivel∈{basico,intermediario,avancado,declarado}, evidencia_id, fonte}. `nivel` **imutável**.
- **Tecnologia**: string canônica; a lista é a **única** fonte permitida de tecnologias no pacote.

### JobRequirements

| Campo | Tipo | Obrig. | Fonte | Regra |
|---|---|---|---|---|
| cargo | str | não | vaga | — |
| obrigatorios | list[Requisito] | sim | vaga | — |
| desejaveis | list[Requisito] | não | vaga | — |
| tecnologias_vaga | list[str] | sim | vaga | não vira competência do candidato |
| responsabilidades | list[str] | não | vaga | — |

**Requisito**: {texto, tecnologia?, tipo∈{tecnico,comportamental}}.

### MatchAnalysis

| Campo | Tipo | Obrig. | Fonte | Regra |
|---|---|---|---|---|
| aderencias | list[Aderencia] | sim | derivado | cada uma referencia `competencia.id`/`tecnologia` real |
| gaps | list[Gap] | sim | derivado | requisito sem evidência no candidato |
| score | float 0..1 | sim | derivado | função determinística (nº aderências/requisitos) |

**Aderencia**: {requisito, evidencia_id, nivel_candidato}. **Nunca** promove requisito a competência.

### Gap (dado estruturado, substitui `[LACUNA]` em texto)

| Campo | Tipo | Obrig. | Fonte | Regra |
|---|---|---|---|---|
| requisito | str | sim | vaga | — |
| presente_no_candidato | bool | sim | derivado | falso = lacuna real |
| evidencia_id | str? | não | curriculo | nulo quando ausente |
| severidade | enum{baixa,media,alta} | sim | derivado | obrigatório>desejável |

### AdaptedResume

| Campo | Tipo | Obrig. | Fonte | Regra |
|---|---|---|---|---|
| cabecalho | dict | sim (se na fonte) | curriculo | igual ao inventário |
| resumo_profissional | str | sim | modelo | sem fatos novos; validado |
| competencias | list[Competencia] | sim | curriculo | subconjunto ordenado do inventário |
| experiencias | list[Experiencia] | sim | curriculo(+modelo p/ redação) | todas presentes; datas/empresa intactas |
| projetos | list[Projeto] | quando existir | curriculo | preservados |
| formacao | list[Formacao] | sim | curriculo | preservada |
| cursos_certificacoes | list | quando existir | curriculo | preservados |
| secoes_omitidas | list[{secao, justificativa}] | sim | derivado | omissão real exige justificativa |

### ApplicationPackage (saída final)

| Campo | Tipo | Obrig. | Regra |
|---|---|---|---|
| resumo_vaga | str | sim | de JobRequirements |
| match | MatchAnalysis | sim | — |
| curriculo_adaptado | AdaptedResume | sim | válido |
| mensagem_apresentacao | str | sim | não vazia |
| perguntas_entrevista | list[str] | sim | ≥1 |
| recomendacoes | list[str] | sim | derivado dos gaps |
| gaps | list[Gap] | sim | estruturado |
| fontes | list[str] | sim | currículo/vaga/mkb |
| requer_aprovacao_humana | bool=True | sim | fixo |
| validacao | ValidationReport | sim | `ok=True` |
| tempos | dict[etapa→segundos] | sim | telemetria simples |

### ValidationReport

| Campo | Tipo | Obrig. | Regra |
|---|---|---|---|
| ok | bool | sim | falso se qualquer violação dura |
| violacoes | list[Violacao] | sim | estruturadas |
| avisos | list[str] | não | não bloqueiam |

**Violacao**: {tipo, campo, esperado, encontrado, severidade}. Tipos: `nivel_alterado`,
`tecnologia_inexistente`, `requisito_como_experiencia`, `experiencia_omitida`,
`link_removido`, `resultado_inventado`, `data_alterada`, `dominio_sem_evidencia`,
`secao_ausente`, `truncado`.

---

## 5. Estratégia de geração (chamadas pequenas e específicas)

Nada é gerado numa única chamada. O currículo **inteiro nunca** é reenviado a cada
passo — cada chamada recebe **apenas os fatos necessários**.

| Chamada | Tipo | Entrada (mínima) | Saída | Validação |
|---|---|---|---|---|
| Extração factual (etapa 2) | IA só para PDF/DOCX | texto do CV (1x) | JSON `CandidateFacts` | cada string tem de casar com a fonte |
| Requisitos (etapa 5) | IA curta | texto da vaga | JSON `JobRequirements` | dedup; sem fatos do candidato |
| Resumo adaptado (etapa 9a) | IA curta | resumo_oficial + top aderências | parágrafo curto | sem nova tecnologia/nível |
| Reescrita de bullets (etapa 9b) | IA curta, **por experiência** | 1 experiência + requisitos | bullets | sem novos fatos naquela experiência |
| Mensagem (etapa 10) | IA curta | nome + 3 competências + vaga | 3–5 linhas | whitelist de tecnologias |
| Perguntas (etapa 11) | IA curta | requisitos + gaps | lista | perguntas ≠ fatos do candidato |

Feito **sem IA** (determinístico): leitura, normalização, comparação, aderências,
lacunas, seleção/ordenação de competências, montagem de experiências/formação/
projetos/cursos, recomendações (derivadas dos gaps), todas as validações e a
montagem final.

**Extração factual determinística (preferencial):** o `RESUME_MASTER.md` é Markdown
estruturado; parseamos por cabeçalhos (`## Experiência`, `## Formação`,
`## Competências`, etc.) e listas, sem IA. IA de extração só entra para PDF/DOCX
sem estrutura clara, e mesmo assim a saída é **verificada** contra o texto-fonte
(qualquer campo que não seja localizável na fonte é descartado e vira Gap/aviso).

---

## 6. Estratégia de modelos

Baseada no benchmark, **sem escolher modelo definitivo agora**:

- **gemma3:4b** — melhor resultado relativo → candidato a **gerador padrão** das
  chamadas curtas (resumo, bullets, mensagem, perguntas).
- **llama3.2:3b** — rápido, mas inventa → **não** usar em geração factual; talvez
  aceitável só para perguntas de entrevista (não são fatos do candidato).
- **qwen2.5:7b / qwen3:8b** — timeout → **fora** para o fluxo interativo.
- **Validação** — **sempre determinística primeiro**. Um "modelo crítico" separado
  só entra se, e onde, a validação determinística comprovadamente não cobrir uma
  classe de erro (a decidir após medição). Preferência forte por não adicionar
  segundo modelo.

**Plano de teste de modelos (pós-redesenho):** rodar cada chamada curta isolada
com gemma3:4b medindo (a) tempo por chamada, (b) taxa de aprovação na validação
determinística, (c) truncamento. Escalar de modelo apenas por chamada específica
que reprovar, nunca o pipeline inteiro. Congelar a escolha só com métricas.

---

## 7. Limites e desempenho

| Parâmetro | Alvo proposto |
|---|---|
| Tokens de saída por chamada | extração ≤1024; requisitos ≤512; resumo ≤300; bullets ≤200/experiência; mensagem ≤250; perguntas ≤400 |
| Nº máximo de chamadas de IA | ≤ (2 fixas) + (1 por experiência, limitado a N experiências) — teto configurável (ex.: 6) |
| Reenvio do currículo inteiro | apenas na etapa 2 (extração); nunca depois |
| Tempo aceitável por etapa | ≤ ~45s |
| Tempo total aceitável | alvo < ~3 min; teto duro configurável |
| Timeout por chamada | por etapa (herda `OLLAMA_TIMEOUT`), sem depender de 600s |

Comportamento em falha:
- **Timeout de etapa:** 1 retry com saída menor; se falhar, etapa marcada como
  falha → pacote não concluído → `candidatura_assistida_erro`.
- **Resposta truncada** (JSON incompleto / seção cortada): detectada
  deterministicamente → retry menor → se persistir, erro estruturado.
- **Seção ausente / violação factual dura:** pacote rejeitado; `ValidationReport`
  com as violações; nunca marcar `concluida`.

---

## 8. Estratégia de validação

Verificações **automáticas e determinísticas** (etapa 12/13), comparando o pacote
com `CandidateFacts` congelado:

| Verificação | Como |
|---|---|
| Todas as experiências presentes | conjunto de `experiencia.id` do pacote ⊇ inventário; senão `experiencia_omitida` (só permitida com justificativa registrada) |
| Formação preservada | `formacao` do pacote == inventário |
| Links preservados | `set(links_pacote) ⊇ set(links_facts)`; senão `link_removido` (reanexa + violação) |
| Níveis idênticos | para cada competência citada, `nivel_pacote == nivel_facts`; elevação → `nivel_alterado` |
| Nenhuma tecnologia nova | toda tecnologia mencionada ∈ `tecnologias` (whitelist); senão `tecnologia_inexistente` |
| Nenhuma data alterada | toda data no pacote ∈ `datas`; senão `data_alterada` |
| Requisito não vira experiência | tecnologias só da vaga não aparecem como competência confirmada; senão `requisito_como_experiencia` |
| Currículo não truncado | seções obrigatórias presentes e não vazias |
| Mensagem / perguntas / recomendações presentes | não vazias |
| Fontes presentes | lista não vazia |
| Aprovação humana presente | `requer_aprovacao_humana==True` |

Testes:
- **Unitários:** parser de Markdown → `CandidateFacts`; normalização de níveis/datas;
  cada validador (níveis, tecnologias, links, datas, omissão) com casos positivos e
  negativos; conversão Gap; montagem determinística.
- **Integração:** pipeline completo com Ollama **mockado** por etapa (respostas
  fixas), incluindo: pacote válido; nível elevado → rejeição; tecnologia nova →
  rejeição; link omitido → reanexado + violação; experiência omitida → rejeição;
  truncamento → retry/erro; timeout → erro estruturado; `candidatura_assistida_erro`
  registrado.
- **QA real (manual, executado pelo usuário):** aprovado com
  `RESUME_MASTER.md` e `Curriculo_Matheus_Silva.pdf` para a vaga do Magalu. Nos
  dois formatos, a validação factual foi **OK** e o pacote terminou com
  `status=sucesso`; as lacunas permaneceram estruturadas e nenhum fato
  profissional foi inventado.

---

## 9. Migração da Sprint 5.2

**Reaproveitar (sem mudança):**
- `DocumentReader` (leitura pdf/docx/txt/md).
- `_contexto_mkb` / `_historico_recente` (MKB e Working Memory).
- `ResearchSpecialist` (vaga por link).
- `OllamaClient` (com `think:false`, `num_predict` por chamada, timeout).
- `JobHunterSpecialist` — a delegação para candidatura (gatilho por documento/
  "candidatura") permanece; passa a chamar o novo pipeline.
- Operational History — os eventos `candidatura_assistida_iniciada/concluida/erro`
  já existem e continuam válidos.
- Approval Gate — inalterado: **preparar** candidatura segue baixo risco;
  submissão (`submeter`/`submeta`/`candidatar`/`enviar`/`aplicar para`) segue alto
  risco. Sem conflito.

**Substituir:**
- O corpo de `AssistedApplication.preparar` (geração única + parsing por marcadores)
  → orquestração do novo pipeline por etapas.
- `build_application_prompt` monolítico → prompts pequenos e específicos.

**Remover:**
- Marcadores `=== SECAO ===` e o parser único de seções (substituídos por contratos
  de dados).
- `num_predict=2048` fixo para o pacote inteiro (agora por etapa).

**Riscos de regressão e mitigação:**
- A resposta ainda deve ter `resultado["tipo"]=="candidatura_assistida"` para o
  mapeamento de eventos do Core não quebrar → manter o contrato de saída do Core.
- A descoberta de vagas do `JobHunterSpecialist` não pode ser afetada → gatilho de
  delegação inalterado; testes de descoberta preservados.
- Chaves de `resultado` consumidas por testes/CLI mudam → atualizar CLI/renderização
  e testes conscientemente.

---

## 10. Responsabilidades por componente (arquivos previstos)

Novos:
- `core/candidate_facts.py` — `CandidateFacts` + extração (Markdown DET / IA-constrita) + normalização + validação de inventário.
- `core/job_requirements.py` — `JobRequirements` + extração de requisitos.
- `core/match_analysis.py` — `MatchAnalysis`, `Gap`, comparação/aderências/lacunas (DET).
- `core/resume_builder.py` — `AdaptedResume` (montagem DET + reescrita curta por bloco).
- `core/factual_validation.py` — validadores + `ValidationReport`.
- `core/application_pipeline.py` — orquestrador das 14 etapas + `ApplicationPackage`.

Alterados:
- `core/assisted_application.py` — vira camada fina que chama `application_pipeline`.
- `core/prompts.py` — remover `build_application_prompt`; adicionar prompts curtos.
- `core/jarvis_core.py` — fiação do novo pipeline.
- `core/cli.py` — renderização do pacote estruturado.
- `core/tests/test_core.py` — testes novos/atualizados.
- `core/README.md` — documentação do fluxo.

Inalterados: `document_reader.py`, `ollama.py`, `web_search.py`,
`operational_history.py`, `risk.py`, `working_memory.py`, `mkb_access.py`,
`memory.py`, `specialists.py` (exceto o ponto de delegação, se necessário).

---

## 11. Estratégia de IA (resumo)

- Fatos: **determinísticos** (parse) ou IA **constrita + verificada** (nunca livre).
- Redação: IA **curta e específica**, um bloco por chamada, sempre validada.
- Validação: **determinística** por padrão; modelo crítico só por exceção medida.
- Sem raciocínio (`think:false`); saída limitada por etapa; sem reenviar o CV inteiro.

---

## 12. Critérios de aceite da 5.3

- Suíte completa sem falhas (PDF pulado sem `pypdf`, verde com ele).
- Nenhuma tecnologia inventada; nenhum nível alterado; datas e links preservados;
  experiência administrativa e formação preservadas — **garantido por validação
  determinística**, não por confiança no modelo.
- Lacunas entregues como **dado estruturado** (`Gap`), além de texto.
- Currículo adaptado, mensagem, perguntas, recomendações, fontes e aviso de
  aprovação humana **sempre presentes** quando `status==sucesso`; caso contrário,
  erro estruturado + `candidatura_assistida_erro`.
- Nenhuma chamada única com o pacote inteiro; ≤ teto de chamadas; sem depender de
  timeout de 600s; tempo total dentro do alvo no QA real.
- Approval Gate, Operational History e MKB compatíveis e intactos.
- QA real (usuário) aprovado com `RESUME_MASTER.md` + vaga do Magalu (Markdown e PDF).

---

## 13. Riscos

| Risco | Mitigação |
|---|---|
| Parser de Markdown frágil a formatos variados | contrato claro do `RESUME_MASTER.md`; fallback IA-constrita + verificação |
| Extração IA em PDF/DOCX inventar | verificação determinística de cada campo contra a fonte; descartar não-verificável |
| Mais etapas = mais pontos de falha | validação + retry por etapa; falha vira erro estruturado, nunca pacote falso |
| Latência ainda alta | chamadas pequenas, sem CV inteiro, saída limitada, competências/experiências sem IA |
| Detecção de "tecnologia nova" com falso positivo | whitelist canônica + normalização (sinônimos) e lista de exceções da vaga |
| Mudança de contrato quebrar CLI/testes | migração consciente; manter `tipo` e eventos do Core |
| Escopo crescer (virar framework) | manter componentes pequenos e específicos; sem orquestrador genérico |

---

## 14. Plano incremental de implementação (proposto)

Fases pequenas, testáveis e reversíveis (implementar **somente após aprovação**):

- **Fase A — Inventário factual (DET):** `candidate_facts.py` + parser Markdown +
  normalização + validação de inventário + testes unitários. (Sem IA, sem pipeline.)
- **Fase B — Requisitos e match (DET):** `job_requirements.py` + `match_analysis.py`
  (`Gap`, aderências, lacunas) + testes.
- **Fase C — Validadores factuais (DET):** `factual_validation.py` + `ValidationReport`
  + testes de cada regra (níveis, tecnologias, links, datas, omissão, truncamento).
- **Fase D — Geração curta (IA):** prompts pequenos + `resume_builder.py` (montagem
  DET + reescrita por bloco) + mensagem/perguntas; integração com Ollama mockado.
- **Fase E — Orquestração:** `application_pipeline.py` unindo as fases, com limites,
  retries e mapeamento de erros; `assisted_application.py` vira camada fina.
- **Fase F — Fiação + CLI + doc:** `jarvis_core.py`, `cli.py`, `README.md`; testes
  de integração completos.
- **Fase G — QA real (usuário):** medição com `qwen`/`gemma`, currículo e vaga reais;
  ajuste de modelo por chamada conforme métricas.

Cada fase entrega valor verificável com testes verdes antes da seguinte.

---

## Observação de execução

O plano foi implementado incrementalmente nas Sprints 5.3, 5.3.1, 5.3.2 e
5.3.3. A Fase G foi executada manualmente no ambiente local do usuário e a Sprint
5 foi encerrada após a homologação dos currículos Markdown e PDF.
