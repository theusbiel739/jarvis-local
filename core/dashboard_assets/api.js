// Chamadas do Dashboard v2 (DEC-083). Só a própria origem. GET: `/health` (estado),
// `/conversations` e `/diagnostics` (Hoje). POST só para a captura do iPhone (Product Slice 01):
// `/capturas/run` e `/capturas/confirmar`. Sem DOM e sem globais do navegador: quem chama injeta
// fetch, timers e visibilidade, o que deixa estas funções testáveis fora do navegador.

// O proxy do Dashboard desiste do Runtime em 5 s e responde `online: false`: ele é a autoridade
// sobre o timeout do Runtime. A página espera mais (margem fixa de 2 s), para que o seu próprio
// prazo só dispare quando o Dashboard não responder — nunca no lugar do proxy.
export const TIMEOUT_SAUDE_MS = 7000;
export const INTERVALO_SAUDE_MS = 30000;  // DEC-083, seção 5
// O proxy espera até 90 s por `/capturas/run` (Lembretes + até 2 anotações no Qwen local); a página
// espera mais, pelo mesmo motivo do `/health`.
export const TIMEOUT_CAPTURAS_MS = 95000;

// Lê `caminho` (GET) uma vez. Resolve sempre (nunca rejeita) com um destes resultados:
//   { tipo: "ok", dados }      o que `validar` aceitou do corpo
//   { tipo: "http", status }   resposta fora de 2xx
//   { tipo: "invalido" }       corpo que não é o JSON esperado
//   { tipo: "timeout" }        sem resposta em `timeoutMs` (a requisição é abortada)
//   { tipo: "falha" }          o Dashboard não respondeu
// O único timer criado é o do prazo, cancelado assim que a resposta chega.
export function lerJson({ caminho, validar, buscarFn, agendar, cancelar, criarControlador = null,
                          timeoutMs = TIMEOUT_SAUDE_MS }) {
  return new Promise((resolver) => {
    const controlador = criarControlador ? criarControlador() : null;
    let terminado = false;
    let prazo = null;
    const fim = (resultado) => {
      if (terminado) return;
      terminado = true;
      if (prazo !== null) { cancelar(prazo); prazo = null; }
      resolver(resultado);
    };
    prazo = agendar(() => {
      prazo = null;
      if (controlador) controlador.abort();
      fim({ tipo: "timeout" });
    }, timeoutMs);
    let pedido;
    try {
      pedido = Promise.resolve(buscarFn(caminho, controlador ? controlador.signal : undefined));
    } catch (erro) {
      pedido = Promise.reject(erro);
    }
    pedido.then((resposta) => {
      if (terminado) return undefined;
      if (!resposta || !resposta.ok) {
        fim({ tipo: "http", status: resposta && Number.isInteger(resposta.status) ? resposta.status : 0 });
        return undefined;
      }
      return Promise.resolve(resposta.json()).then(
        (corpo) => fim(validar(corpo)),
        () => fim({ tipo: "invalido" }));
    }).catch(() => fim({ tipo: "falha" }));
  });
}

// `/health`: { online, persistencia, versao }.
export function lerSaude(dependencias) {
  return lerJson(Object.assign({}, dependencias, { caminho: "/health", validar: saudeValida }));
}

// `/conversations`: [{ temMensagens, atualizadoEm }], na ordem do Runtime (mais recente primeiro).
// O título (a 1ª mensagem do usuário) só decide se a conversa tem mensagens: o texto não sai daqui.
export function lerConversas(dependencias) {
  return lerJson(Object.assign({}, dependencias, { caminho: "/conversations", validar: conversasValidas }));
}

// `/diagnostics`: só os cérebros, e só os campos que a página mostra.
export function lerDiagnostico(dependencias) {
  return lerJson(Object.assign({}, dependencias, { caminho: "/diagnostics", validar: diagnosticoValido }));
}

// `/capturas/run` (POST, sem parâmetros): estado da leitura do Lembretes, propostas pendentes e
// Próximos. Quem chama injeta `enviarFn(caminho, corpo, sinal)`.
export function rodarCapturas(dependencias) {
  return lerJson(Object.assign({}, dependencias, {
    caminho: "/capturas/run", validar: capturasValidas, timeoutMs: TIMEOUT_CAPTURAS_MS,
    buscarFn: (caminho, sinal) => dependencias.enviarFn(caminho, {}, sinal),
  }));
}

// `/capturas/confirmar` (POST): o id da proposta criada pelo servidor e só as escolhas que ela pede.
export function confirmarCaptura(dependencias, pedido) {
  return lerJson(Object.assign({}, dependencias, {
    caminho: "/capturas/confirmar", validar: confirmacaoValida,
    buscarFn: (caminho, sinal) => dependencias.enviarFn(caminho, pedido, sinal),
  }));
}

const objeto = (v) => !!v && typeof v === "object" && !Array.isArray(v);
const contagem = (v) => (Number.isInteger(v) && v >= 0 ? v : null);
const curto = (v, max) => (typeof v === "string" && v.trim() ? v.trim().slice(0, max) : null);
const umDe = (v, opcoes) => (opcoes.includes(v) ? v : null);
const dataIso = (v) => (typeof v === "string" && /^\d{4}-\d{2}-\d{2}$/.test(v) ? v : null);
const horaHm = (v) => (typeof v === "string" && /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(v) ? v : null);
const LEITURAS = ["ok", "lista_nao_encontrada", "lista_ambigua", "sem_permissao", "indisponivel"];
const STATUS_ITEM = ["definida", "ambigua", "nao_suportada", "ausente"];
const RELACOES = ["antes", "depois"];

function capturasValidas(corpo) {
  if (!objeto(corpo) || !LEITURAS.includes(corpo.estado) || !Array.isArray(corpo.pendentes)
      || !Array.isArray(corpo.proximos) || !objeto(corpo.para_hoje)) return { tipo: "invalido" };
  const plano = paraHojeValido(corpo.para_hoje);
  if (!plano) return { tipo: "invalido" };
  return { tipo: "ok", dados: {
    estado: corpo.estado, aguardando: contagem(corpo.aguardando) || 0,
    pendentes: corpo.pendentes.map(propostaValida).filter(Boolean),
    proximos: corpo.proximos.map(proximoValido).filter(Boolean),
    paraHoje: plano, sessaoEstudo: sessaoEstudoValida(corpo.sessao_estudo),
  } };
}

function paraHojeValido(valor) {
  if (!objeto(valor) || !Array.isArray(valor.tarefas) || !Array.isArray(valor.atencao)) return null;
  const tarefas = valor.tarefas.map((t) => objeto(t) ? {
    nome: curto(t.titulo, 80), prazo: curto(t.prazo, 80), ligacao: curto(t.ligacao, 100),
  } : null).filter((t) => t && t.nome && t.prazo).slice(0, 3);
  const atencao = valor.atencao.map((a) => objeto(a) ? {
    nome: curto(a.titulo, 80), quando: curto(a.quando, 80),
  } : null).filter((a) => a && a.nome && a.quando).slice(0, 3);
  return { tarefas, atencao };
}

function sessaoEstudoValida(valor) {
  if (valor === null || valor === undefined) return null;
  if (!objeto(valor) || !["ativa", "concluida"].includes(valor.status)) return null;
  const tarefa = curto(valor.tarefa, 80), inicio = curto(valor.started_at, 40), fim = curto(valor.ends_at, 40);
  if (!tarefa || !inicio || !fim || !Number.isFinite(Date.parse(inicio)) || !Number.isFinite(Date.parse(fim))) return null;
  return { tarefa, relacao: curto(valor.relacao, 100), inicio, fim, status: valor.status };
}

function confirmacaoValida(corpo) {
  if (!objeto(corpo) || corpo.confirmada !== true || !Array.isArray(corpo.proximos)) return { tipo: "invalido" };
  return { tipo: "ok", dados: { jaConfirmada: corpo.ja_confirmada === true,
    proximos: corpo.proximos.map(proximoValido).filter(Boolean) } };
}

// Proposta: só o que o card mostra. Sem a referência do lembrete e sem o texto bruto da anotação.
function propostaValida(p) {
  if (!objeto(p) || typeof p.id !== "string" || !/^cap-[0-9a-f]{16}$/.test(p.id)
      || !["pronta", "sem_itens", "falhou"].includes(p.estado)) return null;
  const compromissos = (Array.isArray(p.compromissos) ? p.compromissos : []).map(compromissoValido);
  if (compromissos.includes(null)) return null;       // as tarefas apontam para a lista inteira
  const tarefas = (Array.isArray(p.tarefas) ? p.tarefas : [])
    .map((t) => tarefaValida(t, compromissos.length)).filter(Boolean);
  return { id: p.id, estado: p.estado, criado: typeof p.criado === "string" ? p.criado : null,
           compromissos, tarefas };
}

function compromissoValido(c) {
  if (!objeto(c)) return null;
  const nome = curto(c.titulo, 80), dataStatus = umDe(c.data_status, STATUS_ITEM),
        horaStatus = umDe(c.hora_status, STATUS_ITEM);
  if (!nome || !dataStatus || !horaStatus) return null;
  return { nome, data: dataIso(c.data), dataStatus, hora: horaHm(c.hora), horaStatus,
           opcoesHora: Array.isArray(c.opcoes_hora) ? c.opcoes_hora.map(horaHm).filter(Boolean).slice(0, 2) : [] };
}

// Tarefa ligada a um compromisso usa a data dele; solta traz a própria (ou pede à pessoa).
function tarefaValida(t, quantos) {
  const nome = objeto(t) ? curto(t.titulo, 80) : null;
  if (!nome) return null;
  const indice = Number.isInteger(t.compromisso) && t.compromisso >= 0 && t.compromisso < quantos
    ? t.compromisso : null;
  return { nome, compromisso: indice, relacao: indice === null ? null : umDe(t.relacao, RELACOES),
           prazo: curto(t.prazo_dito, 40), data: indice === null ? dataIso(t.data) : null,
           dataStatus: indice === null ? umDe(t.data_status, STATUS_ITEM) : null };
}

function proximoValido(e) {
  if (!objeto(e)) return null;
  const nome = curto(e.titulo, 80);
  if (!nome) return null;
  const data = dataIso(e.data);
  if (!data) return null;
  if (e.tipo === "tarefa") return { tipo: "tarefa", nome, data };
  if (e.tipo !== "compromisso") return null;
  return { tipo: "compromisso", nome, data, hora: horaHm(e.hora),
           tarefas: (Array.isArray(e.tarefas) ? e.tarefas : []).filter(objeto)
             .map((t) => ({ nome: curto(t.titulo, 80), relacao: umDe(t.relacao, RELACOES) }))
             .filter((t) => t.nome) };
}

// Só o que a página usa, com tipos conferidos; o resto do corpo é descartado.
function saudeValida(corpo) {
  if (!objeto(corpo) || typeof corpo.online !== "boolean") return { tipo: "invalido" };
  const versao = typeof corpo.versao === "string" && /^[0-9A-Za-z.+-]{1,24}$/.test(corpo.versao)
    ? corpo.versao : null;
  return { tipo: "ok", dados: { online: corpo.online, persistencia: corpo.persistencia === true, versao } };
}

function conversasValidas(corpo) {
  if (!objeto(corpo) || !Array.isArray(corpo.conversations)) return { tipo: "invalido" };
  const lista = corpo.conversations.filter(objeto).map((c) => ({
    temMensagens: typeof c.titulo === "string" && c.titulo.trim() !== "",
    atualizadoEm: typeof c.atualizado_em === "string" ? c.atualizado_em : null,
  }));
  return { tipo: "ok", dados: lista };
}

// Cérebro sem `enabled` booleano não é conhecido: vira null, nunca "desligado" por suposição.
// Nada de provider, transporte, perfil, modelo, caminho ou origem da configuração.
function diagnosticoValido(corpo) {
  if (!objeto(corpo)) return { tipo: "invalido" };
  const o = corpo.brain_openai, c = corpo.brain_claude;
  return { tipo: "ok", dados: {
    openai: objeto(o) && typeof o.enabled === "boolean" ? {
      habilitado: o.enabled, estado: typeof o.estado === "string" ? o.estado : null,
      usadas: contagem(o.used_today), limite: contagem(o.daily_limit),
    } : null,
    claude: objeto(c) && typeof c.enabled === "boolean" ? {
      habilitado: c.enabled,
      bloqueio: typeof c.config_blocked_reason === "string" ? c.config_blocked_reason : null,
      usadas: contagem(c.used_today), limite: contagem(c.daily_limit),
    } : null,
  } };
}

// Polling de `/health` (DEC-083, seção 5):
//   - a cada `intervaloMs` só com a página visível; oculta, o polling fica suspenso;
//   - `aoMudarVisibilidade()` (visível de novo) e `aoFocar()` atualizam na hora;
//   - `atualizar()` serve para depois de ações relevantes;
//   - no máximo uma requisição em voo: um disparo durante ela não cria outra;
//   - um único timer: reagendar sempre cancela o anterior, e durante a requisição não há
//     timer de polling (só o prazo da própria requisição).
export function criarMonitorSaude({ buscar, agendar, cancelar, visivel, aoMudar,
                                    agora = () => new Date(), intervaloMs = INTERVALO_SAUDE_MS }) {
  let timer = null;
  let emVoo = false;
  let ativo = false;

  const limpar = () => {
    if (timer !== null) { cancelar(timer); timer = null; }
  };
  const programar = () => {
    limpar();
    if (ativo && visivel()) timer = agendar(disparar, intervaloMs);
  };
  const disparar = () => { timer = null; atualizar(); };

  function atualizar() {
    if (!ativo || emVoo || !visivel()) return false;
    limpar();
    emVoo = true;
    let pedido;
    try {
      pedido = Promise.resolve(buscar());
    } catch (erro) {
      pedido = Promise.resolve({ tipo: "falha" });
    }
    pedido.then((r) => r, () => ({ tipo: "falha" })).then((resultado) => {
      emVoo = false;
      if (!ativo) return;
      try {
        aoMudar(resultado || { tipo: "falha" }, agora());
      } catch (erro) {
        // erro de tela não interrompe o polling
      }
      programar();
    });
    return true;
  }

  return {
    iniciar() {
      if (ativo) return;
      ativo = true;
      atualizar();
    },
    parar() { ativo = false; limpar(); },
    atualizar,
    aoMudarVisibilidade() {
      if (visivel()) atualizar(); else limpar();
    },
    aoFocar() { atualizar(); },
    estado() { return { ativo, emVoo, temTimer: timer !== null }; },
  };
}
