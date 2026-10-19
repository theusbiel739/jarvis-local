// Chamadas do Dashboard v2 (DEC-083). Só a própria origem e, na M2, só `GET /health`.
// Sem DOM e sem globais do navegador: quem chama injeta fetch, timers e visibilidade, o que
// deixa estas funções testáveis fora do navegador.

// O proxy do Dashboard desiste do Runtime em 5 s e responde `online: false`: ele é a autoridade
// sobre o timeout do Runtime. A página espera mais (margem fixa de 2 s), para que o seu próprio
// prazo só dispare quando o Dashboard não responder — nunca no lugar do proxy.
export const TIMEOUT_SAUDE_MS = 7000;
export const INTERVALO_SAUDE_MS = 30000;  // DEC-083, seção 5

// Lê `/health` uma vez. Resolve sempre (nunca rejeita) com um destes resultados:
//   { tipo: "ok", dados: { online, persistencia, versao } }
//   { tipo: "http", status }   resposta fora de 2xx
//   { tipo: "invalido" }       corpo que não é o JSON esperado
//   { tipo: "timeout" }        sem resposta em `timeoutMs` (a requisição é abortada)
//   { tipo: "falha" }          o Dashboard não respondeu
// O único timer criado é o do prazo, cancelado assim que a resposta chega.
export function lerSaude({ buscarFn, agendar, cancelar, criarControlador = null,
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
      pedido = Promise.resolve(buscarFn("/health", controlador ? controlador.signal : undefined));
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
        (corpo) => fim(saudeValida(corpo)),
        () => fim({ tipo: "invalido" }));
    }).catch(() => fim({ tipo: "falha" }));
  });
}

// Só o que a página usa, com tipos conferidos; o resto do corpo é descartado.
function saudeValida(corpo) {
  if (!corpo || typeof corpo !== "object" || Array.isArray(corpo) || typeof corpo.online !== "boolean") {
    return { tipo: "invalido" };
  }
  const versao = typeof corpo.versao === "string" && /^[0-9A-Za-z.+-]{1,24}$/.test(corpo.versao)
    ? corpo.versao : null;
  return { tipo: "ok", dados: { online: corpo.online, persistencia: corpo.persistencia === true, versao } };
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
