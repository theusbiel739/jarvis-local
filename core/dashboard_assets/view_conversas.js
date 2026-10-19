// Tela Conversas (`#/conversa`) — na M2, só o caminho para o Dashboard atual. Sem lista, sem
// link para uma conversa específica e sem promessa de abri-la (DEC-083).

export const TITULO = "Conversas";

export function montar() {
  return document.getElementById("tpl-conversas").content.cloneNode(true);
}
