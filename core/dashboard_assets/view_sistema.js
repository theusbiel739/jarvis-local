// Tela Sistema (`#/sistema`) — na M2, o estado lido do `/health` e os controles que já
// existem fora da web (menu bar). Nenhuma ação nova (DEC-083).

import { detalhesSaude, textoVerificacao } from "./orb.js";

export const TITULO = "Sistema";

const CAMPOS = ["geral", "dashboard", "runtime", "persistencia", "versao"];

export function montar(resultado, quando) {
  const no = document.getElementById("tpl-sistema").content.cloneNode(true);
  atualizar(no, resultado, quando);
  return no;
}

export function atualizar(raiz, resultado, quando) {
  const detalhes = detalhesSaude(resultado);
  for (const campo of CAMPOS) {
    const alvo = raiz.querySelector('[data-campo="' + campo + '"]');
    if (alvo) alvo.textContent = detalhes[campo];
  }
  const verificado = raiz.querySelector('[data-campo="verificado"]');
  if (verificado && resultado) verificado.textContent = textoVerificacao(quando);
}
