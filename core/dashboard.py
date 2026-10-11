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

M1A.3 (DEC-068/DEC-074): a borda local de `core/web_boundary.py` roda antes de TODAS as
rotas (página, leituras, proxies e `/upload`); o proxy monta cada requisição ao Runtime no
servidor, sem repassar Origin/Sec-Fetch-*/Referer do navegador.

Sprint 8 — o upload grava o arquivo em disco e o pipeline o lê pelo CAMINHO
(o binário NUNCA trafega no /process nem é gravado no SQLite). Runtime e Dashboard
compartilham o sistema de arquivos local (ambos rodam na máquina do usuário).

Uso:
    python3 -m core.dashboard                      # 127.0.0.1:3000 → Runtime :8765
    python3 -m core.dashboard --port 3000 --runtime http://127.0.0.1:8765
    python3 -m core.dashboard --uploads /caminho/para/uploads
"""
from __future__ import annotations

import http.client
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote

from .runtime import RUNTIME_VERSION, CorpoLimitado
from .file_boundary import EXTENSOES_UPLOAD_LEGADO, normalizar_raiz, sanitizar_nome_legado
from .raizes_locais import raiz_uploads
from .upload_seguro import gravar_upload, preparar_raiz_uploads
from .web_boundary import HOSTS_PERMITIDOS, SUPERFICIE_DASHBOARD, avaliar_requisicao

HOST_PADRAO = "127.0.0.1"          # nunca 0.0.0.0
PORT_PADRAO = 3000
RUNTIME_PADRAO = "http://127.0.0.1:8765"
MAX_BODY_BYTES = 256 * 1024          # limite do /process (só texto)
MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # limite do /upload (arquivo em disco)
_TIMEOUT_HEALTH = 5
# O proxy /process deve esperar MAIS que o pior caso do runtime, senão desiste antes
# de a resposta ficar pronta (o browser fica sem retorno até F5). Pior caso do runtime:
# busca web (~30s: 15s × 2 endpoints) + síntese do Ollama (client default 120s) + folga.
# Corrige a inversão de timeout (proxy 120 = teto do Ollama) que causava `[erro]`.
_TIMEOUT_PROCESS = 180
# Sprint 2.1 — o briefing consulta até 6 fontes em sequência, cada uma com prazo de 5 s
# (BriefingRequest padrão): o proxy espera mais que esse pior caso.
_TIMEOUT_BRIEFING = 45
# M1C.2 (DEC-076): prazo por operação de socket do upload de anexo (até 15 MiB, só loopback).
_TIMEOUT_ANEXO = 60
_ROTA_ANEXOS = re.compile(r"/conversations/[^/]+/attachments")
_SLOTS = ("curriculo", "vaga", "fonte")   # 'fonte': ingestão genérica pela UI (Sprint 11)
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
  .item { padding: 8px 8px; border-radius: 8px; display: flex; align-items: center; gap: 6px; }
  .item:hover { background: #171a21; }
  .item.ativo { background: #1b2330; }
  .item-info { flex: 1; min-width: 0; cursor: pointer; }
  .item-top { font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .item-sub { font-size: 11px; color: #8a9099; margin-top: 2px; }
  .item-del { flex: 0 0 auto; background: transparent; border: 0; color: #8a9099; cursor: pointer;
              font-size: 13px; padding: 4px 6px; border-radius: 6px; opacity: .55; }
  .item-del:hover, .item-del:focus-visible { opacity: 1; background: #3a1d1d; color: #ff8a8a; }
  .hint { color: #6b7280; font-size: 12px; padding: 12px 8px; }
  #main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
  #main-abas { display: flex; gap: 4px; padding: 8px 12px 0; border-bottom: 1px solid #23262d; }
  #main-abas .maba { background: none; border: 0; color: #8a9099; padding: 8px 12px;
                     font-size: 13px; cursor: pointer; border-bottom: 2px solid transparent; }
  #main-abas .maba.ativa { color: #e6e6e6; border-bottom-color: #1f6feb; }
  #modo-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 8px 16px 0; }
  .modo-label { font-size: 12px; color: #8a9099; }
  #modo-conversa { background: #12141a; color: #e6e6e6; border: 1px solid #262a33;
                   border-radius: 8px; padding: 5px 8px; font-size: 13px; cursor: pointer; }
  #modo-conversa:focus-visible { outline: 2px solid #1f6feb; outline-offset: 1px; }
  .modo-ajuda { order: 1; flex-basis: 100%; font-size: 12px; color: #8a9099; }
  .modo-ajuda:empty { display: none; }
  .view { flex: 1; overflow-y: auto; min-height: 0; display: none; }
  .view.ativa { display: block; }
  #conversa { padding: 16px; display: flex; flex-direction: column; gap: 10px; }
  .msg { max-width: 780px; padding: 10px 12px; border-radius: 10px; white-space: pre-wrap;
         word-wrap: break-word; line-height: 1.4; font-size: 14px; }
  .user { align-self: flex-end; background: #1f6feb; color: #fff; }
  .jarvis { align-self: flex-start; background: #1b1e26; border: 1px solid #262a33; }
  .sistema { align-self: center; color: #9aa0a6; font-size: 12px; }
  /* Loader "Jarvis está pensando ● ● ●" durante o processamento (CSS nativo). */
  .loader { align-self: flex-start; background: #1b1e26; border: 1px solid #262a33;
            color: #9aa0a6; font-size: 13px; display: flex; align-items: center; gap: 8px; }
  .loader .dots { display: inline-flex; gap: 4px; }
  .loader .dots i { width: 6px; height: 6px; border-radius: 50%; background: #6b7280;
                    display: inline-block; animation: jd 1.2s infinite ease-in-out both; }
  .loader .dots i:nth-child(2){ animation-delay: .18s; }
  .loader .dots i:nth-child(3){ animation-delay: .36s; }
  @keyframes jd { 0%,80%,100%{ transform: scale(.6); opacity:.4 } 40%{ transform: scale(1); opacity:1 } }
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
  /* Morning Briefing (Sprint 2.1) — card efêmero na conversa; cor por estado da seção */
  #btn-briefing { margin-left: auto; padding: 5px 10px; font-size: 13px; }
  .briefing { align-self: stretch; max-width: 780px; background: #10161f;
              border: 1px solid #23324a; border-radius: 12px; padding: 14px; }
  .briefing .bf-topo { font-weight: 600; font-size: 14px; }
  .briefing .bf-sub { font-size: 12px; color: #9aa0a6; margin: 2px 0 10px; }
  .briefing .bf-sec { border-left: 3px solid #3a3f4b; padding: 6px 10px; margin: 6px 0;
                      font-size: 13px; }
  .briefing .bf-meta, .briefing .bf-msg { font-size: 12px; color: #9aa0a6; }
  .briefing ul { margin: 4px 0 0; padding-left: 18px; }
  .briefing a { color: #79c0ff; }
  .bf-badge { font-size: 11px; padding: 1px 8px; border-radius: 999px; border: 1px solid #3a3f4b;
              color: #9aa0a6; margin-right: 4px; }
  .bf-sec[data-status="ok"] { border-left-color: #2ea043; }
  .bf-badge[data-status="ok"] { color: #6ee7a0; border-color: #1c6b2c; }
  .bf-sec[data-status="empty"] { border-left-color: #6b7280; }
  .bf-sec[data-status="unavailable"] { border-left-color: #d29922; }
  .bf-badge[data-status="unavailable"] { color: #f0d890; border-color: #6b5a12; }
  .bf-sec[data-status="error"] { border-left-color: #da3633; }
  .bf-badge[data-status="error"] { color: #ff9d9d; border-color: #5c2020; }
  .bf-badge.bf-marca { color: #e6e6e6; border-style: dashed; }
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
           display: flex; flex-direction: column; gap: 6px; }
  .composer { display: flex; gap: 8px; align-items: flex-end; }
  /* M1C.4 (DEC-079) — anexos da conversa: 📎, prateleira de chips e indicador 🔒 Local. */
  #btn-anexar { border: 1px solid #2b2f38; border-radius: 10px; padding: 0 12px; height: 44px;
                font-size: 13px; background: #1a1d24; color: #e6e6e6; cursor: pointer;
                white-space: nowrap; }
  #btn-anexar[aria-disabled="true"] { opacity: .5; cursor: default; }
  #btn-anexar:focus-visible, .anexo-chip:focus-visible, .anexo-remover:focus-visible {
    outline: 2px solid #1f6feb; outline-offset: 2px; }
  .anexar-ajuda, .anexos-aviso { font-size: 12px; color: #8a9099; }
  .anexar-ajuda:empty, .anexos-aviso:empty { display: none; }
  .anexos-lista { list-style: none; margin: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px; }
  .anexos-lista:empty { display: none; }
  .anexo { display: inline-flex; align-items: stretch; max-width: 100%; }
  .anexo-chip { font: inherit; font-size: 12px; padding: 4px 10px; border-radius: 999px 0 0 999px;
                border: 1px solid #2b2f38; background: #1a1d24; color: #c9ced6; min-height: 26px;
                max-width: 420px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  button.anexo-chip { cursor: pointer; }
  .anexo-chip.selecionado { border-color: #1f6feb; background: #10233f; color: #e6e6e6;
                            font-weight: 600; }
  .anexo-chip.erro { border-color: #5c2020; background: #3a1414; color: #ff9d9d;
                     white-space: normal; }
  .anexo-chip[aria-disabled="true"] { opacity: .6; cursor: default; }
  .anexo-chip.so { border-radius: 999px; }
  .anexo-remover { font: inherit; font-size: 12px; min-width: 26px; min-height: 26px;
                   border: 1px solid #2b2f38; border-left: 0; border-radius: 0 999px 999px 0;
                   background: #1a1d24; color: #c9ced6; cursor: pointer; }
  .anexo-remover:hover { background: #3a1d1d; color: #ff8a8a; }
  .aviso-anexos { margin-top: 10px; }
  .so-leitor { position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0;
               overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }
  #privacidade-local { font-size: 12px; font-weight: 600; padding: 3px 9px; border-radius: 999px;
                       border: 1px solid #5a4a1c; background: #2a2412; color: #f2cc60; }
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
        <div id="modo-bar">
          <label for="modo-conversa" class="modo-label">Modo:</label>
          <select id="modo-conversa" aria-label="Modo da conversa" aria-describedby="modo-ajuda">
            <option value="automatic">✨ Automático (escolhe pela mensagem)</option>
            <option value="research">🌐 Pesquisa</option>
            <option value="study">🎓 Estudos</option>
            <option value="career">💼 Vagas &amp; Carreira</option>
            <option value="documents">📚 Documentos (leitura local)</option>
          </select>
          <span id="privacidade-local" class="oculto">🔒 Local</span>
          <span id="modo-ajuda" class="modo-ajuda"></span>
          <span id="privacidade-ajuda" class="modo-ajuda" role="status"></span>
          <button id="btn-briefing" class="botao secundario" type="button"
                  title="Morning Briefing manual (somente leitura)">☀️ Gerar briefing</button>
        </div>
        <div id="conversa" aria-live="polite"></div>
      </div>
      <div id="view-candidatura" class="view">
        <div class="painel">
          <h2>1 · Documentos</h2>
          <div class="upload-linha">
            <label class="btn-file">Currículo…<input type="file" id="file-cv" accept=".pdf,.docx,.txt,.md"></label>
            <span id="cv-nome" class="arq">nenhum currículo carregado</span>
          </div>
          <div class="upload-linha">
            <label class="btn-file">Vaga…<input type="file" id="file-vaga" accept=".pdf,.docx,.txt,.md"></label>
            <span id="vaga-nome" class="arq">nenhuma vaga carregada</span>
          </div>
          <textarea id="vaga-texto" placeholder="…ou cole aqui a descrição da vaga (opcional)"></textarea>
          <button id="btn-analisar" class="botao">Analisar candidatura</button>
          <span id="cand-aviso" class="arq"></span>
        </div>
        <div id="analise" class="painel oculto"></div>
        <div id="gerar-area" class="painel oculto">
          <h2>3 · Candidatura</h2>
          <button id="btn-gerar" class="botao secundario">Ver rascunho da candidatura</button>
          <div id="candidatura-gerada" class="oculto"></div>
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
        <div id="anexos-area">
          <ul id="anexos-lista" class="anexos-lista" aria-label="Anexos desta conversa"></ul>
          <div id="anexos-aviso" class="anexos-aviso" role="status" aria-live="polite"></div>
          <div id="anexos-anuncio" class="so-leitor" role="status" aria-live="polite"></div>
          <div id="anexos-erro" class="so-leitor" role="alert"></div>
        </div>
        <div class="composer">
          <button id="btn-anexar" type="button" aria-label="Anexar arquivo" aria-controls="file-anexos"
                  aria-describedby="anexar-ajuda anexos-aviso" aria-disabled="false">📎 Anexar arquivo</button>
          <input type="file" id="file-anexos" multiple hidden tabindex="-1" aria-label="Anexar arquivo"
                 accept=".pdf,.docx,.txt,.md,.csv,.xlsx">
          <textarea id="entrada" placeholder="Escreva sua mensagem…  (Enter envia, Shift+Enter quebra linha)" autofocus></textarea>
          <button id="enviar">Enviar</button>
        </div>
        <span id="anexar-ajuda" class="anexar-ajuda"></span>
      </footer>
    </section>
  </div>

<script>
const conversa = document.getElementById("conversa");
const entrada = document.getElementById("entrada");
const btnEnviar = document.getElementById("enviar");
const modoSelect = document.getElementById("modo-conversa");

// ---- Anexos da conversa (M1C.4, DEC-079) -------------------------------
// A prateleira mostra os attachments da CONVERSA, na ordem em que o servidor os lista. A seleção
// vale para a próxima mensagem e vive só nesta página: não vai para o banco, para a URL nem
// para o armazenamento do navegador, e não sobrevive ao reload. Formato, limite, estado do
// anexo e proteção da conversa são do backend — a página só mostra o que ele devolve.
const btnAnexar = document.getElementById("btn-anexar");
const fileAnexos = document.getElementById("file-anexos");
const anexosLista = document.getElementById("anexos-lista");
const anexosAviso = document.getElementById("anexos-aviso");
const anexosAnuncio = document.getElementById("anexos-anuncio");
const anexosErro = document.getElementById("anexos-erro");
const anexarAjuda = document.getElementById("anexar-ajuda");
const privacidadeLocal = document.getElementById("privacidade-local");
const privacidadeAjuda = document.getElementById("privacidade-ajuda");
const MODOS_COM_ANEXOS = ["automatic", "study", "documents"];
const MAX_ANEXO_BYTES = 15 * 1024 * 1024;    // só conforto: quem recusa de verdade é o servidor
const TEXTO_ANEXOS = {
  modo: "Anexos estão disponíveis em Automático, Estudos e Documentos.",
  aguarde: "Aguarde o envio dos anexos terminar.",
  local: "Esta conversa contém histórico derivado de anexos e permanece protegida/local nesta versão. Web, Claude e Developer ficam indisponíveis aqui.",
  enviando: "Enviando…", pronto: "Pronto", erro: "Erro", selecionado: "Selecionado",
  indisponivel: "Indisponível neste modo",
  generico: "Não foi possível anexar o arquivo agora. Tente de novo.",
  remocao: "Não foi possível remover o anexo agora. Tente de novo."
};
const ERRO_ANEXO = {
  corpo_muito_grande: "Arquivo grande demais. O limite é 15 MB por arquivo.",
  tipo_nao_suportado: "Formato não suportado. Use PDF, DOCX, TXT, MD, CSV ou XLSX.",
  arquivo_vazio: "O arquivo está vazio.",
  conteudo_invalido: "O conteúdo do arquivo não corresponde ao formato.",
  limite_quantidade: "Esta conversa já tem 10 anexos. Remova um para anexar outro.",
  limite_total: "Os anexos desta conversa passariam de 64 MB. Remova um para anexar outro.",
  anexos_indisponiveis: "Os anexos estão indisponíveis no momento.",
  nome_invalido: "O nome do arquivo não é aceito. Renomeie e tente de novo.",
  arquivo_incompleto: "O envio não foi concluído. Tente de novo.",
  conversa_nao_encontrada: "Esta conversa não existe mais.",
  arquivo_inexistente: "O arquivo deste anexo não está mais disponível. Remova e anexe de novo.",
  arquivo_trocado: "O arquivo deste anexo não está mais disponível. Remova e anexe de novo."
};
// itens: os chips, na ordem da prateleira (os do servidor primeiro, na ordem dele; os que ainda
// estão subindo, no fim). selecionados: attachment_ids marcados para a próxima mensagem.
const anexosUI = { itens: [], selecionados: new Set(), lote: false, seq: 0 };

function modoAceitaAnexos() { return MODOS_COM_ANEXOS.includes(modoSelect ? modoSelect.value : ""); }
// Código desconhecido cai no texto genérico: nunca caminho, traceback, sha ou detalhe interno.
function textoDoErroDeAnexo(codigo) {
  return Object.prototype.hasOwnProperty.call(ERRO_ANEXO, codigo) ? ERRO_ANEXO[codigo]
                                                                   : TEXTO_ANEXOS.generico;
}
function anunciarAnexos(texto) { anexosAviso.textContent = texto || ""; }
// Mudança de estado de um chip: região polida; erro: região com role="alert". Só o último
// acontecimento fica escrito — a outra região é esvaziada.
function narrarAnexo(texto, erro) {
  anexosAnuncio.textContent = erro ? "" : (texto || "");
  anexosErro.textContent = erro ? (texto || "") : "";
}

function atualizarAnexar() {
  const aceita = modoAceitaAnexos();
  // `aria-disabled` em vez de `disabled`: o botão continua alcançável pelo teclado e a
  // explicação fica ligada a ele. Fora dos três modos, ou com um lote subindo, não abre nada.
  btnAnexar.setAttribute("aria-disabled", aceita && !anexosUI.lote ? "false" : "true");
  anexarAjuda.textContent = aceita ? "" : TEXTO_ANEXOS.modo;
}
// Com um lote subindo o envio fica desabilitado (botão e Enter): nada é tratado como anexado
// antes de estar pronto.
function atualizarEnvio() { btnEnviar.disabled = ocupado || anexosUI.lote; }

function anexosAoMudarModo() {
  // Modo sem suporte: os anexos continuam na conversa e visíveis, mas a seleção é limpa — e
  // não volta sozinha quando o modo voltar a aceitar anexos.
  if (!modoAceitaAnexos()) anexosUI.selecionados.clear();
  atualizarAnexar();
  renderAnexos();
}

function mostrarPrivacidade(conv) {
  // Só o backend acende o indicador (DEC-078/079): `privacy_state` ausente ou desconhecido vale
  // `standard`. Ter anexo guardado, ou ter clicado em anexar, não acende nada.
  const local = !!conv && conv.privacy_state === "local_protected";
  privacidadeLocal.classList.toggle("oculto", !local);
  privacidadeAjuda.textContent = local ? TEXTO_ANEXOS.local : "";
}

async function atualizarPrivacidade() {
  const id = estado.conversationId;
  if (!id) return;
  try {
    const r = await fetch("/conversations/" + encodeURIComponent(id));
    if (!r.ok) return;
    const conv = await r.json();
    if (estado.conversationId === id) mostrarPrivacidade(conv);
  } catch (e) { /* sem resposta: o indicador fica como o backend disse por último */ }
}

// Conversa aberta, criada ou apagada: a prateleira recomeça vazia e SEM seleção — um reload ou
// uma reabertura nunca faz o próximo envio reutilizar arquivos antigos em silêncio.
function prepararAnexos(conv, carregar) {
  anexosUI.itens = [];
  anexosUI.selecionados.clear();
  anunciarAnexos(""); narrarAnexo("");
  mostrarPrivacidade(conv);
  renderAnexos();
  if (conv && carregar) carregarAnexos();
}

function anexoDoServidor(a) {
  const estadoDoAnexo = a.processing_state === "ready" ? "ready"
                      : a.processing_state === "error" ? "error" : "uploading";
  return { chave: a.attachment_id, id: a.attachment_id, nome: a.filename || "arquivo",
           estado: estadoDoAnexo, erro: a.error_code || "", local: false };
}

// Relê a lista do servidor: ao abrir a conversa e depois de cada upload, remoção e `/process`
// com anexos. Sem polling. Só continua selecionado o que continua pronto.
async function carregarAnexos() {
  const id = estado.conversationId;
  if (!id) return;
  let lista = null;
  try {
    const r = await fetch("/conversations/" + encodeURIComponent(id) + "/attachments");
    if (r.ok) lista = (await r.json()).attachments;
  } catch (e) { lista = null; }
  if (estado.conversationId !== id) return;         // a conversa mudou enquanto a lista vinha
  if (!Array.isArray(lista)) {                      // sem lista: nada é inventado nem apagado
    anunciarAnexos(ERRO_ANEXO.anexos_indisponiveis);
    renderAnexos();
    return;
  }
  if (anexosAviso.textContent === ERRO_ANEXO.anexos_indisponiveis) anunciarAnexos("");  // voltou
  // Com um lote desta página subindo, o registro `uploading` do servidor já é o chip local.
  const doServidor = lista
    .filter((a) => a && a.attachment_id && !(anexosUI.lote && a.processing_state === "uploading"))
    .map(anexoDoServidor);
  const prontos = new Set(doServidor.filter((a) => a.estado === "ready").map((a) => a.id));
  Array.from(anexosUI.selecionados).forEach((x) => {
    if (!prontos.has(x)) anexosUI.selecionados.delete(x);
  });
  anexosUI.itens = doServidor.concat(anexosUI.itens.filter((a) => a.local));
  renderAnexos();
}

function renderAnexos() {
  const aceita = modoAceitaAnexos();
  const foco = document.activeElement;              // refazer a lista não pode perder o foco
  const focado = foco && foco.dataset && foco.dataset.anexo
    ? foco.dataset.papel + ":" + foco.dataset.anexo : "";
  anexosLista.innerHTML = "";
  anexosUI.itens.forEach((a) => {
    const pronto = a.estado === "ready", erro = a.estado === "error";
    const selecionado = pronto && aceita && anexosUI.selecionados.has(a.id);
    const li = document.createElement("li");
    li.className = "anexo";
    const chip = document.createElement(pronto ? "button" : "span");
    chip.className = "anexo-chip" + (selecionado ? " selecionado" : "") + (erro ? " erro" : "") +
                     (pronto || erro ? "" : " so");
    // Estado sempre em texto, nunca só em cor. O nome vem do backend (já sanitizado) e entra
    // por textContent.
    let situacao = TEXTO_ANEXOS.enviando;
    if (erro) situacao = TEXTO_ANEXOS.erro + " — " + textoDoErroDeAnexo(a.erro);
    else if (pronto && !aceita) situacao = TEXTO_ANEXOS.indisponivel;
    else if (pronto) situacao = selecionado ? TEXTO_ANEXOS.selecionado : TEXTO_ANEXOS.pronto;
    chip.textContent = (erro ? "⚠ " : selecionado ? "✓ " : "📄 ") + a.nome + " · " + situacao;
    chip.title = a.nome;                            // nome inteiro quando o chip o corta
    if (pronto) {                                   // só o pronto é selecionável (alternância)
      chip.type = "button";
      chip.setAttribute("aria-pressed", selecionado ? "true" : "false");
      if (!aceita) chip.setAttribute("aria-disabled", "true");
      chip.dataset.anexo = a.chave; chip.dataset.papel = "chip";
      chip.onclick = () => alternarAnexo(a.id);
    }
    li.appendChild(chip);
    if (pronto || erro) {                           // remover é um controle separado do chip
      const rm = document.createElement("button");
      rm.type = "button"; rm.className = "anexo-remover";
      // Erro sem registro no servidor é só desta tela: dispensa-se, não há o que remover lá.
      rm.textContent = a.local ? "Dispensar" : "Remover";
      rm.title = a.local ? "Dispensar aviso" : "Remover anexo";
      rm.setAttribute("aria-label", (a.local ? "Dispensar erro de " : "Remover ") + a.nome);
      rm.dataset.anexo = a.chave; rm.dataset.papel = "remover";
      rm.onclick = () => removerAnexo(a.chave);
      li.appendChild(rm);
    }
    anexosLista.appendChild(li);
  });
  if (focado) {
    const alvo = Array.from(anexosLista.querySelectorAll("button"))
      .find((b) => b.dataset.papel + ":" + b.dataset.anexo === focado);
    if (alvo) alvo.focus();
  }
}

function alternarAnexo(id) {
  const a = anexosUI.itens.find((x) => x.id === id);
  if (!a || a.estado !== "ready" || !modoAceitaAnexos()) return;
  if (anexosUI.selecionados.has(id)) anexosUI.selecionados.delete(id);
  else anexosUI.selecionados.add(id);
  renderAnexos();
}

// O que vai no `/process`: só pronto + selecionado + modo compatível, na ordem da prateleira
// (a da listagem do servidor) — nunca na ordem dos cliques.
function anexosParaEnvio() {
  if (!modoAceitaAnexos()) return [];
  return anexosUI.itens.filter((a) => a.estado === "ready" && anexosUI.selecionados.has(a.id))
                       .map((a) => a.id);
}

async function depoisDoEnvioComAnexos(env, ids) {
  // A seleção que foi no pedido só é limpa com evidência estruturada de consumo: HTTP 200,
  // `sucesso` e `resultado.anexos`. Anexo não lido, operação não suportada, IA local fora,
  // mensagem consumida por pendência, erro HTTP ou de rede: ela fica para nova tentativa.
  const res = env && env.resposta && env.resposta.resultado;
  if (env && env.httpStatus === 200 && env.status === "sucesso" && res && res.anexos)
    ids.forEach((id) => anexosUI.selecionados.delete(id));
  await carregarAnexos();            // os anexos continuam na conversa, para reuso
  await atualizarPrivacidade();      // 🔒 Local: o backend decide, depois de todo envio assim
}

function focarAnexo(chave) {
  const alvo = chave && Array.from(anexosLista.querySelectorAll("button"))
    .find((b) => b.dataset.anexo === chave);
  (alvo || btnAnexar).focus();                      // sem chip seguinte: o foco vai para o 📎
}

async function removerAnexo(chave) {
  const i = anexosUI.itens.findIndex((a) => a.chave === chave);
  if (i < 0) return;
  const a = anexosUI.itens[i], convId = estado.conversationId;
  const seguinte = anexosUI.itens[i + 1] ? anexosUI.itens[i + 1].chave : "";
  if (a.local) {                                    // erro só da tela: some sem ir ao servidor
    anexosUI.itens.splice(i, 1);
    renderAnexos();
    focarAnexo(seguinte);
    return;
  }
  try {
    await fetch("/conversations/" + encodeURIComponent(convId) + "/attachments/" +
                encodeURIComponent(a.id), { method: "DELETE" });
  } catch (e) { /* a lista relida abaixo diz se saiu */ }
  if (estado.conversationId !== convId) return;
  anunciarAnexos(anexosUI.lote ? TEXTO_ANEXOS.aguarde : "");
  await carregarAnexos();                           // o servidor diz o que continua na conversa
  if (estado.conversationId !== convId) return;
  if (anexosUI.itens.some((x) => x.id === a.id)) {  // continua lá: não removeu
    if (!anexosAviso.textContent || anexosUI.lote) anunciarAnexos(TEXTO_ANEXOS.remocao);
    return;
  }
  narrarAnexo(a.nome + ": removido");                  // a releitura já o tirou da seleção
  focarAnexo(seguinte);
}

async function enviarUmAnexo(convId, arquivo, item) {
  let resp = null, dados = null;
  narrarAnexo(item.nome + ": " + TEXTO_ANEXOS.enviando);
  if (arquivo.size > MAX_ANEXO_BYTES) {
    dados = { erro: "corpo_muito_grande" };         // conforto: nem sobe; o limite é do servidor
  } else {
    try {
      // Bytes do arquivo no corpo, nome percent-encoded no cabeçalho. Nunca um formulário.
      resp = await fetch("/conversations/" + encodeURIComponent(convId) + "/attachments", {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream",
                   "X-Filename": encodeURIComponent(arquivo.name) },
        body: arquivo
      });
      dados = await resp.json();
    } catch (e) { resp = null; dados = null; }
  }
  if (estado.conversationId !== convId) return;     // conversa trocada: a prateleira já é outra
  const pos = anexosUI.itens.indexOf(item);
  const criado = !!(resp && resp.status === 201 && dados && dados.attachment_id);
  const registrado = criado ? dados : (dados && dados.attachment) || null;
  if (registrado) {
    // O servidor tem o registro (pronto ou em erro): o chip local sai e a lista relida o traz,
    // com o nome sanitizado e o estado que o backend gravou.
    if (pos >= 0) anexosUI.itens.splice(pos, 1);
    // O que acabou de subir e ficou pronto entra selecionado para a próxima mensagem.
    if (criado && dados.processing_state === "ready" && modoAceitaAnexos())
      anexosUI.selecionados.add(dados.attachment_id);
    if (registrado.processing_state === "error")
      narrarAnexo((registrado.filename || item.nome) + ": " +
                  textoDoErroDeAnexo(registrado.error_code || (dados && dados.erro)), true);
    else narrarAnexo((registrado.filename || item.nome) + ": " + TEXTO_ANEXOS.pronto);
    await carregarAnexos();
    return;
  }
  // Recusado antes de existir no servidor (ou sem resposta): erro só desta tela.
  item.estado = "error";
  item.erro = (dados && typeof dados.erro === "string") ? dados.erro : "";
  narrarAnexo(item.nome + ": " + textoDoErroDeAnexo(item.erro), true);
  renderAnexos();
}

// Um lote por vez; os arquivos sobem um a um, na ordem em que o usuário escolheu.
async function enviarLote(arquivos) {
  if (anexosUI.lote || !arquivos.length || !modoAceitaAnexos()) return;
  let aviso = "";
  trocarView("conversa");                           // nada sobe sem chip visível
  anexosUI.lote = true;
  atualizarAnexar(); atualizarEnvio();
  try {
    // Sem conversa ativa: cria a conversa vazia pelo caminho de sempre (sem mensagem, sem
    // modelo, sem memória) — uma só para o lote inteiro.
    if (!estado.conversationId) await novaConversa(false);
    const convId = estado.conversationId;
    if (!convId) { aviso = TEXTO_ANEXOS.generico; return; }   // não criou: nada sobe
    anunciarAnexos(TEXTO_ANEXOS.aguarde);
    const fila = arquivos.map((arquivo) => {        // nada sobe sem chip visível
      const item = { chave: "local-" + (++anexosUI.seq), id: "", nome: arquivo.name,
                     estado: "uploading", erro: "", local: true };
      anexosUI.itens.push(item);
      return { arquivo, item };
    });
    renderAnexos();
    for (const { arquivo, item } of fila) {
      if (estado.conversationId !== convId) break;  // conversa trocada: o resto do lote não sobe
      await enviarUmAnexo(convId, arquivo, item);
    }
  } finally {
    anexosUI.lote = false;
    atualizarAnexar(); atualizarEnvio();
    anunciarAnexos(aviso);
  }
}

function aoClicarAnexar(ev) {
  // Com `aria-disabled` o botão ainda recebe o clique (e Enter/Espaço), mas não abre o seletor.
  if (btnAnexar.getAttribute("aria-disabled") === "true") { if (ev) ev.preventDefault(); return; }
  fileAnexos.value = "";                            // o mesmo arquivo de novo dispara `change`
  fileAnexos.click();
}
function aoEscolherArquivos() {
  const arquivos = Array.from(fileAnexos.files || []);
  fileAnexos.value = "";
  enviarLote(arquivos);
}
btnAnexar.addEventListener("click", aoClicarAnexar);
fileAnexos.addEventListener("change", aoEscolherArquivos);

// Conversation mode: reflete o modo da conversa ATIVA e persiste a troca (PATCH).
// M1B.2 (DEC-069): a ajuda ligada ao seletor diz o que o modo faz de verdade. "Geral"
// (conversa livre) não existe como capability: some das escolhas novas, mas a conversa
// antiga que já está em Geral abre com o modo dela — sem migração silenciosa.
const modoAjuda = document.getElementById("modo-ajuda");
const AJUDA_MODO = {
  automatic: "Automático só decide como responder cada mensagem. O Jarvis não age sozinho, não agenda nada e não usa a nuvem por conta própria.",
  documents: "Trabalha com documentos das pastas autorizadas do Jarvis e com os anexos desta conversa.",
  general: "Conversa livre ainda não está disponível. Use Automático, Estudos, Pesquisa ou Vagas & Carreira.",
};
function setModoSelect(mode){
  if (!modoSelect) return;
  mode = mode || "automatic";
  let geral = modoSelect.querySelector('option[value="general"]');
  if (mode === "general" && !geral) {            // só a conversa antiga em Geral mostra a opção
    geral = document.createElement("option");
    geral.value = "general"; geral.textContent = "💬 Geral"; geral.disabled = true;
    modoSelect.appendChild(geral);
  } else if (mode !== "general" && geral) {
    geral.remove();
  }
  modoSelect.value = mode;
  if (modoAjuda) modoAjuda.textContent = AJUDA_MODO[mode] || "";
  anexosAoMudarModo();                                   // DEC-079: 📎 e chips seguem o modo
}
setModoSelect(modoSelect && modoSelect.value);   // ajuda visível desde o carregamento
if (modoSelect) modoSelect.addEventListener("change", async () => {
  const mode = modoSelect.value;
  if (!estado.conversationId) await novaConversa(false); // garante conversa p/ persistir o modo
  const id = estado.conversationId;
  if (!id) return;
  setModoSelect(mode);                                   // novaConversa zera p/ automatic; restaura
  try {
    const r = await fetch("/conversations/" + encodeURIComponent(id), {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: mode }) });
    if (!r.ok) { alert("Não foi possível mudar o modo agora."); return; }
  } catch (e) { alert("Falha ao mudar o modo (Runtime offline?)."); return; }
  // atualiza o estado local (sem reload) para a sidebar/reabertura refletirem
  const c = (estado.conversas || []).find(x => x.conversation_id === id);
  if (c) c.mode = mode;
});
const elStatus = document.getElementById("status");
const sidebarConteudo = document.getElementById("sidebar-conteudo");
let ocupado = false;
const estado = { aba: "conversas", cv: null, vaga: null, pacote: null,
                 conversationId: null, conversas: [] };
// Bug 2 (8.1.1): estado central da aprovação por solicitacao_id ORIGINAL. Os cards
// que representam a MESMA aprovação compartilham este estado; a proteção contra 2º
// clique é IMEDIATA no cliente (não depende de consulta assíncrona). Valores:
// "pendente" | "resolvendo" | o desfecho que o CORE confirmou (desfechoDaResposta) —
// nunca derivado do clique (M1B.1, DEC-069). Fila e Histórico só leem.
const aprovState = {};

function elementosDaAprovacao(sid) {
  const out = [];
  document.querySelectorAll("[data-aprov-sid]").forEach((el) => {
    if (!sid || el.dataset.aprovSid === sid) out.push(el);
  });
  return out;
}
function travarAprovacao(sid) {                 // desabilita os botões do card AGORA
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
function finalizarAprovacao(sid, desfecho) {    // marca no card o desfecho que o Core confirmou
  elementosDaAprovacao(sid).forEach((el) => {
    if (el.classList.contains("aprovacao") && !el.querySelector(".marca-final")) {
      desfecho.linhas.forEach((linha) => {
        const m = document.createElement("div");
        m.className = "arq marca-final"; m.textContent = linha;
        el.appendChild(m);
      });
    }
  });
}

// M1B.1 (DEC-069): aprovação = decisão, nunca execução. O desfecho do card vem SÓ da
// resposta do Core: "Decisão registrada" só existe com `resultado.aprovacao`. A mutação
// do Developer tem contrato próprio — a resposta dela já diz o que aconteceu.
const NADA_EXECUTADO = "Nada foi executado: o Jarvis não executa ações externas nesta versão.";
const DESFECHOS_DE_DECISAO = ["registrada", "recusada", "developer", "nao_liberada"];
const SEM_PENDENCIA = { estado: "sem_pendencia",
                        linhas: ["Não havia aprovação pendente nesta conversa."] };
function desfechoDaResposta(env) {
  const r = (env && env.resposta) || {};
  const res = r.resultado || {};
  const lacunas = r.lacunas || [];
  // sem resposta do Core: rede, Runtime fora ou erro de contrato/persistência/interno
  if (!env || env.erro || r.erro || lacunas.includes("erro_interno_core"))
    return { estado: "falha", linhas: [] };
  if (env.status === "pendente_aprovacao") return { estado: "pendente", linhas: [] };
  if (res.aprovacao === "aprovada")
    return { estado: "registrada", linhas: ["✅ Decisão registrada."]
             .concat(res.execucao === "nao_conectada" ? [NADA_EXECUTADO] : []) };
  if (lacunas.includes("aprovacao_recusada"))
    return { estado: "recusada", linhas: ["⛔ Recusa registrada.", "Nada foi executado."] };
  if (res.tipo === "developer_mutacao_resultado" || res.tipo === "developer_mutacao_rejeitada")
    return { estado: "developer", linhas: [] };
  if (lacunas.includes("auditoria_indisponivel"))       // decidida, mas não liberada: o Core diz por quê
    return { estado: "nao_liberada",
             linhas: [(r.proxima_acao_sugerida || {}).observacao].filter(Boolean) };
  return SEM_PENDENCIA;
}

// "sim"/"não" DIGITADOS no chat: o card da mesma aprovação (mesmo solicitacao_id) recebe o
// desfecho que o Core confirmou. Resposta que não resolve aprovação não toca em card.
function concluirCardPeloCore(env) {
  const sid = env && env.solicitacao && env.solicitacao.id;
  const desfecho = desfechoDaResposta(env);
  if (!sid || !DESFECHOS_DE_DECISAO.includes(desfecho.estado)) return;
  aprovState[sid] = desfecho.estado;
  travarAprovacao(sid);
  finalizarAprovacao(sid, desfecho);
}

// Resolve a aprovação pelo card da conversa (único lugar de decisão até a M4). Sincroniza
// os cards do mesmo solicitacao_id e impede reentrada antes da resposta HTTP.
async function decidirAprovacao(sid, decisao, opts) {
  opts = opts || {};
  const chave = sid || "_ativa_";
  const st = aprovState[chave];
  if (st && st !== "pendente") return;           // 2º clique (resolvendo) ou desfecho já confirmado
  aprovState[chave] = "resolvendo";
  travarAprovacao(sid);                          // desabilita o card imediatamente
  if (opts.viaCard) addMsg(decisao, "user");
  let env = null;
  try { env = await processarTexto(decisao); }
  catch (e) { env = null; }
  let desfecho = desfechoDaResposta(env);
  if (desfecho.estado === "falha") {             // sem resposta do Core: estado coerente, sem envio múltiplo
    aprovState[chave] = "pendente";
    destravarAprovacao(sid);
    addMsg("Não foi possível registrar a decisão. Tente novamente.", "sistema");
    atualizarSidebar();
    return;
  }
  if (opts.viaCard) mostrarResposta(env);
  const sidCore = env.solicitacao && env.solicitacao.id;
  if (DESFECHOS_DE_DECISAO.includes(desfecho.estado) && sid && sidCore && sidCore !== sid) {
    concluirCardPeloCore(env);                   // o Core resolveu OUTRA aprovação: o card dela
    desfecho = SEM_PENDENCIA;                    // recebe o desfecho; este não tinha pendência
  }
  if (desfecho.estado === "pendente") {          // o Core manteve a pendência (ex.: repergunta)
    aprovState[chave] = "pendente";
    destravarAprovacao(sid);
  } else {
    aprovState[chave] = desfecho.estado;
    finalizarAprovacao(sid, desfecho);
  }
  atualizarSidebar();                            // recarrega fila/histórico (somente leitura)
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
    return "⛔ Recusa registrada.\\nNada foi executado.";        // canônico (DEC-069)
  if (res.aprovacao === "aprovada") return res.observacao || "Aprovação registrada.";
  if (res.tipo === "candidatura_assistida" && env.status === "sucesso")
    return "Rascunho de candidatura gerado (revisão humana). Aderência: " +
           (res.compatibilidade || "?") + ".";
  // M1B.2 (DEC-069): módulo não conectado não é falha temporária — sem "tente novamente".
  if ((r.lacunas || []).some((l) => String(l).startsWith("especialista_indisponivel")))
    return "Ainda não sei fazer isso: este módulo não está disponível nesta versão.";
  if (r.erro && !res.mensagem) return res_erro(r);
  // Fallback humano — nunca exibir um cru "[erro]"/"[status]" ao usuário; sucesso sem
  // texto não é evidência de conclusão, então nada de "Concluído." (DEC-069); erro sem
  // texto não tem causa conhecida, então não culpa ninguém.
  return res.conteudo || res.mensagem || prox.sugestao ||
         (env.status === "sucesso" ? "O Jarvis não retornou texto nesta resposta." :
          ERRO_EXIBIDO.desconhecida.join("\\n"));
}
function res_erro(r) {
  return (r.mensagem) || (r.erro ? ("Erro: " + r.erro) : "Ocorreu um erro.");
}

// Sprint 11 — apresentação de erro: mensagem humana + orientação + ID correlacionável,
// com detalhes técnicos em disclosure (não despeja stacktrace/erro cru como texto principal).
// M1B.4 (DEC-069): a CAUSA vem das lacunas que o especialista grava ao pegar a exceção
// (WebSearchError → pesquisa_web_falhou; OllamaError → ia_local_indisponivel), nunca de uma
// substring: `urlopen` também é a busca web, e não só o Ollama. O texto técnico só decide o
// que vai para os detalhes. O histórico grava estas MESMAS linhas (runtime._resumo_resposta).
const ERRO_EXIBIDO = {
  pesquisa: ["Não foi possível concluir a pesquisa agora porque a fonte externa não respondeu.",
             "O que fazer: tente novamente mais tarde."],
  ia_local: ["Não consegui gerar a resposta agora: a IA local (Ollama) parece indisponível. Se a busca encontrou fontes, elas continuam válidas.",
             "O que fazer: verifique se o serviço (ex.: Ollama) está ativo e tente novamente."],
  desconhecida: ["Não foi possível concluir esta ação.", "O que fazer: tente novamente."]
};
function ehErroTecnico(t){ return /urlopen|errno|connection refused|traceback|<[^>]*error/i.test(String(t||"")); }
// Resposta concluída e conteúdo nunca são erro: só a mensagem de status de um turno não
// concluído (erro ou parcial) vira a bolha de erro.
function causaDoErro(env, txt) {
  const r = env.resposta || {}, res = r.resultado || {}, lacunas = r.lacunas || [];
  if (env.status === "sucesso" || res.conteudo) return null;
  if (lacunas.includes("pesquisa_web_falhou")) return "pesquisa";
  if (!ehErroTecnico(txt)) return null;                 // mensagem legível: exibe como veio
  return lacunas.includes("ia_local_indisponivel") ? "ia_local" : "desconhecida";
}
function copiarId(t){ try{ navigator.clipboard.writeText(t); }catch(e){} }
function bolhaErro(env, causa, tecnico){
  const id = (env && (env.request_id || (env.resposta && env.resposta.id))) || "";
  const div = document.createElement("div");
  div.className = "msg jarvis"; div.setAttribute("role", "alert");
  const [humano, oQueFazer] = ERRO_EXIBIDO[causa];
  let html = esc(humano) + "<div style='color:#9aa0a6;font-size:12px'>" + esc(oQueFazer) + "</div>";
  if (id) html += "<div style='font-size:12px'>ID: <code>" + esc(id) + "</code> " +
    "<button onclick=\\"copiarId('" + esc(id) + "')\\">Copiar ID</button></div>";
  html += "<details><summary>Detalhes técnicos</summary><code>" + esc(tecnico) + "</code></details>";
  div.innerHTML = html;
  const aviso = avisoDeAnexos(env, tecnico);     // M1C.4: o aviso de anexos acompanha a bolha
  if (aviso) {
    const extra = document.createElement("div");
    extra.className = "aviso-anexos"; extra.textContent = aviso;
    div.appendChild(extra);
  }
  conversa.appendChild(div); rolar(); return div;
}
// M1C.4 (DEC-079): o aviso estruturado do backend (`proxima_acao_sugerida.aviso_anexos`) vai na
// MESMA bolha, depois de uma linha em branco — a composição que o Runtime grava no histórico.
// Nunca repetido se já estiver no texto; a página não monta aviso a partir de lacuna.
function avisoDeAnexos(env, txt) {
  const aviso = (((env || {}).resposta || {}).proxima_acao_sugerida || {}).aviso_anexos;
  return (typeof aviso === "string" && aviso && !String(txt).includes(aviso)) ? aviso : "";
}
function mostrarResposta(env){
  const txt = textoDaResposta(env);
  // dispara para QUALQUER status não concluído (inclui 'parcial', ex.: busca ok mas Ollama
  // OFF); a causa exibida é a das lacunas, nunca deduzida do texto técnico.
  const causa = causaDoErro(env, txt);
  if (causa) { bolhaErro(env, causa, txt); return; }
  const aviso = avisoDeAnexos(env, txt);
  addMsg(aviso ? txt + "\\n\\n" + aviso : txt, "jarvis");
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
  // Cards do mesmo solicitacao_id compartilham o estado (Bug 2). A decisão passa
  // pelo fluxo central: trava imediata (disabled real) e sem reenvio no 2º clique.
  bA.onclick = () => decidirAprovacao(sid, "sim", { viaCard: true });
  bR.onclick = () => decidirAprovacao(sid, "não", { viaCard: true });
  // Se esta aprovação já foi resolvida (por outro card do mesmo sid), nasce travada.
  if (sid && aprovState[sid] && aprovState[sid] !== "pendente") {
    bA.disabled = true; bR.disabled = true; card.classList.add("resolvida");
  }
  card.appendChild(t); card.appendChild(bA); card.appendChild(bR);
  conversa.appendChild(card); rolar();
  return card;
}

// ---- Chamada única ao Runtime -----------------------------------------
async function processarTexto(texto, anexoIds) {
  // Sprint 9.1: toda mensagem pertence à conversa ativa (garante uma se faltar).
  if (!estado.conversationId) await novaConversa(false);
  const corpo = { texto: texto, origem: "dashboard", conversation_id: estado.conversationId };
  // M1C.4 (DEC-079): só os ids dos anexos selecionados, na ordem da prateleira. Sem seleção o
  // campo nem existe; nome, caminho, conteúdo ou sha nunca vão no pedido.
  if (anexoIds && anexoIds.length) corpo.attachment_ids = anexoIds;
  const resp = await fetch("/process", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(corpo)
  });
  const env = await resp.json();
  // O status HTTP acompanha o envelope sem mudar o que ele é (não enumerável).
  Object.defineProperty(env, "httpStatus", { value: resp.status, enumerable: false });
  return env;
}

// DEC-075: a Candidatura NÃO é turno de chat. Vai sem conversation_id e com o marcador fechado
// do fluxo; o Runtime usa um contexto descartável só desta análise — modo, título e mensagens
// da conversa ativa ficam intocados e nenhuma aprovação pendente é lida ou criada.
async function processarCandidatura(texto) {
  const resp = await fetch("/process", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ texto: texto, origem: "dashboard",
                           metadados: { fluxo: "assisted_application" } })
  });
  return await resp.json();
}

// Loader "Jarvis está pensando/pesquisando ● ● ●" — feedback durante o processamento.
// Some ao concluir/falhar; #conversa tem aria-live, então o texto é anunciado.
function criarLoader(texto){
  const ehBusca = /^(pesquis|busque|buscar|ache|encontr|investig)/i.test((texto||"").trim());
  const div = document.createElement("div");
  div.className = "msg loader";
  div.setAttribute("role", "status");
  div.innerHTML = "<span>Jarvis está " + (ehBusca ? "pesquisando" : "pensando") +
    "</span><span class='dots'><i></i><i></i><i></i></span>";
  conversa.appendChild(div); rolar();
  return div;
}
function removerLoader(el){ if (el && el.parentNode) el.parentNode.removeChild(el); }

async function enviar(texto, anexoIds) {
  if (ocupado || !texto.trim()) return;
  ocupado = true; btnEnviar.disabled = true;
  conversa.setAttribute("aria-busy", "true");
  trocarView("conversa");
  addMsg(texto, "user");
  const loader = criarLoader(texto);            // indicador enquanto o Jarvis trabalha
  let recebido = null;
  try {
    const env = recebido = await processarTexto(texto, anexoIds);
    removerLoader(loader);                       // some ao concluir
    mostrarResposta(env);                        // render automático + scroll (via rolar())
    if (env.status === "pendente_aprovacao")
      cardAprovacao(env.solicitacao && env.solicitacao.id);
    else concluirCardPeloCore(env);              // "sim"/"não" digitados fecham o card pelo Core
  } catch (e) {
    removerLoader(loader);                        // some também em erro
    addMsg("Não foi possível obter a resposta agora. O Runtime está rodando? " +
           "Se a busca demorou, tente novamente.", "sistema");
    // Reconciliação: se o processamento concluiu e PERSISTIU (ex.: conexão caiu no fim),
    // recarrega a conversa da persistência para exibir a resposta SEM exigir F5.
    reconciliarConversa();
  } finally {
    ocupado = false; btnEnviar.disabled = false;
    conversa.removeAttribute("aria-busy");
    entrada.focus();
    atualizarSidebar();   // atualiza a aba ativa sem recarregar a página
    atualizarPainelPlano(estado.conversationId);   // 9.3: cria/atualiza o painel do plano
    // M1C.4: pedido com anexos → seleção, prateleira e 🔒 Local voltam do backend.
    if (anexoIds && anexoIds.length) await depoisDoEnvioComAnexos(recebido, anexoIds);
  }
}

// Recarrega a conversa ativa da persistência e renderiza o último turno do Jarvis, caso
// o retorno HTTP tenha se perdido (proxy/socket) mas o Runtime já tenha persistido.
async function reconciliarConversa(){
  try {
    if (!estado.conversationId) return;
    const r = await fetch("/conversations/" + encodeURIComponent(estado.conversationId));
    if (!r.ok) return;
    const c = await r.json();
    const msgs = (c && (c.mensagens || c.messages)) || [];
    const ultima = msgs.length ? msgs[msgs.length - 1] : null;
    const papel = ultima && (ultima.role || ultima.papel);         // coluna real: role
    const conteudo = ultima && (ultima.texto || ultima.conteudo);  // coluna real: texto
    if (ultima && papel && papel !== "user" && conteudo) {
      addMsg(String(conteudo), "jarvis");        // exibe a resposta recuperada, sem F5
    }
  } catch (e) { /* silencioso: reconciliação é best-effort */ }
}

function enviarDaEntrada() {
  const t = entrada.value;
  if (!t.trim()) return;
  // M1C.4 (DEC-079): com upload em curso a mensagem não sai — nada é tratado como anexado
  // antes de estar pronto. O texto digitado fica onde está.
  if (anexosUI.lote) { anunciarAnexos(TEXTO_ANEXOS.aguarde); return; }
  entrada.value = "";
  enviar(t, anexosParaEnvio()).then(atualizarEnvio);
}

btnEnviar.addEventListener("click", enviarDaEntrada);
entrada.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); enviarDaEntrada(); }
});

// ---- Morning Briefing (Sprint 2.1): manual, somente leitura, card efêmero -------
// O card não entra na conversa nem é persistido; só o resumo operacional fica no Runtime.
// M1B.3 (DEC-069): o card só mostra estado que o payload prova — `error_code` e os flags
// `partial`/`truncated` da seção viram marcas curtas; nada é inferido.
const BF_ESTADO = { ok: "ok", empty: "vazio", unavailable: "indisponível", error: "erro" };
const BF_CODIGO = { not_configured: "não configurado", auth_required: "autorização necessária" };
const BF_GERAL = { complete: "completo", partial: "parcial", unavailable: "sem dados" };
const btnBriefing = document.getElementById("btn-briefing");
let briefingOcupado = false;
function bfQuando(iso, dia) {               // horário local; data só se não for o dia do briefing
  try {
    const d = new Date(iso);
    const ymd = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" +
      String(d.getDate()).padStart(2, "0");
    if (ymd === dia) return horaDe(iso);
    return d.toLocaleDateString([], { day: "2-digit", month: "2-digit" }) + " " + horaDe(iso);
  } catch (e) { return ""; }
}
function bfLink(ref) {                     // só https; o clique abre a publicação original
  try { const u = new URL(ref); return u.protocol === "https:" ? u.href : null; }
  catch (e) { return null; }
}
function bfAttr(s) {
  return String(s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/'/g, "&#39;")
    .replace(/</g, "&lt;").replace(/>/g, "&gt;");
}
function bfTitulo(i) {
  const link = i.ref ? bfLink(i.ref) : null;
  return link ? "<a href='" + bfAttr(link) + "' target='_blank' rel='noopener noreferrer'>" +
    esc(i.title) + "</a>" : esc(i.title);
}
function cardBriefing(b) {
  const card = document.createElement("div");
  card.className = "briefing"; card.setAttribute("role", "region");
  card.setAttribute("aria-label", "Morning Briefing");
  let h = "<div class='bf-topo'>☀️ Morning Briefing · " + esc(b.day) + " · " +
    esc(BF_GERAL[b.overall] || b.overall) + "</div><div class='bf-sub'>gerado às " +
    esc(horaDe(b.finished_at)) + " · " + esc(Math.round(b.duration_ms || 0)) +
    " ms · somente leitura · não fica salvo na conversa</div>";
  (b.sections || []).forEach(s => {
    const st = BF_ESTADO[s.status] ? s.status : "";      // fora do contrato: mostrado como veio
    const meta = [];
    if (s.origin) meta.push("fonte " + s.origin);
    if (s.as_of) meta.push("dados de " + bfQuando(s.as_of, b.day));
    meta.push("consultado " + bfQuando(s.fetched_at, b.day));
    const marcas = [];
    if (BF_CODIGO[s.error_code]) marcas.push(BF_CODIGO[s.error_code]);
    if (s.partial === true) marcas.push("parcial");
    if (s.truncated === true) marcas.push("mais itens não exibidos");
    h += "<div class='bf-sec' data-status='" + st + "'><span class='bf-badge' data-status='" +
      st + "'>" + esc(BF_ESTADO[s.status] || s.status) + "</span>" +
      marcas.map(m => "<span class='bf-badge bf-marca'>" + esc(m) + "</span>").join("") +
      "<b>" + esc(s.label || s.section) +
      "</b> <span class='bf-meta'>" + esc(meta.join(" · ")) + "</span>";
    if (s.message) h += "<div class='bf-msg'>" + esc(s.message) + "</div>";
    const itens = s.items || [];
    if (itens.length) h += "<ul>" + itens.map(i => "<li>" +
      (i.at ? esc(bfQuando(i.at, b.day)) + " " : "") +
      bfTitulo(i) + (i.detail ? " — " + esc(i.detail) : "") + "</li>").join("") + "</ul>";
    h += "</div>";
  });
  h += "<details><summary>Texto do briefing</summary><pre class='doc'>" + esc(b.text) +
    "</pre></details>";
  card.innerHTML = h; conversa.appendChild(card); rolar();
  return card;
}
async function gerarBriefing() {
  if (briefingOcupado) return;
  briefingOcupado = true; btnBriefing.disabled = true;
  trocarView("conversa");
  const loader = addMsg("Gerando briefing…", "sistema");
  try {
    const r = await fetch("/briefing/run", { method: "POST",
      headers: { "Content-Type": "application/json" }, body: "{}" });
    let d = {};
    try { d = await r.json(); } catch (e) { d = {}; }
    removerLoader(loader);
    if (r.status === 409)
      addMsg("Já existe um briefing em execução. Aguarde e tente de novo.", "sistema");
    else if (!r.ok || !d.briefing) addMsg("Não foi possível gerar o briefing agora (" +
      (d.erro || r.status) + ").", "sistema");
    else cardBriefing(d.briefing);
  } catch (e) {
    removerLoader(loader);
    addMsg("Não foi possível gerar o briefing agora. O Runtime está rodando?", "sistema");
  } finally {
    briefingOcupado = false; btnBriefing.disabled = false;
  }
}
btnBriefing.addEventListener("click", gerarBriefing);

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
  // M1C.4: nome de anexo só aparece com a Conversa aberta — fora dela a prateleira some.
  document.getElementById("anexos-area").classList.toggle("oculto", nome !== "conversa");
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
// M1B.1 (DEC-069): aprovação é decisão registrada, nunca "feito" — sem verde. "Nada
// executado" só fora da mutação do Developer, que tem executor próprio.
function emojiAprovacao(a) {
  if (a === "aprovada") return "📝";
  if (a === "recusada") return "⛔";
  return "🟠";
}
function ehDoDeveloper(tipo) { return String(tipo || "").startsWith("developer_mutacao"); }
function labelAprovacao(a, developer) {
  if (a === "aprovada") return "Decisão registrada" + (developer ? "" : " · nada executado");
  if (a === "recusada") return "Recusa registrada" + (developer ? "" : " · nada executado");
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
    sidebarConteudo.innerHTML = '<div class="hint">Nenhuma execução ainda.</div>';   // DEC-069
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
      (ap ? " · " + emojiAprovacao(ap) + " " + labelAprovacao(ap, ehDoDeveloper(e.tipo)) : "");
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
    const info = document.createElement("div");
    info.className = "item-info";
    const top = document.createElement("div");
    top.className = "item-top";
    const titulo = (c.titulo || "").trim() || "Nova conversa";
    top.textContent = "💬 " + titulo;
    const sub = document.createElement("div");
    sub.className = "item-sub"; sub.textContent = horaDe(c.atualizado_em);
    info.appendChild(top); info.appendChild(sub);
    info.onclick = () => abrirConversa(c.conversation_id);
    // Botão de excluir: <button> real (acessível por teclado, não depende de hover).
    const del = document.createElement("button");
    del.className = "item-del"; del.type = "button";
    del.textContent = "🗑"; del.title = "Excluir conversa";
    del.setAttribute("aria-label", "Excluir conversa " + titulo);
    del.onclick = (ev) => { ev.stopPropagation(); excluirConversa(c.conversation_id, titulo); };
    item.appendChild(info); item.appendChild(del);
    sidebarConteudo.appendChild(item);
  });
}

async function excluirConversa(id, titulo) {
  if (!confirm("Excluir a conversa \\"" + (titulo || "") + "\\"? As mensagens e os anexos dela " +
               "são removidos. Esta ação não pode ser desfeita."))
    return;                                        // cancelar não apaga nada
  try {
    const r = await fetch("/conversations/" + encodeURIComponent(id), { method: "DELETE" });
    if (!r.ok) { alert("Não foi possível excluir a conversa agora."); return; }
  } catch (e) { alert("Falha ao excluir (Runtime offline?)."); return; }
  // Remove do estado local e atualiza a sidebar imediatamente.
  estado.conversas = (estado.conversas || []).filter((c) => c.conversation_id !== id);
  if (estado.conversationId === id) {              // apagou a conversa ATIVA → estado limpo
    estado.conversationId = null;
    conversa.innerHTML = "";
    prepararAnexos(null, false);                   // sem conversa: sem chips e sem 🔒 Local
    trocarView("conversa");
  }
  renderConversas(estado.conversas);
}

async function novaConversa(focar) {
  try {
    const r = await fetch("/conversations", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ origem: "dashboard" })
    });
    const c = await r.json();
    estado.conversationId = c.conversation_id;
    prepararAnexos(c, false);                            // conversa nova: prateleira vazia
  } catch (e) { return; }
  setModoSelect("automatic");                            // Nova conversa começa em Automático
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
    prepararAnexos(conv, true);                         // chips do servidor, nenhum selecionado
    setModoSelect(conv.mode || "automatic");            // seletor reflete o modo da conversa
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
    mostrarResposta({ status: rec.status, request_id: rec.request_id, resposta: rec.resposta || {} });
    // M1B.1 (DEC-069): execução reaberta é SÓ LEITURA — nunca cria card: a pendência
    // pertence à conversa de origem, e daqui a decisão iria para a conversa ativa.
    // Estado LOCAL (aprovState, só o que o Core confirmou) antes do persistido (Bug 2).
    if (rec.status === "pendente_aprovacao") {
      const sid = exec.solicitacao_id;
      const local = sid && aprovState[sid];
      const ap = local === "registrada" ? "aprovada" : local === "recusada" ? "recusada"
                 : exec.approval_status;
      const developer = ehDoDeveloper(resultado.tipo);
      if (local === "resolvendo") addMsg("Decisão em processamento…", "sistema");
      else if (ap === "aprovada")
        addMsg("📝 Decisão registrada." + (developer ? "" : " " + NADA_EXECUTADO), "sistema");
      else if (ap === "recusada")
        addMsg("⛔ Recusa registrada." + (developer ? "" : " Nada foi executado."), "sistema");
      else addMsg("🟠 Aprovação pendente. Decida no card da conversa de origem.", "sistema");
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
    sidebarConteudo.innerHTML = '<div class="hint">Carregue um currículo/vaga na aba Candidatura para começar.</div>';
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
  if (!pend.length && !apr.length && !rec.length) {
    sidebarConteudo.innerHTML = '<div class="hint">Nenhuma aprovação registrada ainda.</div>';
    return;
  }
  // M1B.1 (DEC-069): a fila só LÊ. Decidir daqui mandaria "sim/não" para a conversa ativa,
  // não para a dona da aprovação; a decisão fica no card da conversa de origem (até a M4).
  const aviso = document.createElement("div");
  aviso.className = "hint"; aviso.textContent = "Somente leitura. Decida no card da conversa de origem.";
  sidebarConteudo.appendChild(aviso);
  secaoFila("🟠 Pendentes", pend);
  secaoFila("📝 Decisões registradas", apr);
  secaoFila("⛔ Recusas registradas", rec);
}

function secaoFila(titulo, itens) {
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
    sub.className = "item-sub";
    sub.textContent = horaDe(e.criado_em) + " · " + labelAprovacao(e.approval_status, ehDoDeveloper(e.tipo));
    item.appendChild(top); item.appendChild(sub);
    item.onclick = () => abrirExecucao(e);       // só mostra a execução; nunca decide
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
  if (!estado.cv) { aviso.textContent = "Carregue um currículo primeiro."; return; }
  const vagaTxt = document.getElementById("vaga-texto").value.trim();
  if (!estado.vaga && !vagaTxt) { aviso.textContent = "Carregue a vaga (arquivo) ou cole o texto."; return; }
  // Frase de conexão longa (>30 chars) com a palavra "vaga" colada ao caminho da
  // vaga: o extrator do pipeline classifica currículo/vaga pela janela de 30 chars
  // ANTES de cada caminho; assim o nome do currículo (ex.: "cv.pdf") não vaza para
  // a janela da vaga e nada é classificado errado.
  let texto = "prepare candidatura assistida usando o meu curriculo em " + estado.cv.caminho +
              " e considere a descricao da vaga que esta em ";
  texto += estado.vaga ? estado.vaga.caminho : vagaTxt;

  btnAnalisar.disabled = true; aviso.textContent = "Analisando… (pode levar alguns segundos)";
  try {
    const env = await processarCandidatura(texto);
    const res = (env.resposta || {}).resultado || {};
    if (env.status === "sucesso" && res.tipo === "candidatura_assistida") {
      estado.pacote = res;
      renderAnalise(res);
      document.getElementById("gerar-area").classList.remove("oculto");
      document.getElementById("candidatura-gerada").classList.add("oculto");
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

// Sprint 11 (Fluxo B): matching por CATEGORIAS. Mostra a compatibilidade geral
// (obrigatórios aplicáveis), a quebra por categoria e o status de cada requisito.
var _STATUS_ROTULO = {comprovado:"comprovado", parcial:"parcial",
                      nao_comprovado:"não comprovado", nao_aplicavel:"não aplicável"};
var _STATUS_COR = {comprovado:"#2e7d32", parcial:"#b8860b",
                   nao_comprovado:"#b00020", nao_aplicavel:"#6b7280"};
function _statusChip(st) {
  return '<span style="font-size:11px;padding:1px 7px;border-radius:9px;color:#fff;background:'
    + (_STATUS_COR[st] || "#6b7280") + '">' + esc(_STATUS_ROTULO[st] || st) + '</span>';
}
function blocoCategorias(pkg) {
  const mc = pkg.match_categorias;
  if (!mc || !mc.por_categoria || !mc.por_categoria.length) return "";
  const pct = (mc.compatibilidade_geral_pct != null) ? mc.compatibilidade_geral_pct : "?";
  const semObrig = !mc.obrigatorios_aplicaveis;
  let html =
    (semObrig
      ? '<div class="compat" style="font-size:18px">Análise por categorias ' +
        '<small>(a vaga não traz requisitos obrigatórios estruturados — avaliação por contexto)</small></div>'
      : '<div class="compat">' + esc(pct) + '% ' +
        '<small>compatibilidade geral (requisitos obrigatórios aplicáveis: ' +
        esc(mc.obrigatorios_aplicaveis) + ')</small></div>') +
    "<div class='arq' style='color:#9aa0a6'>Cada requisito é classificado em uma de 6 categorias e " +
    "recebe um status factual (comprovado / parcial / não comprovado / não aplicável). " +
    "Logística/condições (local, escala) não penalizam — ficam “não aplicável”. Pesos: " +
    "comprovado=1, parcial=0,5, não comprovado=0; “não aplicável” fora do denominador.</div>";
  mc.por_categoria.forEach(function (c) {
    const sp = (c.score_obrigatorio != null) ? Math.round(c.score_obrigatorio * 100) + "%" : "—";
    html += '<div style="margin:10px 0;padding:8px 10px;border:1px solid #23262d;border-radius:8px">' +
      '<div style="display:flex;justify-content:space-between;gap:8px">' +
      '<strong>' + esc(c.rotulo) + '</strong>' +
      '<span class="arq" style="color:#9aa0a6">obrig.: ' + esc(sp) + '</span></div>' +
      '<div style="margin-top:6px;display:flex;flex-direction:column;gap:4px">' +
      (c.requisitos || []).map(function (r) {
        return '<div style="display:flex;justify-content:space-between;gap:10px;align-items:center">' +
          '<span>' + esc(r.requisito) + (r.classe !== "obrigatorio"
            ? ' <em class="arq" style="color:#9aa0a6">(' + esc(r.classe) + ')</em>' : '') + '</span>' +
          _statusChip(r.status) + '</div>';
      }).join("") + '</div></div>';
  });
  return html;
}

const AVISO_RASCUNHO =
  "⚠ RASCUNHO — revise antes de usar. O Jarvis não envia candidaturas: o envio é feito por você fora do Jarvis.";
function blocoFontesValidacao(pkg) {
  const val = pkg.validacao || {};
  const obs = pkg.observacoes || [];
  // Fallbacks aplicados = observações que descrevem descartes/substituições.
  const fallbacks = obs.filter(o => /descartad|fallback|substitu|mantid/i.test(o));
  const outros = obs.filter(o => !fallbacks.includes(o));
  const qissues = pkg.qualidade_issues || [];
  const incompleto = pkg.rascunho_incompleto || qissues.length > 0;
  const okFactual = (val.ok !== false) && fallbacks.length === 0 && !incompleto;
  let valHtml;
  if (incompleto) {
    // Sprint 11 (QA C): nunca "pronto" com placeholders/afirmações/objetivo anterior/perguntas off-topic.
    valHtml = "<div class='chip falta'>⛔ RASCUNHO INCOMPLETO — requer revisão humana</div>" +
      ul(qissues.map(q => q.tipo + ": " + (q.encontrado || "")));
  } else if (okFactual) {
    valHtml = "<div class='chip ok'>✅ Sem problemas factuais detectados</div>";
  } else {
    valHtml = "<div class='chip falta'>⚠ Conteúdo corrigido por fallback</div>" + ul(fallbacks);
  }
  // DEC-069: preparação nunca é envio — o Jarvis não envia candidaturas.
  const revisao = pkg.requer_aprovacao_humana
    ? "<div class='arq'>" + AVISO_RASCUNHO + "</div>"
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
  const temCategorias = pkg.match_categorias && (pkg.match_categorias.por_categoria || []).length;
  el.innerHTML =
    "<h2>2 · Análise</h2>" +
    // Fluxo B: análise por categorias é a principal quando disponível.
    (temCategorias
      ? blocoCategorias(pkg) +
        "<hr style='border:0;border-top:1px solid #23262d;margin:14px 0'>" +
        '<div class="compat" style="font-size:16px">' + esc(pkg.compatibilidade || "?") +
        ' <small>aderência técnica (só tecnologias da vaga — métrica secundária)</small></div>'
      : '<div class="compat">' + esc(pkg.compatibilidade || "?") + ' <small>aderência técnica (só tecnologias da vaga)</small></div>' +
        "<div class='arq' style='color:#9aa0a6'>⚠ Este percentual mede apenas as TECNOLOGIAS da vaga. " +
        "Formação, experiência, ferramentas/processos, LGPD/segurança e logística (local/escala) " +
        "não entram no cálculo automático — revise os requisitos da vaga abaixo manualmente.</div>" +
        "<h3>Requisitos da vaga (revisão manual)</h3>" +
        ul([].concat((pkg.requisitos && pkg.requisitos.obrigatorios) || [],
                     (pkg.requisitos && pkg.requisitos.desejaveis) || []))) +
    "<h3>Requisitos atendidos (tecnologias)</h3>" + chips(m.tecnologias_comprovadas || [], "ok") +
    "<h3>Requisitos não comprovados (tecnologias)</h3>" + chips(m.tecnologias_ausentes || [], "falta") +
    "<h3>Outros requisitos sem evidência</h3>" + ul(m.requisitos_sem_evidencia || []) +
    "<h3>Pontos fortes</h3>" + ul(pkg.pontos_fortes || []) +
    "<h3>Lacunas / a desenvolver</h3>" + ul(fracos) +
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

// "não informado" e vazios NÃO são impressos no currículo (preserva o dado interno,
// mas não polui o visual). Genérico — sem hardcode de dados pessoais.
function _val(v){ return (v && String(v).trim() && v !== "não informado") ? String(v).trim() : ""; }
function _rotuloLink(u){
  const low = String(u || "").toLowerCase();
  if (low.includes("linkedin")) return "LinkedIn";
  if (low.includes("github")) return "GitHub";
  if (low.includes("gitlab")) return "GitLab";
  if (low.includes("behance")) return "Behance";
  return "";
}
function _a4Preview(estr, textoCru) {
  // Preview visual (A4) do currículo adaptado a partir do dict estruturado do pipeline.
  const e = estr || {};
  // Cabeçalho profissional: identidade/contato vêm do `cabecalho` (contato) e `links`
  // do inventário factual. Só renderiza campos REAIS; nada é inventado.
  const cab = e.cabecalho || e.contato || {};
  const nome = _val(cab.nome) || "Currículo";
  const contatoLinha = [cab.cidade, cab.uf, cab.telefone, cab.email].map(_val)
    .filter(Boolean).join(" | ");
  const linksLinha = (e.links || []).filter(Boolean).map(u => {
    const r = _rotuloLink(u);
    return r ? (r + ": " + esc(u)) : esc(u);
  }).join(" | ");
  const comp = (e.competencias || []).map(c => esc(c.nome) + (c.nivel ? " (" + esc(c.nivel) + ")" : "")).join(" · ");
  const exps = (e.experiencias || []).map(x => {
    const cargo = _val(x.cargo), empresa = _val(x.empresa);
    const cab2 = [cargo, empresa].filter(Boolean).map(esc).join(" — ");
    const per = (x.inicio || x.fim) ? " (" + esc([_val(x.inicio), _val(x.fim)].filter(Boolean).join("–")) + ")" : "";
    return "<div class='a4-item'><b>" + (cab2 || "Experiência") + per + "</b>" +
      ((x.descricoes || []).length ? "<ul>" + x.descricoes.map(d => "<li>" + esc(d) + "</li>").join("") + "</ul>" : "") +
      "</div>";
  }).join("");
  const form = (e.formacao || []).map(f => {
    const curso = _val(f.curso), inst = _val(f.instituicao);
    const titulo = [curso, inst].filter(Boolean).map(esc).join(" — ");
    const per = (f.inicio || f.fim) ? " (" + esc([_val(f.inicio), _val(f.fim)].filter(Boolean).join("–")) + ")" : "";
    return titulo ? "<div class='a4-item'>" + titulo + per + "</div>" : "";
  }).filter(Boolean).join("");
  const proj = (e.projetos || []).map(p => "<div class='a4-item'>" + esc(_val(p.nome)) + "</div>").filter(x => x !== "<div class='a4-item'></div>").join("");
  return "<div class='a4'>" +
    "<div class='a4-head'><h2>" + esc(nome) + "</h2>" +
      (contatoLinha ? "<div class='a4-contato'>" + contatoLinha + "</div>" : "") +
      (linksLinha ? "<div class='a4-contato'>" + linksLinha + "</div>" : "") +
    "</div>" +
    (e.resumo_profissional ? "<h4>Resumo</h4><p>" + esc(e.resumo_profissional) + "</p>" : "") +
    (exps ? "<h4>Experiência</h4>" + exps : "") +
    (form ? "<h4>Formação</h4>" + form : "") +
    (proj ? "<h4>Projetos</h4>" + proj : "") +
    (comp ? "<h4>Competências</h4><p>" + comp + "</p>" : "") +
    (!e.resumo_profissional && !exps && !form ? "<pre class='doc'>" + esc(textoCru || "—") + "</pre>" : "") +
    "</div>";
}
function renderCandidaturaGerada(pkg) {
  // Currículo adaptado JÁ traz os níveis originais preservados; nada é regenerado aqui.
  const el = document.getElementById("candidatura-gerada");
  el.classList.remove("oculto");
  const estr = pkg.curriculo_adaptado_estruturado || {};
  const cru = pkg.curriculo_adaptado || "";
  // O editor é só uma área temporária: nada do que é digitado é persistido (DEC-069).
  el.innerHTML =
    "<div class='rascunho-banner' role='note'>" + AVISO_RASCUNHO + "</div>" +
    "<h3>Currículo adaptado</h3>" +
    "<button class='btn-editar' onclick='alternarEditarCurriculo()'>✎ Editar texto temporariamente</button> " +
    "<span id='cv-editor-aviso' class='arq'>Alterações não são salvas.</span>" +
    "<div id='cv-preview'>" + _a4Preview(estr, cru) + "</div>" +
    "<textarea id='cv-editor' class='oculto' aria-label='Editar texto temporariamente' " +
      "aria-describedby='cv-editor-aviso'>" + esc(cru) + "</textarea>" +
    "<h3>Mensagem de apresentação</h3><pre class='doc'>" + esc(pkg.mensagem_apresentacao || "—") + "</pre>" +
    "<h3>Perguntas previstas</h3>" + ul(pkg.perguntas_entrevista || []) +
    "<h3>Recomendações</h3>" + ul(pkg.recomendacoes || []);
}
function alternarEditarCurriculo() {
  const pv = document.getElementById("cv-preview"), ed = document.getElementById("cv-editor");
  if (!pv || !ed) return;
  const editando = !ed.classList.contains("oculto");
  pv.classList.toggle("oculto", !editando);   // ao voltar, mostra preview
  ed.classList.toggle("oculto", editando);
}

// M1B.1 (DEC-069): não há envio de candidatura na UI — o Jarvis prepara e analisa; o envio
// é do usuário, fora do Jarvis. Rascunho incompleto segue sinalizado em "Validação factual".
document.getElementById("btn-gerar").addEventListener("click", () => {
  const pkg = estado.pacote; if (!pkg) return;
  renderCandidaturaGerada(pkg);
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
  document.getElementById("cand-aviso").textContent = "Candidatura reaberta da biblioteca (dados persistidos).";
}

// ---- Status do Runtime -------------------------------------------------
async function checarStatus() {
  try {
    const r = await fetch("/health");
    const h = await r.json();
    if (h.online) {
      elStatus.textContent = "🟢 Jarvis local ativo · Versão " + (h.versao || "?") +   // DEC-069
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


# ---------------------------------------------------------------------------
# Sprint 11 — UX e Dashboard unificado. Painel operacional que PROJETA os contratos
# do Runtime (status/tasks/history/approvals/skills/agents/diagnostics/privacy). A UI
# não é fonte de verdade: só lê e, para mutações, chama endpoints que delegam ao
# Approval Gate/Supervisor. Design system acessível (tokens, teclado, contraste,
# reduced-motion), estados loading/empty/error e erro com ID correlacionável.
# ---------------------------------------------------------------------------
SPRINT11_HTML = """
<style>
:root{
  --s11-bg:#0e1116; --s11-surface:#171b22; --s11-border:#2a2f3a; --s11-text:#e6e9ef;
  --s11-muted:#9aa4b2; --s11-accent:#4f8cff; --s11-success:#3fb950; --s11-warning:#d29922;
  --s11-danger:#f85149; --s11-focus:#79c0ff; --s11-radius:10px; --s11-space:12px;
}
#ops-overlay{position:fixed;inset:0;background:var(--s11-bg);color:var(--s11-text);
  display:none;grid-template-columns:220px 1fr;z-index:9999;font-family:-apple-system,Segoe UI,Roboto,sans-serif}
#ops-overlay.aberto{display:grid}
#ops-nav{background:var(--s11-surface);border-right:1px solid var(--s11-border);padding:var(--s11-space);overflow:auto}
#ops-nav h2{font-size:13px;color:var(--s11-muted);text-transform:uppercase;letter-spacing:.05em}
.ops-navbtn{display:block;width:100%;text-align:left;background:none;border:1px solid transparent;
  color:var(--s11-text);padding:8px 10px;border-radius:var(--s11-radius);margin:2px 0;cursor:pointer;font-size:14px}
.ops-navbtn[aria-current="true"]{background:#1f2733;border-color:var(--s11-border)}
.ops-navbtn:hover{background:#1f2733}
.ops-navbtn:focus-visible,.ops-btn:focus-visible,.ops-navbtn:focus,.ops-close:focus-visible{
  outline:2px solid var(--s11-focus);outline-offset:2px}
#ops-main{padding:20px;overflow:auto}
.ops-card{background:var(--s11-surface);border:1px solid var(--s11-border);border-radius:var(--s11-radius);
  padding:14px;margin:8px 0}
.ops-badge{display:inline-block;padding:2px 8px;border-radius:20px;font-size:12px;border:1px solid var(--s11-border)}
.ops-badge[data-state="RUNNING"],.ops-badge[data-tone="ok"]{color:var(--s11-success);border-color:var(--s11-success)}
.ops-badge[data-state="FAILED"],.ops-badge[data-tone="danger"]{color:var(--s11-danger);border-color:var(--s11-danger)}
.ops-badge[data-state="BLOCKED_APPROVAL"],.ops-badge[data-tone="warn"]{color:var(--s11-warning);border-color:var(--s11-warning)}
.ops-table{width:100%;border-collapse:collapse;font-size:13px}
.ops-table th,.ops-table td{border-bottom:1px solid var(--s11-border);padding:6px 8px;text-align:left}
.ops-btn{background:var(--s11-accent);color:#fff;border:none;border-radius:8px;padding:8px 12px;cursor:pointer;font-size:13px}
.ops-btn.danger{background:var(--s11-danger)}
.ops-muted{color:var(--s11-muted)}
.ops-empty,.ops-loading,.ops-error{padding:16px;color:var(--s11-muted);text-align:center}
.ops-error{color:var(--s11-danger)}
.ops-corr{font-family:ui-monospace,Menlo,monospace;font-size:12px;background:#10141b;padding:2px 6px;border-radius:6px}
#ops-open{position:fixed;right:16px;bottom:16px;z-index:9000}
@media (prefers-reduced-motion: reduce){*{transition:none!important;animation:none!important}}
@media (max-width:760px){#ops-overlay{grid-template-columns:1fr}#ops-nav{display:none}}
/* Preview A4 do currículo adaptado (Sprint 11) */
.rascunho-banner{background:#2a2410;border:1px solid #d29922;color:#f0d890;border-radius:8px;padding:8px 12px;margin:8px 0}
.btn-editar{background:#1f2733;border:1px solid #2a2f3a;color:#e6e9ef;border-radius:8px;padding:6px 10px;cursor:pointer;margin-bottom:8px}
.btn-editar:focus-visible{outline:2px solid #79c0ff;outline-offset:2px}
.a4{background:#fff;color:#1a1a1a;max-width:820px;margin:8px 0;padding:32px 40px;border-radius:6px;
    box-shadow:0 2px 12px rgba(0,0,0,.4);line-height:1.5}
.a4 .a4-head h2{margin:0 0 4px;font-size:22px;color:#111}
.a4 .a4-head{margin-bottom:10px;padding-bottom:8px;border-bottom:1px solid #ddd}
.a4 .a4-contato{font-size:12px;color:#333;margin-top:2px;word-break:break-word}
.a4 h4{margin:14px 0 4px;font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:#444;border-bottom:1px solid #ddd;padding-bottom:2px}
.a4 .a4-item{margin:4px 0}
.a4 ul{margin:4px 0 4px 18px}
#cv-editor{width:100%;min-height:280px;background:#0c0e13;color:#e6e6e6;border:1px solid #23262d;border-radius:8px;padding:10px;font-family:ui-monospace,Menlo,monospace}
.oculto{display:none}
</style>

<button id="ops-open" class="ops-btn" onclick="opsToggle(true)" aria-haspopup="dialog">🛰️ Operações</button>

<div id="ops-overlay" role="dialog" aria-modal="true" aria-label="Painel operacional do Jarvis">
  <nav id="ops-nav" role="navigation" aria-label="Navegação do painel">
    <h2>Jarvis</h2>
    <button class="ops-navbtn" data-screen="home" aria-current="true" onclick="opsShow('home')">Home</button>
    <button class="ops-navbtn" data-screen="tasks" onclick="opsShow('tasks')">Tasks</button>
    <button class="ops-navbtn" data-screen="timeline" onclick="opsShow('timeline')">Timeline</button>
    <button class="ops-navbtn" data-screen="aprovacoes" onclick="opsShow('aprovacoes')">Aprovações</button>
    <button class="ops-navbtn" data-screen="memoria" onclick="opsShow('memoria')">Memória</button>
    <button class="ops-navbtn" data-screen="grafo" onclick="opsShow('grafo')">Grafo</button>
    <button class="ops-navbtn" data-screen="fontes" onclick="opsShow('fontes')">Fontes</button>
    <button class="ops-navbtn" data-screen="skills" onclick="opsShow('skills')">Skills &amp; Agentes</button>
    <button class="ops-navbtn" data-screen="saude" onclick="opsShow('saude')">Saúde</button>
    <button class="ops-navbtn" data-screen="privacidade" onclick="opsShow('privacidade')">Privacidade</button>
    <button class="ops-navbtn" onclick="opsToggle(false)" style="margin-top:16px">← Voltar à conversa</button>
  </nav>
  <main id="ops-main" role="main" aria-live="polite" tabindex="-1">
    <div id="ops-screen"><div class="ops-loading" role="status">Carregando…</div></div>
  </main>
</div>

<script>
// A UI é PROJEÇÃO: só lê contratos e, p/ mutar, chama endpoints que delegam ao Core.
// Nenhuma regra de autorização/transição vive aqui.
const OPS = {tela:"home", timer:null, foco:null};
function opsToggle(abrir){
  const ov=document.getElementById('ops-overlay');
  ov.classList.toggle('aberto', abrir);
  if(abrir){ OPS.foco=document.activeElement; document.getElementById('ops-main').focus(); opsShow(OPS.tela); }
  else { if(OPS.timer) clearInterval(OPS.timer); if(OPS.foco) OPS.foco.focus(); }
}
async function opsGet(p){
  try{ const r=await fetch(p,{headers:{'Accept':'application/json'}}); return {ok:r.ok, code:r.status, data:await r.json()}; }
  catch(e){ return {ok:false, code:0, data:{erro:'runtime_indisponivel'}}; }
}
async function opsPost(p, body){
  try{ const r=await fetch(p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});
       return {ok:r.ok, code:r.status, data:await r.json()}; }
  catch(e){ return {ok:false, code:0, data:{erro:'runtime_indisponivel'}}; }
}
function opsErro(msg, id){
  const idhtml = id ? '<div>ID: <span class="ops-corr">'+opsSafe(id)+'</span> '+
    '<button class="ops-btn" onclick="opsCopiar(\\''+opsSafe(id)+'\\')">Copiar ID</button></div>' : '';
  return '<div class="ops-error" role="alert">'+opsSafe(msg)+
    '<div class="ops-muted">Ação sugerida: tentar novamente ou verificar o serviço.</div>'+idhtml+'</div>';
}
function opsCopiar(t){ try{ navigator.clipboard.writeText(t); }catch(e){} }
function opsSafe(s){ return String(s==null?'':s).replace(/[&<>"]/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
function opsKV(obj){  // renderiza campos legíveis (não JSON cru); vazio → nota
  const ks=Object.keys(obj||{}).filter(k=>obj[k]!=null && obj[k]!=='' && !(Array.isArray(obj[k])&&!obj[k].length));
  if(!ks.length) return '<div class="ops-muted">— sem dados</div>';
  return '<table class="ops-table"><tbody>'+ks.map(k=>{ let v=obj[k];
    if(typeof v==='object') v=JSON.stringify(v);
    return '<tr><td class="ops-muted">'+opsSafe(k)+'</td><td>'+opsSafe(v)+'</td></tr>'; }).join('')+'</tbody></table>';
}
async function opsImportar(){  // upload → ingestão pelo pipeline EXISTENTE (não parseia na UI)
  const inp=document.getElementById('ops-file'); const st=document.getElementById('ops-import-status');
  const f=inp && inp.files && inp.files[0];
  if(!f){ st.textContent='Selecione um arquivo primeiro.'; return; }
  st.textContent='Enviando '+f.name+'…';
  let up;
  try{
    const r=await fetch('/upload',{method:'POST',body:f,
      headers:{'X-Filename':encodeURIComponent(f.name),'X-Slot':'fonte'}});
    up=await r.json(); if(!r.ok||!up.ok){ throw up; }
  }catch(e){ st.innerHTML=opsErro('Falha ao enviar o arquivo ('+opsSafe((e&&e.erro)||'')+').'); return; }
  st.textContent='Ingerindo…';
  const ing=await opsPost('/ingest/sources',{path:up.caminho});
  if(!ing.ok){
    const id=(ing.data&&(ing.data.correlation_id||ing.data.request_id))||'';
    st.innerHTML=opsErro('Não foi possível ingerir o arquivo. '+opsSafe((ing.data&&ing.data.detalhe)||''), id);
    return;
  }
  st.innerHTML='<span class="ops-badge" data-tone="ok">Ingerido</span> '+opsSafe(f.name);
  opsShow('fontes');   // recarrega Fontes do Core
}
async function opsGrafoBuscar(){  // só consulta o endpoint que EXIGE entity após entrada válida
  const q=(document.getElementById('ops-graph-q').value||'').trim();
  const res=document.getElementById('ops-graph-res');
  if(!q){ res.innerHTML='<div class="ops-empty">Digite uma entidade para explorar.</div>'; return; }
  res.innerHTML='<div class="ops-loading" role="status">Buscando…</div>';
  const r=await opsGet('/graph/neighbors?entity='+encodeURIComponent(q)+'&direction=both');
  if(!r.ok){
    // distingue (mesmo contrato do Core): entidade ausente × grafo indisponível.
    const err=(r.data&&r.data.erro)||'';
    if(err==='entidade_nao_encontrada'){
      res.innerHTML='<div class="ops-empty">A entidade “'+opsSafe(q)+'” não existe no grafo. '+
        'O grafo é populado por ingestão de documentos (não por pesquisa web).</div>'; }
    else if(err==='nao_encontrado'){
      res.innerHTML=opsErro('Grafo indisponível no momento.', q); }
    else { res.innerHTML=opsErro('Não foi possível consultar o grafo.', q); }
    return;
  }
  const viz=(r.data.neighbors||r.data.vizinhos||[]);
  const rels=(r.data.relations||[]);
  if(!viz.length){ res.innerHTML='<div class="ops-empty">Sem relações para “'+opsSafe(q)+'”.</div>'; return; }
  const centroId=r.data.entity||'';
  // relação (+evidência) que conecta o centro a cada vizinho — apresentação humana.
  const relDe=(vid)=> rels.find(x=> x.src===vid || x.dst===vid) || null;
  const TIPO={source:'Fonte',conceito:'Conceito',skill:'Competência',project:'Projeto',
              person:'Pessoa',study:'Estudo',goal:'Objetivo',decision:'Decisão'};
  res.innerHTML='<div class="ops-card"><b>Vizinhos de “'+opsSafe(q)+'” ('+viz.length+')</b></div>'+
    viz.map(v=>{
      const rel=relDe(v.id);
      const ev=(rel&&(rel.evidence||[])[0])||null;
      let pagina='';
      if(ev&&ev.locator&&ev.locator.page!=null) pagina='página '+opsSafe(ev.locator.page);
      else if(ev&&ev.chunk_id) pagina='trecho '+opsSafe(ev.chunk_id);
      let c='<div class="ops-card">';
      c+='<div class="ops-badge">'+opsSafe(TIPO[v.type]||v.type||'entidade')+'</div> ';
      c+='<b>'+opsSafe(v.name||v.id)+'</b>';
      if(rel) c+='<div class="ops-muted">Relação: '+opsSafe(rel.relation_type)+
                 (rel.status_efetivo==='proposed'?' (proposta — ainda não aprovada)':'')+'</div>';
      if(ev) c+='<div class="ops-muted">Evidência/proveniência: '+
                (pagina?opsSafe(pagina):'registrada')+'</div>';
      // detalhes técnicos ficam recolhidos (não são a representação principal).
      c+='<details><summary class="ops-muted">detalhes técnicos</summary>'+
         '<pre style="white-space:pre-wrap;font-size:11px">'+
         opsSafe(JSON.stringify(rel?{entidade:v,relacao:rel}:v,null,2))+'</pre></details>';
      return c+'</div>';
    }).join('');
}
function opsShow(tela){
  OPS.tela=tela;
  document.querySelectorAll('.ops-navbtn').forEach(b=>b.setAttribute('aria-current', b.dataset.screen===tela ? 'true':'false'));
  const el=document.getElementById('ops-screen'); el.innerHTML='<div class="ops-loading" role="status">Carregando…</div>';
  if(OPS.timer) clearInterval(OPS.timer);
  const rapido = (tela==='home'||tela==='tasks'||tela==='aprovacoes');
  (opsRender[tela]||opsRender.home)();
  OPS.timer=setInterval(()=> (opsRender[tela]||opsRender.home)(), rapido?4000:15000);  // polling adaptativo
}
const opsRender={
  async home(){ const r=await opsGet('/status'); const el=document.getElementById('ops-screen'); if(!r.ok){el.innerHTML=opsErro('Não foi possível carregar a Home.');return;}
    // M1B.3 (DEC-069): conta só especialista conectado ao Core (`/agents`); o número de
    // `/status` é o tamanho do catálogo e inclui módulos não conectados.
    const ra=await opsGet('/agents');
    const conectados=ra.ok?(ra.data.agents||[]).filter(a=>a.conectado===true).length:null;
    const d=r.data; el.innerHTML='<section role="region" aria-label="Home"><h1>Home</h1>'+
      '<div class="ops-card">Jarvis: <span class="ops-badge" data-tone="'+(d.persistencia?'ok':'danger')+'">'+opsSafe(d.online)+'</span>'+
      ' · Persistência: '+(d.persistencia?'ok':'—')+' · schema '+opsSafe(d.schema_versao)+'</div>'+
      '<div class="ops-card"><b>Precisa da sua ação:</b> '+ (d.acao_necessaria?('<span class="ops-badge" data-tone="warn">sim</span>'):'não') +
      ' · Aprovações pendentes: '+opsSafe(d.aprovacoes_pendentes)+'</div>'+
      '<div class="ops-card">Tarefas ativas: '+opsSafe(d.tarefas_ativas)+' · Especialistas conectados: '+(conectados===null?'—':opsSafe(conectados))+'</div>'+
      '<div class="ops-card">Falhas recentes: '+((d.falhas_recentes||[]).length||'nenhuma')+'</div></section>'; },
  async tasks(){ const r=await opsGet('/tasks'); const el=document.getElementById('ops-screen'); if(!r.ok){el.innerHTML=opsErro('Não foi possível carregar as Tasks.');return;}
    const ts=r.data.tasks||[]; if(!ts.length){el.innerHTML='<div class="ops-empty">Nenhuma task.</div>';return;}
    let h='<section role="region" aria-label="Task Board"><h1>Task Board</h1><table class="ops-table"><thead><tr>'+
      '<th>task_id</th><th>capability</th><th>estado</th><th>attempts</th><th>erro</th><th>ações</th></tr></thead><tbody>';
    ts.forEach(t=>{ const acoes=opsAcoesTask(t);
      h+='<tr><td class="ops-corr">'+opsSafe(t.task_id)+'</td><td>'+opsSafe(t.capability)+'</td>'+
      '<td><span class="ops-badge" data-state="'+opsSafe(t.state)+'">'+opsSafe(t.state)+'</span></td>'+
      '<td>'+opsSafe(t.attempts)+'</td><td>'+opsSafe(t.erro||'')+'</td><td>'+acoes+'</td></tr>'; });
    el.innerHTML=h+'</tbody></table></section>'; },
  async timeline(){ const r=await opsGet('/history'); const el=document.getElementById('ops-screen'); if(!r.ok){el.innerHTML=opsErro('Não foi possível carregar a Timeline.');return;}
    const evs=r.data.events||[]; if(!evs.length){el.innerHTML='<div class="ops-empty">Sem eventos.</div>';return;}
    let h='<section role="region" aria-label="Timeline"><h1>Timeline</h1>';
    evs.slice(0,200).forEach(e=>{ h+='<div class="ops-card"><span class="ops-badge">'+opsSafe(e.evento)+'</span> '+
      '<span class="ops-muted">'+opsSafe(e.criado_em)+'</span><details><summary>Detalhes técnicos</summary>'+
      '<code>'+opsSafe(e.detalhe)+'</code></details></div>'; });
    el.innerHTML=h+'</section>'; },
  async aprovacoes(){ const r=await opsGet('/approvals'); const el=document.getElementById('ops-screen'); if(!r.ok){el.innerHTML=opsErro('Não foi possível carregar as Aprovações.');return;}
    const aps=(r.data.approvals||[]).filter(a=>a.status==='pendente'); if(!aps.length){el.innerHTML='<div class="ops-empty">Nenhuma aprovação pendente.</div>';return;}
    // M1B.1 (DEC-069): somente leitura até a M4 — decidir aqui só mudaria o banco, sem o Core.
    let h='<section role="region" aria-label="Aprovações"><h1>Aprovações</h1>'+
      '<div class="ops-card ops-muted">Somente leitura. Decida no card da conversa de origem.</div>';
    aps.forEach(a=>{ h+='<div class="ops-card"><b>'+opsSafe(a.capability||'ação')+'</b> · risco '+
      '<span class="ops-badge" data-tone="warn">'+opsSafe(a.risco)+'</span><div class="ops-muted">'+opsSafe((a.motivos||[]).join(', '))+
      ' · task/req: <span class="ops-corr">'+opsSafe(a.solicitacao_id||a.request_id)+'</span></div></div>'; });
    el.innerHTML=h+'</section>'; },
  async memoria(){ const cid=estado.conversationId||'';
    // M1B.3 (DEC-069): foco e plano são de UMA conversa — consulta a ativa no endpoint que já
    // aceita o parâmetro; sem conversa ativa, diz isso em vez de "nenhum". Sem contador de
    // propostas: esta tela não tem fonte para ele (exceção C rejeitada).
    const r=await opsGet('/memory'+(cid?'?conversation_id='+encodeURIComponent(cid):'')); const el=document.getElementById('ops-screen'); if(!r.ok){el.innerHTML=opsErro('Não foi possível carregar a Memória.');return;}
    const d=r.data||{}; let h='<section role="region" aria-label="Memória"><h1>Memória</h1>';
    const perfil=d.profile||{}; const conv=d.conversation||{}; const study=d.study||{};
    const semConversa='<div class="ops-muted">— sem conversa ativa: abra uma conversa para ver o foco e o plano dela</div>';
    h+='<div class="ops-card"><b>Perfil</b> <span class="ops-badge" data-tone="ok">persistido</span>'+opsKV(perfil)+'</div>';
    h+='<div class="ops-card"><b>Foco da conversa</b> <span class="ops-badge">memória de conversa</span>'+
       (!cid?semConversa:conv.assunto?opsKV({assunto:conv.assunto}):'<div class="ops-muted">— sem foco ativo</div>')+'</div>';
    h+='<div class="ops-card"><b>Plano de estudo ativo</b>'+(!cid?semConversa:(study && Object.keys(study).length?opsKV(study):'<div class="ops-muted">— nenhum</div>'))+'</div>';
    el.innerHTML=h+'</section>'; },
  async grafo(){ const el=document.getElementById('ops-screen');
    // Estado VAZIO por padrão: só consulta o endpoint que exige entity após entrada válida.
    el.innerHTML='<section role="region" aria-label="Grafo"><h1>Knowledge Graph</h1>'+
      '<div class="ops-card ops-muted">Digite uma entidade para explorar relações, vizinhos e evidências (graph_entity/relation/evidence).</div>'+
      '<div class="ops-card"><label for="ops-graph-q">Entidade</label> '+
      '<input id="ops-graph-q" type="text" aria-label="Entidade do grafo" placeholder="ex.: python" '+
      'onkeydown="if(event.key===\\'Enter\\')opsGrafoBuscar()"> '+
      '<button class="ops-btn" onclick="opsGrafoBuscar()">Explorar</button></div>'+
      '<div id="ops-graph-res"><div class="ops-empty">Nenhuma entidade selecionada.</div></div></section>'; },
  async fontes(){ const r=await opsGet('/ingest/sources'); const el=document.getElementById('ops-screen'); if(!r.ok){el.innerHTML=opsErro('Não foi possível carregar as Fontes.');return;}
    const fs=r.data.sources||[]; let h='<section role="region" aria-label="Fontes"><h1>Fontes e arquivos</h1>';
    // M1B.3 (DEC-069): a ingestão alimenta o Grafo; o chat não consulta Fontes nesta versão.
    h+='<div class="ops-card ops-muted">Fontes alimentam o Grafo. O chat ainda não usa Fontes diretamente nas respostas.</div>';
    // Importar arquivo → pipeline de ingestão existente (upload → /ingest/sources).
    h+='<div class="ops-card"><label for="ops-file">Adicionar arquivo (.pdf/.docx/.txt/.md)</label> '+
       '<input id="ops-file" type="file" accept=".pdf,.docx,.txt,.md" aria-label="Arquivo para ingestão"> '+
       '<button class="ops-btn" onclick="opsImportar()">Importar arquivo</button>'+
       '<div id="ops-import-status" role="status" aria-live="polite"></div></div>';
    if(!fs.length){ h+='<div class="ops-empty">Nenhuma fonte disponível/ingerida.</div>'; }
    else { h+='<table class="ops-table"><thead><tr><th>fonte</th><th>tipo</th><th>status</th><th>data</th></tr></thead><tbody>';
      fs.forEach(f=>{ const nome=f.display_name||f.nome||f.titulo||f.id||'—';
        const sid=(f.id&&f.id!==nome)?('<div class="ops-muted" style="font-size:11px">'+opsSafe(f.id)+'</div>'):'';
        h+='<tr><td>'+opsSafe(nome)+sid+'</td><td>'+opsSafe(f.media_type||f.tipo||'—')+'</td>'+
        '<td><span class="ops-badge">'+opsSafe(f.status||'—')+'</span></td><td class="ops-muted">'+opsSafe(f.created_at||f.criado_em||f.data||'')+'</td></tr>'; });
      h+='</tbody></table>'; }
    el.innerHTML=h+'</section>'; },
  async skills(){ const rs=await opsGet('/skills'); const ra=await opsGet('/agents'); const el=document.getElementById('ops-screen');
    let h='<section role="region" aria-label="Skills e Agentes"><h1>Skills &amp; Agentes</h1>';
    // M1B.3 (DEC-069): o catálogo de roteamento não é capability — `conectado` (do Core real)
    // decide o que está disponível, e a contagem considera só conectado=true.
    h+='<h2>Especialistas</h2>';
    if(!ra.ok){ h+=opsErro('Não foi possível carregar os especialistas.'); }
    else { const ags=ra.data.agents||[];
      h+='<div class="ops-muted">Conectados ao Core: '+ags.filter(a=>a.conectado===true).length+'.</div>';
      ags.forEach(a=>{ h+='<div class="ops-card"><b>'+opsSafe(a.capability)+'</b> · '+opsSafe(a.descricao)+' '+
        (a.conectado===true?'<span class="ops-badge" data-tone="ok">disponível</span>':'<span class="ops-badge">Não conectado</span>')+'</div>'; });
      (ra.data.dev_only||[]).forEach(d=>{ h+='<div class="ops-card"><b>'+opsSafe(d)+'</b> <span class="ops-badge" data-tone="warn">DEV-ONLY</span> — não executável pela UI</div>'; }); }
    // Skills: só o registro local (instalação e permissões); nada as executa no produto.
    h+='<h2>Skills</h2><div class="ops-muted">Registro local de instalação e permissões. O chat não usa skills nesta versão.</div>';
    if(!rs.ok){ h+=opsErro('Não foi possível carregar as skills.'); }
    else { const sk=rs.data.skills||[]; if(!sk.length){h+='<div class="ops-empty">Nenhuma skill instalada.</div>';}
      sk.forEach(s=>{ h+='<div class="ops-card"><b>'+opsSafe(s.name)+'</b> · grants: '+opsSafe((s.granted||[]).join(', ')||'—')+'</div>'; }); }
    el.innerHTML=h+'</section>'; },
  async saude(){ const r=await opsGet('/diagnostics'); const el=document.getElementById('ops-screen'); if(!r.ok){el.innerHTML=opsErro('Não foi possível carregar o Diagnóstico.');return;}
    const d=r.data||{}; const p=d.persistencia||{}; let h='<section role="region" aria-label="Saúde"><h1>Saúde / Diagnóstico</h1>';
    h+='<div class="ops-card">Runtime: <span class="ops-badge" data-tone="ok">'+opsSafe(d.runtime)+'</span></div>';
    h+='<div class="ops-card">Persistência (SQLite): <span class="ops-badge" data-tone="'+(p.ok?'ok':'danger')+'">'+(p.ok?'ok':'falha')+'</span>'+
       ' · schema '+opsSafe(p.schema_versao)+' · execuções '+opsSafe(p.execucoes)+'</div>';
    h+='<div class="ops-card"><b>Tarefas por estado</b>'+opsKV(d.tarefas_por_estado||{})+'</div>';
    h+='<div class="ops-card">Eventos recentes: '+opsSafe(d.eventos_recentes)+'</div>';
    h+='<div class="ops-card ops-muted">'+opsSafe((d.ollama||{}).nota||'')+'</div>';
    el.innerHTML=h+'</section>'; },
  async privacidade(){ const r=await opsGet('/privacy'); const el=document.getElementById('ops-screen'); if(!r.ok){el.innerHTML=opsErro('Não foi possível carregar Privacidade.');return;}
    const d=r.data; let h='<section role="region" aria-label="Privacidade"><h1>Privacidade / Permissões</h1>';
    h+='<div class="ops-card">Segredos (apenas NOMES): '+opsSafe((d.secrets_nomes||[]).join(', ')||'nenhum')+'</div>';
    h+='<div class="ops-card ops-muted">'+opsSafe(d.nota||'')+'</div></section>'; el.innerHTML=h; }
};
function opsAcoesTask(t){
  const b=(a,l)=>'<button class="ops-btn" onclick="opsTask(\\''+opsSafe(t.task_id)+'\\',\\''+a+'\\')">'+l+'</button> ';
  let s='';
  if(t.state==='RUNNING'||t.state==='READY') s+=b('pause','Pausar')+b('cancel','Cancelar')+b('takeover','Pausar e assumir');
  if(t.state==='PAUSED') s+=b('resume','Retomar')+b('cancel','Cancelar');
  return s||'<span class="ops-muted">—</span>';
}
async function opsTask(id, acao){
  const r=await opsPost('/tasks/'+encodeURIComponent(id)+'/'+acao, {});
  if(!r.ok){ alert('Falha ('+r.code+'): a decisão pertence ao Supervisor.'); }
  opsShow('tasks');
}
document.addEventListener('keydown', e=>{  // teclado: Esc fecha o overlay
  if(e.key==='Escape' && document.getElementById('ops-overlay').classList.contains('aberto')) opsToggle(false);
});
</script>
"""

# Injeta o painel operacional ANTES de </body>, preservando todo o conteúdo (e marcadores
# de teste) do dashboard de conversa/candidatura existente.
INDEX_HTML = INDEX_HTML.replace("</body>", SPRINT11_HTML + "\n</body>")


# Destino do proxy Dashboard → Runtime (M1A.3, DEC-068): só o Runtime local, porta explícita.
_DESTINO_RUNTIME = re.compile(
    r"http://(?P<host>127\.0\.0\.1|localhost):(?P<porta>[1-9][0-9]{0,4})/*")


def validar_runtime_url(url) -> str:
    """M1A.3 (DEC-068): o proxy Dashboard → Runtime só fala com `http://127.0.0.1:<porta>` ou
    `http://localhost:<porta>` (porta explícita 1–65535; barra final tolerada, como antes).
    Host/IP externo, `0.0.0.0`, outro loopback, IPv6, credenciais na URL, outro esquema,
    caminho/query ou URL malformada → erro explícito, nunca fallback para o padrão.
    Devolve a forma canônica, sem barra final."""
    m = _DESTINO_RUNTIME.fullmatch(url) if isinstance(url, str) else None
    if m is None or int(m.group("porta")) > 65535:
        raise ValueError(f"destino do Runtime recusado: {url!r} — o proxy só aceita "
                         f"http://127.0.0.1:<porta> ou http://localhost:<porta> (DEC-068)")
    return f"http://{m.group('host')}:{m.group('porta')}"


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

    # M1A.3 (DEC-068, Cabeçalhos): toda resposta final (≥ 200), inclusive as do `send_error`
    # da stdlib, sai com nosniff/no-store, sem framing e sem Referer. A CSP da página atual é
    # SÓ `frame-ancestors 'none'`: ela usa <script>/<style> e handlers inline, e a CSP
    # estrita é da Dashboard v2 (M2). Nenhum `Access-Control-*` (sem CORS).
    _CABECALHOS_SEGURANCA = (("X-Content-Type-Options", "nosniff"),
                             ("Cache-Control", "no-store"),
                             ("X-Frame-Options", "DENY"),
                             ("Referrer-Policy", "no-referrer"),
                             ("Content-Security-Policy", "frame-ancestors 'none'"))

    def log_message(self, *args):
        return

    def send_response_only(self, code, message=None):
        self._codigo_resposta = code
        super().send_response_only(code, message)

    def end_headers(self):
        if getattr(self, "_codigo_resposta", 0) >= 200:     # nunca no `100 Continue`
            for nome, valor in self._CABECALHOS_SEGURANCA:
                self.send_header(nome, valor)
        super().end_headers()

    def _corpo_declarado(self) -> bool:
        """A requisição anunciou corpo: Content-Length diferente de 0, repetido, ou
        Transfer-Encoding (que este servidor não decodifica). Sem cabeçalhos parseados, não
        há corpo anunciado — `_responder` nunca pode levantar."""
        headers = getattr(self, "headers", None)
        if headers is None:
            return False
        tamanhos = headers.get_all("Content-Length") or []
        if headers.get("Transfer-Encoding") is not None or len(tamanhos) > 1:
            return True
        return bool(tamanhos) and tamanhos[0].strip() not in ("", "0")

    def _borda_ok(self, metodo: str) -> bool:
        """M1A.3 (DEC-068/DEC-074): a borda local roda ANTES de qualquer rota, página e
        leituras inclusive — Host exato com a porta real do socket, `Origin` ausente ou a
        própria origem exata, método na allowlist exata da rota (fora dela: 404, como antes),
        `application/json` estrito em POST/PATCH e o contrato HTTP do `/upload` legado. A
        recusa não lê o corpo e mantém o formato de erro de cada rota."""
        decisao = avaliar_requisicao(SUPERFICIE_DASHBOARD, metodo, self.path, self.headers,
                                     self.server.server_address[1])
        if decisao:
            return True
        if decisao.status == 404:
            self._responder(404, {"erro": "nao_encontrado"})
        elif self.path.split("?", 1)[0] == "/upload":
            # formato que a página lê no upload; arquivo grande mantém o código de sempre
            erro = "arquivo_muito_grande" if decisao.status == 413 else decisao.motivo
            self._responder(decisao.status, {"ok": False, "erro": erro})
        else:
            self._responder(decisao.status, {"status": "erro", "erro": decisao.motivo})
        return False

    def _responder(self, code, corpo, tipo="application/json; charset=utf-8"):
        if isinstance(corpo, (dict, list)):
            corpo = json.dumps(corpo, ensure_ascii=False)
        dados = corpo.encode("utf-8") if isinstance(corpo, str) else corpo
        try:
            self.send_response(code)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(dados)))
            if self._corpo_declarado():
                # M1A.3 (mesma regra da M1A.2): requisição com corpo nunca reaproveita a
                # conexão — bytes não lidos (recusa da borda, 413, GET/DELETE com corpo,
                # chunked) não podem virar a próxima requisição do keep-alive.
                self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(dados)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Navegador desconectou antes da resposta; encerra em silêncio (sem traceback).
            self.close_connection = True

    # -- GET: página + health + histórico/biblioteca/fila (proxy) --------
    def do_GET(self):   # noqa: N802
        if not self._borda_ok("GET"):
            return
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
        elif (caminho in ("/status", "/tasks", "/approvals", "/skills", "/agents",
                          "/diagnostics", "/privacy", "/history")
              or caminho.startswith("/ingest/")):
            # Sprint 11 — projeções READ-ONLY: PROXY dos contratos do Runtime (origem única,
            # sem CORS). A UI não é fonte de verdade; só projeta. (/ingest/* alimenta Fontes.)
            code, dados = self._proxy_get(self.path)
            self._responder(code, dados)
        else:
            self._responder(404, {"erro": "nao_encontrado"})

    # Proxy → Runtime: cada requisição é montada no servidor (urllib) só com Host do Runtime,
    # Content-Type e corpo; Origin, Sec-Fetch-*, Referer e cookies do navegador NUNCA seguem.
    # O anti-CSRF antigo por substring (`_origem_confiavel`) saiu: a borda é `_borda_ok`.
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
            if not self._borda_ok("POST"):
                return
            caminho = self.path.split("?", 1)[0]
            if caminho == "/upload":
                self._upload()
                return
            if _ROTA_ANEXOS.fullmatch(caminho):                  # anexo da Conversa (M1C.2)
                self._proxy_anexo(caminho)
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
            if (caminho.startswith("/approvals/") or caminho.startswith("/tasks/")
                    or caminho == "/ingest/sources" or caminho.startswith("/ingest/sources/")
                    or caminho == "/briefing/run"):
                # Sprint 11 — mutações: PROXY para o Runtime, que delega a Approval Gate/
                # Supervisor/pipeline de ingestão (a UI NUNCA decide autorização/transição/parse).
                # Host/Origin/Content-Type já passaram pela borda (`_borda_ok`, M1A.3).
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except (TypeError, ValueError):
                    length = 0
                body = self.rfile.read(length) if 0 < length <= MAX_BODY_BYTES else b"{}"
                code, dados = self._proxy_post(
                    caminho, body, _TIMEOUT_BRIEFING if caminho == "/briefing/run"
                    else _TIMEOUT_HEALTH)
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

    def do_PATCH(self):  # noqa: N802
        """Conversation mode: PROXY PATCH ao Runtime (borda local antes; runtime valida)."""
        try:
            if not self._borda_ok("PATCH"):
                return
            caminho = self.path.split("?", 1)[0]
            if not caminho.startswith("/conversations/"):
                self._responder(404, {"erro": "nao_encontrado"})
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except (TypeError, ValueError):
                length = 0
            body = self.rfile.read(length) if 0 < length <= MAX_BODY_BYTES else b"{}"
            req = urllib.request.Request(
                self.server.jarvis_runtime + caminho, data=body, method="PATCH",
                headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=_TIMEOUT_HEALTH) as r:
                    self._responder(r.status, r.read())
            except urllib.error.HTTPError as e:
                self._responder(e.code, e.read())
            except (urllib.error.URLError, OSError):
                self._responder(502, {"erro": "runtime_indisponivel"})
        except Exception:   # noqa: BLE001
            self._responder(500, {"status": "erro", "erro": "erro_dashboard"})

    def do_DELETE(self):  # noqa: N802
        """Exclusão de conversa: PROXY DELETE ao Runtime (borda local antes)."""
        try:
            if not self._borda_ok("DELETE"):
                return
            caminho = self.path.split("?", 1)[0]
            if not caminho.startswith("/conversations/"):
                self._responder(404, {"erro": "nao_encontrado"})
                return
            req = urllib.request.Request(
                self.server.jarvis_runtime + caminho, method="DELETE")
            try:
                with urllib.request.urlopen(req, timeout=_TIMEOUT_HEALTH) as r:
                    self._responder(r.status, r.read())
            except urllib.error.HTTPError as e:
                self._responder(e.code, e.read())
            except (urllib.error.URLError, OSError):
                self._responder(502, {"erro": "runtime_indisponivel"})
        except Exception:   # noqa: BLE001
            self._responder(500, {"status": "erro", "erro": "erro_dashboard"})

    def _upload(self):
        """Recebe um arquivo (corpo cru; nome/slot nos headers) e o grava em disco.
        O dashboard NÃO parseia o documento — quem lê é o DocumentReader, dentro do
        pipeline, quando o caminho for processado por `POST /process`. M1A.4: gravação
        confinada, privada e atômica em `upload_seguro`; nomes, slots e resposta legados."""
        decisao = sanitizar_nome_legado(self.headers.get("X-Filename") or "",
                                        EXTENSOES_UPLOAD_LEGADO)
        if not decisao:
            self._responder(400, {"ok": False, "erro": "tipo_nao_suportado"})
            return
        nome = decisao.valor
        slot = _slot_valido(self.headers.get("X-Slot"))
        ext = os.path.splitext(nome)[1].lower()
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except (TypeError, ValueError):
            length = 0
        if length <= 0:
            self._responder(400, {"ok": False, "erro": "arquivo_vazio"})
            return
        if length > MAX_UPLOAD_BYTES:
            self._responder(413, {"ok": False, "erro": "arquivo_muito_grande"})
            return
        gravado = gravar_upload(self.server.jarvis_uploads, slot, nome, self.rfile, length,
                                max_bytes=MAX_UPLOAD_BYTES)
        if not gravado:
            codigo = 500 if gravado.motivo in ("destino_invalido", "falha_ao_salvar") else 400
            self._responder(codigo, {"ok": False, "erro": gravado.motivo})
            return
        self._responder(200, {"ok": True, "nome": nome, "tipo": ext.lstrip("."), "slot": slot,
                              "caminho": os.path.abspath(os.path.join(
                                  self.server.jarvis_uploads, slot, nome))})

    def _proxy_anexo(self, caminho: str) -> None:
        """M1C.2 (DEC-076) — upload de anexo em streaming até o Runtime, que é o dono do arquivo:
        o corpo do navegador segue em blocos, limitado ao `Content-Length`, sem ser gravado nem
        acumulado aqui. Só `Content-Type`, `Content-Length` e `X-Filename` vão adiante — nunca
        Origin, Referer, Sec-Fetch-*, Cookie ou Authorization do navegador. Se o navegador parar
        antes, o Runtime vê o fim do corpo e responde `arquivo_incompleto`."""
        corpo = CorpoLimitado(self.rfile, int(self.headers.get("Content-Length")))
        declarado = corpo.restante
        destino = urllib.parse.urlsplit(self.server.jarvis_runtime)
        conn = http.client.HTTPConnection(destino.hostname, destino.port, timeout=_TIMEOUT_ANEXO)
        try:
            try:
                conn.putrequest("POST", caminho, skip_accept_encoding=True)
                conn.putheader("Content-Type", "application/octet-stream")
                conn.putheader("Content-Length", str(declarado))
                conn.putheader("X-Filename", self.headers.get("X-Filename"))
            except ValueError:                  # CR/LF no nome: nem chega ao Runtime
                self._responder(400, {"status": "erro", "erro": "nome_invalido"})
                return
            conn.endheaders()
            enviados = 0
            while True:
                bloco = corpo.read()
                if not bloco:
                    break
                conn.send(bloco)
                enviados += len(bloco)
            if enviados < declarado:
                conn.sock.shutdown(socket.SHUT_WR)      # corpo curto: o Runtime vê o fim
            resposta = conn.getresponse()
            self._responder(resposta.status, resposta.read())
        except (OSError, http.client.HTTPException):
            self._responder(502, {"erro": "runtime_indisponivel"})
        finally:
            conn.close()
            corpo.descartar()

    def _proxy_post(self, caminho: str, body: bytes, timeout: float = _TIMEOUT_HEALTH):
        """Encaminha um POST genérico ao Runtime (ex.: /conversations)."""
        req = urllib.request.Request(
            self.server.jarvis_runtime + caminho, data=body, method="POST",
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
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
    # M1A.4: mesma resolução do Runtime/RuntimeManager (`raizes_locais.raiz_uploads`).
    return os.path.abspath(uploads_dir) if uploads_dir else raiz_uploads()


def validar_bind(host) -> str:
    """M1A.3 (DEC-068, Bind): o Dashboard só escuta em `127.0.0.1` ou `localhost`, comparados
    exatamente — nada de `0.0.0.0`, `""` (todas as interfaces), IPv6, ponto final, outro IP de
    loopback ou nome/IP externo. Qualquer outro valor é recusado ANTES de abrir o socket, com
    erro explícito; nunca há fallback silencioso para o padrão."""
    if not isinstance(host, str) or host not in HOSTS_PERMITIDOS:
        raise ValueError(f"bind recusado: {host!r} — o Dashboard só escuta em 127.0.0.1 ou "
                         f"localhost (DEC-068)")
    return host


def criar_servidor(host: str = HOST_PADRAO, port: int = PORT_PADRAO,
                   runtime_url: str = RUNTIME_PADRAO,
                   uploads_dir: str = None) -> ThreadingHTTPServer:
    """Cria o servidor do dashboard (não inicia o loop). bind apenas local: `validar_bind`
    recusa qualquer host fora de 127.0.0.1/localhost antes do socket (M1A.3, DEC-068)."""
    validar_bind(host)
    destino = validar_runtime_url(runtime_url)      # também antes do socket: sem fallback
    uploads = _uploads_padrao(uploads_dir)
    normalizar_raiz(uploads)                        # M1A.4: raiz `/` ou relativa → erro aqui
    servidor = ThreadingHTTPServer((host, port), _Handler)
    if servidor.server_address[0] != "127.0.0.1":     # `localhost` tem de cair no loopback
        endereco = servidor.server_address[0]
        servidor.server_close()
        raise ValueError(f"bind recusado: {host!r} resolveu para {endereco!r}, fora do "
                         f"loopback 127.0.0.1 (DEC-068)")
    servidor.jarvis_runtime = destino
    servidor.jarvis_uploads = uploads
    try:
        preparar_raiz_uploads(uploads, _SLOTS)      # 0700 + `.part` órfão de uma queda anterior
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
        elif a == "--host":
            if i + 1 >= len(args):
                print("bind recusado: --host sem valor (use 127.0.0.1 ou localhost). "
                      "O Dashboard não iniciou.", file=sys.stderr)
                return 2
            host = args[i + 1]   # M1A.3 (DEC-068): só 127.0.0.1 ou localhost, ver validar_bind
        elif a == "--runtime":
            if i + 1 >= len(args):
                print("destino do Runtime recusado: --runtime sem valor (use "
                      "http://127.0.0.1:<porta> ou http://localhost:<porta>). "
                      "O Dashboard não iniciou.", file=sys.stderr)
                return 2
            runtime_url = args[i + 1]   # M1A.3 (DEC-068): só Runtime local (validar_runtime_url)
        elif a == "--uploads" and i + 1 < len(args):
            uploads_dir = args[i + 1]
    try:
        validar_bind(host)
        validar_runtime_url(runtime_url)
    except ValueError as erro:
        print(f"{erro}. O Dashboard não iniciou.", file=sys.stderr)
        return 2
    try:
        normalizar_raiz(_uploads_padrao(uploads_dir))   # M1A.4: raiz `/`… → não sobe
    except ValueError as erro:
        print(f"raiz de uploads recusada ({_uploads_padrao(uploads_dir)!r}): {erro}. "
              "O Dashboard não iniciou.", file=sys.stderr)
        return 2
    return servir(host, port, runtime_url, uploads_dir)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
