"""Metadados de APRESENTAÇÃO da resposta do assistant (M1D.5, schema v14).

Servem só para a página mostrar uma mensagem como ela foi mostrada ao vivo depois de fechar e
reabrir a conversa: o formato do texto, o cérebro de exibição e o modelo/esforço SOLICITADOS ao
OpenAI naquela mensagem. Vocabulário fechado, decidido pelo SERVIDOR a partir do que o turno já
devolveu (`resultado.formato_texto`, `resultado.cerebro` e o módulo da Solicitação) e gravado no
mesmo INSERT da resposta. A mensagem do usuário e todo o histórico anterior ficam NULL.

Estes campos NÃO autorizam cloud, NÃO participam do roteamento, NÃO entram no histórico enviado
ao provider (`mensagens_para_historico` não os lê), NÃO alteram a proveniência (DEC-081) e NÃO
são fonte de verdade de privacidade (`privacy_state` vem só de `attachment_derived`). Valor que
não caiba no vocabulário vira NULL: a gravação do turno nunca cai por causa deles.

Regra de atribuição (a mesma da página ao vivo): `openai`/`claude` só quando o cérebro pedido é o
cérebro USADO; pedido bloqueado, redirecionado ou com falha do provider é estado/aviso, nunca o
cérebro que respondeu — a exibição fica Local, Pesquisa ou Vagas e o modelo pedido fica só como
"solicitado".

Somente biblioteca padrão.
"""
from __future__ import annotations

from .brain_provider_openai import ALLOWLIST_V1, ESFORCOS_V1

FORMATO_MARKDOWN = "markdown"
FORMATOS = (FORMATO_MARKDOWN,)                      # NULL = texto puro
CEREBROS = ("local", "openai", "claude", "pesquisa", "vagas")
MODELOS = ALLOWLIST_V1
ESFORCOS = ESFORCOS_V1
# Colunas de `messages`, na ordem do INSERT e da projeção pública (`apresentacao`).
COLUNAS = ("formato_texto", "cerebro_exibicao", "modelo_solicitado", "esforco_solicitado")
# Nome de cada coluna no objeto público `apresentacao` da mensagem.
CAMPOS_PUBLICOS = {"formato_texto": "formato_texto", "cerebro_exibicao": "cerebro",
                   "modelo_solicitado": "modelo", "esforco_solicitado": "reasoning_effort"}
_PEDIDOS = ("openai", "claude")
_CEREBRO_DO_MODULO = {"research": "pesquisa", "job_hunter": "vagas"}


def vazia() -> dict:
    return dict.fromkeys(COLUNAS)


def do_turno(status, solicitacao, resposta, texto_exibido) -> dict:
    """As quatro colunas da resposta deste turno. `texto_exibido` é o texto principal que a
    página mostra (sem o aviso de anexos): só ele sendo o `conteudo` gerado vira Markdown."""
    apresentacao = vazia()
    if status == "pendente_aprovacao":              # a página não põe rodapé numa pendência
        return apresentacao
    res = (resposta or {}).get("resultado") if isinstance(resposta, dict) else None
    res = res if isinstance(res, dict) else {}
    cerebro = res.get("cerebro") if isinstance(res.get("cerebro"), dict) else {}
    pedido = cerebro.get("solicitado") if cerebro.get("solicitado") in _PEDIDOS else None
    if pedido and cerebro.get("usado") == pedido:
        apresentacao["cerebro_exibicao"] = pedido
    else:
        modulo = (solicitacao or {}).get("modulo") if isinstance(solicitacao, dict) else None
        apresentacao["cerebro_exibicao"] = _CEREBRO_DO_MODULO.get(modulo, "local")
    conteudo = res.get("conteudo")
    if (res.get("formato_texto") == FORMATO_MARKDOWN and isinstance(conteudo, str)
            and texto_exibido == conteudo):
        apresentacao["formato_texto"] = FORMATO_MARKDOWN
    if pedido == "openai":                          # SOLICITADOS, usados ou não
        if cerebro.get("modelo") in MODELOS:
            apresentacao["modelo_solicitado"] = cerebro["modelo"]
        if cerebro.get("reasoning_effort") in ESFORCOS:
            apresentacao["esforco_solicitado"] = cerebro["reasoning_effort"]
    return apresentacao


def valida(apresentacao) -> dict:
    """Só o vocabulário fechado passa; o resto vira NULL (o CHECK do banco é a segunda trava)."""
    a = apresentacao if isinstance(apresentacao, dict) else {}
    permitidos = {"formato_texto": FORMATOS, "cerebro_exibicao": CEREBROS,
                  "modelo_solicitado": MODELOS, "esforco_solicitado": ESFORCOS}
    return {c: (a.get(c) if a.get(c) in permitidos[c] else None) for c in COLUNAS}


def publica(row) -> "dict | None":
    """Objeto público `apresentacao` de uma linha de `messages` (None quando tudo é NULL)."""
    valores = {CAMPOS_PUBLICOS[c]: row[c] for c in COLUNAS}
    return valores if any(v is not None for v in valores.values()) else None
