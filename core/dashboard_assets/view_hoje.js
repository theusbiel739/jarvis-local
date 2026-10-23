// Tela Hoje (`#/hoje`) — a entrada do Jarvis (M2.5): Continuar e Cérebros, só com dados que os
// contratos atuais já entregam (`/conversations`, `/diagnostics`, `/health`). Product Slice 01:
// "Do iPhone" (propostas das anotações da lista Jarvis do Lembretes, confirmadas aqui) e
// "Próximos" (só o que já foi confirmado), pelo `/capturas/run`. Product Slice 02: "Para hoje",
// dentro do Próximos, calculado aqui a partir dele e da hora atual (sem modelo, sem rota). Sem polling próprio: carrega ao
// montar, ao voltar à página (foco/visível) e quando o Jarvis volta de offline.
// As funções puras (exportadas) não tocam no DOM.

import { derivarEstado } from "./orb.js";

export const TITULO = "Hoje";

export const TEXTO = Object.freeze({
  carregandoConversas: "Carregando conversas…",
  semConversa: "Nada para continuar ainda.",
  erroConversas: "Não foi possível carregar as conversas agora.",
  verificandoCerebros: "Verificando…",
  erroCerebros: "Não foi possível verificar agora.",
  offline: "Indisponível enquanto o Jarvis estiver offline.",
  offlineComDados: "Jarvis offline: estes dados são do último carregamento.",
  local: "Modelo local — não verificado pela interface",
  desligado: "Desligado",
  naoConfigurado: "Não configurado",
  lendoCapturas: "Lendo a lista Jarvis do Lembretes… anotações novas podem levar alguns segundos.",
  semCapturas: "Nenhuma anotação nova do iPhone.",
  aguardando: "Há mais anotações novas: elas aparecem na próxima leitura.",
  listaNaoEncontrada: "Lista “Jarvis” não encontrada no Lembretes (iCloud).",
  listaAmbigua: "Há mais de uma lista “Jarvis” no Lembretes (iCloud); deixe só uma.",
  semPermissao: "O Jarvis precisa de permissão para ler o Lembretes: Ajustes do Sistema › Privacidade e Segurança › Automação.",
  erroCapturas: "Não foi possível ler as anotações do iPhone agora.",
  capturasDesligadas: "A captura do iPhone está desligada neste Jarvis.",
  capturasOcupadas: "Já existe uma leitura em andamento. Tente de novo em instantes.",
  falhou: "Não consegui interpretar esta anotação agora.",
  semItens: "Não encontrei compromisso nem tarefa nesta anotação.",
  descartar: "Para descartar, apague a anotação no Lembretes.",
  horaAmbigua: "Horário ambíguo: escolha antes de confirmar.",
  horaInsegura: "Não consegui determinar o horário com segurança.",
  dataInsegura: "Não consegui determinar a data com segurança.",
  horario: "Horário",
  escolherData: "Escolher data",
  hoje: "Hoje",
  amanha: "Amanhã",
  meiaNoite: "Meia-noite",
  meioDia: "Meio-dia",
  antesDe: "Antes de",
  depoisDe: "Depois de",
  para: "Para",
  antes: "Antes",
  depois: "Depois",
  prazoAnotado: "Prazo anotado",
  semHorario: "sem horário",
  horarioPendente: "horário a escolher",
  dataPendente: "data a informar",
  confirmar: "Confirmar",
  confirmando: "Confirmando…",
  erroConfirmar: "Não foi possível confirmar agora.",
  preparacao: "Preparação",
  tarefa: "Tarefa",
  nadaUrgente: "Nada urgente para hoje.",
  ate: "Até",
  venceHoje: "Vence hoje",
  venceAmanha: "Vence amanhã",
  venceAmanhaDepoisDaHora: "vence amanhã",
  carregandoProximos: "Carregando…",
  semProximos: "Nada confirmado ainda.",
  erroProximos: "Não foi possível carregar os próximos agora.",
});

// ---- Funções puras ------------------------------------------------------------------------

// A conversa mais recente COM mensagens; as vazias são ignoradas (DEC-083). A lista já vem do
// Runtime da mais recente para a mais antiga. Nesta etapa o card não mostra título nem conteúdo
// (DEC-070, modo discreto): só que ela existe e quando foi atualizada.
export function escolherContinuar(conversas) {
  if (!Array.isArray(conversas)) return null;
  for (const c of conversas) {
    if (c && c.temMensagens === true) return { atualizadoEm: c.atualizadoEm || null };
  }
  return null;
}

// "Atualizada hoje às 08:31" · "Atualizada ontem às 19:36" · "Atualizada em 17/10 às 19:36".
// Data ilegível → "" (não se inventa horário).
export function quandoAtualizada(iso, agora) {
  const data = typeof iso === "string" ? new Date(iso) : null;
  if (!data || Number.isNaN(data.getTime()) || !(agora instanceof Date)) return "";
  const p = (n) => String(n).padStart(2, "0");
  const hora = p(data.getHours()) + ":" + p(data.getMinutes());
  const dia = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
  const dias = Math.round((dia(agora) - dia(data)) / 86400000);
  if (dias === 0) return "Atualizada hoje às " + hora;
  if (dias === 1) return "Atualizada ontem às " + hora;
  return "Atualizada em " + p(data.getDate()) + "/" + p(data.getMonth() + 1) + " às " + hora;
}

const BLOQUEIO_OPENAI = Object.freeze({
  auth_required: "login necessário", usage_exhausted: "limite atingido",
  rate_limited: "alta demanda", unavailable: "indisponível", timeout: "não respondeu a tempo",
});

const hoje = (c) => c.usadas + " de " + c.limite + " hoje (limite do Jarvis)";
const comContagem = (c) => c.usadas !== null && c.limite !== null;
const esgotado = (c) => comContagem(c) && c.usadas >= c.limite;

// Linhas do card Cérebros (DEC-083, seção 7). `online`: o `/health` provou o Jarvis ativo.
// null = não exibir (dado ausente ou não determinável). Nada aqui afirma disponibilidade: o
// Runtime não verifica o modelo local, e o estado da nuvem é o do último bloqueio, não uma prova
// de agora.
export function linhasCerebros(diagnostico, online) {
  const d = diagnostico || {};
  return {
    local: online === true ? TEXTO.local : null,
    openai: textoOpenAI(d.openai),
    claude: textoClaude(d.claude),
  };
}

function textoOpenAI(o) {
  if (!o) return null;
  if (!o.habilitado) return TEXTO.desligado;
  if (esgotado(o)) return "Limite diário do Jarvis atingido (" + o.usadas + " de " + o.limite + " hoje)";
  let texto = "Habilitado";
  if (o.estado === "available") texto += " · nenhum bloqueio registrado";
  else if (Object.prototype.hasOwnProperty.call(BLOQUEIO_OPENAI, o.estado)) {
    texto += " · último bloqueio: " + BLOQUEIO_OPENAI[o.estado];
  }
  return comContagem(o) ? texto + " · " + hoje(o) : texto;
}

// Vocabulário da DEC-071: Desligado (`flag_off`), Não configurado, Configurado e Indisponível
// (limite diário esgotado). Desligado sem motivo conhecido não é determinável: não aparece.
function textoClaude(c) {
  if (!c) return null;
  if (c.habilitado) {
    if (esgotado(c)) return "Indisponível — limite diário do Jarvis atingido (" + c.usadas + " de " + c.limite + " hoje)";
    return comContagem(c) ? "Configurado · " + hoje(c) : "Configurado";
  }
  if (c.bloqueio === "flag_off") return TEXTO.desligado;
  if (c.bloqueio) return TEXTO.naoConfigurado;
  return null;
}

// "Segunda-feira, 19 de outubro"
export function dataPorExtenso(data) {
  const texto = new Intl.DateTimeFormat("pt-BR", { weekday: "long", day: "numeric", month: "long" })
    .format(data);
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

// ---- Captura do iPhone (Product Slice 01) ---------------------------------------------------
// A data e a hora vêm resolvidas do Runtime (o modelo nunca decide); aqui só se formata e se
// confere o que a pessoa ainda precisa escolher antes de confirmar.

const DIAS = ["Domingo", "Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado"];
const HORA = /^(?:[01]\d|2[0-3]):[0-5]\d$/;
const pedeData = (c) => c.dataStatus === "nao_suportada" || c.dataStatus === "ausente";
const pedeDataTarefa = (t) => t.compromisso === null && t.dataStatus !== "definida";
const p2 = (n) => String(n).padStart(2, "0");

// "2026-10-23" → "Sexta, 23/10". Data inválida → "".
export function formatarDia(iso) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(typeof iso === "string" ? iso : "");
  if (!m) return "";
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  if (d.getMonth() !== Number(m[2]) - 1 || d.getDate() !== Number(m[3])) return "";
  return DIAS[d.getDay()] + ", " + m[3] + "/" + m[2];
}

// Data e horário FINAIS de um compromisso da proposta, com a escolha feita até agora.
export function quandoTexto(c, escolha) {
  const e = escolha || {};
  const dia = pedeData(c) ? (formatarDia(e.data) || TEXTO.dataPendente) : formatarDia(c.data);
  let hora = c.hora;
  if (c.horaStatus === "ausente") hora = TEXTO.semHorario;
  else if (c.horaStatus !== "definida") hora = HORA.test(e.hora || "") && (c.horaStatus !== "ambigua"
    || c.opcoesHora.includes(e.hora)) ? e.hora : TEXTO.horarioPendente;
  return dia + " · " + hora;
}

// A relação como rótulo, sem montar frase: "Antes de: Prova", "Depois de: Prova", "Para: Prova".
// Tarefa solta não tem relação (null).
export function relacaoTarefa(t, compromissos) {
  const c = t.compromisso !== null && compromissos ? compromissos[t.compromisso] : null;
  if (!c) return null;
  const rotulo = t.relacao === "antes" ? TEXTO.antesDe : t.relacao === "depois" ? TEXTO.depoisDe : TEXTO.para;
  return rotulo + ": " + c.nome;
}

// Data FINAL de uma tarefa solta: a resolvida pelo Runtime ou a escolhida pela pessoa.
export function diaTarefa(t, escolha) {
  if (t.dataStatus === "definida") return formatarDia(t.data);
  return formatarDia((escolha || {}).data) || TEXTO.dataPendente;
}

// Opções de hora ambígua: "12" vira Meia-noite / Meio-dia; as demais, o próprio horário.
export function rotuloHora(hora) {
  return hora === "00:00" ? TEXTO.meiaNoite : hora === "12:00" ? TEXTO.meioDia : hora;
}

// AAAA-MM-DD local de `base` + `somar` dias (atalhos Hoje/Amanhã).
export function diaIso(base, somar) {
  const d = new Date(base.getFullYear(), base.getMonth(), base.getDate() + somar);
  return d.getFullYear() + "-" + p2(d.getMonth() + 1) + "-" + p2(d.getDate());
}

export function rotuloTarefa(t) {
  return t.compromisso !== null ? TEXTO.preparacao : TEXTO.tarefa;
}

// O pedido de confirmação, ou null enquanto faltar alguma escolha (ou não houver o que confirmar).
// Só vai o id da proposta do servidor e o que ela pede: hora ambígua/não suportada e data não
// determinada (de compromisso ou de tarefa solta); o resto vai null (o Runtime recusa qualquer
// valor fora disso). `escolhas` = { compromissos: [{ hora, data }], tarefas: [{ data }] }.
export function pedidoConfirmacao(proposta, escolhas) {
  if (!proposta || proposta.estado !== "pronta") return null;
  const porItem = escolhas || {};
  const horas = [], datas = [], datasTarefas = [];
  for (let i = 0; i < proposta.compromissos.length; i++) {
    const c = proposta.compromissos[i], e = (porItem.compromissos && porItem.compromissos[i]) || {};
    let hora = null, data = null;
    if (c.horaStatus === "ambigua" || c.horaStatus === "nao_suportada") {
      if (!HORA.test(e.hora || "") || (c.horaStatus === "ambigua" && !c.opcoesHora.includes(e.hora))) return null;
      hora = e.hora;
    }
    if (pedeData(c)) {
      if (!formatarDia(e.data)) return null;
      data = e.data;
    }
    horas.push(hora); datas.push(data);
  }
  for (let i = 0; i < proposta.tarefas.length; i++) {
    const t = proposta.tarefas[i], e = (porItem.tarefas && porItem.tarefas[i]) || {};
    if (!pedeDataTarefa(t)) { datasTarefas.push(null); continue; }
    if (!formatarDia(e.data)) return null;
    datasTarefas.push(e.data);
  }
  return { proposta: proposta.id, horas, datas, datas_tarefas: datasTarefas };
}

// "Anotação de 22/10 às 07:39" (horário local da criação no Lembretes).
export function origemAnotacao(iso) {
  const d = typeof iso === "string" ? new Date(iso) : null;
  if (!d || Number.isNaN(d.getTime())) return "";
  const p = (n) => String(n).padStart(2, "0");
  return "Anotação de " + p(d.getDate()) + "/" + p(d.getMonth() + 1) + " às " + p(d.getHours()) + ":" + p(d.getMinutes());
}

// Linhas do card Próximos, na ordem do Runtime (data e hora): cada compromisso (data · hora —
// nome) seguido das tarefas ligadas a ele (Antes/Depois/Preparação — nome); tarefa solta na data.
export function linhasProximos(proximos) {
  const linhas = [];
  for (const e of proximos || []) {
    if (e.tipo === "compromisso") {
      linhas.push({ rotulo: formatarDia(e.data) + (e.hora ? " · " + e.hora : ""), texto: e.nome, ligada: false });
      for (const t of e.tarefas || []) {
        const rotulo = t.relacao === "antes" ? TEXTO.antes : t.relacao === "depois" ? TEXTO.depois : TEXTO.preparacao;
        linhas.push({ rotulo, texto: t.nome, ligada: true });
      }
    } else {
      linhas.push({ rotulo: formatarDia(e.data), texto: TEXTO.tarefa + ": " + e.nome, ligada: false });
    }
  }
  return linhas;
}

const LEITURA = Object.freeze({ lista_nao_encontrada: "listaNaoEncontrada", lista_ambigua: "listaAmbigua",
                                sem_permissao: "semPermissao", indisponivel: "erroCapturas" });

// Texto de estado do card Do iPhone e se "Tentar de novo" aparece.
export function estadoCapturas(capturas, offline) {
  const c = capturas || { status: "carregando" };
  if (c.status === "carregando") return { texto: offline ? TEXTO.offline : TEXTO.lendoCapturas, tentar: false };
  if (c.status === "erro") {
    const falha = c.falha || {};
    const texto = offline ? TEXTO.offline : falha.tipo === "http" && falha.status === 503 ? TEXTO.capturasDesligadas
      : falha.tipo === "http" && falha.status === 409 ? TEXTO.capturasOcupadas : TEXTO.erroCapturas;
    return { texto, tentar: !offline };
  }
  const d = c.dados;
  if (offline) return { texto: TEXTO.offlineComDados, tentar: false };
  if (LEITURA[d.estado]) return { texto: TEXTO[LEITURA[d.estado]], tentar: true };
  if (!d.pendentes.length) return { texto: d.aguardando ? TEXTO.aguardando : TEXTO.semCapturas, tentar: false };
  return { texto: d.aguardando ? TEXTO.aguardando : "", tentar: false };
}

// ---- Para hoje (Product Slice 02) ---------------------------------------------------------
// Leitura imediata do Próximos (itens confirmados) com a hora atual. Entram as tarefas cujo prazo
// efetivo vence hoje ou amanhã, por prazo crescente (empate na ordem dos dados), no máximo 3;
// compromissos de hoje e amanhã ficam em Atenção. Prazo efetivo: o horário do compromisso para a
// tarefa ligada a ele ("antes de" ou sem relação); a própria data para a tarefa solta; sem hora,
// o fim do dia. "Depois de" não tem prazo na v1, e o que já venceu não aparece. Sem score, sem
// modelo e sem sugestão de horário.
const MAX_PARA_HOJE = 3;
const MAX_ATENCAO = 3;

function instante(data, hora) {
  const d = /^(\d{4})-(\d{2})-(\d{2})$/.exec(data || ""), h = /^(\d{2}):(\d{2})$/.exec(hora || "");
  if (!d) return null;
  return h ? new Date(+d[1], +d[2] - 1, +d[3], +h[1], +h[2]) : new Date(+d[1], +d[2] - 1, +d[3], 23, 59, 59, 999);
}

// "faltam 35 min" (menos de 1 hora) · "faltam 12 h" (horas inteiras, sem precisão artificial).
function faltam(ms) {
  const minutos = Math.ceil(ms / 60000);
  return minutos < 60 ? "faltam " + minutos + " min" : "faltam " + Math.floor(minutos / 60) + " h";
}

export function paraHoje(proximos, agora) {
  const hoje = diaIso(agora, 0), amanha = diaIso(agora, 1);
  const candidatas = [], atencao = [];
  for (const e of Array.isArray(proximos) ? proximos : []) {
    if (!e || (e.data !== hoje && e.data !== amanha)) continue;
    const prazo = instante(e.data, e.hora);
    if (!prazo || prazo <= agora) continue;                       // vencido: fora da v1
    if (e.tipo === "compromisso") {
      atencao.push({ prazo, nome: e.nome, quando: (e.data === hoje ? TEXTO.hoje : TEXTO.amanha) + (e.hora ? " · " + e.hora : "") });
      for (const t of e.tarefas || []) {
        if (t.relacao === "depois") continue;
        candidatas.push({ prazo, dia: e.data, hora: e.hora, nome: t.nome,
                          ligacao: (t.relacao === "antes" ? TEXTO.antesDe : TEXTO.para) + ": " + e.nome });
      }
    } else if (e.tipo === "tarefa") {
      candidatas.push({ prazo, dia: e.data, hora: null, nome: e.nome, ligacao: null });
    }
  }
  const porPrazo = (a, b) => a.prazo - b.prazo;                     // sort estável: empate na ordem dos dados
  return {
    tarefas: candidatas.sort(porPrazo).slice(0, MAX_PARA_HOJE).map((t) => ({ nome: t.nome, ligacao: t.ligacao,
      prazo: t.hora ? TEXTO.ate + " " + t.hora + " · " + (t.dia === hoje ? faltam(t.prazo - agora) : TEXTO.venceAmanhaDepoisDaHora)
        : (t.dia === hoje ? TEXTO.venceHoje : TEXTO.venceAmanha) })),
    atencao: atencao.sort(porPrazo).slice(0, MAX_ATENCAO).map((a) => ({ nome: a.nome, quando: a.quando })),
  };
}

// ---- Tela ---------------------------------------------------------------------------------
// Um estado por montagem, com o próprio controle de pedido em voo (no máximo um por fonte);
// respostas de uma montagem anterior são descartadas.
let tela = null;

const CAMPOS = ["data", "continuar", "continuar-estado", "continuar-conversa", "continuar-meta",
  "continuar-ajuda", "cerebros", "cerebros-estado", "cerebros-lista", "cerebro-local",
  "cerebro-openai", "cerebro-claude", "capturas", "capturas-estado", "capturas-lista", "proximos",
  "proximos-estado", "proximos-lista", "para-hoje", "para-hoje-lista", "para-hoje-vazio", "atencao",
  "atencao-lista"];
const ACOES = ["tentar-conversas", "tentar-cerebros", "tentar-capturas"];
const LEITORES = Object.freeze({ conversas: "lerConversas", diagnostico: "lerDiagnostico",
                                 capturas: "rodarCapturas" });

export function montar(saude, quando, servicos) {
  const no = document.getElementById("tpl-hoje").content.cloneNode(true);
  const refs = {};
  for (const c of CAMPOS) refs[c] = no.querySelector('[data-campo="' + c + '"]');
  for (const a of ACOES) refs["acao-" + a] = no.querySelector('[data-acao="' + a + '"]');
  tela = { refs, servicos: servicos || null, saude: saude || null,
           emVoo: { conversas: false, diagnostico: false, capturas: false },
           conversas: { status: "carregando", dados: null }, diagnostico: { status: "carregando", dados: null },
           // captura: escolhas por proposta (sobrevivem às releituras), confirmação em voo e erro
           // por proposta, e uma revisão para só reconstruir as listas quando o dado muda
           capturas: { status: "carregando", dados: null }, escolhas: {}, confirmando: {},
           errosConfirmacao: {}, rev: 0, revDesenhada: -1 };
  refs.data.textContent = dataPorExtenso(new Date());
  refs["acao-tentar-conversas"].addEventListener("click", () => carregar("conversas"));
  refs["acao-tentar-cerebros"].addEventListener("click", () => carregar("diagnostico"));
  refs["acao-tentar-capturas"].addEventListener("click", () => carregar("capturas"));
  desenhar();
  carregar("conversas");
  carregar("diagnostico");
  carregar("capturas");
  return no;
}

// Chamado pelo app a cada leitura do `/health`. Só redesenha; volta a ler as fontes apenas quando
// o Jarvis sai de offline (nada de requisição periódica nova).
export function atualizar(_raiz, saude) {
  if (!tela) return;
  const antes = derivarEstado(tela.saude).chave;
  tela.saude = saude || null;
  desenhar();
  if (antes === "offline" && derivarEstado(tela.saude).chave !== "offline") recarregar();
}

// Chamado pelo app quando a página volta a ficar visível ou recupera o foco.
export function aoVoltar() { recarregar(); }

function recarregar() {
  if (!tela) return;
  carregar("conversas");
  carregar("diagnostico");
  carregar("capturas");
}

function carregar(fonte) {
  const minha = tela;
  if (!minha || !minha.servicos || minha.emVoo[fonte]) return;
  const ler = minha.servicos[LEITORES[fonte]];
  if (typeof ler !== "function") return;
  minha.emVoo[fonte] = true;
  if (minha[fonte].status !== "ok") minha[fonte] = { status: "carregando", dados: null };
  desenhar();
  Promise.resolve().then(ler).then((r) => r, () => ({ tipo: "falha" })).then((resultado) => {
    minha.emVoo[fonte] = false;
    if (tela !== minha) return;                       // a tela foi remontada: resposta velha
    // Falha depois de um carregamento bom mantém o dado anterior (sem apagar o card).
    minha[fonte] = resultado && resultado.tipo === "ok"
      ? { status: "ok", dados: resultado.dados }
      : (minha[fonte].status === "ok" ? minha[fonte] : { status: "erro", dados: null, falha: resultado || null });
    if (fonte === "capturas") minha.rev++;
    desenhar();
  });
}

const mostrar = (el, visivel) => { if (el) el.hidden = !visivel; };

function desenhar() {
  if (!tela) return;
  const r = tela.refs;
  const offline = derivarEstado(tela.saude).chave === "offline";

  // Continuar
  const conv = tela.conversas;
  const escolhida = conv.status === "ok" ? escolherContinuar(conv.dados) : null;
  let estado = "";
  if (conv.status === "carregando") estado = TEXTO.carregandoConversas;
  else if (conv.status === "erro") estado = offline ? TEXTO.offline : TEXTO.erroConversas;
  else if (!escolhida) estado = offline ? TEXTO.offline : TEXTO.semConversa;
  else if (offline) estado = TEXTO.offlineComDados;
  r["continuar-estado"].textContent = estado;
  mostrar(r["continuar-estado"], !!estado);
  r.continuar.setAttribute("aria-busy", conv.status === "carregando" ? "true" : "false");
  mostrar(r["continuar-conversa"], !!escolhida);
  mostrar(r["continuar-ajuda"], !!escolhida);
  mostrar(r["acao-tentar-conversas"], conv.status === "erro" && !offline);
  r["continuar-meta"].textContent = escolhida ? quandoAtualizada(escolhida.atualizadoEm, new Date()) : "";

  // Cérebros
  const diag = tela.diagnostico;
  const linhas = diag.status === "ok" ? linhasCerebros(diag.dados, tela.saude && tela.saude.tipo === "ok"
    ? tela.saude.dados.online : null) : null;
  let estadoCerebros = "";
  if (offline) estadoCerebros = TEXTO.offline;
  else if (diag.status === "carregando") estadoCerebros = TEXTO.verificandoCerebros;
  else if (diag.status === "erro") estadoCerebros = TEXTO.erroCerebros;
  r["cerebros-estado"].textContent = estadoCerebros;
  mostrar(r["cerebros-estado"], !!estadoCerebros);
  r.cerebros.setAttribute("aria-busy", diag.status === "carregando" ? "true" : "false");
  mostrar(r["acao-tentar-cerebros"], diag.status === "erro" && !offline);
  const comLista = !offline && !!linhas;
  mostrar(r["cerebros-lista"], comLista);
  for (const nome of ["local", "openai", "claude"]) {
    const alvo = r["cerebro-" + nome];
    const texto = comLista ? linhas[nome] : null;
    alvo.textContent = texto || "";
    mostrar(alvo.parentNode, !!texto);
  }

  // Do iPhone e Próximos (Product Slice 01): os dois vêm do `/capturas/run`
  const cap = tela.capturas;
  const est = estadoCapturas(cap, offline);
  r["capturas-estado"].textContent = est.texto;
  mostrar(r["capturas-estado"], !!est.texto);
  r.capturas.setAttribute("aria-busy", cap.status === "carregando" ? "true" : "false");
  mostrar(r["acao-tentar-capturas"], est.tentar);
  const comDados = cap.status === "ok";
  mostrar(r["capturas-lista"], comDados && cap.dados.pendentes.length > 0);
  let estadoProximos = "";
  if (!comDados) {
    estadoProximos = cap.status === "carregando" ? TEXTO.carregandoProximos : (offline ? TEXTO.offline : TEXTO.erroProximos);
  } else if (!cap.dados.proximos.length) estadoProximos = TEXTO.semProximos;
  r["proximos-estado"].textContent = estadoProximos;
  mostrar(r["proximos-estado"], !!estadoProximos);
  r.proximos.setAttribute("aria-busy", cap.status === "carregando" ? "true" : "false");
  mostrar(r["proximos-lista"], comDados && cap.dados.proximos.length > 0);
  if (comDados && tela.rev !== tela.revDesenhada) {      // só quando o dado ou uma escolha muda
    tela.revDesenhada = tela.rev;
    r["capturas-lista"].replaceChildren(...cap.dados.pendentes.map(noProposta));
    r["proximos-lista"].replaceChildren(...linhasProximos(cap.dados.proximos).map(noProximo));
  }

  // Para hoje (Product Slice 02): a cada desenho, com a hora de agora (o tempo restante acompanha
  // as atualizações que a tela já recebe; nenhum timer novo)
  const plano = comDados ? paraHoje(cap.dados.proximos, new Date()) : null;
  mostrar(r["para-hoje"], !!plano);
  mostrar(r["para-hoje-lista"], !!plano && plano.tarefas.length > 0);
  r["para-hoje-vazio"].textContent = TEXTO.nadaUrgente;
  mostrar(r["para-hoje-vazio"], !!plano && !plano.tarefas.length);
  mostrar(r.atencao, !!plano && plano.atencao.length > 0);
  if (plano) {
    r["para-hoje-lista"].replaceChildren(...plano.tarefas.map(noParaHoje));
    r["atencao-lista"].replaceChildren(...plano.atencao.map(noAtencao));
  }
}

function noParaHoje(t) {
  const li = criar("li", "para-hoje-item");
  li.appendChild(criar("span", "para-hoje-nome", t.nome));
  li.appendChild(criar("span", "para-hoje-prazo", t.prazo));
  if (t.ligacao) li.appendChild(criar("span", "para-hoje-ligacao", t.ligacao));
  return li;
}

function noAtencao(a) {
  const li = criar("li", "atencao-item");
  li.appendChild(criar("span", "atencao-nome", a.nome));
  li.appendChild(criar("span", "atencao-quando", a.quando));
  return li;
}

function redesenhar() {
  if (!tela) return;
  tela.rev++;
  desenhar();
}

const criar = (tag, classe, texto) => {
  const no = document.createElement(tag);
  if (classe) no.className = classe;
  if (typeof texto === "string") no.textContent = texto;
  return no;
};

function noProposta(p) {
  const caixa = criar("div", "captura");
  caixa.appendChild(criar("p", "captura-origem", origemAnotacao(p.criado)));
  if (p.estado !== "pronta") {
    caixa.appendChild(criar("p", "card-estado", p.estado === "falhou" ? TEXTO.falhou : TEXTO.semItens));
    caixa.appendChild(criar("p", "discreto", TEXTO.descartar));
    return caixa;
  }
  const escolhas = tela.escolhas[p.id] || (tela.escolhas[p.id] = {
    compromissos: p.compromissos.map(() => ({ hora: null, data: null })),
    tarefas: p.tarefas.map(() => ({ data: null })) });
  p.compromissos.forEach((c, i) => caixa.appendChild(noCompromisso(c, escolhas.compromissos[i])));
  p.tarefas.forEach((t, i) => caixa.appendChild(noTarefa(t, p.compromissos, escolhas.tarefas[i])));
  const ocupado = !!tela.confirmando[p.id];
  const acoes = criar("div", "card-acoes");
  const botao = criar("button", "botao", ocupado ? TEXTO.confirmando : TEXTO.confirmar);
  botao.type = "button";
  botao.disabled = ocupado || !pedidoConfirmacao(p, escolhas);
  botao.addEventListener("click", () => confirmar(p));
  acoes.appendChild(botao);
  caixa.appendChild(acoes);
  if (tela.errosConfirmacao[p.id]) {
    const erro = criar("p", "captura-erro", tela.errosConfirmacao[p.id]);
    erro.setAttribute("role", "alert");
    caixa.appendChild(erro);
  }
  return caixa;
}

function noCompromisso(c, escolha) {
  const item = criar("div", "captura-item");
  item.appendChild(criar("p", "captura-nome", c.nome));
  item.appendChild(criar("p", "captura-quando", quandoTexto(c, escolha)));
  if (c.horaStatus === "ambigua") {
    item.appendChild(criar("p", "captura-aviso", TEXTO.horaAmbigua));
    const grupo = criar("div", "captura-escolha");
    grupo.setAttribute("role", "group");
    grupo.setAttribute("aria-label", TEXTO.horario + " de " + c.nome);
    for (const opcao of c.opcoesHora) {
      const b = criar("button", "botao-secundario", rotuloHora(opcao));
      b.type = "button";
      b.setAttribute("aria-pressed", escolha.hora === opcao ? "true" : "false");
      b.addEventListener("click", () => { escolha.hora = opcao; redesenhar(); });
      grupo.appendChild(b);
    }
    item.appendChild(grupo);
  } else if (c.horaStatus === "nao_suportada") {
    item.appendChild(criar("p", "captura-aviso", TEXTO.horaInsegura));
    item.appendChild(campo("time", TEXTO.horario, escolha.hora, (v) => { escolha.hora = HORA.test(v) ? v : null; }));
  }
  if (pedeData(c)) escolhaData(item, escolha);
  return item;
}

function noTarefa(t, compromissos, escolha) {
  const item = criar("div", "captura-item");
  item.appendChild(criar("p", "captura-rotulo", rotuloTarefa(t)));
  item.appendChild(criar("p", "captura-nome", t.nome));
  const relacao = relacaoTarefa(t, compromissos);
  if (relacao) {
    item.appendChild(criar("p", "captura-quando", relacao));
    return item;
  }
  item.appendChild(criar("p", "captura-quando", diaTarefa(t, escolha)));
  if (pedeDataTarefa(t)) {
    if (t.prazo) item.appendChild(criar("p", "captura-aviso", TEXTO.prazoAnotado + ": " + t.prazo));
    escolhaData(item, escolha);
  }
  return item;
}

// Data que o Jarvis não determinou: Hoje, Amanhã ou uma data escolhida — nunca um palpite.
function escolhaData(item, escolha) {
  item.appendChild(criar("p", "captura-aviso", TEXTO.dataInsegura));
  const grupo = criar("div", "captura-escolha");
  grupo.setAttribute("role", "group");
  grupo.setAttribute("aria-label", TEXTO.escolherData);
  const agora = new Date();
  for (const [rotulo, somar] of [[TEXTO.hoje, 0], [TEXTO.amanha, 1]]) {
    const dia = diaIso(agora, somar);
    const b = criar("button", "botao-secundario", rotulo);
    b.type = "button";
    b.setAttribute("aria-pressed", escolha.data === dia ? "true" : "false");
    b.addEventListener("click", () => { escolha.data = dia; redesenhar(); });
    grupo.appendChild(b);
  }
  grupo.appendChild(campo("date", TEXTO.escolherData, escolha.data, (v) => { escolha.data = formatarDia(v) ? v : null; }));
  item.appendChild(grupo);
}

// Informação humana obrigatória (hora ou data que o Jarvis não determinou com segurança).
function campo(tipo, rotulo, valor, aoMudar) {
  const caixa = criar("label", "captura-campo", rotulo + " ");
  const entrada = criar("input");
  entrada.type = tipo;
  entrada.required = true;
  entrada.value = valor || "";
  entrada.addEventListener("change", () => { aoMudar(entrada.value); redesenhar(); });
  caixa.appendChild(entrada);
  return caixa;
}

function noProximo(linha) {
  const li = criar("li", linha.ligada ? "proximo proximo-ligado" : "proximo");
  li.appendChild(criar("span", "proximo-rotulo", linha.rotulo));
  li.appendChild(criar("span", "proximo-texto", linha.texto));
  return li;
}

// Confirma UMA proposta. Sucesso: ela sai do Do iPhone e o Próximos vem do Runtime. Proposta que
// o Runtime não conhece mais (reiniciou): lê de novo. Outra falha: erro só nesta proposta.
function confirmar(p) {
  const minha = tela;
  const pedido = minha ? pedidoConfirmacao(p, minha.escolhas[p.id]) : null;
  if (!pedido || minha.confirmando[p.id] || !minha.servicos
      || typeof minha.servicos.confirmarCaptura !== "function") return;
  minha.confirmando[p.id] = true;
  minha.errosConfirmacao[p.id] = null;
  redesenhar();
  Promise.resolve().then(() => minha.servicos.confirmarCaptura(pedido))
    .then((r) => r, () => ({ tipo: "falha" })).then((resultado) => {
      minha.confirmando[p.id] = false;
      if (tela !== minha) return;
      if (resultado && resultado.tipo === "ok" && minha.capturas.status === "ok") {
        const dados = minha.capturas.dados;
        minha.capturas = { status: "ok", dados: Object.assign({}, dados, {
          pendentes: dados.pendentes.filter((x) => x.id !== p.id), proximos: resultado.dados.proximos }) };
        delete minha.escolhas[p.id];
      } else if (resultado && resultado.tipo === "http" && resultado.status === 404) {
        carregar("capturas");
      } else {
        minha.errosConfirmacao[p.id] = TEXTO.erroConfirmar;
      }
      redesenhar();
    });
}
