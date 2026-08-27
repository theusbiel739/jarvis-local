"""Matching por CATEGORIAS (Sprint 11, Fluxo B) — determinístico e revisável.

Evolui a análise de aderência para além de "tecnologias". Cada requisito da vaga é
classificado em UMA de 6 categorias explícitas e recebe um status factual contra o
inventário congelado (`CandidateFacts`):

    comprovado | parcial | nao_comprovado | nao_aplicavel

Princípios (todos verificáveis por teste):
  - CATEGORIAS e léxicos são um conjunto FECHADO e explícito, definidos ANTES de
    qualquer peso. A classificação é por prioridade fixa (determinística).
  - Nunca inventa evidência: um requisito só é `comprovado`/`parcial` se um termo
    saliente dele casar com o inventário real (competência, formação, experiência…).
  - Requisitos de LOGÍSTICA/CONDIÇÕES (local, escala, turno) não são competências
    que um currículo "prova": ficam `nao_aplicavel` (fora do denominador) a menos que
    haja evidência positiva. Assim o candidato NUNCA é penalizado como "ausente" por
    algo que o currículo simplesmente não declara.
  - Pesos por status são EXPLÍCITOS e uniformes entre requisitos obrigatórios; os
    desejáveis são medidos à parte e não afundam o candidato.
  - O score "compatibilidade geral" tem denominador = requisitos OBRIGATÓRIOS
    APLICÁVEIS (todas as categorias relevantes participam, cada um com peso 1).

Somente biblioteca padrão. Sem IA.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .candidate_facts import CandidateFacts, _sem_acento, detectar_tecnologias

# ---------------------------------------------------------------------------
# 1) AS 6 CATEGORIAS — definidas explicitamente ANTES de qualquer peso.
#    `chave`: id estável | `rotulo`: exibição | `provavel`: se um CV pode comprová-la
#    (logística não é competência do candidato) | `lexico`: termos (sem acento) que
#    associam um requisito à categoria. A classificação usa a ORDEM desta tupla como
#    prioridade (a primeira categoria cujo léxico casar vence). Determinístico.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Categoria:
    chave: str
    rotulo: str
    provavel: bool
    lexico: tuple


CATEGORIAS = (
    Categoria("logistica_condicoes", "Logística e condições da vaga", False, (
        "presencial", "remoto", "hibrido", "home office", "escala", "12x36", "6x1",
        "turno", "noturno", "diurno", "plantao", "disponibilidade", "viagem",
        "viagens", "cnh", "habilitacao", "veiculo proprio", "carro proprio",
        "mudanca", "relocacao", "regime", "clt", "pj", "estagio", "aprendiz",
        "carga horaria", "horario",
    )),
    Categoria("formacao", "Formação acadêmica", True, (
        "formacao", "graduacao", "graduado", "graduando", "cursando", "superior",
        "bacharel", "bacharelado", "licenciatura", "tecnologo", "tecnologia em",
        "ensino medio", "ensino tecnico", "curso tecnico", "pos-graduacao",
        "pos graduacao", "mestrado", "doutorado", "mba", "escolaridade", "diploma",
        "nivel superior", "nivel tecnico",
    )),
    Categoria("processos_ferramentas", "Processos e ferramentas (ITSM)", True, (
        "servicenow", "jira", "zendesk", "glpi", "freshdesk", "movidesk", "otrs",
        "itil", "itsm", "sla", "ola", "ticket", "tickets", "chamado", "chamados",
        "service desk", "help desk", "helpdesk", "escalonamento", "escalar",
        "abertura de chamado", "base de conhecimento", "kanban", "workflow",
        "fluxo de atendimento", "sistema de tickets",
    )),
    Categoria("conhecimento_tecnico_redes", "Conhecimento técnico e redes", True, (
        "redes", "rede", "tcp", "tcp/ip", "ip", "dns", "dhcp", "vlan", "vpn",
        "roteador", "roteamento", "switch", "firewall", "proxy", "gateway",
        "protocolo", "protocolos", "cabeamento", "wireless", "wi-fi", "lan", "wan",
        "seguranca", "seguranca da informacao", "lgpd", "antivirus", "backup",
        "active directory", "ldap", "hardware", "infraestrutura",
    )),
    Categoria("tecnologias_so", "Tecnologias e sistemas operacionais", True, ()),  # via detectar_tecnologias
    Categoria("experiencia_atividades", "Experiência e atividades", True, (
        "experiencia", "vivencia", "atuacao", "atuar", "suporte", "atendimento",
        "instalacao", "instalar", "configuracao", "configurar", "manutencao",
        "manutencoes", "reparo", "diagnostico", "troubleshooting", "resolucao",
        "montagem", "formatacao", "atendimento ao usuario", "suporte tecnico",
        "suporte ao usuario", "suporte n1", "suporte n2", "campo",
    )),
)
# Categoria de fallback (catch-all) quando nenhum léxico casa: atividades.
_CAT_FALLBACK = "experiencia_atividades"
_POR_CHAVE = {c.chave: c for c in CATEGORIAS}

# ---------------------------------------------------------------------------
# 2) PESOS — explícitos, uniformes entre obrigatórios, definidos DEPOIS das categorias.
#    comprovado=1, parcial=0.5, nao_comprovado=0. `nao_aplicavel` NÃO entra no
#    denominador (não é competência do candidato). Fácil de revisar/ajustar.
# ---------------------------------------------------------------------------
STATUS_PESO = {"comprovado": 1.0, "parcial": 0.5, "nao_comprovado": 0.0}
# `nao_aplicavel` é intencionalmente omitido de STATUS_PESO (excluído do cálculo).

COMPROVADO, PARCIAL, NAO_COMPROVADO, NAO_APLICAVEL = (
    "comprovado", "parcial", "nao_comprovado", "nao_aplicavel")

# Rótulos de formação/seção que não são "área" a casar (evita falsos positivos).
_STOP_TOKEN = frozenset(
    "de da do dos das em e ou com sem para por na no as os um uma que ao "
    "formacao curso area nivel completo cursando andamento superior tecnico "
    "ensino grau titulo requisito requisitos experiencia conhecimento "
    # conectores genéricos demais para servir de evidência (cruzam áreas distintas):
    "informacao informacoes sistema sistemas dados".split())


def _tokens_salientes(texto: str) -> list:
    """Tokens de conteúdo (sem acento) de um requisito: >=2 chars, sem stopwords/rótulos.
    Preserva acrônimos curtos (ex.: 'ti', 'rh') removendo só ruído estrutural."""
    out = []
    for w in re.split(r"[^a-z0-9]+", _sem_acento(texto)):
        if len(w) >= 2 and w not in _STOP_TOKEN:
            out.append(w)
    return out


# Fronteiras de ORAÇÃO (quebras fortes): quebra de linha, ';', marcadores de lista e
# FIM DE FRASE ('. '). NÃO quebra por vírgula nem por conectores (" e ", " com "),
# para preservar enumerações ("Windows, Linux e macOS") e verbo+objeto ("Identificar,
# diagnosticar e resolver problemas"). Não quebra "/" nem "12x36" (siglas/expressões).
_FRAG_SPLIT_RE = re.compile(r"[;\n•·▪◦]+|\.(?:\s+|$)")


def _fragmento_significativo_unico(palavra: str) -> bool:
    """Palavra isolada só é um requisito válido se for tecnologia, sigla (LGPD/DNS/SLA)
    ou termo de categoria — nunca um verbo/substantivo solto ('lidando', 'monitores')."""
    if detectar_tecnologias(palavra):
        return True
    p = palavra.strip(".,;:")
    if p.isupper() and 2 <= len(p) <= 6:               # sigla: LGPD, DNS, DHCP, SLA
        return True
    n = _sem_acento(palavra)
    return any(_sem_acento(t) == n for cat in CATEGORIAS for t in cat.lexico)


# Substantivos-CABEÇA de uma condição de trabalho (logística). Quando um deles aparece
# CAPITALIZADO no meio de uma oração, marca o início de uma NOVA condição que veio
# grudada sem pontuação (ex.: "…Campinas / SP Escala de trabalho 12x36"). Genérico —
# não hardcoda cidade nem escala específica.
_COND_HEADS = frozenset(("disponibilidade", "escala", "turno", "horario", "jornada",
                         "regime", "carga", "plantao", "modalidade"))


def _split_condicoes(frag: str) -> list:
    """Separa condições de trabalho adjacentes grudadas sem pontuação, cortando ANTES
    de um substantivo-cabeça de condição capitalizado no meio da oração."""
    palavras = frag.split()
    cortes = [0]
    for i in range(1, len(palavras)):
        w = palavras[i]
        if w[:1].isupper() and _sem_acento(w.strip(".,;:/")) in _COND_HEADS:
            cortes.append(i)
    if len(cortes) == 1:
        return [frag]
    cortes.append(len(palavras))
    return [" ".join(palavras[cortes[k]:cortes[k + 1]]).strip()
            for k in range(len(cortes) - 1)]


def _fragmentar(texto: str) -> list:
    """Segmenta uma descrição em ORAÇÕES/AÇÕES completas (unidades semânticas), não em
    palavras. Preserva enumerações, objetos e complementos. Separa condições logísticas
    adjacentes grudadas. Rejeita fragmentos semanticamente vazios (palavra solta sem
    contexto). Todos os fragmentos são substrings do texto — não inventa nada. Genérico."""
    out, vistos = [], set()
    brutos = []
    for p in _FRAG_SPLIT_RE.split(" " + (texto or "").strip() + " "):
        brutos.extend(_split_condicoes(p.strip()))
    for p in brutos:
        p = p.strip(" -–—•·.\t")
        if len(p) < 3 or not any(c.isalpha() for c in p):
            continue
        # palavra isolada sem valor semântico autônomo → descarta
        if len(p.split()) == 1 and not _fragmento_significativo_unico(p):
            continue
        chave = _sem_acento(p)
        if chave in vistos:
            continue
        vistos.add(chave)
        out.append(p)
    return out[:40]


def _tem_token(token: str, corpo: str) -> bool:
    """Casa `token`/termo em `corpo` (ambos sem acento) por FRONTEIRA DE PALAVRA.
    Evita substring espúria em ambos os sentidos (ex.: 'ti' em 'gestao',
    'formacao' dentro de 'informacao')."""
    if not token or not corpo:
        return False
    return re.search(r"\b" + re.escape(token) + r"\b", corpo) is not None


def _primeira_pos(termos, n: str):
    """Menor posição (índice de caractere) em que algum `termo` casa em `n`
    (fronteira de palavra). None se nenhum casar."""
    melhor = None
    for t in termos:
        m = re.search(r"\b" + re.escape(_sem_acento(t)) + r"\b", n)
        if m and (melhor is None or m.start() < melhor):
            melhor = m.start()
    return melhor


def classificar_requisito(texto: str) -> str:
    """Classifica um requisito em UMA categoria (chave). Prioridade fixa por categoria,
    com um override semântico: uma oração ENCABEÇADA por uma atividade (o verbo/termo de
    atividade aparece ANTES do termo de tecnologia/rede) é Experiência — a tecnologia ou
    rede citada é objeto/contexto da atividade, não o assunto. 'Noções de redes…',
    'Familiaridade com ServiceNow…' (encabeçadas por substantivo) mantêm sua categoria.
    Determinístico."""
    n = _sem_acento(texto)
    pos_atividade = _primeira_pos(_POR_CHAVE["experiencia_atividades"].lexico, n)
    for cat in CATEGORIAS:
        if cat.chave == "experiencia_atividades":
            continue                                   # tratada via override/fallback
        if cat.chave == "tecnologias_so":
            if detectar_tecnologias(texto):
                # atividade que menciona tech → Experiência (tech listada à parte)
                if pos_atividade is not None:
                    return "experiencia_atividades"
                return cat.chave
            continue
        pos_cat = _primeira_pos(cat.lexico, n)
        if pos_cat is not None:
            # Override só para REDES: se a atividade encabeça a oração (aparece antes do
            # termo de rede), a rede é objeto/contexto → Experiência. Logística, formação
            # e processos mantêm prioridade estrita (não são afetados).
            if cat.chave == "conhecimento_tecnico_redes" \
                    and pos_atividade is not None and pos_atividade < pos_cat:
                return "experiencia_atividades"
            return cat.chave
    # nenhum léxico casou, mas pode haver tecnologia (ex.: só 'Python')
    if detectar_tecnologias(texto):
        return "experiencia_atividades" if pos_atividade is not None else "tecnologias_so"
    return _CAT_FALLBACK


# ---------------------------------------------------------------------------
# 3) Corpus do candidato — formal (forte) vs. experiência (fraco). Determinístico.
# ---------------------------------------------------------------------------
def _corpus(facts: CandidateFacts):
    formal = []
    for c in facts.competencias:
        formal.append(c.nome)
    for f in facts.formacao:
        formal.append(" ".join([f.instituicao, f.curso, f.nivel]))
    for cur in facts.cursos_certificacoes:
        formal.append(" ".join([cur.nome, cur.instituicao]))
    experiencia = [facts.resumo_oficial or ""]
    for e in facts.experiencias:
        experiencia.append(e.cargo)
        experiencia.extend(e.descricoes)
    for p in facts.projetos:
        experiencia.append(p.nome)
        experiencia.append(p.descricao)
    return _sem_acento(" \n ".join(formal)), _sem_acento(" \n ".join(experiencia))


def avaliar_requisito(texto: str, categoria: str, facts: CandidateFacts,
                      corpo_formal: str, corpo_exp: str):
    """Status factual de um requisito. Nunca inventa: exige casamento real. DET.
    Devolve (status, evidencia)."""
    cat = _POR_CHAVE.get(categoria)
    tech_req = detectar_tecnologias(texto)
    tech_cand = set(facts.tecnologias)

    # a) Requisito com tecnologia(s)/SO: avalia cada uma contra a whitelist do candidato.
    if tech_req:
        presentes = [t for t in tech_req if t in tech_cand]
        if len(presentes) == len(tech_req):
            return COMPROVADO, "tech:" + ",".join(presentes)
        if presentes:
            return PARCIAL, "tech:" + ",".join(presentes)
        # nenhuma tech comprovada: ainda pode haver menção textual (parcial)
        tokens = _tokens_salientes(texto)
        if any(_tem_token(t, corpo_exp) for t in tokens):
            return PARCIAL, "texto:experiencia"
        return NAO_COMPROVADO, ""

    tokens = _tokens_salientes(texto)

    # b) Logística/condições: não é competência do CV. Só conta se houver evidência
    #    positiva (ex.: candidato mora na cidade / cita a escala); senão, nao_aplicavel.
    if cat is not None and not cat.provavel:
        if tokens and any(_tem_token(t, corpo_formal) or _tem_token(t, corpo_exp) for t in tokens):
            return COMPROVADO, "texto:candidato"
        return NAO_APLICAVEL, ""

    # b2) Formação: nunca penaliza quem tem diploma. Comprovado se a ÁREA casa a
    #     formação do candidato; parcial se ele tem formação mas a área não confirma;
    #     nao_comprovado só quando não há formação alguma.
    if categoria == "formacao":
        if not facts.formacao:
            return NAO_COMPROVADO, ""
        corpo_form = _sem_acento(
            " ".join(f.curso + " " + f.nivel + " " + f.instituicao for f in facts.formacao))
        if tokens and any(_tem_token(t, corpo_form) for t in tokens):
            return COMPROVADO, "formacao:area"
        return PARCIAL, "formacao:sem_area"

    # c) Categorias comprováveis (redes, processos, atividades):
    #    forte = campo estruturado (competência/formação/curso) → comprovado;
    #    fraco = só experiência/resumo → parcial; nada → nao_comprovado.
    if tokens and any(_tem_token(t, corpo_formal) for t in tokens):
        return COMPROVADO, "formal"
    if tokens and any(_tem_token(t, corpo_exp) for t in tokens):
        return PARCIAL, "experiencia"
    return NAO_COMPROVADO, ""


# ---------------------------------------------------------------------------
# 4) Resultado estruturado.
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class RequisitoAvaliado:
    requisito: str
    categoria: str
    classe: str          # obrigatorio | desejavel | diferencial
    status: str
    evidencia: str = ""

    def to_dict(self) -> dict:
        return {"requisito": self.requisito, "categoria": self.categoria,
                "classe": self.classe, "status": self.status, "evidencia": self.evidencia}


def _score(avaliados) -> float:
    """Média uniforme dos pesos de status sobre requisitos APLICÁVEIS (exclui
    nao_aplicavel). 0.0 se não houver requisitos aplicáveis."""
    aplic = [a for a in avaliados if a.status in STATUS_PESO]
    if not aplic:
        return 0.0
    return round(sum(STATUS_PESO[a.status] for a in aplic) / len(aplic), 2)


@dataclass(frozen=True)
class MatchCategorias:
    avaliados: tuple
    compatibilidade_geral: float          # obrigatórios aplicáveis, peso uniforme
    obrigatorios_aplicaveis: int
    por_categoria: tuple                  # dicts com quebra por categoria
    desejaveis_score: float
    pesos: dict

    def to_dict(self) -> dict:
        return {
            "compatibilidade_geral": self.compatibilidade_geral,
            "compatibilidade_geral_pct": int(round(self.compatibilidade_geral * 100)),
            "obrigatorios_aplicaveis": self.obrigatorios_aplicaveis,
            "desejaveis_score": self.desejaveis_score,
            "por_categoria": list(self.por_categoria),
            "avaliados": [a.to_dict() for a in self.avaliados],
            "pesos": dict(self.pesos),
        }


def analisar_categorias(facts: CandidateFacts, req) -> MatchCategorias:
    """Análise por categorias do inventário × requisitos da vaga. DET, sem IA."""
    corpo_formal, corpo_exp = _corpus(facts)
    classes = (("obrigatorio", getattr(req, "obrigatorios", ())),
               ("desejavel", getattr(req, "desejaveis", ())),
               ("diferencial", getattr(req, "diferenciais", ())))

    avaliados = []
    for classe, lista in classes:
        for r in lista:
            texto = getattr(r, "texto", str(r))
            cat = classificar_requisito(texto)
            status, ev = avaliar_requisito(texto, cat, facts, corpo_formal, corpo_exp)
            avaliados.append(RequisitoAvaliado(texto, cat, classe, status, ev))

    # Contexto (item 2 QA Sprint 11): quando a vaga não traz requisitos estruturados
    # (prosa sem "Requisitos:"), as responsabilidades e as tecnologias da vaga ainda
    # carregam sinal categorizável. Entram como classe "contexto" — categorizadas e
    # avaliadas, mas FORA do denominador do score obrigatório. Garante que a análise
    # por categorias apareça, sem inflar/afundar a compatibilidade obrigatória.
    ja_texto = {_sem_acento(a.requisito) for a in avaliados}
    for resp in getattr(req, "responsabilidades", ()) or ():
        # Atomiza a descrição em requisitos mínimos (item QA Sprint 11): uma frase de
        # prosa como "…Windows, Linux e macOS, redes TCP/IP…, presencial em Campinas…"
        # não pode virar UM item de uma só categoria. Cada fragmento é classificado
        # na sua categoria — sem hardcode desta vaga e sem inventar evidência.
        for frag in _fragmentar(resp):
            chave = _sem_acento(frag)
            if not chave or chave in ja_texto:
                continue
            cat = classificar_requisito(frag)
            # Oração puramente de tecnologia (ex.: "Conhecimento de Windows, Linux e
            # macOS") não vira um item agregado: a granularidade por tecnologia
            # (comprovado/nao_comprovado individual) vem do laço por-tecnologia abaixo.
            if cat == "tecnologias_so":
                continue
            ja_texto.add(chave)
            status, ev = avaliar_requisito(frag, cat, facts, corpo_formal, corpo_exp)
            avaliados.append(RequisitoAvaliado(frag, cat, "contexto", status, ev))
    # Tecnologias/SO: SEMPRE listadas individualmente (granularidade por tecnologia:
    # comprovado/nao_comprovado), inclusive quando aparecem dentro de uma oração de
    # atividade. Requisitos ESTRUTURADOS que já são tech não são duplicados.
    ja_tech = {t for a in avaliados if a.classe != "contexto"
               for t in detectar_tecnologias(a.requisito)}
    for t in getattr(req, "tecnologias_vaga", ()) or ():
        if t in ja_tech:
            continue
        ja_tech.add(t)
        status, ev = avaliar_requisito(t, "tecnologias_so", facts, corpo_formal, corpo_exp)
        avaliados.append(RequisitoAvaliado(t, "tecnologias_so", "contexto", status, ev))

    obrig = [a for a in avaliados if a.classe == "obrigatorio"]
    desej = [a for a in avaliados if a.classe == "desejavel"]

    # Quebra por categoria (só categorias com pelo menos 1 requisito).
    por_categoria = []
    for cat in CATEGORIAS:
        do_cat = [a for a in avaliados if a.categoria == cat.chave]
        if not do_cat:
            continue
        obrig_cat = [a for a in do_cat if a.classe == "obrigatorio"]
        conta = {s: sum(1 for a in do_cat if a.status == s)
                 for s in (COMPROVADO, PARCIAL, NAO_COMPROVADO, NAO_APLICAVEL)}
        por_categoria.append({
            "chave": cat.chave, "rotulo": cat.rotulo, "provavel": cat.provavel,
            "total": len(do_cat), "obrigatorios": len(obrig_cat),
            "comprovado": conta[COMPROVADO], "parcial": conta[PARCIAL],
            "nao_comprovado": conta[NAO_COMPROVADO], "nao_aplicavel": conta[NAO_APLICAVEL],
            "score_obrigatorio": _score(obrig_cat),
            "requisitos": [a.to_dict() for a in do_cat],
        })

    aplic_obrig = [a for a in obrig if a.status in STATUS_PESO]
    return MatchCategorias(
        avaliados=tuple(avaliados),
        compatibilidade_geral=_score(obrig),
        obrigatorios_aplicaveis=len(aplic_obrig),
        por_categoria=tuple(por_categoria),
        desejaveis_score=_score(desej),
        pesos={"status": dict(STATUS_PESO),
               "regra": "compatibilidade_geral = media uniforme dos pesos de status "
                        "sobre requisitos OBRIGATORIOS aplicaveis; nao_aplicavel fora "
                        "do denominador; desejaveis medidos a parte."},
    )
