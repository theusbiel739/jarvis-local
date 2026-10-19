// Bootstrap do Dashboard v2 (DEC-083): roteador por hash, estado do Jarvis no topo e polling
// de `/health`. A página não ganha autoridade nova: só lê `/health` e linka para `/legacy`.

import { lerSaude, criarMonitorSaude } from "./api.js";
import { derivarEstado } from "./orb.js";
import * as hoje from "./view_hoje.js";
import * as conversas from "./view_conversas.js";
import * as sistema from "./view_sistema.js";

// ---- Rotas -----------------------------------------------------------------------------
// O hash carrega só o nome da tela. Sem hash ou com hash desconhecido → `#/hoje`.
export const ROTA_PADRAO = "#/hoje";
export const ROTAS = Object.freeze({
  "#/hoje": hoje,
  "#/conversa": conversas,
  "#/sistema": sistema,
});

export function resolverRota(hash) {
  return typeof hash === "string" && Object.prototype.hasOwnProperty.call(ROTAS, hash)
    ? hash : ROTA_PADRAO;
}

// ---- Página ----------------------------------------------------------------------------
const pagina = {
  rota: null,
  saude: null,       // último resultado de lerSaude (null = ainda sem resposta)
  verificadoEm: null,
};

function aplicarRota({ focar }) {
  const hash = window.location.hash;
  const rota = resolverRota(hash);
  // Corrige a URL sem gerar `hashchange` (sem loop e sem entrada nova no histórico).
  if (rota !== hash) window.history.replaceState(null, "", rota);
  if (rota === pagina.rota) return;
  pagina.rota = rota;
  const tela = ROTAS[rota];
  const conteudo = document.getElementById("conteudo");
  conteudo.replaceChildren(tela.montar(pagina.saude, pagina.verificadoEm));
  document.title = tela.TITULO + " · Jarvis";
  for (const item of document.querySelectorAll(".nav-item")) {
    if (item.dataset.rota === rota) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  }
  if (focar) {
    const titulo = conteudo.querySelector("h1");
    if (titulo) titulo.focus();
  }
}

function aplicarSaude(resultado, quando) {
  pagina.saude = resultado;
  pagina.verificadoEm = quando;
  const estado = derivarEstado(resultado);
  document.getElementById("estado").dataset.estado = estado.chave;
  document.getElementById("orb").dataset.estado = estado.chave;
  document.getElementById("estado-texto").textContent = estado.texto;
  const faixa = document.getElementById("faixa");
  faixa.textContent = estado.faixa || "";
  faixa.dataset.estado = estado.chave;
  faixa.hidden = !estado.faixa;
  const tela = ROTAS[pagina.rota];
  if (tela && typeof tela.atualizar === "function") {
    tela.atualizar(document.getElementById("conteudo"), resultado, quando);
  }
}

const monitor = typeof document === "undefined" ? null : criarMonitorSaude({
  buscar: () => lerSaude({
    buscarFn: (url, signal) => window.fetch(url, {
      method: "GET", cache: "no-store", credentials: "same-origin",
      headers: { Accept: "application/json" }, signal,
    }),
    agendar: (fn, ms) => window.setTimeout(fn, ms),
    cancelar: (id) => window.clearTimeout(id),
    criarControlador: () => new AbortController(),
  }),
  agendar: (fn, ms) => window.setTimeout(fn, ms),
  cancelar: (id) => window.clearTimeout(id),
  visivel: () => document.visibilityState === "visible",
  aoMudar: aplicarSaude,
});

// Para depois de ações relevantes (a partir da M3).
export function atualizarSaude() {
  return monitor ? monitor.atualizar() : false;
}

function iniciar() {
  document.getElementById("pular").addEventListener("click", (evento) => {
    evento.preventDefault();          // o hash é das rotas: pular só move o foco
    document.getElementById("conteudo").focus();
  });
  window.addEventListener("hashchange", () => aplicarRota({ focar: true }));
  document.addEventListener("visibilitychange", () => monitor.aoMudarVisibilidade());
  window.addEventListener("focus", () => monitor.aoFocar());
  aplicarRota({ focar: false });
  monitor.iniciar();
}

if (typeof document !== "undefined") iniciar();
