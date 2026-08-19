"""Dashboard Web do Jarvis Local (Sprint 7.1 → 8).

Interface web para conversar com o Jarvis e conduzir o fluxo de candidatura sem
terminal. Serve uma página única (HTML/CSS/JS puro, tema escuro) e faz PROXY das
chamadas do navegador para o Runtime HTTP existente:

    navegador (http://127.0.0.1:3000)
      → GET  /            → página
      → GET  /health      → proxy p/ Runtime /health (+ versão)
      → GET  /executions* → proxy p/ Runtime (histórico / biblioteca / fila)
      → POST /process     → proxy p/ Runtime /process
      → POST /upload      → salva currículo/vaga em disco (transporte; NÃO parseia)
      → GET  /uploads     → lista os arquivos enviados (biblioteca)

Assim o navegador fala com uma única origem (sem CORS) e a lógica de negócio
permanece EXCLUSIVAMENTE no Runtime/Core. O dashboard não fala com o JarvisCore
diretamente e não parseia documentos (quem lê é o DocumentReader, dentro do
pipeline, ao processar `POST /process`). bind apenas em 127.0.0.1.

Sprint 8 — o upload grava o arquivo em disco e o pipeline o lê pelo CAMINHO
(o binário NUNCA trafega no /process nem é gravado no SQLite). Runtime e Dashboard
compartilham o sistema de arquivos local (ambos rodam na máquina do usuário).

Uso:
    python3 -m core.dashboard                      # 127.0.0.1:3000 → Runtime :8765
    python3 -m core.dashboard --port 3000 --runtime http://127.0.0.1:8765
    python3 -m core.dashboard --uploads /caminho/para/uploads
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

from .runtime import RUNTIME_VERSION

HOST_PADRAO = "127.0.0.1"          # nunca 0.0.0.0
PORT_PADRAO = 3000
RUNTIME_PADRAO = "http://127.0.0.1:8765"
MAX_BODY_BYTES = 256 * 1024          # limite do /process (só texto)
MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # limite do /upload (arquivo em disco)
_TIMEOUT_HEALTH = 5
_TIMEOUT_PROCESS = 120
_SLOTS = ("curriculo", "vaga")
_EXT_OK = (".pdf", ".docx", ".txt", ".md")


INDEX_HTML = """<!DOCTYPE html>
<html lang="pt-br">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Jarvis Local</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin: 0; height: 100vh; display: flex; flex-direction: column;
         background: #0f1115; color: #e6e6e6;
         font-family: -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif; }
  header { padding: 12px 16px; border-bottom: 1px solid #23262d; background: #12141a;
           display: flex; align-items: baseline; gap: 12px; }
  header h1 { font-size: 16px; margin: 0; font-weight: 600; }
  #status { font-size: 13px; color: #9aa0a6; }
  #app { flex: 1; display: flex; min-height: 0; }
  #sidebar { width: 288px; flex: none; display: flex; flex-direction: column;
             border-right: 1px solid #23262d; background: #0c0e13; }
  #abas { display: flex; border-bottom: 1px solid #23262d; }
  #abas .aba { flex: 1; background: none; border: 0; color: #8a9099; padding: 9px 2px;
               font-size: 11px; cursor: pointer; border-bottom: 2px solid transparent;
               white-space: nowrap; }
  #abas .aba.ativa { color: #e6e6e6; border-bottom-color: #1f6feb; }
  .btn-nova { width: 100%; border: 0; border-radius: 8px; padding: 9px 10px; margin: 4px 0 8px;
              background: #1f6feb; color: #fff; font-size: 13px; font-weight: 600; cursor: pointer; }
  #sidebar-conteudo { flex: 1; overflow-y: auto; padding: 8px; }
  .grupo { font-size: 11px; text-transform: uppercase; letter-spacing: .04em;
           color: #6b7280; padding: 12px 8px 4px; }
  .item { padding: 8px 8px; border-radius: 8px; cursor: pointer; }
  .item:hover { background: #171a21; }
  .item.ativo { background: #1b2330; }
  .item-top { font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .item-sub { font-size: 11px; color: #8a9099; margin-top: 2px; }
  .item-acoes { margin-top: 6px; display: flex; gap: 6px; }
  .item-acoes button { border: 0; border-radius: 6px; padding: 4px 10px; font-size: 12px; cursor: pointer; }
  .hint { color: #6b7280; font-size: 12px; padding: 12px 8px; }
  #main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
  #main-abas { display: flex; gap: 4px; padding: 8px 12px 0; border-bottom: 1px solid #23262d; }
  #main-abas .maba { background: none; border: 0; color: #8a9099; padding: 8px 12px;
                     font-size: 13px; cursor: pointer; border-bottom: 2px solid transparent; }
  #main-abas .maba.ativa { color: #e6e6e6; border-bottom-color: #1f6feb; }
  .view { flex: 1; overflow-y: auto; min-height: 0; display: none; }
  .view.ativa { display: block; }
  #conversa { padding: 16px; display: flex; flex-direction: column; gap: 10px; }
  .msg { max-width: 780px; padding: 10px 12px; border-radius: 10px; white-space: pre-wrap;
         word-wrap: break-word; line-height: 1.4; font-size: 14px; }
  .user { align-self: flex-end; background: #1f6feb; color: #fff; }
  .jarvis { align-self: flex-start; background: #1b1e26; border: 1px solid #262a33; }
  .sistema { align-self: center; color: #9aa0a6; font-size: 12px; }
  .aprovacao { align-self: flex-start; max-width: 780px; background: #2a2410;
               border: 1px solid #6b5a12; border-radius: 10px; padding: 12px; }
  .aprovacao .titulo { font-weight: 600; margin-bottom: 8px; }
  .aprovacao button { border: 0; border-radius: 8px; padding: 8px 14px; font-size: 14px;
                      cursor: pointer; margin-right: 8px; }
  .btn-aprovar { background: #2ea043; color: #fff; }
  .btn-recusar { background: #da3633; color: #fff; }
  .aprovacao.resolvida button { opacity: .45; cursor: default; }
  /* Plano de estudo (Sprint 9.3) — painel só-leitura dentro da conversa */
  .plano-estudo { align-self: stretch; max-width: 780px; background: #10161f;
                  border: 1px solid #23324a; border-radius: 12px; padding: 14px; }
  .plano-estudo .pe-topo { display: flex; justify-content: space-between; align-items: baseline;
                           gap: 10px; margin-bottom: 6px; }
  .plano-estudo .pe-tema { font-weight: 600; font-size: 14px; }
  .plano-estudo .pe-status { font-size: 11px; text-transform: uppercase; letter-spacing: .5px;
                             color: #8b95a3; border: 1px solid #2b3546; border-radius: 999px;
                             padding: 2px 8px; }
  .plano-estudo .pe-status.concluido { color: #2ea043; border-color: #1c6b2c; }
  .plano-estudo .pe-barra { height: 8px; background: #1b2230; border-radius: 999px; overflow: hidden;
                            margin: 8px 0 4px; }
  .plano-estudo .pe-barra > i { display: block; height: 100%; background: #1f6feb; width: 0; }
  .plano-estudo .pe-resumo { font-size: 12px; color: #9aa0a6; margin-bottom: 8px; }
  .plano-estudo ol { margin: 0; padding-left: 0; list-style: none; display: flex;
                     flex-direction: column; gap: 4px; }
  .plano-estudo li { font-size: 13px; display: flex; gap: 8px; align-items: flex-start; }
  .plano-estudo li .pe-check { flex: 0 0 auto; width: 16px; text-align: center; }
  .plano-estudo li.feita .pe-titulo { color: #8b95a3; text-decoration: line-through; }
  .plano-estudo li.proxima .pe-titulo { color: #e6edf3; font-weight: 600; }
  .plano-estudo li .pe-foco { color: #6b7280; }
  .plano-estudo .pe-dica { font-size: 11px; color: #6b7280; margin-top: 8px; }
  /* Candidatura */
  #view-candidatura { padding: 16px; }
  .painel { background: #12141a; border: 1px solid #23262d; border-radius: 12px;
            padding: 16px; margin-bottom: 14px; max-width: 860px; }
  .painel h2 { font-size: 14px; margin: 0 0 12px; }
  .painel h3 { font-size: 13px; color: #9aa0a6; margin: 14px 0 6px; }
  .oculto { display: none; }
  .upload-linha { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
  .btn-file { background: #1f6feb; color: #fff; border-radius: 8px; padding: 8px 14px;
              font-size: 14px; cursor: pointer; }
  .btn-file input { display: none; }
  .arq { font-size: 13px; color: #9aa0a6; }
  #vaga-texto { width: 100%; min-height: 60px; resize: vertical; padding: 8px 10px;
                border-radius: 8px; border: 1px solid #2b2f38; background: #0b0d11;
                color: #e6e6e6; font: inherit; margin: 6px 0 12px; }
  .botao { border: 0; border-radius: 8px; padding: 9px 16px; font-size: 14px; font-weight: 600;
           background: #1f6feb; color: #fff; cursor: pointer; }
  .botao:disabled { opacity: .5; cursor: default; }
  .botao.secundario { background: #2b2f38; }
  .botao.perigo { background: #b3401f; }
  .compat { font-size: 34px; font-weight: 700; }
  .compat small { font-size: 13px; color: #9aa0a6; font-weight: 400; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .chip { font-size: 12px; padding: 3px 10px; border-radius: 999px; }
  .chip.ok { background: #10331d; color: #6ee7a0; border: 1px solid #1c5233; }
  .chip.falta { background: #3a1414; color: #ff9d9d; border: 1px solid #5c2020; }
  .lista { margin: 4px 0 0; padding-left: 18px; font-size: 13px; }
  .lista li { margin: 3px 0; }
  pre.doc { white-space: pre-wrap; word-wrap: break-word; background: #0b0d11;
            border: 1px solid #23262d; border-radius: 8px; padding: 12px; font-size: 13px;
            max-height: 340px; overflow-y: auto; }
  footer { border-top: 1px solid #23262d; background: #12141a; padding: 10px 16px;
           display: flex; gap: 8px; align-items: flex-end; }
  #entrada { flex: 1; resize: none; min-height: 44px; max-height: 160px; padding: 10px 12px;
             border-radius: 10px; border: 1px solid #2b2f38; background: #0b0d11; color: #e6e6e6;
             font: inherit; }
  #enviar { border: 0; border-radius: 10px; padding: 0 18px; height: 44px; font-size: 14px;
            font-weight: 600; background: #1f6feb; color: #fff; cursor: pointer; }
  #enviar:disabled { opacity: .5; cursor: default; }
</style>
</head>
<body>
  <header>
    <h1>Jarvis Local</h1>
    <span id="status">verificando…</span>
  </header>
  <div id="app">
    <aside id="sidebar" aria-label="Painel lateral">
      <div id="abas">
        <button class="aba ativa" data-aba="conversas">Conversas</button>
        <button class="aba" data-aba="historico">Histórico</button>
        <button class="aba" data-aba="biblioteca">Biblioteca</button>
        <button class="aba" data-aba="aprovacoes">Aprovações</button>
      </div>
      <div id="sidebar-conteudo"><div class="hint">carregando…</div></div>
    </aside>
    <section id="main">
      <div id="main-abas">
        <button class="maba ativa" data-view="conversa">💬 Conversa</button>
        <button class="maba" data-view="candidatura">📋 Candidatura</button>
        <button class="maba" data-view="grafo">🕸 Grafo</button>
      </div>
      <div id="view-conversa" class="view ativa">
        <div id="conversa" aria-live="polite"></div>
      </div>
      <div id="view-candidatura" class="view">
        <div class="painel">
          <h2>1 · Documentos</h2>
          <div class="upload-linha">
            <label class="btn-file">Currículo…<input type="file" id="file-cv" accept=".pdf,.docx,.txt,.md"></label>
            <span id="cv-nome" class="arq">nenhum currículo enviado</span>
          </div>
          <div class="upload-linha">
            <label class="btn-file">Vaga…<input type="file" id="file-vaga" accept=".pdf,.docx,.txt,.md"></label>
            <span id="vaga-nome" class="arq">nenhuma vaga enviada</span>
          </div>
          <textarea id="vaga-texto" placeholder="…ou cole aqui a descrição da vaga (opcional)"></textarea>
          <button id="btn-analisar" class="botao">Analisar candidatura</button>
          <span id="cand-aviso" class="arq"></span>
        </div>
        <div id="analise" class="painel oculto"></div>
        <div id="gerar-area" class="painel oculto">
          <h2>3 · Candidatura</h2>
          <button id="btn-gerar" class="botao secundario">Ver candidatura gerada</button>
          <div id="candidatura-gerada" class="oculto"></div>
          <button id="btn-enviar-cand" class="botao perigo oculto">Enviar candidatura (requer aprovação)</button>
        </div>
      </div>
      <div id="view-grafo" class="view">
        <div class="painel">
          <h2>Grafo de conhecimento <span class="arq">(somente leitura)</span></h2>
          <div class="upload-linha">
            <input id="grafo-id" type="text" placeholder="ID da entidade (ex.: ent-…)"
                   style="flex:1;min-width:220px">
            <button id="grafo-carregar" class="botao secundario">Carregar vizinhos</button>
          </div>
          <div id="grafo-aviso" class="arq"></div>
        </div>
        <div id="grafo-canvas" class="painel" style="min-height:320px"></div>
        <div id="grafo-detalhe" class="painel oculto"></div>
      </div>
      <footer>
        <textarea id="entrada" placeholder="Escreva sua mensagem…  (Enter envia, Shift+Enter quebra linha)" autofocus></textarea>
        <button id="enviar">Enviar</button>
      </footer>
    </section>
  </div>

<script>
const conversa = document.getElementById("conversa");
const entrada = document.getElementById("entrada");
const btnEnviar = document.getElementById("enviar");
const elStatus = document.getElementById("status");
const sidebarConteudo = document.getElementById("sidebar-conteudo");
let ocupado = false;
const estado = { aba: "conversas", cv: null, vaga: null, pacote: null,
                 conversationId: null, conversas: [] };
// Bug 2 (8.1.1): estado central da aprovação por solicitacao_id ORIGINAL. Card
// principal e itens da fila que representam a MESMA aprovação compartilham este
// estado; a proteção contra 2º clique é IMEDIATA no cliente (não depende de
// consulta assíncrona). Valores: "resolvendo" | "aprovada" | "recusada".
const aprovState = {};

function elementosDaAprovacao(sid) {
  const out = [];
  document.querySelectorAll("[data-aprov-sid]").forEach((el) => {
    if (!sid || el.dataset.aprovSid === sid) out.push(el);
  });
  return out;
}
function travarAprovacao(sid) {                 // desabilita botões AGORA (card + fila)
  elementosDaAprovacao(sid).forEach((el) => {
    el.querySelectorAll("button").forEach((b) => { b.disabled = true; });
    el.classList.add("resolvida");
  });
}
function destravarAprovacao(sid) {              // reverte (ex.: erro de rede)
  elementosDaAprovacao(sid).forEach((el) => {
    el.querySelectorAll("button").forEach((b) => { b.disabled = false; });
    el.classList.remove("resolvida");
  });
}
function finalizarAprovacao(sid, status) {      // marca estado final no card
  const rotulo = status === "aprovada" ? "✅ Aprovado." : "⛔ Recusado.";
  elementosDaAprovacao(sid).forEach((el) => {
    if (el.classList.contains("aprovacao") && !el.querySelector(".marca-final")) {
      const m = document.createElement("div");
      m.className = "arq marca-final"; m.textContent = rotulo;
      el.appendChild(m);
    }
  });
}

// Resolve uma aprovação por QUALQUER componente (card ou fila). Sincroniza todos
// os componentes do mesmo solicitacao_id e impede reentrada antes da resposta HTTP.
async function decidirAprovacao(sid, decisao, opts) {
  opts = opts || {};
  const chave = sid || "_ativa_";
  const st = aprovState[chave];
  if (st === "resolvendo" || st === "aprovada" || st === "recusada") return;  // 2º clique / duplo clique
  aprovState[chave] = "resolvendo";
  travarAprovacao(sid);                          // desabilita card + fila imediatamente
  if (opts.viaCard) addMsg(decisao, "user");
  let env = null, falhou = false;
  try { env = await processarTexto(decisao); }
  catch (e) { falhou = true; }
  const indisponivel = env && ((env.resposta && env.resposta.erro === "runtime_indisponivel")
                               || env.erro === "runtime_indisponivel");
  if (falhou || indisponivel) {                  // erro de rede: estado coerente, sem envio múltiplo
    aprovState[chave] = "pendente";
    destravarAprovacao(sid);
    addMsg("Não foi possível registrar a decisão. Tente novamente.", "sistema");
    atualizarSidebar();
    return;
  }
  aprovState[chave] = decisao === "sim" ? "aprovada" : "recusada";
  if (opts.viaCard && env) addMsg(textoDaResposta(env), "jarvis");
  finalizarAprovacao(sid, aprovState[chave]);
  atualizarSidebar();                            // recarrega fila/histórico sem recriar botões ativos
  checarStatus();
}

function rolar() { conversa.scrollTop = conversa.scrollHeight; }
function esc(s){ const d=document.createElement("div"); d.textContent = s==null?"":String(s); return d.innerHTML; }

function addMsg(texto, classe) {
  const div = document.createElement("div");
  div.className = "msg " + classe;
  div.textContent = texto;
  conversa.appendChild(div);
  rolar();
  return div;
}

function textoDaResposta(env) {
  const r = env.resposta || {};
  const res = r.resultado || {};
  const prox = r.proxima_acao_sugerida || {};
  if (env.status === "pendente_aprovacao")
    return prox.pergunta || "Esta ação é sensível. Você aprova? (sim/não)";
  if ((r.lacunas || []).includes("aprovacao_recusada"))
    return "Recusado. Fluxo encerrado com segurança; nenhuma ação foi executada.";
  if (res.aprovacao === "aprovada") return res.observacao || "Aprovação registrada.";
  if (res.tipo === "candidatura_assistida" && env.status === "sucesso")
    return "Rascunho de candidatura gerado (revisão humana). Aderência: " +
           (res.compatibilidade || "?") + ".";
  if (r.erro && !res.mensagem) return res_erro(r);
  return res.conteudo || res.mensagem || prox.sugestao || ("[" + env.status + "]");
}
function res_erro(r) {
  return (r.mensagem) || (r.erro ? ("Erro: " + r.erro) : "Ocorreu um erro.");
}

function cardAprovacao(sid) {
  const card = document.createElement("div");
  card.className = "aprovacao";
  if (sid) card.dataset.aprovSid = sid;          // identidade estável (solicitacao_id)
  const t = document.createElement("div");
  t.className = "titulo"; t.textContent = "⚠ Aprovação necessária";
  const bA = document.createElement("button");
  bA.className = "btn-aprovar"; bA.textContent = "Aprovar";
  const bR = document.createElement("button");
  bR.className = "btn-recusar"; bR.textContent = "Recusar";
  // Card e fila compartilham o estado por solicitacao_id (Bug 2). A decisão passa
  // pelo fluxo central: trava imediata (disabled real) e sem reenvio no 2º clique.
  bA.onclick = () => decidirAprovacao(sid, "sim", { viaCard: true });
  bR.onclick = () => decidirAprovacao(sid, "não", { viaCard: true });
  // Se esta aprovação já foi resolvida por outro componente, nasce travada.
  if (sid && aprovState[sid] && aprovState[sid] !== "pendente") {
    bA.disabled = true; bR.disabled = true; card.classList.add("resolvida");
  }
  card.appendChild(t); card.appendChild(bA); card.appendChild(bR);
  conversa.appendChild(card); rolar();
  return card;
}

// ---- Chamada única ao Runtime -----------------------------------------
async function processarTexto(texto) {
  // Sprint 9.1: toda mensagem pertence à conversa ativa (garante uma se faltar).
  if (!estado.conversationId) await novaConversa(false);
  const resp = await fetch("/process", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ texto: texto, origem: "dashboard",
                           conversation_id: estado.conversationId })
  });
  return await resp.json();
}

async function enviar(texto) {
  if (ocupado || !texto.trim()) return;
  ocupado = true; btnEnviar.disabled = true;
  trocarView("conversa");
  addMsg(texto, "user");
  try {
    const env = await processarTexto(texto);
    addMsg(textoDaResposta(env), "jarvis");
    if (env.status === "pendente_aprovacao")
      cardAprovacao(env.solicitacao && env.solicitacao.id);
  } catch (e) {
    addMsg("Não foi possível falar com o Runtime. Ele está rodando?", "sistema");
  } finally {
    ocupado = false; btnEnviar.disabled = false; entrada.focus();
    atualizarSidebar();   // atualiza a aba ativa sem recarregar a página
    atualizarPainelPlano(estado.conversationId);   // 9.3: cria/atualiza o painel do plano
  }
}

function enviarDaEntrada() {
  const t = entrada.value;
  if (!t.trim()) return;
  entrada.value = "";
  enviar(t);
}

btnEnviar.addEventListener("click", enviarDaEntrada);
entrada.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); enviarDaEntrada(); }
});

// ---- Abas (sidebar / main) --------------------------------------------
function atualizarSidebar() {
  if (estado.aba === "biblioteca") carregarBiblioteca();
  else if (estado.aba === "aprovacoes") carregarFila();
  else if (estado.aba === "historico") carregarHistorico();
  else carregarConversas();
}
document.querySelectorAll("#abas .aba").forEach(b => {
  b.onclick = () => {
    estado.aba = b.dataset.aba;
    document.querySelectorAll("#abas .aba").forEach(x => x.classList.toggle("ativa", x === b));
    atualizarSidebar();
  };
});
function trocarView(nome) {
  document.querySelectorAll("#main-abas .maba").forEach(b => b.classList.toggle("ativa", b.dataset.view === nome));
  document.querySelectorAll("#main .view").forEach(v => v.classList.remove("ativa"));
  const el = document.getElementById("view-" + nome);
  if (el) el.classList.add("ativa");
}
document.querySelectorAll("#main-abas .maba").forEach(b => { b.onclick = () => trocarView(b.dataset.view); });

// ---- Histórico ---------------------------------------------------------
function emojiStatus(s) {
  if (s === "sucesso") return "🟢";
  if (s === "pendente_aprovacao") return "🟠";
  if (s === "erro") return "🔴";
  if (s === "parcial") return "🟡";
  return "⚪";
}
function emojiAprovacao(a) {
  if (a === "aprovada") return "🟢";
  if (a === "recusada") return "🔴";
  return "🟠";
}
function labelAprovacao(a) {
  if (a === "aprovada") return "Aprovação aprovada";
  if (a === "recusada") return "Aprovação recusada";
  return "Aprovação pendente";
}
function horaDe(iso) {
  try { return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); }
  catch (e) { return ""; }
}
function grupoDe(iso) {
  try {
    const d = new Date(iso), h = new Date();
    return d.toDateString() === h.toDateString() ? "Hoje" : d.toLocaleDateString();
  } catch (e) { return ""; }
}

function renderSidebar(execs) {
  sidebarConteudo.innerHTML = "";
  if (!execs || !execs.length) {
    sidebarConteudo.innerHTML = '<div class="hint">Sem conversas ainda.</div>';
    return;
  }
  let grupoAtual = null;
  execs.forEach((e) => {
    const g = grupoDe(e.criado_em);
    if (g !== grupoAtual) {
      grupoAtual = g;
      const gh = document.createElement("div");
      gh.className = "grupo"; gh.textContent = g;
      sidebarConteudo.appendChild(gh);
    }
    const item = document.createElement("div");
    item.className = "item";
    const ap = e.approval_status;   // pendente | aprovada | recusada | null
    const top = document.createElement("div");
    top.className = "item-top";
    top.textContent = (ap ? emojiAprovacao(ap) : emojiStatus(e.status)) + " " +
      ((e.texto || "(sem texto)").trim() || "(sem texto)");
    const sub = document.createElement("div");
    sub.className = "item-sub";
    sub.textContent = horaDe(e.criado_em) +
      (ap ? " · " + emojiAprovacao(ap) + " " + labelAprovacao(ap) : "");
    item.appendChild(top); item.appendChild(sub);
    item.onclick = () => {
      document.querySelectorAll("#sidebar-conteudo .item.ativo").forEach(x => x.classList.remove("ativo"));
      item.classList.add("ativo");
      abrirExecucao(e);
    };
    sidebarConteudo.appendChild(item);
  });
}

async function carregarHistorico() {
  try {
    const r = await fetch("/executions");
    if (!r.ok) throw new Error("http " + r.status);
    const d = await r.json();
    renderSidebar(d.executions || []);
  } catch (e) {
    sidebarConteudo.innerHTML = '<div class="hint">Histórico indisponível (Runtime offline?).</div>';
  }
}

// ---- Conversas (chat contínuo, Sprint 9.1) ----------------------------
async function carregarConversas() {
  let convs = [];
  try {
    const r = await fetch("/conversations");
    if (r.ok) convs = (await r.json()).conversations || [];
  } catch (e) {}
  estado.conversas = convs;
  renderConversas(convs);
}

function renderConversas(convs) {
  sidebarConteudo.innerHTML = "";
  const btn = document.createElement("button");
  btn.className = "btn-nova"; btn.textContent = "+ Nova conversa";
  btn.onclick = () => novaConversa(true);
  sidebarConteudo.appendChild(btn);
  if (!convs || !convs.length) {
    const h = document.createElement("div");
    h.className = "hint"; h.textContent = "Nenhuma conversa ainda.";
    sidebarConteudo.appendChild(h);
    return;
  }
  convs.forEach((c) => {
    const item = document.createElement("div");
    item.className = "item" + (c.conversation_id === estado.conversationId ? " ativo" : "");
    const top = document.createElement("div");
    top.className = "item-top";
    top.textContent = "💬 " + ((c.titulo || "").trim() || "Nova conversa");
    const sub = document.createElement("div");
    sub.className = "item-sub"; sub.textContent = horaDe(c.atualizado_em);
    item.appendChild(top); item.appendChild(sub);
    item.onclick = () => abrirConversa(c.conversation_id);
    sidebarConteudo.appendChild(item);
  });
}

async function novaConversa(focar) {
  try {
    const r = await fetch("/conversations", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ origem: "dashboard" })
    });
    const c = await r.json();
    estado.conversationId = c.conversation_id;
  } catch (e) { return; }
  conversa.innerHTML = "";
  if (focar) { trocarView("conversa"); entrada.focus(); }
  if (estado.aba === "conversas") carregarConversas();
}

// Sprint 9.3 — painel SÓ-LEITURA do plano de estudo ativo, dentro da conversa.
// Aparece só quando há plano; usa o endpoint GET read-only; a alteração é por
// linguagem natural no chat (não há botão de edição nesta Sprint).
async function atualizarPainelPlano(convId) {
  const antigo = document.getElementById("plano-estudo");
  if (antigo) antigo.remove();
  if (!convId) return;
  let plans = [];
  try {
    const r = await fetch("/study/plans?conversation_id=" + encodeURIComponent(convId));
    if (r.ok) plans = (await r.json()).plans || [];
  } catch (e) { return; }
  const plano = plans.find((p) => p.status === "ativo") || plans[0];
  if (!plano) return;
  const etapas = plano.etapas || [];
  const total = plano.total_etapas != null ? plano.total_etapas : etapas.length;
  const feitas = plano.etapas_concluidas != null
    ? plano.etapas_concluidas : etapas.filter((e) => e.concluida).length;
  const pct = total ? Math.round((feitas / total) * 100) : 0;
  const concluido = plano.status === "concluido" || (total > 0 && feitas === total);
  const proxima = etapas.find((e) => !e.concluida);

  const el = document.createElement("div");
  el.className = "plano-estudo"; el.id = "plano-estudo";
  const topo = document.createElement("div"); topo.className = "pe-topo";
  const tema = document.createElement("span"); tema.className = "pe-tema";
  tema.textContent = "📚 Plano de estudos — " + (plano.tema || "estudo");
  const st = document.createElement("span");
  st.className = "pe-status" + (concluido ? " concluido" : "");
  st.textContent = concluido ? "concluído" : (plano.status || "ativo");
  topo.appendChild(tema); topo.appendChild(st); el.appendChild(topo);

  const barra = document.createElement("div"); barra.className = "pe-barra";
  const fill = document.createElement("i"); fill.style.width = pct + "%";
  barra.appendChild(fill); el.appendChild(barra);

  const resumo = document.createElement("div"); resumo.className = "pe-resumo";
  resumo.textContent = feitas + "/" + total + " etapas concluídas (" + pct + "%)"
    + (proxima ? " · Próxima: etapa " + proxima.etapa + " — " + (proxima.titulo || "") : "");
  el.appendChild(resumo);

  const ol = document.createElement("ol");
  etapas.forEach((e) => {
    const li = document.createElement("li");
    if (e.concluida) li.className = "feita";
    else if (proxima && e.etapa === proxima.etapa) li.className = "proxima";
    const ck = document.createElement("span"); ck.className = "pe-check";
    ck.textContent = e.concluida ? "✓" : "○"; li.appendChild(ck);
    const corpo = document.createElement("span");
    const t = document.createElement("span"); t.className = "pe-titulo";
    t.textContent = "Etapa " + e.etapa + ": " + (e.titulo || ""); corpo.appendChild(t);
    if (e.foco) {
      const f = document.createElement("span"); f.className = "pe-foco";
      f.textContent = " — " + e.foco; corpo.appendChild(f);
    }
    li.appendChild(corpo); ol.appendChild(li);
  });
  el.appendChild(ol);

  const dica = document.createElement("div"); dica.className = "pe-dica";
  dica.textContent = "Use o chat: “concluí a etapa 1”, “qual é meu progresso?”, "
    + "“o que falta estudar?”, “continue o plano”.";
  el.appendChild(dica);

  conversa.insertBefore(el, conversa.firstChild);
}

async function abrirConversa(id) {
  try {
    const r = await fetch("/conversations/" + encodeURIComponent(id));
    if (!r.ok) { addMsg("Conversa não encontrada.", "sistema"); return; }
    const conv = await r.json();
    estado.conversationId = conv.conversation_id;
    trocarView("conversa");
    conversa.innerHTML = "";
    // A mensagem guarda apenas o texto exibido (9.1.1); os detalhes do turno
    // continuam reconstruíveis pela execution (request_id → Biblioteca).
    (conv.mensagens || []).forEach((m) => {
      addMsg(m.texto || "", m.role === "user" ? "user" : "jarvis");
    });
    if (!(conv.mensagens || []).length)
      addMsg("Conversa vazia. Escreva a primeira mensagem.", "sistema");
    await atualizarPainelPlano(conv.conversation_id);   // 9.3: plano ativo (se houver)
    if (estado.aba === "conversas") renderConversas(estado.conversas);   // destaca a ativa
  } catch (e) {
    addMsg("Não foi possível abrir a conversa.", "sistema");
  }
}

async function abrirExecucao(exec) {
  try {
    const r = await fetch("/executions/" + encodeURIComponent(exec.request_id));
    if (!r.ok) { addMsg("Execução não encontrada.", "sistema"); return; }
    const rec = await r.json();
    const resultado = (rec.resposta || {}).resultado || {};
    // Hotfix 8.1.2: se é uma candidatura persistida, reconstruir o PAINEL COMPLETO
    // (não só o resumo) a partir do JSON — sem regenerar nada.
    if (rec.status === "sucesso" && resultado.tipo === "candidatura_assistida"
        && resultado.curriculo_adaptado) {
      abrirCandidatura(resultado);
      return;
    }
    trocarView("conversa");
    conversa.innerHTML = "";
    addMsg(rec.texto || "(sem texto)", "user");
    addMsg(textoDaResposta({ status: rec.status, resposta: rec.resposta || {} }), "jarvis");
    // Só mostra card ativo se a aprovação AINDA estiver pendente; senão, estado
    // final. Consulta o estado LOCAL (aprovState) além do persistido, para não
    // recriar botões ativos de uma aprovação já resolvida nesta sessão (Bug 2).
    if (rec.status === "pendente_aprovacao") {
      const sid = exec.solicitacao_id;
      const ap = (sid && aprovState[sid]) || exec.approval_status;
      if (ap === "aprovada") addMsg("✅ Esta ação já foi aprovada.", "sistema");
      else if (ap === "recusada") addMsg("⛔ Esta ação já foi recusada.", "sistema");
      else if (ap === "resolvendo") addMsg("Decisão em processamento…", "sistema");
      else cardAprovacao(sid);
    }
  } catch (e) {
    addMsg("Não foi possível abrir a execução.", "sistema");
  }
}

// ---- Biblioteca --------------------------------------------------------
async function carregarBiblioteca() {
  sidebarConteudo.innerHTML = '<div class="hint">carregando…</div>';
  let uploads = [], execs = [];
  try { uploads = (await (await fetch("/uploads")).json()).uploads || []; } catch (e) {}
  try { execs = (await (await fetch("/executions")).json()).executions || []; } catch (e) {}
  sidebarConteudo.innerHTML = "";
  const cvs = uploads.filter(u => u.slot === "curriculo");
  const vagas = uploads.filter(u => u.slot === "vaga");
  const cands = execs.filter(e => e.tipo === "candidatura_assistida");

  secaoBiblioteca("Currículos", cvs, (u) => reutilizarUpload(u, "curriculo"), (u) => "📄 " + u.nome, (u) => u.tipo.toUpperCase() + " · reutilizar");
  secaoBiblioteca("Vagas", vagas, (u) => reutilizarUpload(u, "vaga"), (u) => "📄 " + u.nome, (u) => u.tipo.toUpperCase() + " · reutilizar");
  secaoBiblioteca("Candidaturas", cands, (e) => abrirExecucao(e),
    (e) => "🟢 " + ((e.texto || "candidatura").trim() || "candidatura"),
    (e) => horaDe(e.criado_em) + " · abrir");
  if (!cvs.length && !vagas.length && !cands.length)
    sidebarConteudo.innerHTML = '<div class="hint">Envie um currículo/vaga na aba Candidatura para começar.</div>';
}

function secaoBiblioteca(titulo, itens, onClick, topFn, subFn) {
  if (!itens || !itens.length) return;
  const gh = document.createElement("div");
  gh.className = "grupo"; gh.textContent = titulo;
  sidebarConteudo.appendChild(gh);
  itens.forEach((it) => {
    const item = document.createElement("div");
    item.className = "item";
    const top = document.createElement("div");
    top.className = "item-top"; top.textContent = topFn(it);
    const sub = document.createElement("div");
    sub.className = "item-sub"; sub.textContent = subFn(it);
    item.appendChild(top); item.appendChild(sub);
    item.onclick = () => onClick(it);
    sidebarConteudo.appendChild(item);
  });
}

function reutilizarUpload(u, slot) {
  if (slot === "vaga") { estado.vaga = u; document.getElementById("vaga-nome").textContent = "📄 " + u.nome + " (substituir)"; }
  else { estado.cv = u; document.getElementById("cv-nome").textContent = "📄 " + u.nome + " (substituir)"; }
  trocarView("candidatura");
  document.getElementById("cand-aviso").textContent = "Reutilizando “" + u.nome + "”.";
}

// ---- Fila de Aprovações -----------------------------------------------
function ehDecisao(texto) {
  const n = (texto || "").trim().toLowerCase().replace(/[.!?]/g, "");
  return ["sim", "s", "não", "nao", "n"].includes(n);
}

// Bloqueador 6: uma aprovação por solicitacao_id (identidade estável). As execuções
// auxiliares "sim"/"não" continuam no histórico, mas NÃO viram itens independentes
// na fila nem duplicam contagens. O estado vem do approval_status (tabela approvals).
function dedupAprovacoes(execs) {
  const porSolic = {};
  (execs || []).forEach((e) => {
    if (!e.approval_status) return;                 // só execuções com aprovação
    const sid = e.solicitacao_id || e.request_id;
    const dec = ehDecisao(e.texto);
    if (!porSolic[sid]) { porSolic[sid] = { rep: e, status: e.approval_status }; return; }
    const cur = porSolic[sid];
    cur.status = e.approval_status;                 // mesmo sid → mesmo estado
    // representante estável: a solicitação ORIGINAL (não a decisão), a mais antiga.
    const repDec = ehDecisao(cur.rep.texto);
    if (repDec && !dec) cur.rep = e;
    else if (!dec && !repDec && (e.criado_em || "") < (cur.rep.criado_em || "")) cur.rep = e;
  });
  return Object.values(porSolic).map((x) => Object.assign({}, x.rep, { approval_status: x.status }));
}

async function carregarFila() {
  sidebarConteudo.innerHTML = '<div class="hint">carregando…</div>';
  let execs = [];
  try { execs = (await (await fetch("/executions")).json()).executions || []; }
  catch (e) { sidebarConteudo.innerHTML = '<div class="hint">Fila indisponível (Runtime offline?).</div>'; return; }
  sidebarConteudo.innerHTML = "";
  const itens = dedupAprovacoes(execs);
  const pend = itens.filter(e => e.approval_status === "pendente");
  const apr = itens.filter(e => e.approval_status === "aprovada");
  const rec = itens.filter(e => e.approval_status === "recusada");
  secaoFila("🟠 Pendentes", pend, true);
  secaoFila("🟢 Aprovadas", apr, false);
  secaoFila("🔴 Recusadas", rec, false);
  if (!pend.length && !apr.length && !rec.length)
    sidebarConteudo.innerHTML = '<div class="hint">Nenhuma aprovação registrada ainda.</div>';
}

function secaoFila(titulo, itens, acionavel) {
  if (!itens || !itens.length) return;
  const gh = document.createElement("div");
  gh.className = "grupo"; gh.textContent = titulo + " (" + itens.length + ")";
  sidebarConteudo.appendChild(gh);
  itens.forEach((e) => {
    const item = document.createElement("div");
    item.className = "item";
    const top = document.createElement("div");
    top.className = "item-top";
    top.textContent = emojiAprovacao(e.approval_status) + " " + ((e.texto || "ação sensível").trim() || "ação sensível");
    const sub = document.createElement("div");
    sub.className = "item-sub"; sub.textContent = horaDe(e.criado_em);
    const sid = e.solicitacao_id;
    if (sid) item.dataset.aprovSid = sid;        // mesma identidade do card (Bug 2)
    item.appendChild(top); item.appendChild(sub);
    top.onclick = () => abrirExecucao(e);
    if (acionavel) {
      const acoes = document.createElement("div");
      acoes.className = "item-acoes";
      const bA = document.createElement("button");
      bA.className = "btn-aprovar"; bA.textContent = "Aprovar";
      bA.onclick = (ev) => { ev.stopPropagation(); decidirAprovacao(sid, "sim", { viaCard: false }); };
      const bR = document.createElement("button");
      bR.className = "btn-recusar"; bR.textContent = "Recusar";
      bR.onclick = (ev) => { ev.stopPropagation(); decidirAprovacao(sid, "não", { viaCard: false }); };
      // Se já está resolvendo/resolvida nesta sessão, nasce travada.
      if (sid && aprovState[sid] && aprovState[sid] !== "pendente") {
        bA.disabled = true; bR.disabled = true; item.classList.add("resolvida");
      }
      acoes.appendChild(bA); acoes.appendChild(bR);
      item.appendChild(acoes);
    }
    sidebarConteudo.appendChild(item);
  });
}

// ---- Upload de documentos ---------------------------------------------
async function subirArquivo(input, slot) {
  const f = input.files && input.files[0];
  if (!f) return;
  const alvo = slot === "vaga" ? "vaga-nome" : "cv-nome";
  document.getElementById(alvo).textContent = "enviando " + f.name + "…";
  try {
    const r = await fetch("/upload", {
      method: "POST",
      headers: { "X-Filename": encodeURIComponent(f.name), "X-Slot": slot },
      body: f
    });
    const d = await r.json();
    if (!d.ok) {
      document.getElementById(alvo).textContent = "falhou: " + (d.erro || "erro");
      return;
    }
    if (slot === "vaga") estado.vaga = d; else estado.cv = d;
    document.getElementById(alvo).textContent = "📄 " + d.nome + " (substituir)";
    document.getElementById("cand-aviso").textContent = "";
    if (estado.aba === "biblioteca") carregarBiblioteca();
  } catch (e) {
    document.getElementById(alvo).textContent = "falha no upload";
  }
}
document.getElementById("file-cv").addEventListener("change", (e) => subirArquivo(e.target, "curriculo"));
document.getElementById("file-vaga").addEventListener("change", (e) => subirArquivo(e.target, "vaga"));

// ---- Análise + Geração de candidatura ---------------------------------
const btnAnalisar = document.getElementById("btn-analisar");
btnAnalisar.addEventListener("click", analisarCandidatura);

async function analisarCandidatura() {
  const aviso = document.getElementById("cand-aviso");
  if (!estado.cv) { aviso.textContent = "Envie um currículo primeiro."; return; }
  const vagaTxt = document.getElementById("vaga-texto").value.trim();
  if (!estado.vaga && !vagaTxt) { aviso.textContent = "Envie a vaga (arquivo) ou cole o texto."; return; }
  // Frase de conexão longa (>30 chars) com a palavra "vaga" colada ao caminho da
  // vaga: o extrator do pipeline classifica currículo/vaga pela janela de 30 chars
  // ANTES de cada caminho; assim o nome do currículo (ex.: "cv.pdf") não vaza para
  // a janela da vaga e nada é classificado errado.
  let texto = "prepare candidatura assistida usando o meu curriculo em " + estado.cv.caminho +
              " e considere a descricao da vaga que esta em ";
  texto += estado.vaga ? estado.vaga.caminho : vagaTxt;

  btnAnalisar.disabled = true; aviso.textContent = "Analisando… (pode levar alguns segundos)";
  try {
    const env = await processarTexto(texto);
    const res = (env.resposta || {}).resultado || {};
    if (env.status === "sucesso" && res.tipo === "candidatura_assistida") {
      estado.pacote = res;
      renderAnalise(res);
      document.getElementById("gerar-area").classList.remove("oculto");
      document.getElementById("candidatura-gerada").classList.add("oculto");
      document.getElementById("btn-enviar-cand").classList.add("oculto");
      aviso.textContent = "";
    } else {
      const r = env.resposta || {};
      renderErroAnalise(r.mensagem || res.mensagem || (r.lacunas || []).join(", ") || "Não foi possível analisar.");
      aviso.textContent = "";
    }
  } catch (e) {
    renderErroAnalise("Não foi possível falar com o Runtime.");
    aviso.textContent = "";
  } finally {
    btnAnalisar.disabled = false;
    atualizarSidebar();
  }
}

function ul(itens) {
  if (!itens || !itens.length) return '<div class="arq">—</div>';
  return '<ul class="lista">' + itens.map(x => "<li>" + esc(x) + "</li>").join("") + "</ul>";
}
function chips(itens, cls) {
  if (!itens || !itens.length) return '<div class="arq">—</div>';
  return '<div class="chips">' + itens.map(x => '<span class="chip ' + cls + '">' + esc(x) + "</span>").join("") + "</div>";
}

function blocoFontesValidacao(pkg) {
  const val = pkg.validacao || {};
  const obs = pkg.observacoes || [];
  // Fallbacks aplicados = observações que descrevem descartes/substituições.
  const fallbacks = obs.filter(o => /descartad|fallback|substitu|mantid/i.test(o));
  const outros = obs.filter(o => !fallbacks.includes(o));
  const okFactual = (val.ok !== false) && fallbacks.length === 0;
  let valHtml;
  if (okFactual) {
    valHtml = "<div class='chip ok'>✅ Aprovada</div>";
  } else {
    valHtml = "<div class='chip falta'>⚠ Conteúdo corrigido por fallback</div>" + ul(fallbacks);
  }
  const revisao = pkg.requer_aprovacao_humana
    ? "<div class='arq'>⚠ Rascunho: exige revisão e aprovação humana antes de qualquer envio.</div>"
    : "";
  const avisosLista = outros.length ? ("<h3>Avisos</h3>" + ul(outros)) : "";
  return "<h3>Fontes utilizadas</h3>" + ul(pkg.fontes || []) +
         "<h3>Validação factual</h3>" + valHtml +
         avisosLista +
         "<h3>Revisão humana</h3>" + (revisao || "<div class='arq'>—</div>");
}

function renderAnalise(pkg) {
  const m = pkg.match || {};
  const gaps = (pkg.gaps || []).filter(g => !g.presente_no_candidato).map(g => g.requisito || g.tecnologia);
  const fracos = (pkg.lacunas && pkg.lacunas.length) ? pkg.lacunas : gaps;
  const el = document.getElementById("analise");
  el.classList.remove("oculto");
  el.innerHTML =
    "<h2>2 · Análise</h2>" +
    '<div class="compat">' + esc(pkg.compatibilidade || "?") + ' <small>compatibilidade</small></div>' +
    "<h3>Tecnologias encontradas</h3>" + chips(m.tecnologias_comprovadas || [], "ok") +
    "<h3>Tecnologias ausentes</h3>" + chips(m.tecnologias_ausentes || [], "falta") +
    "<h3>Pontos fortes</h3>" + ul(pkg.pontos_fortes || []) +
    "<h3>Pontos fracos</h3>" + ul(fracos) +
    "<h3>Recomendações</h3>" + ul(pkg.recomendacoes || []) +
    "<hr style='border:0;border-top:1px solid #23262d;margin:14px 0'>" +
    blocoFontesValidacao(pkg);
}

function renderErroAnalise(msg) {
  const el = document.getElementById("analise");
  el.classList.remove("oculto");
  el.innerHTML = "<h2>2 · Análise</h2><div class='arq'>⚠ " + esc(msg) + "</div>";
  document.getElementById("gerar-area").classList.add("oculto");
}

function renderCandidaturaGerada(pkg) {
  // Currículo adaptado JÁ traz os níveis originais preservados (nivel_original),
  // pois é o texto persistido pelo pipeline — nada é regenerado aqui.
  const el = document.getElementById("candidatura-gerada");
  el.classList.remove("oculto");
  el.innerHTML =
    "<h3>Currículo adaptado</h3><pre class='doc'>" + esc(pkg.curriculo_adaptado || "—") + "</pre>" +
    "<h3>Mensagem de apresentação</h3><pre class='doc'>" + esc(pkg.mensagem_apresentacao || "—") + "</pre>" +
    "<h3>Perguntas previstas</h3>" + ul(pkg.perguntas_entrevista || []) +
    "<h3>Recomendações</h3>" + ul(pkg.recomendacoes || []);
}

document.getElementById("btn-gerar").addEventListener("click", () => {
  const pkg = estado.pacote; if (!pkg) return;
  renderCandidaturaGerada(pkg);
  document.getElementById("btn-enviar-cand").classList.remove("oculto");
});

document.getElementById("btn-enviar-cand").addEventListener("click", () => {
  enviar("envie minha candidatura para esta vaga");
});

// Reabre uma candidatura PERSISTIDA (Biblioteca/Histórico) reconstruindo o painel
// completo a partir do JSON — SEM /process, SEM Ollama, SEM recalcular match.
// Hotfix 8.1.2.
function abrirCandidatura(pkg) {
  estado.pacote = pkg;
  trocarView("candidatura");
  renderAnalise(pkg);                       // compatibilidade, tecnologias, fontes, validação, avisos, revisão
  document.getElementById("gerar-area").classList.remove("oculto");
  renderCandidaturaGerada(pkg);             // currículo (com níveis), mensagem, perguntas, recomendações
  document.getElementById("btn-enviar-cand").classList.remove("oculto");
  document.getElementById("cand-aviso").textContent = "Candidatura reaberta da biblioteca (dados persistidos).";
}

// ---- Status do Runtime -------------------------------------------------
async function checarStatus() {
  try {
    const r = await fetch("/health");
    const h = await r.json();
    if (h.online) {
      elStatus.textContent = "🟢 Online · Versão " + (h.versao || "?") +
        " · Persistência " + (h.persistencia ? "ok" : "indisponível");
    } else {
      elStatus.textContent = "🔴 Offline · Versão " + (h.versao || "?");
    }
  } catch (e) {
    elStatus.textContent = "🔴 Offline";
  }
}

async function iniciarChat() {
  await carregarConversas();
  const convs = estado.conversas || [];
  if (convs.length) {
    await abrirConversa(convs[0].conversation_id);   // seleciona a mais recente
  } else {
    await novaConversa(false);                        // ou cria a primeira
  }
  if (estado.aba === "conversas") carregarConversas();
}

// ---- Grafo (Sprint 6): visualização READ-ONLY de conexões -------------
// Representa visualmente contratos já homologados (/graph/*). Nunca escreve, nunca
// promove, nunca esconde origin. Layout determinístico (vizinhos ordenados por id).
let grafoRels = [], grafoNodes = {};
function grafoAviso(t){ document.getElementById("grafo-aviso").textContent = t || ""; }
function grafoDetalheLimpar(){ const d=document.getElementById("grafo-detalhe"); d.classList.add("oculto"); d.innerHTML=""; }
async function carregarGrafo(id){
  id = (id||"").trim();
  grafoDetalheLimpar();
  if(!id){ grafoAviso("Informe o ID de uma entidade (ex.: ent-…)."); return; }
  grafoAviso("carregando…");
  const canvas = document.getElementById("grafo-canvas");
  let center, data;
  try {
    const rc = await fetch("/graph/entities/" + encodeURIComponent(id));
    if(rc.status === 404){ grafoAviso("Entidade não encontrada."); canvas.innerHTML=""; return; }
    if(!rc.ok){ grafoAviso("Erro ao consultar a entidade (Runtime offline?)."); return; }
    center = await rc.json();
    const rn = await fetch("/graph/neighbors?entity=" + encodeURIComponent(id) + "&direction=both");
    if(!rn.ok){ grafoAviso("Erro ao consultar vizinhos (Runtime offline?)."); return; }
    data = await rn.json();
  } catch(e){ grafoAviso("Falha de conexão com o Runtime. Verifique se está online."); return; }
  grafoAviso("");
  document.getElementById("grafo-id").value = id;
  renderGrafo(center, data);
}
function renderGrafo(center, data){
  const canvas = document.getElementById("grafo-canvas");
  grafoRels = (data.relations||[]).slice().sort((a,b)=> a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  grafoNodes = {};
  grafoNodes[center.id] = center;
  (data.neighbors||[]).forEach(n => { grafoNodes[n.id] = n; });
  if(grafoRels.length === 0){
    canvas.innerHTML = "<div class='hint'>Sem conexões para <b>"+esc(center.name||center.id)+"</b>.</div>";
    return;
  }
  // posições: centro fixo; vizinhos únicos em círculo, ordem determinística por id
  const cx=210, cy=175, R=120;
  const vizinhos = [...new Set(grafoRels.map(r => r.src===center.id ? r.dst : r.src))].sort();
  const pos = {}; pos[center.id] = [cx, cy];
  vizinhos.forEach((vid,i) => {
    const ang = -Math.PI/2 + (i * 2*Math.PI / vizinhos.length);
    pos[vid] = [cx + R*Math.cos(ang), cy + R*Math.sin(ang)];
  });
  let svg = "<svg width='100%' viewBox='0 0 420 350' style='max-height:340px'>";
  grafoRels.forEach((r,idx) => {
    const outro = (r.src===center.id) ? r.dst : r.src;
    const [x1,y1]=pos[center.id], [x2,y2]=pos[outro]||[cx,cy];
    const ativo = (r.status_efetivo === "active");
    const cor = ativo ? "#3a7bd5" : "#8a6d3b";
    const traco = ativo ? "" : "stroke-dasharray='5 4'";
    svg += "<line data-rel='"+idx+"' x1='"+x1+"' y1='"+y1+"' x2='"+x2+"' y2='"+y2+"' stroke='"+cor+"' stroke-width='2' "+traco+" style='cursor:pointer'/>";
    const mx=(x1+x2)/2, my=(y1+y2)/2 - (idx%2? 8:-8);
    svg += "<text data-rel='"+idx+"' x='"+mx+"' y='"+my+"' fill='#c9c9c9' font-size='10' text-anchor='middle' style='cursor:pointer'>"+esc(r.relation_type)+(ativo?"":" (proposta)")+"</text>";
  });
  Object.keys(pos).forEach(nid => {
    const [x,y]=pos[nid]; const n=grafoNodes[nid]||{id:nid}; const centro=(nid===center.id);
    svg += "<circle data-node='"+esc(nid)+"' cx='"+x+"' cy='"+y+"' r='"+(centro?9:7)+"' fill='"+(centro?"#1f6feb":"#2a2f37")+"' stroke='#5a6472' style='cursor:pointer'/>";
    svg += "<text data-node='"+esc(nid)+"' x='"+x+"' y='"+(y-12)+"' fill='#e6e6e6' font-size='11' text-anchor='middle' style='cursor:pointer'>"+esc((n.name||nid).slice(0,22))+"</text>";
    svg += "<text x='"+x+"' y='"+(y+18)+"' fill='#8a9099' font-size='9' text-anchor='middle'>"+esc(n.type||"")+"</text>";
  });
  svg += "</svg>";
  svg += "<div class='hint'>Clique num nó para navegar; numa conexão para ver detalhes. Linha tracejada = proposta (não é fato).</div>";
  canvas.innerHTML = svg;
  canvas.querySelectorAll("[data-node]").forEach(el => el.onclick = () => carregarGrafo(el.getAttribute("data-node")));
  canvas.querySelectorAll("[data-rel]").forEach(el => el.onclick = () => mostrarDetalheRel(parseInt(el.getAttribute("data-rel"),10)));
}
function mostrarDetalheRel(idx){
  const r = grafoRels[idx]; if(!r) return;
  const d = document.getElementById("grafo-detalhe");
  const sname = (grafoNodes[r.src]||{}).name || r.src;
  const dname = (grafoNodes[r.dst]||{}).name || r.dst;
  const proposta = (r.status_efetivo === "proposed");
  let h = "<h2>Conexão</h2>";
  if(proposta) h += "<div class='arq'>⚠ PROPOSTA — conhecimento ainda não aprovado (não é fato).</div>";
  h += "<div class='hint'>"+esc(sname)+" — <b>"+esc(r.relation_type)+"</b> → "+esc(dname)+"</div>";
  h += "<ul>";
  h += "<li>origin: <b>"+esc(r.origin)+"</b></li>";
  h += "<li>status: "+esc(r.status)+" · status_efetivo: <b>"+esc(r.status_efetivo)+"</b></li>";
  h += "<li>confidence: "+esc(r.confidence)+"</li>";
  h += "</ul>";
  h += "<div class='hint'>Proveniência / evidência:</div><ul>";
  (r.evidence||[]).forEach(ev => {
    const partes = [];
    if(ev.kind) partes.push("kind="+esc(ev.kind));
    if(ev.source_id) partes.push("source="+esc(ev.source_id));
    if(ev.chunk_id) partes.push("chunk="+esc(ev.chunk_id));
    if(ev.locator) partes.push("locator="+esc(JSON.stringify(ev.locator)));
    if(ev.mkb_ref) partes.push("mkb_ref="+esc(ev.mkb_ref));
    h += "<li>"+partes.join(" · ")+"</li>";
  });
  if(!(r.evidence||[]).length) h += "<li class='hint'>(sem evidência registrada)</li>";
  h += "</ul>";
  d.innerHTML = h; d.classList.remove("oculto");
}
document.getElementById("grafo-carregar").onclick = () => carregarGrafo(document.getElementById("grafo-id").value);
document.getElementById("grafo-id").addEventListener("keydown", e => { if(e.key==="Enter") carregarGrafo(e.target.value); });
document.getElementById("grafo-canvas").innerHTML = "<div class='hint'>Informe o ID de uma entidade e clique em “Carregar vizinhos”.</div>";

checarStatus();
iniciarChat();
</script>
</body>
</html>
"""


def _runtime_url(base: str) -> str:
    return base.rstrip("/")


def _sanitizar_nome(nome: str) -> str:
    """Nome de arquivo seguro: só o basename, sem separadores nem caracteres
    perigosos. Evita path traversal (o binário é gravado dentro do uploads_dir)."""
    nome = os.path.basename(unquote(nome or "").replace("\\", "/")).strip()
    nome = re.sub(r"[^A-Za-z0-9._-]+", "_", nome).strip("._") or "arquivo"
    return nome[:120]


def _slot_valido(slot: str) -> str:
    slot = (slot or "").strip().lower()
    return slot if slot in _SLOTS else "curriculo"


class _Handler(BaseHTTPRequestHandler):
    server_version = "jarvis-dashboard/8.0"
    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, *args):
        return

    def _responder(self, code, corpo, tipo="application/json; charset=utf-8"):
        if isinstance(corpo, (dict, list)):
            corpo = json.dumps(corpo, ensure_ascii=False)
        dados = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
        self.send_response(code)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    # -- GET: página + health + histórico/biblioteca/fila (proxy) --------
    def do_GET(self):   # noqa: N802
        caminho = self.path.split("?", 1)[0]
        if caminho in ("/", "/index.html"):
            self._responder(200, INDEX_HTML, "text/html; charset=utf-8")
        elif caminho == "/health":
            self._responder(200, self._health())
        elif caminho == "/uploads":
            self._responder(200, self._listar_uploads())
        elif caminho == "/executions" or caminho.startswith("/executions/"):
            code, dados = self._proxy_get(caminho)   # histórico/biblioteca/fila: proxy
            self._responder(code, dados)
        elif caminho == "/conversations" or caminho.startswith("/conversations/"):
            code, dados = self._proxy_get(caminho)   # chat contínuo (Sprint 9.1): proxy
            self._responder(code, dados)
        elif caminho == "/study/plans" or caminho.startswith("/study/plans/"):
            code, dados = self._proxy_get(self.path)  # planos de estudo (9.3): query preservada
            self._responder(code, dados)
        elif caminho == "/memory":
            code, dados = self._proxy_get(self.path)  # visão agregada (9.4): query preservada
            self._responder(code, dados)
        elif caminho.startswith("/graph/"):
            # Sprint 6 — visualização de conexões: PROXY read-only dos endpoints /graph/* do
            # runtime (entities/relations/neighbors/path). Query preservada. Nenhuma mutação.
            code, dados = self._proxy_get(self.path)
            self._responder(code, dados)
        else:
            self._responder(404, {"erro": "nao_encontrado"})

    def _proxy_get(self, caminho: str):
        try:
            with urllib.request.urlopen(self.server.jarvis_runtime + caminho,
                                        timeout=_TIMEOUT_HEALTH) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
        except (urllib.error.URLError, OSError):
            return 502, json.dumps(
                {"erro": "runtime_indisponivel", "executions": []},
                ensure_ascii=False).encode("utf-8")

    def _health(self) -> dict:
        base = self.server.jarvis_runtime
        try:
            with urllib.request.urlopen(base + "/health", timeout=_TIMEOUT_HEALTH) as r:
                h = json.loads(r.read().decode("utf-8"))
            return {"online": True, "service": h.get("service", "jarvis-local"),
                    "persistencia": h.get("persistencia", False), "versao": RUNTIME_VERSION}
        except (urllib.error.URLError, ValueError, OSError):
            return {"online": False, "versao": RUNTIME_VERSION}

    def _listar_uploads(self) -> dict:
        """Lista os arquivos enviados (biblioteca). Dados de arquivo em disco —
        nunca binários no SQLite. Slot vem do subdiretório."""
        base = self.server.jarvis_uploads
        itens = []
        for slot in _SLOTS:
            d = os.path.join(base, slot)
            try:
                nomes = os.listdir(d)
            except OSError:
                continue
            for nome in nomes:
                p = os.path.join(d, nome)
                if not os.path.isfile(p):
                    continue
                ext = os.path.splitext(nome)[1].lower()
                if ext not in _EXT_OK:
                    continue
                try:
                    mtime = os.stat(p).st_mtime
                except OSError:
                    mtime = 0
                itens.append({"nome": nome, "tipo": ext.lstrip("."),
                              "slot": slot, "caminho": os.path.abspath(p),
                              "mtime": mtime})
        itens.sort(key=lambda x: x["mtime"], reverse=True)
        return {"uploads": itens}

    # -- POST: /process (proxy) e /upload (grava em disco) ---------------
    def do_POST(self):  # noqa: N802
        try:
            caminho = self.path.split("?", 1)[0]
            if caminho == "/upload":
                self._upload()
                return
            if caminho == "/conversations":                     # criar conversa (proxy)
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except (TypeError, ValueError):
                    length = 0
                body = self.rfile.read(length) if 0 < length <= MAX_BODY_BYTES else b"{}"
                code, dados = self._proxy_post("/conversations", body)
                self._responder(code, dados)
                return
            if caminho != "/process":
                self._responder(404, {"erro": "nao_encontrado"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                length = 0
            if length > MAX_BODY_BYTES:
                self._responder(413, {"status": "erro", "erro": "corpo_muito_grande"})
                return
            body = self.rfile.read(length) if length > 0 else b"{}"
            code, dados = self._proxy_process(body)
            self._responder(code, dados)
        except Exception:   # noqa: BLE001 — nunca vaza traceback
            self._responder(500, {"status": "erro", "erro": "erro_dashboard"})

    def _upload(self):
        """Recebe um arquivo (corpo cru; nome/slot nos headers) e o grava em disco.
        O dashboard NÃO parseia o documento — quem lê é o DocumentReader, dentro do
        pipeline, quando o caminho for processado por `POST /process`."""
        nome = _sanitizar_nome(self.headers.get("X-Filename") or "")
        slot = _slot_valido(self.headers.get("X-Slot"))
        ext = os.path.splitext(nome)[1].lower()
        if ext not in _EXT_OK:
            self._responder(400, {"ok": False, "erro": "tipo_nao_suportado"})
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        if length <= 0:
            self._responder(400, {"ok": False, "erro": "arquivo_vazio"})
            return
        if length > MAX_UPLOAD_BYTES:
            # descarta o corpo cedo e recusa
            self._responder(413, {"ok": False, "erro": "arquivo_muito_grande"})
            return
        dados = self.rfile.read(length)
        destino_dir = os.path.join(self.server.jarvis_uploads, slot)
        try:
            os.makedirs(destino_dir, exist_ok=True)
            destino = os.path.join(destino_dir, nome)
            with open(destino, "wb") as f:
                f.write(dados)
        except OSError:
            self._responder(500, {"ok": False, "erro": "falha_ao_salvar"})
            return
        self._responder(200, {"ok": True, "nome": nome, "tipo": ext.lstrip("."),
                              "slot": slot, "caminho": os.path.abspath(destino)})

    def _proxy_post(self, caminho: str, body: bytes):
        """Encaminha um POST genérico ao Runtime (ex.: /conversations)."""
        req = urllib.request.Request(
            self.server.jarvis_runtime + caminho, data=body, method="POST",
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=_TIMEOUT_HEALTH) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
        except (urllib.error.URLError, OSError):
            return 502, json.dumps({"erro": "runtime_indisponivel"},
                                   ensure_ascii=False).encode("utf-8")

    def _proxy_process(self, body: bytes):
        req = urllib.request.Request(
            self.server.jarvis_runtime + "/process", data=body, method="POST",
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=_TIMEOUT_PROCESS) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:          # repassa o envelope de erro do Runtime
            return e.code, e.read()
        except (urllib.error.URLError, OSError):
            return 502, json.dumps(
                {"status": "erro", "erro": "runtime_indisponivel",
                 "resposta": {"status": "erro", "erro": "runtime_indisponivel",
                              "resultado": {"mensagem": "Runtime indisponível."}}},
                ensure_ascii=False).encode("utf-8")


def _uploads_padrao(uploads_dir: str = None) -> str:
    """Diretório de uploads. Contrato único: `JARVIS_UPLOADS_DIR` (plural).
    Compatibilidade temporária com o nome singular `JARVIS_UPLOAD_DIR`.
    Precedência: argumento explícito > JARVIS_UPLOADS_DIR (plural) >
    JARVIS_UPLOAD_DIR (singular, legado) > default cwd/data/uploads."""
    base = (uploads_dir
            or os.environ.get("JARVIS_UPLOADS_DIR")
            or os.environ.get("JARVIS_UPLOAD_DIR")     # legado (singular)
            or os.path.join(os.getcwd(), "data", "uploads"))
    return os.path.abspath(base)


def criar_servidor(host: str = HOST_PADRAO, port: int = PORT_PADRAO,
                   runtime_url: str = RUNTIME_PADRAO,
                   uploads_dir: str = None) -> ThreadingHTTPServer:
    """Cria o servidor do dashboard (não inicia o loop). bind apenas local."""
    servidor = ThreadingHTTPServer((host, port), _Handler)
    servidor.jarvis_runtime = _runtime_url(runtime_url)
    servidor.jarvis_uploads = _uploads_padrao(uploads_dir)
    try:
        os.makedirs(servidor.jarvis_uploads, exist_ok=True)
    except OSError:
        pass
    servidor.timeout = 30
    return servidor


def servir(host: str = HOST_PADRAO, port: int = PORT_PADRAO,
           runtime_url: str = RUNTIME_PADRAO, uploads_dir: str = None) -> int:
    servidor = criar_servidor(host, port, runtime_url, uploads_dir)
    h, p = servidor.server_address[0], servidor.server_address[1]
    print(f"[jarvis-dashboard] em http://{h}:{p}  →  Runtime {servidor.jarvis_runtime}\n"
          f"Uploads: {servidor.jarvis_uploads}\n"
          f"Abra http://{h}:{p} no navegador. Ctrl-C para encerrar.")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando dashboard.")
    finally:
        servidor.server_close()
    return 0


def main(argv: list) -> int:
    host, port = HOST_PADRAO, PORT_PADRAO
    runtime_url = os.environ.get("JARVIS_RUNTIME_URL", RUNTIME_PADRAO)
    uploads_dir = None
    args = argv[1:]
    for i, a in enumerate(args):
        if a == "--port" and i + 1 < len(args):
            try:
                port = int(args[i + 1])
            except ValueError:
                print("porta inválida", file=sys.stderr)
                return 2
        elif a == "--host" and i + 1 < len(args):
            host = args[i + 1]
        elif a == "--runtime" and i + 1 < len(args):
            runtime_url = args[i + 1]
        elif a == "--uploads" and i + 1 < len(args):
            uploads_dir = args[i + 1]
    return servir(host, port, runtime_url, uploads_dir)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
