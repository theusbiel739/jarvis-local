# JARVIS — Design Bible (UX Bridge)

**Decisões:** [DEC-065](DECISIONS.md), [DEC-066](DECISIONS.md) (arquitetura, CSP e regra
DOM/XSS), [DEC-067](DECISIONS.md) (anexos na Conversa), [DEC-068](DECISIONS.md) (perímetro web,
cabeçalhos e arquivos), [DEC-069](DECISIONS.md) (verdade da interface atual),
[DEC-070](DECISIONS.md) (Meu Dia), [DEC-071](DECISIONS.md) (Integrações e Sistema),
[DEC-072](DECISIONS.md) (Conversa, Estudos, Carreira e Memória) e [DEC-083](DECISIONS.md)
(Dashboard v2 Foundation) · **Estado:** G2 PASS em
06/10/2026 ([DEC-073](DECISIONS.md)) — UX Bridge em implementação; M1A PASS em 07/10/2026
(`main @ 914d89f`); M1B PASS em 09/10/2026 (`main @ 078e002`); M1C concluída — PASS em
11/10/2026 (`main @ c1871e0`); M1D (DEC-080) e DEC-082 encerradas, conforme o baseline declarado
pelo dono em 19/10/2026 (`main @ 96ecbeb`); próxima etapa: M2 — Dashboard v2 Foundation
(DEC-083) · Especificação de
telas e estados: [UX_BRIDGE_SPEC.md](UX_BRIDGE_SPEC.md) · Escopo: Dashboard v2 na G3 (só tema
escuro); os componentes de anexo (seção 5) valem também para a M1C no Dashboard atual.

## 1. Regra central

> A UI nunca apresenta como disponível uma capability que o runtime não possui ou não tem
> autoridade para executar.

Consequências diretas:
- toda ação visível aponta para uma linha da matriz capabilities × autoridade
  ([UX_BRIDGE_SPEC.md](UX_BRIDGE_SPEC.md), seção 3);
- o que é futuro aparece como "Em breve", sem ação, ou fica fora (spec, seção 4);
- nenhum número sem fonte: sem progresso, percentuais, sequências de dias ou contadores
  inventados;
- lacunas sempre visíveis: "Não configurado", "Autorização necessária", "Indisponível", parcial e
  truncado nunca são escondidos nem preenchidos.

Corolários (DEC-069) — a UI nunca apresenta:
- **decisão como execução** (aprovar registra uma decisão; não diz que algo externo ocorreu);
- **preparação como envio** (gerar ou revisar não é enviar, publicar, aplicar ou responder);
- **módulo ausente como falha temporária** (sem "tente novamente" quando repetir não resolve);
- **dado não consultado como estado real** (vazio, zero ou "nenhum" só com consulta de verdade);
- **capability futura como disponível**.

Quatro conceitos ficam sempre distintos na tela: **decisão** (o que o usuário registrou),
**execução** (o que o Jarvis fez), **capability** (o que o Runtime sabe fazer) e **estado** (o que
foi consultado).

## 2. Princípios

1. **Interface futurista, comportamento familiar:** a aparência pode ser nova; padrões de
   navegação, formulários e confirmação continuam os convencionais.
2. **Estado vem do runtime:** disponibilidade, contadores e estados derivam de contratos
   existentes (`/health`, `/status`, `/diagnostics`, respostas das ações), nunca de flags fixas no
   front.
3. **Nenhuma ação fora da autoridade:** sem "Enviar"/"Candidatar"; sem "Conectar" OAuth (a UI
   mostra o comando da CLI); sem parar/reiniciar pela web (aponta para o menu bar); sem toggle de
   agendamento.
4. **Local primeiro e visível:** uso de cloud (`@claude`) sempre sinalizado; o briefing mostra
   "sem cloud" quando `cloud_used=false`. Anexo é sempre local: com anexo presente, `@claude` não
   envia nada à cloud e a resposta diz que o arquivo permaneceu local (DEC-067).
5. **Privacidade de relance:** modo discreto ligado por padrão (seção 7); nada pessoal em URL,
   `localStorage` ou logs da UI.
6. **Nenhum recurso externo:** sem webfont, CDN, imagem ou script remoto; a UI funciona offline e
   não gera tráfego fora de `127.0.0.1`. No Dashboard v2 a CSP garante isso (seção 10).
7. **Texto honesto:** pt-BR direto; nenhuma promessa antropomórfica ("estou sempre ouvindo",
   "cuido de tudo").
8. **Toast é da página:** avisos efêmeros dentro da UI; nunca notificação do sistema operacional.
9. **Processamento sempre visível:** toda ação em curso mostra estado explícito (como o "Gerando
   briefing…" do dashboard atual). Evidência do Product Utility Gate (05/10/2026): a espera de
   ≈ 5–8 s do briefing não incomodou porque o processamento estava visível. Princípio, não
   threshold numérico.

## 3. Identidade visual

Dark, glass discreto, azul/violeta elétrico, amarelo só como detalhe de marca (nunca como estado),
identidade urbana/tecnológica original, sidebar recolhível, cards, Sistema separado, avatar
pessoal e Orb. Só tema escuro na G3; tema claro fora do escopo. Avatar: monograma com as iniciais
até haver decisão sobre imagem. Emojis não substituem ícones: todo ícone tem rótulo de texto ou
nome acessível.

## 4. Design tokens (`--jv-*`)

### 4.1 Cores

Contraste WCAG 2.x medido por script contra `bg`, `surface-1` e `surface-2`; a tabela traz o
pior caso. Texto exige 4,5:1; componentes de interface e gráficos, 3:1.

| Token | Valor | Uso | Contraste mínimo |
|---|---|---|---|
| `bg` | `#0A0D14` | fundo do app | — |
| `surface-1` | `#121826` | painéis, sidebar | — |
| `surface-2` | `#1A2133` | cartões, diálogos | — |
| `glass` | `surface-2` a 72% de opacidade + blur 16 px | só sobre o fundo escuro do app; fallback sólido `surface-2` | contraste calculado sobre o fallback |
| `text` | `#E8ECF5` | texto principal | 13,6:1 |
| `text-muted` | `#A3ADC2` | texto secundário | 7,1:1 |
| `text-faint` | `#8590A6` | só informação não essencial | 5,0:1 |
| `border` | `#2A3350` | divisórias decorativas | — |
| `border-control` | `#64719A` | borda de campos e controles | 3,3:1 |
| `accent` | `#5B9BFF` | texto/ícone de ação | 5,8:1 |
| `accent-strong` | `#2F6FEB` | fundo de botão primário (texto branco) | 4,6:1 (texto branco) |
| `violet` | `#A78BFA` | texto/ícone de destaque | 5,9:1 |
| `violet-strong` | `#7C4DFF` | fundo de destaque (texto branco) | 4,8:1 (texto branco) |
| `on-strong` | `#FFFFFF` | texto sobre `accent-strong` e `violet-strong` (errata da DEC-083) | 4,6:1 (sobre `accent-strong`) |
| `brand-yellow` | `#FFD84D` | detalhe de marca (Orb, avatar); nunca estado | 11,6:1 |
| `success` | `#3FB950` | ok | 6,3:1 |
| `warning` | `#FFA657` | degradado, atenção | 8,3:1 |
| `danger` | `#FF7B72` | erro | 6,4:1 |
| `info` | `#58A6FF` | informação | 6,3:1 |
| `focus` | `#79C0FF` | anel de foco (2 px, offset 2 px) | 8,3:1 |
| `orb-offline` | `#6E7891` | Orb offline (só gráfico) | 3,6:1 |

`warning` (laranja) e `brand-yellow` ficam separados de propósito: amarelo nunca indica estado.

### 4.2 Tipografia

Fonte do sistema (`-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial,
sans-serif`), sem webfont; mono do sistema (`ui-monospace, Menlo, monospace`) para IDs e códigos.
Escala: 12 / 13 / 14 / 16 / 20 / 24 / 32 px; corpo 14–16 px com altura de linha 1,5; títulos com
peso 600.

### 4.3 Espaço, forma, movimento e camadas

| Grupo | Valores |
|---|---|
| Espaçamento (base 4) | 4 · 8 · 12 · 16 · 24 · 32 · 48 px |
| Raio | 6 · 10 · 16 px · pílula |
| Duração | 120 ms (feedback) · 200 ms (transição) · 320 ms (painel) · pulso do Orb 1.600 ms |
| Easing | `cubic-bezier(.2, .8, .2, 1)` |
| Breakpoints | 480 · 768 · 1024 · 1280 px — sidebar vira só ícones abaixo de 1024 e gaveta abaixo de 768; na primeira versão do v2, abaixo de 1024 a navegação é uma barra horizontal (errata da DEC-083) |
| Camadas | base · sticky · overlay · dialog · toast |

## 5. Componentes base

| Componente | Regra |
|---|---|
| AppShell | sidebar recolhível + barra superior + área principal; landmarks `nav`, `header`, `main`; skip link; sidebar completa a partir de 1024 px, só ícones (com nome acessível) entre 768 e 1024 px e gaveta abaixo de 768 px — nesta versão, abaixo de 1024 px a navegação é uma barra horizontal sem esconder nenhum item, e ícones e gaveta ficam para depois (errata da DEC-083); gaveta com botão de fechar sempre visível, foco preso, Esc fecha e foco devolvido ao gatilho; nenhum painel esconde a própria navegação ou saída; sem rolagem horizontal em 320 px (DEC-083) |
| Sidebar | só itens com tela própria (DEC-083): na M2, Hoje · Conversas · Sistema, com o link permanente "Dashboard atual" (`/legacy`) no rodapé; Estudos, Carreira e Memória entram quando tiverem tela (M5); "Voz" e "Casa" fora da M2, nem como "Em breve" (ajusta a DEC-065); `aria-current` no item ativo |
| TopBar | Orb com texto; avatar só na M6 (DEC-083); contador de aprovações só a partir da M5, contando só `decidable=true` com `conversation_id` válido e navegação exata (DEC-070, DEC-071) |
| Orb | estados e precedência da spec (seção 8); estático, exceto pulso em `processando`; sem forma de onda, anel de escuta ou qualquer estado de voz; a partir da M4, clicável → Sistema › Saúde, com a mesma função de estado da Saúde; estado histórico nunca o altera (DEC-071) |
| IntegrationCard | nome de produto, estado no vocabulário da seção 6 e um qualificador com horário ("Último uso OK no briefing das HH:MM" ou "Último estado conhecido no briefing das HH:MM"); escopo em texto fiel; ajuda "Como reconectar/desconectar (método atual)" só como texto, nunca como ação; nunca token, segredo, caminho, e-mail ou lat/lon (DEC-071) |
| ApprovalRow (Sistema) | só leitura: pendente e decidível · pendente obsoleta/órfã · aprovada · recusada · expirada; sem Aprovar, Recusar ou Abrir conversa na M4 (DEC-071); a partir da M5, "Abrir conversa" só para `decidable=true` com `conversation_id` válido, levando a `#/conversa/<id>` — a decisão continua só no ApprovalCard (DEC-072) |
| ConversationList | nova conversa; as 100 mais recentes com título e modo; selecionada; excluir com o texto fiel aos efeitos; rodapé "Mostrando as 100 conversas mais recentes."; sem renomear, busca, favoritas, tags, pastas ou paginação (DEC-072) |
| ConversationHeader | título e seletor de modo da conversa (Automático, Pesquisa, Estudos, Vagas & Carreira); conversas antigas em Documentos ou Geral mostram o modo persistido com a explicação, sem permitir escolhê-lo de novo (DEC-072) |
| TurnDetails | detalhes do turno sob demanda (`/executions/{request_id}`): "Fontes (N)" fechado por padrão (título, domínio, link) e vagas reais com links; links só http/https validados, `rel="noopener noreferrer"`, texto por `textContent` (DEC-072) |
| ClaudeOneShot (Estudos) | "Tentar usar Claude nesta pergunta"; só no modo Estudos; vale para a próxima mensagem e volta a OFF depois do envio; desabilitado (com o motivo) quando Claude está Desligado, Não configurado, com cota esgotada ou há anexo; ajuda fixa sobre opt-in e resposta local (DEC-072) |
| StatusPill | só vocabulário da seção 6; sempre texto + cor |
| SectionCard | cartão de seção do briefing: rótulo, estado, origem, horário, itens, parcial/truncado; antes de gerar, só horário e estado da última execução, sem itens (DEC-070) |
| StateBlock | os cinco estados da spec (seção 9) |
| GlobalBanner (Meu Dia) | só offline ou persistência indisponível; texto fixo e ação possível ("inicie pelo menu bar"); nunca para falha histórica (DEC-070) |
| ActionItem (Meu Dia) | só ação humana com caminho resolvível — na M3, "Autorização necessária" do último briefing, com o horário dele e o disclosure "Como reconectar (método atual)" (a partir da M4, leva a Integrações); nunca aprovação até a M5, nunca erro técnico (DEC-070, DEC-071) |
| ContinueCard (Hoje) | card "Continuar" com a conversa mais recente com mensagens (`titulo` não vazio; vazias ignoradas — DEC-083); na M2.5, sem título nem preview: só "Conversa mais recente com mensagens" e o horário da atualização (errata da DEC-083); até a navegação exata da M5, CTA sempre "Abrir conversas no Dashboard atual" (`/legacy`) com a ajuda "Escolha esta conversa na lista do Dashboard atual."; nunca "Continuar no Dashboard atual" nem promessa de abrir a conversa automaticamente; plano de estudo só se for da mesma conversa ("Plano de estudo · etapa n de m"); nunca candidatura, task ou execução (DEC-070) |
| BrainStatus (Hoje) | bloco Cérebros, só no v2 (DEC-083): Local, OpenAI e Claude com o vocabulário da seção 6; lê só `enabled`, `estado`, `used_today`, `daily_limit` e `config_blocked_reason`; nunca provider, transporte, perfil, caminho ou origem da configuração; sem ação |
| ApprovalCard | Aprovar/Recusar com confirmação; desabilita após decidir; estado final só pela resposta do Core ("Decisão registrada.", "Recusa registrada.", "Nada foi executado…", "Não havia aprovação pendente nesta conversa."); nunca verde de "feito"; listas de aprovação fora da conversa são só leitura até a M4 (DEC-069) |
| ComingSoonItem | esmaecido, `aria-disabled="true"`, sem clique, uma linha com a dependência ("Depende da Sprint 3"); Job Scout e Career Navigator não usam este componente na M5 — ficam fora (DEC-072) |
| DataTable | cabeçalhos reais (`th`), rolagem própria em telas estreitas |
| Dialog | foco preso, Esc fecha, foco volta ao gatilho |
| Toast | efêmero, dentro da página, `role="status"` (ou `alert` para erro) |
| AttachButton | 📎 com nome acessível "Anexar arquivo"; abre o seletor limitado aos formatos da v1 (PDF, DOCX, TXT, MD, CSV, XLSX); só existe a partir da M1C |
| AttachmentChip | nome do arquivo sempre por `textContent`, tipo e tamanho; estado com texto — Enviando… · Pronto · Erro (mensagem fixa do contrato, `role="alert"`); mudança de estado anunciada com `aria-live="polite"`; ✕ com nome acessível "Remover <arquivo>", antes e depois do envio; o chip pertence à prateleira da conversa: envio bem-sucedido limpa a seleção e não remove o chip, e o attachment pode ser selecionado de novo; a v1 não cria chip por mensagem no histórico (DEC-079); sem preview, miniatura ou download |

AttachButton e AttachmentChip nascem na M1C, no Dashboard atual, e migram para o v2 na M5 com as
mesmas regras (DEC-067).

## 6. Texto e vocabulário

- Idioma pt-BR; frases curtas; mensagens de estado fixas, vindas do contrato (nunca texto de
  exceção, traceback ou caminho).
- Estado de integração: **Configurado**, **Não configurado**, **Autorização necessária**,
  **Indisponível** e **Desligado** (só com enable/opt-in explícito em OFF: Claude, notícias) —
  spec, seção 7; DEC-071. Qualificadores: **Último uso OK no briefing das HH:MM** (execução desta
  instância) e **Último estado conhecido no briefing das HH:MM** (histórico depois de reinício).
  Nunca "Conectado", "Online" ou "Sincronizado" sem evidência correspondente.
- Sistema (DEC-071): **Para reiniciar: menu bar → Reiniciar Jarvis**; **Modelo local — não
  verificado pela interface**; tasks como **Execuções internas do Jarvis** (nunca "Minhas
  tarefas"); capacidades como "<produto> — disponível" ou **Não conectado**; histórico como
  **Última falha técnica registrada: <tipo redigido> · <horário>**, só em Avançado.
- Conversa, Estudos, Carreira e Memória (DEC-072): **Esta conversa não existe mais.**;
  **Mostrando as 100 conversas mais recentes.**; **Documentos agora faz parte de Estudos.**;
  **Tentar usar Claude nesta pergunta** com a ajuda **Claude é opcional e nunca é usado
  automaticamente. Se a pergunta não atender aos critérios de privacidade ou disponibilidade, o
  Jarvis responderá localmente.**; `@claude` fora de Estudos: **Claude só pode ser solicitado no
  modo Estudos. Esta mensagem seguirá o modo atual sem Claude.**; **Criar candidatura no
  Dashboard atual**; **Fontes e Grafo no Dashboard atual**; **A base MKB é uma fonte de
  conhecimento separada e ainda não está integrada a esta interface.**; exclusão: **Excluir esta
  conversa? As mensagens e os anexos dela são removidos. Planos de estudo criados nela e o
  histórico técnico de execuções continuam.** Nunca "Renomear", "Apagado para sempre",
  "Esquecido em todos os lugares" ou "Enviar candidatura".
- Estado do Orb: **Local ativo**, **Processando**, **Degradado**, **Offline**, **Erro**.
- "Automático" sempre qualificado como modo de roteamento da conversa: **"✨ Automático (escolhe
  pela mensagem)"**, com a ajuda "Automático só decide como responder cada mensagem. O Jarvis não
  age sozinho, não agenda nada e não usa a nuvem por conta própria." (DEC-069).
- Modo Documentos: **"📚 Documentos (leitura local)"**, com a ajuda "Trabalha com documentos das
  pastas autorizadas do Jarvis e com os anexos desta conversa." (DEC-079).
- Estado de anexo: **Enviando**, **Pronto**, **Erro**. Modo sem suporte a anexo na v1 (Pesquisa,
  Vagas & Carreira, Geral) recebe mensagem explícita, nunca troca silenciosa de modo.
- Aprovação (DEC-069), sempre conforme a resposta do Core: **✅ Decisão registrada.** + **Nada foi
  executado: o Jarvis não executa ações externas nesta versão.**; **⛔ Recusa registrada.** +
  **Nada foi executado.**; **Não havia aprovação pendente nesta conversa.**; pendência de ação
  externa: **Esta ação não é executada pelo Jarvis nesta versão. Aprovar apenas registra sua
  decisão. Você aprova? (sim/não)** (mutação do Developer fora); listas só leitura dizem **Decida
  no card da conversa de origem.**
- Módulo ausente: **Ainda não sei fazer isso: este módulo não está disponível nesta versão.**
  Erro temporário é outra mensagem; "tente novamente" só quando repetir pode resolver.
- Rascunho de candidatura: **⚠ RASCUNHO — revise antes de usar. O Jarvis não envia candidaturas: o
  envio é feito por você fora do Jarvis.**
- Fontes: **Fontes alimentam o Grafo. O chat ainda não usa Fontes diretamente nas respostas.**
- Meu Dia (DEC-070): **Nenhuma ação pendente.**; **Não foi possível verificar agora.**; **O
  briefing de hoje ainda não foi gerado.**; **Gerando briefing…**; **Nada para continuar ainda.**;
  CTA para o legado sempre com **Dashboard atual** (ex.: **Abrir conversas no Dashboard atual** —
  DEC-083);
  **Como reconectar (método atual)**. "Aqui está seu dia" só com briefing real; nenhum contador de
  "coisas pendentes", "falhas recentes", "e-mails importantes", "tarefas urgentes" ou aprovações.
- Dashboard v2 (DEC-083): a Home se chama **Hoje**; na M2, **O briefing e as conversas continuam no
  Dashboard atual.**, **As conversas continuam no Dashboard atual.**, **Abrir Dashboard atual**,
  **Operações no Dashboard atual** e **Para reiniciar: menu bar → Reiniciar Jarvis**; Continuar
  (M2.5): **Conversa mais recente com mensagens**, **Atualizada hoje/ontem/em DD/MM às HH:MM**,
  **Abrir conversas no Dashboard atual** e **Escolha esta conversa na lista do Dashboard atual.**;
  Orb também
  com **Verificando estado…** antes da primeira resposta; faixa **Jarvis offline — inicie pelo menu
  bar**. Cérebros (só no v2): **Modelo local — não verificado pela interface**; OpenAI
  **Desligado**, **Habilitado · nenhum bloqueio registrado**, **Habilitado**, **Último bloqueio:
  login necessário | limite atingido | alta demanda | indisponível | não respondeu a tempo**,
  **Limite diário do Jarvis atingido** e **N de M hoje (limite do Jarvis)**; Claude com o
  vocabulário de integração acima. Nunca "disponível agora", "online", "conectado" ou "cota
  OpenAI"; os textos da página atual não mudam.

**Rótulos proibidos como funcionais na G3:** "Enviar candidatura", "Envio bloqueado",
"Candidatar", "Candidatura automática", "Ouvindo", "Falando", "Transcrevendo", "Ei, Jarvis"/wake
word, "Sempre com você", "Sempre ativo", "Conectado"/"Autorizado" para integrações, "Agendar
briefing"/"Briefing agendado", notificações proativas, "Projetos", qualquer percentual de progresso
sem fonte; "Aprovado"/"Concluído"/verde de "feito" para uma decisão sem execução; "antes de
qualquer envio" ou texto equivalente que sugira envio pelo Jarvis; "E-mails relevantes" sem
ranking de relevância (usar "E-mails recentes");
para anexos na v1, "Salvar na MKB"/"Salvar na memória" (memória a partir de anexo só com ação
explícita e decisão própria futura, nunca como consequência do upload), "Adicionar às Fontes",
qualquer ação que envie o anexo à cloud e leitura de imagem/OCR.

## 7. Privacidade na interface — modo discreto

- **Ligado por padrão.** Oculta de relance remetente e assunto de e-mail e os detalhes de agenda
  (título, local, descrição); o horário do compromisso continua visível. No Meu Dia (DEC-070),
  oculta também os títulos pessoais de pendências, o título da conversa e o tema do plano de
  estudo. Clima e notícias não são ocultados.
- Revelar é ação explícita por cartão ou seção e temporária: não persiste e volta a ocultar ao
  recarregar.
- A preferência ligado/desligado fica só no navegador (`localStorage`), como valor booleano, sem
  nenhum conteúdo pessoal. Leitura e escrita protegidas: se o armazenamento falhar ou estiver
  vazio, vale **ligado**.
- Fora o modo discreto, `localStorage` guarda só preferências de tela (ex.: sidebar recolhida).
  Nada de conteúdo do briefing, mensagens, prompts ou dados de integração em URL, armazenamento do
  navegador ou logs da UI.
- **Anexos (DEC-067):** nome, conteúdo e caminho nunca vão para `localStorage`, URL ou logs da UI;
  os anexos pendentes de uma conversa são recuperados do servidor depois de um reload; a UI nunca
  recebe caminho absoluto.
- **Integrações e Sistema (DEC-071):** nunca exibir refresh/access token, client secret, caminho
  do arquivo de credencial, conta/e-mail, lat/lon ou nome físico do banco na área principal; nomes
  técnicos de variáveis ou segredos, se úteis, só em Avançado. Privacidade só com afirmações
  comprováveis ("Provedor cloud pago: nenhum configurado", "Orçamento cloud: desligado", "Claude:
  <estado real>", "Agenda e Gmail: somente leitura", "Histórico operacional: armazenado
  localmente"); nunca "100% privado" ou "nada sai do seu Mac".

## 8. Acessibilidade e reduced-motion

Alvo: WCAG 2.2 AA.
- Teclado completo, ordem lógica, skip link para o conteúdo principal.
- Landmarks; `aria-current` na navegação; `aria-expanded` na sidebar e em seções recolhíveis.
- Foco sempre visível com o token `focus`; diálogos com foco preso e Esc.
- Alvos de clique ≥ 24 × 24 px.
- Zoom de 200% e largura de 320 px sem rolagem horizontal da página.
- Nada comunicado só por cor ou emoji; Orb e StatusPill sempre com texto.
- `aria-live="polite"` para status; `role="alert"` só para erro.
- Itens "Em breve" com `aria-disabled` e explicação textual.
- **`prefers-reduced-motion: reduce`:** sem pulso do Orb, sem transições, sem blur animado; trocas
  de estado instantâneas.
- Glass com fallback sólido; o contraste nunca depende do que está atrás.

## 9. Verificação na G3

- Script de contraste sobre os tokens desta seção 4 (texto ≥ 4,5:1; controles e gráficos ≥ 3:1).
- Testes estruturais do HTML: todo botão com nome acessível, landmarks presentes, media query de
  reduced-motion, todo ComingSoonItem com `aria-disabled`, nenhum rótulo proibido funcional,
  nenhum recurso externo.
- Passeio só com teclado e com VoiceOver no Jarvis.app reconstruído; zoom 200% e 320 px.
- Privacidade: inspeção de URL e `localStorage` sem conteúdo pessoal; modo discreto ligado numa
  primeira abertura.
- Segurança da página (seção 10): cabeçalhos presentes nas duas páginas; nenhum `<script>` sem
  `src`, handler inline (`on*=`) ou atributo `style=` nos assets do v2; nenhum `insertAdjacentHTML`,
  `outerHTML`, `document.write`, `eval` ou `new Function`; cada uso restante de `innerHTML` listado
  numa allowlist revisada de markup estática; console sem violação de CSP no QA real.
- Lógica pura do `orb.js`: teste via JavaScriptCore/JXA só suplementar, macOS-only e pulado se
  indisponível; nunca requisito da suíte oficial, do build, do G3 ou de CI futura.

## 10. Segurança da página: CSP e DOM

Arquitetura e servidor de assets: [UX_BRIDGE_SPEC.md](UX_BRIDGE_SPEC.md), seção 10.1 (DEC-066).
O perímetro web local (`Host`, `Origin`, métodos e `Content-Type`) e a fronteira de arquivos são
contrato da M1A — Local Web + File Boundary Security — na [DEC-068](DECISIONS.md). Para a página,
valem: a página só chama a própria origem (o Dashboard); o Runtime nunca é chamado pelo navegador;
CORS nunca é habilitado; anexos são referenciados por id, nunca por caminho absoluto.

### 10.1 CSP

- **Dashboard v2:** CSP estrita, incluindo `frame-ancestors 'none'`. Política inicial (ajuste só
  com decisão registrada):

  ```
  default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self';
  base-uri 'none'; form-action 'self'; frame-ancestors 'none'
  ```

- **`/legacy`, durante a coexistência (e a página atual em `/` até a M2):**
  `Content-Security-Policy: frame-ancestors 'none'`, sem `script-src` incompatível com os handlers
  inline legados.
- **Nas duas:** `X-Frame-Options: DENY` (no v2, junto da CSP — DEC-068),
  `X-Content-Type-Options: nosniff`, `Cache-Control: no-store` e `Referrer-Policy: no-referrer`
  (links externos não vazam o endereço local).
- **Respostas JSON:** `X-Content-Type-Options: nosniff` e `Cache-Control: no-store`; nenhum
  cabeçalho `Access-Control-*`.
- **Consequências para o código do v2:** sem `<script>` inline, sem handler inline (`onclick=` e
  afins) e sem atributo `style=` em markup; eventos por `addEventListener`; estilo por classe
  (ajuste pontual via `element.style` em JS é permitido).

### 10.2 Regra DOM/XSS

- Dados dinâmicos vindos de Gmail, Calendar, chat, memória, uploads ou qualquer fonte externa
  entram preferencialmente por `textContent`, `createElement` e atributos explicitamente seguros.
- `innerHTML` **não recebe** conteúdo dinâmico externo ou pessoal, nem por concatenação manual com
  escape. Se `innerHTML` permanecer, fica limitado a markup estática e confiável, escrita no
  próprio código.
- Atributos explicitamente seguros: `class`, `aria-*`, `data-*` e `role` com valores do próprio
  código; `href` conforme as regras de links abaixo; nenhum `src` vindo de dado externo.
- Meta: minimizar ou eliminar `innerHTML` dinâmico no Dashboard v2.

**Links (`href`):**
- **Links internos controlados pela aplicação:** rotas por hash (`#/...`) e caminhos same-origin
  explicitamente permitidos (por exemplo, `/legacy`).
- **URLs externas ou derivadas de dados:** somente `http:` ou `https:`, com validação por parser
  (não por comparação de texto); `rel="noopener noreferrer"` quando abrirem nova aba.
- **Proibidos:** `javascript:`, `data:`, `blob:` e qualquer esquema fora da allowlist.
