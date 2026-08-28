"""Reference Resolver determinístico — reuso de resultados de vagas (Sprint 8.6.2).

Segundo incremento da Sprint 8.6 (Contexto Conversacional e Reuso de Resultados).
Consome o `Artifact` da 8.6.1 e resolve, SEM LLM e SEM nova busca, referências ao
CONJUNTO ATIVO de vagas do turno anterior:

  - projeção:        "os links", "as urls"                → lista os links do conjunto;
  - ordinal:         "a primeira", "a segunda", "a última" → uma vaga do conjunto;
  - transformação:   "1 de cada site"                      → uma vaga por domínio;
  - referência:      "essas vagas", "dessas", "elas"       → reconhece o conjunto;
  - comparação:      "qual dessas combina comigo?"         → reconhece, mas DIFERE a
    operação (fica para política/fiação posterior) — fail-closed, sem inventar match.

Princípios:
  - DETERMINÍSTICO: conjuntos de sinais ortogonais (mesmo estilo de `conversation_memory`),
    nada de LLM, embeddings ou segundo classificador de intent;
  - FAIL-CLOSED: sem conjunto ativo, referência ambígua ou operação não suportada NÃO
    adivinham nem disparam busca — devolvem uma `Resposta` estruturada e segura;
  - NENHUMA nova busca: o resolvedor só LÊ o `Artifact`; nunca chama especialista/searcher;
  - PASS-THROUGH: turno que não é referência (ex.: uma busca nova) devolve `None`, deixando
    o fluxo atual (MemoryEngine 9.2/9.3 → Core) intacto.

O conjunto ativo é RECUPERADO da persistência já existente (`executions`), sem novo schema,
sem nova memória e sem persistência paralela. Reconstrói uma `Resposta` homologada a partir
da execução PERSISTIDA (dado do servidor, confiável — não payload de UI) para alimentar
`artifact_de_resposta`, preservando a fronteira fail-closed do contrato da 8.6.1.

Python 3.9 / stdlib. Sem dependência externa.
"""
from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlparse

from .candidate_facts import _sem_acento
from .contract import Resposta, Solicitacao
from .conversation_state import (
    Artifact, ConversationStateError, artifact_de_resposta, ARTIFACT_KIND_VAGAS,
)
from .jarvis_core import Interacao

# --- conjuntos de sinais (extensíveis; ortogonais) -------------------------
# Deiticos que apontam para o conjunto anterior (sem nomear assunto novo).
_DEITICOS = {"essas", "esses", "dessas", "desses", "delas", "deles", "elas", "eles",
             "estas", "estes", "destas", "destes", "essa", "esse", "dessa", "desse"}
# Projeção de campo do conjunto.
_PROJECAO = {"link", "links", "url", "urls", "endereco", "enderecos"}
# Ordinais (mapeados para posição 1-based; -1 = última).
_ORDINAIS = {
    "primeira": 1, "primeiro": 1, "segunda": 2, "segundo": 2, "terceira": 3, "terceiro": 3,
    "quarta": 4, "quarto": 4, "quinta": 5, "quinto": 5, "sexta": 6, "sexto": 6,
    "setima": 7, "setimo": 7, "oitava": 8, "oitavo": 8, "nona": 9, "nono": 9,
    "decima": 10, "decimo": 10, "ultima": -1, "ultimo": -1,
}
# Transformação "1 de cada site": exige 'cada' + um termo de agrupamento por fonte.
_AGRUPADORES_SITE = {"site", "sites", "fonte", "fontes", "dominio", "dominios", "portal", "portais"}
# Comparação (fica DIFERIDA nesta sprint).
_COMPARACAO = {"combina", "combinam", "combino", "compativel", "compativeis", "match",
               "aderente", "aderentes", "aderencia", "encaixa", "encaixo"}
# Verbos de BUSCA nova: se presentes, é pedido novo → o resolvedor NÃO reusa (pass-through).
_VERBOS_BUSCA = {"pesquise", "pesquisar", "pesquisa", "busque", "buscar", "ache", "achar",
                 "procure", "procurar", "encontre", "encontrar", "traz", "traga_vagas"}
# Atualização EXPLÍCITA do conjunto (Sprint 8.6): força EXECUTE_TOOL (nova busca), mesmo
# quando há um deitico ("atualize essas vagas"). Freshness explícita, sem TTL/persistência.
_ATUALIZAR = {"atualize", "atualizar", "atualiza", "atualizado", "atualizados", "atualizada",
              "atualizadas", "refaca", "refazer", "refaz", "novamente", "recente", "recentes"}


def _tem_atualizar(pal: list) -> bool:
    if any(p in _ATUALIZAR for p in pal):
        return True
    s = " ".join(pal)
    return "de novo" in s or "mais recente" in s or "nova busca" in s

_SOL_MODULO = "core"          # reuso é resolvido na camada de memória, não por especialista

# Tipos de resultado persistido que DEFINEM o conjunto ativo (redefinem o que passa a ser
# referenciável). Leituras (reuso_links/reuso_ordinal), erros e clarificações NÃO entram aqui.
TIPO_REUSO_POR_SITE = "reuso_por_site"     # transformação "1 de cada site" (subconjunto)
_TIPOS_DEFINIDORES = frozenset({ARTIFACT_KIND_VAGAS, TIPO_REUSO_POR_SITE})
# Leituras/clarificações do PRÓPRIO reuso de vagas: atravessam sem quebrar o contexto.
_TIPOS_REUSO_TRANSPARENTE = frozenset({"reuso_links", "reuso_ordinal", "reuso_indisponivel",
                                       "reuso_comparacao"})
# Especialistas de OUTRO domínio: um turno destes é uma BOUNDARY de contexto.
_MODULOS_OUTRO_DOMINIO = frozenset({"study", "research", "career", "document",
                                    "personal_organization"})


def _palavras(texto: str) -> list:
    return re.findall(r"[a-z0-9]+", _sem_acento(texto or ""))


def _dominio(url: str) -> str:
    """Host normalizado (sem 'www.'); '' quando não há URL reconhecível."""
    try:
        net = urlparse(url if "//" in (url or "") else "//" + (url or "")).netloc.lower()
    except ValueError:
        return ""
    return net[4:] if net.startswith("www.") else net


def _tem_transform_site(palavras: list) -> bool:
    return "cada" in palavras and any(p in _AGRUPADORES_SITE for p in palavras)


def _ordinal(palavras: list) -> Optional[int]:
    """Posição referenciada (1-based; -1=última) ou None. Aceita palavra ordinal ou
    dígito curto precedido de artigo ('a 2', 'o 3')."""
    for p in palavras:
        if p in _ORDINAIS:
            return _ORDINAIS[p]
    # 'a 2' / 'o 3' — dígito 1..99 logo após um artigo.
    m = re.search(r"\b[ao]s?\s+(\d{1,2})\b", " ".join(palavras))
    if m:
        return int(m.group(1))
    return None


def tem_sinal_de_referencia(texto: str) -> bool:
    """Pré-filtro barato: o turno CARREGA algum sinal de referência ao conjunto?
    Só quando True vale a pena recuperar o Artifact (evita I/O em turnos comuns).
    NÃO inclui 'vagas' isolado — pedido novo de busca não deve casar aqui."""
    pal = _palavras(texto)
    if not pal:
        return False
    if any(p in _PROJECAO for p in pal):
        return True
    if any(p in _DEITICOS for p in pal):
        return True
    if any(p in _COMPARACAO for p in pal):
        return True
    if _tem_transform_site(pal):
        return True
    if _ordinal(pal) is not None and any(p in _DEITICOS for p in pal) is False:
        # ordinal sozinho ("a primeira") também é referência ao conjunto
        return True
    return False


# ---------------------------------------------------------------------------
# Recuperação do conjunto ATIVO a partir da persistência existente (executions).
# ---------------------------------------------------------------------------
def _resposta_de_execucao(d: dict) -> Resposta:
    """Reconstrói uma `Resposta` homologada a partir do dict PERSISTIDO da execução
    (dado do servidor, confiável). Espelha `_solicitacao_de_dict` do runtime."""
    return Resposta(
        id=d["id"], status=d["status"], confianca=d["confianca"],
        fontes=list(d.get("fontes") or []), lacunas=list(d.get("lacunas") or []),
        proxima_acao_sugerida=dict(d.get("proxima_acao_sugerida") or {}),
        resultado=d.get("resultado"), evidencias=list(d.get("evidencias") or []))


def _artifact_de_execucao(resp_dict: dict) -> Optional[Artifact]:
    """Deriva o Artifact de UMA execução DEFINIDORA de conjunto (server-side, confiável).

    - `tipo == "vagas"`         → deriva direto via `artifact_de_resposta` (contrato 8.6.1);
    - `tipo == "reuso_por_site"`→ ADAPTAÇÃO MÍNIMA: o subconjunto já está em `resultado["vagas"]`;
      normaliza para um resultado de vagas e reusa `artifact_de_resposta` SEM alargar seu
      contrato (a fonte é a `executions` do próprio servidor, não payload da UI).

    Em ambos os casos os IDs seguem sendo derivados do LINK (idênticos aos do conjunto
    original), o snapshot é defensivo e duplicata/malformação continuam fail-closed
    (`artifact_de_resposta` levanta `ConversationStateError`). A proveniência
    (`origem_request_id`) é o id do TURNO DEFINIDOR (`resp_dict["id"]`)."""
    resultado = resp_dict.get("resultado")
    if not isinstance(resultado, dict):
        return None
    tipo = resultado.get("tipo")
    if tipo == ARTIFACT_KIND_VAGAS:
        return artifact_de_resposta(_resposta_de_execucao(resp_dict))
    if tipo == TIPO_REUSO_POR_SITE:
        adaptado = dict(resp_dict)
        adaptado["resultado"] = {"tipo": ARTIFACT_KIND_VAGAS, "vagas": resultado.get("vagas")}
        return artifact_de_resposta(_resposta_de_execucao(adaptado))
    return None


def _classificar_execucao(execu) -> str:
    """Classifica UMA execução persistida para a busca retrógrada do conjunto ativo,
    usando SÓ metadata já persistida (`resultado.tipo` + `solicitacao.modulo/intencao`):

      - "definidor"   — define o conjunto: `tipo` ∈ {vagas, reuso_por_site};
      - "transparente"— pode ser atravessada sem quebrar o contexto: leituras do próprio
        reuso de vagas (reuso_links/ordinal/indisponivel ou intenção `reuso_conjunto:*`) e
        conversa geral/saudação (`intencao == "conversa_geral"`, ex.: "obrigado");
      - "boundary"    — interrompe a continuidade: especialista de OUTRO domínio
        (study/research/career/document/personal_organization) e, por segurança, qualquer
        turno não classificável (core desconhecido/erro, execução ausente/ilegível)."""
    resp = execu.get("resposta") if isinstance(execu, dict) else None
    resultado = resp.get("resultado") if isinstance(resp, dict) else None
    tipo = resultado.get("tipo") if isinstance(resultado, dict) else None
    if tipo in _TIPOS_DEFINIDORES:
        return "definidor"
    sol = (execu.get("solicitacao") or {}) if isinstance(execu, dict) else {}
    intencao = sol.get("intencao") or ""
    if tipo in _TIPOS_REUSO_TRANSPARENTE or intencao.startswith("reuso_conjunto:"):
        return "transparente"     # leitura do próprio reuso de vagas
    if intencao == "conversa_geral":
        return "transparente"     # saudação/agradecimento não muda de assunto
    return "boundary"             # outro domínio / não classificável → fail-closed


def artifact_ativo_de_conversa(conv: dict, buscar_execucao) -> Optional[Artifact]:
    """Deriva o Artifact do CONJUNTO ATIVO respeitando a BOUNDARY de contexto.

    Varre as mensagens de trás para frente e classifica cada execução:
      - DEFINIDOR (vagas / reuso_por_site) → usa e ENCERRA;
      - TRANSPARENTE (leitura de reuso, conversa geral) → atravessa e continua;
      - BOUNDARY (outro domínio / não classificável) → ENCERRA sem conjunto ativo.

    Assim, um turno de outro domínio (ex.: estudo) quebra a continuidade e impede reusar um
    conjunto de vagas anterior; uma saudação ("obrigado") não quebra; uma nova busca de vagas
    mais recente substitui o contexto naturalmente (é o definidor mais recente).

    Fail-closed: o primeiro DEFINIDOR é a autoridade — se não puder virar Artifact
    (ausente/malformado/link duplicado/vagas vazias), devolve None e NÃO cai para um definidor
    mais antigo. Uma BOUNDARY também interrompe: nunca procura vagas antigas atrás dela."""
    if not conv:
        return None
    for m in reversed(conv.get("mensagens") or []):
        if m.get("role") != "jarvis":
            continue
        rid = m.get("request_id")
        if not rid:
            continue
        execu = buscar_execucao(rid)
        categoria = _classificar_execucao(execu)
        if categoria == "transparente":
            continue
        if categoria == "boundary":
            return None           # outro domínio: quebra a continuidade do conjunto
        # DEFINIDOR (mais recente antes de qualquer boundary) — decide e para (fail-closed).
        try:
            return _artifact_de_execucao((execu or {}).get("resposta"))
        except (ConversationStateError, KeyError, TypeError, ValueError):
            return None
    return None


# ---------------------------------------------------------------------------
# Resolvedor — de (texto, Artifact) para uma Interacao (short-circuit) ou None.
# ---------------------------------------------------------------------------
def _solicitacao(op: str) -> Solicitacao:
    return Solicitacao(intencao=f"reuso_conjunto:{op}", contexto_autorizado={},
                       modulo=_SOL_MODULO, restricoes=[], nivel_risco="baixo",
                       necessidade_aprovacao=False)


def _sucesso(op: str, resultado: dict, fontes: list) -> Interacao:
    sol = _solicitacao(op)
    resultado = dict(resultado)
    resultado.setdefault("reuso", True)
    resp = Resposta(
        id=sol.id, status="sucesso", confianca="alta", fontes=list(fontes),
        lacunas=[], evidencias=[{"fonte": f} for f in fontes],
        resultado=resultado,
        proxima_acao_sugerida={"acao": "nenhuma", "necessidade_aprovacao": False})
    return Interacao(sol, resp)


def _fail_closed(op: str, lacunas: list, mensagem: str, acao: str = "descrever_tarefa",
                 extra: dict = None) -> Interacao:
    sol = _solicitacao(op)
    resultado = {"tipo": "reuso_indisponivel", "reuso": True, "mensagem": mensagem}
    if extra:
        resultado.update(extra)
    resp = Resposta(
        id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
        lacunas=list(lacunas), resultado=resultado,
        proxima_acao_sugerida={"acao": acao, "necessidade_aprovacao": False})
    return Interacao(sol, resp)


# -- builders por operação (cada um só LÊ o Artifact; nunca busca) -----------
def _projecao_links(artifact: Artifact) -> Interacao:
    links = [l for l in artifact.links() if l]
    # As URLs devem aparecer NO TEXTO exibido (o dashboard mostra `mensagem`); antes só
    # dizia "Aqui estão os N links" sem concatená-los. Nunca inventa link: usa os reais.
    corpo = "\n".join(links)
    mensagem = (f"Aqui estão os {len(links)} link(s) das vagas anteriores:\n{corpo}"
                if links else "Não há links nas vagas anteriores.")
    return _sucesso("links", {
        "tipo": "reuso_links", "origem_artifact": artifact.artifact_id,
        "quantidade": len(links), "links": links, "mensagem": mensagem}, links)


def _ordinal_reuse(artifact: Artifact, ordinal: int) -> Interacao:
    idx = len(artifact) - 1 if ordinal == -1 else ordinal - 1
    if idx < 0 or idx >= len(artifact):
        return _fail_closed(
            "ordinal", ["ordinal_fora_de_faixa"],
            f"O conjunto tem {len(artifact)} vaga(s); não existe essa posição.",
            acao="nenhuma", extra={"origem_artifact": artifact.artifact_id,
                                   "quantidade": len(artifact)})
    item = artifact.itens[idx]
    return _sucesso("ordinal", {
        "tipo": "reuso_ordinal", "origem_artifact": artifact.artifact_id,
        "posicao": idx + 1, "vaga": item.to_dict(),
        "mensagem": f"Vaga na posição {idx + 1} do conjunto anterior."},
        [item.link] if item.link else [])


def _transform_por_site(artifact: Artifact) -> Interacao:
    vistos, escolhidas, sites = set(), [], []
    for it in artifact.itens:
        dom = _dominio(it.link)
        chave = dom or f"__sem_dominio__{it.item_id}"
        if chave in vistos:
            continue
        vistos.add(chave)
        escolhidas.append(it.to_dict())
        sites.append(dom)
    links = [v.get("link") for v in escolhidas if v.get("link")]
    corpo = ("\n" + "\n".join(links)) if links else ""
    return _sucesso("por_site", {
        "tipo": TIPO_REUSO_POR_SITE, "origem_artifact": artifact.artifact_id,
        "quantidade": len(escolhidas), "vagas": escolhidas, "sites": sites,
        "mensagem": f"Selecionei 1 vaga por site: {len(escolhidas)} no total.{corpo}"}, links)


def _comparacao(artifact: Artifact, perfil_tecnologias) -> Interacao:
    """Comparação DETERMINÍSTICA (sem LLM): interseção entre as tecnologias declaradas
    de cada vaga do conjunto ativo e o stack do perfil. Devolve a mais compatível, as
    razões (tecs em comum) e limitações explícitas. Nunca inventa perfil nem requisitos."""
    perfil = sorted({str(t).lower() for t in (perfil_tecnologias or []) if str(t).strip()})
    if not perfil:   # sem perfil suficiente → clarificação (não adivinha)
        return _fail_closed(
            "comparacao", ["perfil_insuficiente_para_comparar"],
            ("Para dizer qual combina mais preciso conhecer suas tecnologias/stack. "
             "Cadastre seu stack no perfil e pergunte de novo."),
            acao="informar_perfil",
            extra={"origem_artifact": artifact.artifact_id, "quantidade": len(artifact)})
    pset = set(perfil)
    ranking = []
    for it in artifact.itens:
        techs = sorted({str(t).lower() for t in (it.dados.get("tecnologias") or [])})
        comuns = sorted(pset.intersection(techs))
        ranking.append({"link": it.link, "cargo": it.dados.get("cargo"),
                        "empresa": it.dados.get("empresa"), "tecnologias": techs,
                        "tec_em_comum": comuns, "score": len(comuns)})
    melhor_i = max(range(len(ranking)), key=lambda i: (ranking[i]["score"], -i))
    melhor = ranking[melhor_i]
    tem_match = melhor["score"] > 0
    limitacoes = [
        "comparação baseada apenas na interseção de tecnologias declaradas (stack do perfil)",
        "modalidade, localização, senioridade e salário não foram avaliados",
        "não infere requisitos ausentes das vagas nem do perfil",
    ]
    if tem_match:
        msg = (f"A vaga mais compatível é '{melhor['cargo']}' ({melhor['empresa']}) — "
               f"tecnologias em comum: {', '.join(melhor['tec_em_comum'])}.")
    else:
        msg = ("Nenhuma das vagas do conjunto lista tecnologias em comum com seu stack "
               f"({', '.join(perfil)}); não dá para destacar uma como mais compatível.")
    sol = _solicitacao("comparacao")
    fontes = [melhor["link"]] if (tem_match and melhor["link"]) else []
    resp = Resposta(
        id=sol.id, status="sucesso", confianca="media", fontes=list(fontes),
        lacunas=[] if tem_match else ["sem_intersecao_de_tecnologias"],
        evidencias=[{"fonte": f} for f in fontes],
        resultado={"tipo": "reuso_comparacao", "reuso": True,
                   "origem_artifact": artifact.artifact_id, "perfil_tecnologias": perfil,
                   "quantidade": len(artifact), "ranking": ranking,
                   "melhor": melhor if tem_match else None,
                   "razoes": melhor["tec_em_comum"] if tem_match else [],
                   "limitacoes": limitacoes, "mensagem": msg},
        proxima_acao_sugerida={"acao": "nenhuma", "necessidade_aprovacao": False})
    return Interacao(sol, resp)


def _clarificar(op: str, artifact: Optional[Artifact]) -> Interacao:
    if op == "sem_conjunto":
        return _fail_closed(
            "sem_conjunto", ["sem_conjunto_ativo"],
            "Não há um conjunto de vagas anterior para referenciar. Faça uma busca primeiro.")
    if op == "comparacao":       # referência reconhecida, mas perfil insuficiente
        return _comparacao(artifact, None)
    # deitico sem operação reconhecível
    return _fail_closed(
        "referencia_ambigua", ["operacao_ambigua_sobre_conjunto"],
        (f"Entendi que você se refere às {len(artifact)} vagas anteriores, mas não identifiquei "
         "a operação. Você quer os links, uma delas (ex.: a primeira) ou 1 de cada site?"),
        acao="descrever_tarefa",
        extra={"origem_artifact": artifact.artifact_id, "quantidade": len(artifact)})


def resolver_referencia(texto: str, artifact: Optional[Artifact],
                        perfil_tecnologias=None) -> Optional[Interacao]:
    """Resolve um turno seguindo a POLÍTICA determinística (fonte única em
    `conversation_policy`). Devolve `Interacao` (short-circuit, sem Core e sem busca) para
    REUSE/TRANSFORM/ASK_CLARIFICATION; devolve `None` para EXECUTE_TOOL (deixa o Core agir —
    inclusive nova busca em atualização explícita ou turno não-referência)."""
    from . import conversation_policy as cp
    d = cp.decidir(texto, artifact, perfil_tecnologias)
    if d.acao == cp.EXECUTE_TOOL:
        return None
    if d.acao == cp.ASK_CLARIFICATION:
        return _clarificar(d.op, artifact)
    if d.acao == cp.TRANSFORM:
        return _transform_por_site(artifact)
    # REUSE
    if d.op == "links":
        return _projecao_links(artifact)
    if d.op == "ordinal":
        return _ordinal_reuse(artifact, d.alvo)
    if d.op == "comparacao":
        return _comparacao(artifact, perfil_tecnologias)
    return None
