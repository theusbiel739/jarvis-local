// Tela Hoje (`#/hoje`) — na M2, só a fundação: título, data e o caminho honesto para o
// Dashboard atual. Os blocos do Meu Dia chegam na M3 (DEC-070, DEC-083).

export const TITULO = "Hoje";

export function montar() {
  const no = document.getElementById("tpl-hoje").content.cloneNode(true);
  no.querySelector('[data-campo="data"]').textContent = dataPorExtenso(new Date());
  return no;
}

// "Segunda-feira, 19 de outubro"
export function dataPorExtenso(data) {
  const texto = new Intl.DateTimeFormat("pt-BR", { weekday: "long", day: "numeric", month: "long" })
    .format(data);
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}
