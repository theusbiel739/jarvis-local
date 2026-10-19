// Estado do Jarvis a partir da leitura de `/health` (DEC-083, seção 5). Funções puras, sem
// DOM: o Orb e a tela Sistema usam a mesma derivação (DEC-071). Processando e Erro entram com
// as primeiras ações; aqui só existem os estados que um `/health` consegue provar.

export const TEXTO_ESTADO = Object.freeze({
  verificando: "Verificando estado…",
  offline: "Offline",
  degradado: "Degradado",
  local_ativo: "Local ativo",
});

export const FAIXA_OFFLINE = "Jarvis offline — inicie pelo menu bar.";
export const FAIXA_PERSISTENCIA =
  "Persistência local indisponível agora. Para reiniciar: menu bar → Reiniciar Jarvis.";

const estado = (chave, faixa) => Object.freeze({ chave, texto: TEXTO_ESTADO[chave], faixa });

// `resultado` é o de `lerSaude` (api.js); `null` = ainda sem resposta.
export function derivarEstado(resultado) {
  if (!resultado) return estado("verificando", null);
  if (resultado.tipo === "ok" && resultado.dados && resultado.dados.online === true) {
    return resultado.dados.persistencia === true
      ? estado("local_ativo", null)
      : estado("degradado", FAIXA_PERSISTENCIA);
  }
  return estado("offline", FAIXA_OFFLINE);
}

const SEM_DADO = "—";

// Campos da tela Sistema, todos texto. Nada é afirmado sem a resposta que o prova: o que a
// leitura não trouxe fica "—".
export function detalhesSaude(resultado) {
  const geral = derivarEstado(resultado).texto;
  const vazio = { geral, dashboard: SEM_DADO, runtime: SEM_DADO, persistencia: SEM_DADO, versao: SEM_DADO };
  if (!resultado) return vazio;
  switch (resultado.tipo) {
    case "ok": {
      const d = resultado.dados || {};
      const online = d.online === true;
      return {
        geral,
        dashboard: "Respondendo",
        runtime: online ? "Respondendo" : "Sem resposta",
        persistencia: online ? (d.persistencia === true ? "Ok" : "Indisponível") : SEM_DADO,
        versao: d.versao || SEM_DADO,
      };
    }
    case "timeout":
      return { ...vazio, dashboard: "Não respondeu a tempo" };
    case "http":
      return { ...vazio, dashboard: "Resposta inesperada (HTTP " + (resultado.status || "?") + ")" };
    case "invalido":
      return { ...vazio, dashboard: "Resposta inválida" };
    default:
      return { ...vazio, dashboard: "Sem resposta" };
  }
}

// "Verificado às 14:03:27" — hora local, sem data.
export function textoVerificacao(quando) {
  if (!(quando instanceof Date) || Number.isNaN(quando.getTime())) return "";
  const p = (n) => String(n).padStart(2, "0");
  return "Verificado às " + p(quando.getHours()) + ":" + p(quando.getMinutes()) + ":" + p(quando.getSeconds());
}
