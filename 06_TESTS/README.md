# 06_TESTS

Área destinada à validação do Jarvis Local.

## Conteúdo previsto

- testes de contratos;
- avaliações de prompts;
- testes de módulos;
- cenários de aprovação humana;
- validações de privacidade e segurança;
- fixtures sintéticas ou anonimizadas;
- critérios de aceitação;
- registros de resultados reproduzíveis.

## Princípios de teste

- Validar saídas estruturadas e comportamento, não apenas execução sem erro.
- Separar testes locais de integrações externas.
- Verificar ausência de invenções e vazamento de dados.
- Incluir cenários de falha, ausência de contexto e recusa humana.
- Não usar dados pessoais reais quando uma fixture sintética for suficiente.
- Não transformar resultados de teste em fatos oficiais da MKB.

## Execução da suíte (offline x live) — Pré-Sprint 12

A suíte oficial vive em `core/tests/test_core.py` (unittest). O runner
`core/tests/suite.py` separa a execução por dependência, SEM alterar testes ou produção:

| Bucket | O que roda | Internet? | Comando |
|---|---|---|---|
| `unit` | offline/determinístico puro (feedback rápido) | não | `python3 -m core.tests.suite unit` |
| `integracao` | offline/determinístico com servidor HTTP local ou subprocesso | não | `python3 -m core.tests.suite integracao` |
| `offline`/`all` | `unit` + `integracao` = **suíte offline completa** (default) | não | `python3 -m core.tests.suite` |
| `live` | integração EXTERNA real (rede/serviço) — hoje vazio | sim | `JARVIS_LIVE_TESTS=1 python3 -m core.tests.suite live` |

Evidência (2026-09-01): a suíte inteira é offline e determinística — todas as dependências
externas (WebSearcher/OllamaClient) já são stubadas/mockadas. Medição: `unit` 1260 testes OK,
`integracao` 304 testes OK, total 1564 testes, 0 falhas/0 erros, sem internet. Não há teste
`live` hoje; o bucket existe para quarentenar futuros testes de rede real.

Baseline Sprint 0 (2026-09-30, `c2416c7`, Python 3.9.6): suíte offline completa 248 classes,
2036 testes, OK (2 skipped), ≈ 191 s. Detalhe por área na DEC-043.

Como marcar um teste como live (futuro): adicionar `live_externo = True` como atributo da
classe de teste. Ele passa a rodar só com `JARVIS_LIVE_TESTS=1`, preservando o caminho real
de produção (stub apenas da dependência externa, como já feito no Job Hunter).

Os testes de build/empacotamento (py2app/bundle/macOS, ex.: `TestSprint96App`,
`TestSprint1*`) rodam headless com fakes, mas só validam o artefato real no Mac.
