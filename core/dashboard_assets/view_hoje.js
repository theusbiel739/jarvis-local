// Tela Hoje (`#/hoje`) — a entrada do Jarvis (M2.5): Continuar e Cérebros, só com dados que os
// contratos atuais já entregam (`/conversations`, `/diagnostics`, `/health`). Sem polling próprio:
// carrega ao montar, ao voltar à página (foco/visível) e quando o Jarvis volta de offline.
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

// ---- Tela ---------------------------------------------------------------------------------
// Um estado por montagem, com o próprio controle de pedido em voo (no máximo um por fonte);
// respostas de uma montagem anterior são descartadas.
let tela = null;

const CAMPOS = ["data", "continuar", "continuar-estado", "continuar-conversa", "continuar-meta",
  "continuar-ajuda", "cerebros", "cerebros-estado", "cerebros-lista", "cerebro-local",
  "cerebro-openai", "cerebro-claude"];
const ACOES = ["tentar-conversas", "tentar-cerebros"];

export function montar(saude, quando, servicos) {
  const no = document.getElementById("tpl-hoje").content.cloneNode(true);
  const refs = {};
  for (const c of CAMPOS) refs[c] = no.querySelector('[data-campo="' + c + '"]');
  for (const a of ACOES) refs["acao-" + a] = no.querySelector('[data-acao="' + a + '"]');
  tela = { refs, servicos: servicos || null, saude: saude || null,
           emVoo: { conversas: false, diagnostico: false },
           conversas: { status: "carregando", dados: null }, diagnostico: { status: "carregando", dados: null } };
  refs.data.textContent = dataPorExtenso(new Date());
  refs["acao-tentar-conversas"].addEventListener("click", () => carregar("conversas"));
  refs["acao-tentar-cerebros"].addEventListener("click", () => carregar("diagnostico"));
  desenhar();
  carregar("conversas");
  carregar("diagnostico");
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
}

function carregar(fonte) {
  const minha = tela;
  if (!minha || !minha.servicos || minha.emVoo[fonte]) return;
  const ler = fonte === "conversas" ? minha.servicos.lerConversas : minha.servicos.lerDiagnostico;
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
      : (minha[fonte].status === "ok" ? minha[fonte] : { status: "erro", dados: null });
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
}
