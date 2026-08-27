"""Validação factual e estrutural determinística (Sprint 5.3, Fase C).

Comparando a saída (texto redigido pela IA + estrutura montada) contra o
`CandidateFacts` congelado, sem IA. Se qualquer violação DURA for encontrada, o
pacote não pode ser entregue (regra 8 da Sprint): rejeita o pacote inteiro.

Tipos de violação: nivel_alterado, tecnologia_inexistente,
requisito_como_experiencia, experiencia_omitida, formacao_alterada,
link_removido, certificacao_omitida, projeto_omitido, resultado_inventado,
data_alterada, dominio_sem_evidencia, secao_ausente, truncado.

Somente biblioteca padrão.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .candidate_facts import (
    CandidateFacts, _sem_acento, detectar_tecnologias, extrair_datas,
    _ELEVACAO_PALAVRAS, _classificar_secao,
)

# Violações que impedem a entrega do pacote (duras) vs. avisos (auto-corrigidas).
DURAS = {
    "tecnologia_inexistente", "nivel_alterado", "data_alterada",
    "requisito_como_experiencia", "experiencia_omitida", "formacao_alterada",
    "certificacao_omitida", "projeto_omitido", "resultado_inventado",
    "dominio_sem_evidencia", "secao_ausente", "truncado",
    "inventario_vazio", "inventario_invalido", "nivel_invalido",
    # 5.3 (correção): extração determinística incompleta/malformada é inválida.
    "competencia_malformada", "email_invalido", "link_invalido",
    "experiencia_ausente_na_fonte", "formacao_ausente_na_fonte",
    "projeto_ausente_na_fonte",
    # 5.3.1 (BUG 2): inferências profissionais inventadas pela IA.
    "cargo_inventado", "experiencia_inventada",
    "empresa_inventada", "certificacao_inventada",
    # 8.1 (Bloqueadores 1 e 2): conhecimento/estudo virando experiência/atuação,
    # atividade acrescentada sem evidência na fonte, competência/nível perdidos.
    "conhecimento_como_experiencia", "atividade_sem_evidencia",
    "competencia_omitida", "nivel_omitido_ou_alterado",
}
# link_removido é auto-corrigido na montagem (reanexo) → registrado como aviso.


@dataclass(frozen=True)
class Violacao:
    tipo: str
    campo: str
    esperado: str
    encontrado: str
    severidade: str = "alta"

    def to_dict(self) -> dict:
        return {"tipo": self.tipo, "campo": self.campo, "esperado": self.esperado,
                "encontrado": self.encontrado, "severidade": self.severidade}


@dataclass
class ValidationReport:
    ok: bool = True
    violacoes: list = field(default_factory=list)
    avisos: list = field(default_factory=list)

    def adicionar(self, v: Violacao) -> None:
        self.violacoes.append(v)
        if v.tipo in DURAS:
            self.ok = False

    def aviso(self, msg: str) -> None:
        self.avisos.append(msg)

    def estender(self, outro: "ValidationReport") -> None:
        for v in outro.violacoes:
            self.adicionar(v)
        self.avisos.extend(outro.avisos)

    def to_dict(self) -> dict:
        return {"ok": self.ok, "violacoes": [v.to_dict() for v in self.violacoes],
                "avisos": list(self.avisos)}


# ---------------------------------------------------------------------------
# Validadores de texto redigido pela IA (campos de "afirmação do candidato")
# ---------------------------------------------------------------------------
def validar_tecnologias_texto(texto: str, facts: CandidateFacts, tech_ausentes=()) -> list:
    """Toda tecnologia citada num campo-afirmação deve estar na whitelist do candidato."""
    ausentes = set(tech_ausentes or ())
    viol = []
    for tech in detectar_tecnologias(texto):
        if tech not in facts.tecnologias:
            tipo = "requisito_como_experiencia" if tech in ausentes else "tecnologia_inexistente"
            viol.append(Violacao(tipo=tipo, campo="curriculo_adaptado",
                                 esperado="tecnologia do inventário", encontrado=tech))
    return viol


def validar_datas_texto(texto: str, facts: CandidateFacts) -> list:
    viol = []
    for data in extrair_datas(texto):
        if data not in facts.datas:
            viol.append(Violacao(tipo="data_alterada", campo="curriculo_adaptado",
                                 esperado="data do inventário", encontrado=data))
    return viol


def validar_niveis_texto(texto: str, facts: CandidateFacts) -> list:
    """Heurística conservadora: nome de competência de nível baixo/intermediário
    próximo de uma palavra de elevação (avançado, especialista...) → nivel_alterado."""
    n = _sem_acento(texto)
    viol = []
    for c in facts.competencias:
        if c.nivel not in ("basico", "intermediario"):
            continue
        nome = _sem_acento(c.nome)
        if not nome or len(nome) < 3:
            continue
        for m in re.finditer(re.escape(nome), n):
            janela = n[max(0, m.start() - 40):m.end() + 40]
            if any(_sem_acento(p) in janela for p in _ELEVACAO_PALAVRAS):
                viol.append(Violacao(tipo="nivel_alterado", campo="competencia",
                                     esperado=c.nivel, encontrado="nível elevado em prosa: " + c.nome))
                break
    return viol


# ---------------------------------------------------------------------------
# BUG 2 (Sprint 5.3.1): bloqueio de inferências profissionais inventadas.
# A IA pode redigir sem introduzir tecnologia/data/nível novos e, ainda assim,
# inventar um CARGO, uma EXPERIÊNCIA profissional (transformando estudo em
# atuação), uma EMPRESA ou uma CERTIFICAÇÃO. Estes validadores determinísticos
# comparam o texto redigido com o CandidateFacts e barram a invenção.
# ---------------------------------------------------------------------------
_PROFISSOES = (
    "desenvolvedor", "desenvolvedora", "programador", "programadora",
    "analista", "engenheiro", "engenheira", "gerente", "coordenador",
    "coordenadora", "arquiteto", "arquiteta", "consultor", "consultora",
    "supervisor", "supervisora", "diretor", "diretora", "administrador",
    "administradora", "designer", "cientista", "especialista",
    "tecnico", "assistente", "auxiliar", "estagiario",
)
# Verbos/expressões que AFIRMAM atuação profissional pretérita (não estudo).
_VERBOS_EXPERIENCIA = (
    "realizei", "atuei", "trabalhei", "liderei", "gerenciei", "coordenei",
    "implementei", "executei", "desenvolvi", "mantive", "administrei",
    "fui responsavel", "responsavel por", "tenho experiencia",
    "possuo experiencia", "anos de experiencia", "atuacao como",
    "experiencia como", "atuando como", "trabalhando como",
    # Sprint 8.1 (Bloqueador 1): afirmar "experiência EM/COM/DE/NA/NO <algo>" também
    # é alegação de atuação; barra transformar "conhecimento em X" → "experiência em X"
    # quando o candidato não tem experiência profissional real.
    "experiencia em", "experiencia com", "experiencia de", "experiencia na",
    "experiencia no", "experiencia pratica", "pratica em", "atuei em", "atuei na",
)
# Conectivos que introduzem, de forma explícita, um nome de EMPRESA/CERTIFICAÇÃO.
# Conservador de propósito (evita falso positivo em prosa comum).
_CTX_EMPRESA = ("empresa", "@")
_CTX_CERT = ("certificado", "certificacao", "certificacoes", "diploma")


def _palavra_presente(termo_norm: str, texto_norm: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(termo_norm) + r"(?![a-z0-9])",
                     texto_norm) is not None


def _tem_experiencia_profissional(facts: CandidateFacts) -> bool:
    """True se o inventário registra ao menos uma experiência profissional real."""
    for e in facts.experiencias:
        emp = (e.empresa or "").strip()
        cargo = (e.cargo or "").strip()
        if (emp and emp != "não informado") or (cargo and cargo != "não informado"):
            return True
    return False


def _texto_fonte_facts(facts: CandidateFacts) -> str:
    """Concatenação normalizada de TODO o inventário congelado — a fonte da verdade
    contra a qual medimos invenção.

    Correção do bug de homologação 5.3.1: inclui descrições de experiência e de
    projetos. Assim, uma profissão/entidade REAL do currículo (ex.: um cargo
    citado numa descrição de projeto) não é falsamente acusada de invenção quando
    aparece no conteúdo determinístico. Isso remove falso positivo sem afrouxar a
    validação: uma palavra que a IA inventa e que não existe em NENHUM campo do
    inventário continua sendo barrada."""
    partes = [facts.resumo_oficial or ""]
    if facts.contato:
        partes += [facts.contato.get("nome", ""), facts.contato.get("local", "")]
    partes += [c.nome for c in facts.competencias] + list(facts.tecnologias)
    for e in facts.experiencias:
        partes += [e.empresa, e.cargo] + list(e.descricoes)
    for f in facts.formacao:
        partes += [f.instituicao, f.curso, f.nivel]
    for c in facts.cursos_certificacoes:
        partes += [c.nome, c.instituicao]
    for p in facts.projetos:
        partes += [p.nome, p.descricao]
    partes += list(facts.idiomas)
    return _sem_acento(" ".join(x for x in partes if x))


def _cargos_permitidos(facts: CandidateFacts) -> set:
    """Profissões honestas: as que já aparecem em QUALQUER campo do inventário."""
    texto = _texto_fonte_facts(facts)
    return {_sem_acento(p) for p in _PROFISSOES if _palavra_presente(_sem_acento(p), texto)}


def _vocabulario_permitido(facts: CandidateFacts) -> set:
    """Tokens alfanuméricos presentes no inventário (fonte da verdade)."""
    return set(re.findall(r"[a-z0-9]+", _texto_fonte_facts(facts)))


def validar_cargos_texto(texto: str, facts: CandidateFacts) -> list:
    """Cargo/profissão citado no texto que o inventário não sustenta → invenção."""
    n = _sem_acento(texto)
    permitidos = _cargos_permitidos(facts)
    viol, ja = [], set()
    for prof in _PROFISSOES:
        pn = _sem_acento(prof)
        if pn in permitidos or pn in ja:
            continue
        if _palavra_presente(pn, n):
            ja.add(pn)
            viol.append(Violacao(tipo="cargo_inventado", campo="curriculo_adaptado",
                                 esperado="cargo do inventário", encontrado=prof))
    return viol


def validar_experiencia_texto(texto: str, facts: CandidateFacts) -> list:
    """Afirmação de atuação profissional quando o candidato não tem experiência."""
    if _tem_experiencia_profissional(facts):
        return []
    n = _sem_acento(texto)
    for verbo in _VERBOS_EXPERIENCIA:
        if _palavra_presente(_sem_acento(verbo), n):
            return [Violacao(tipo="experiencia_inventada", campo="curriculo_adaptado",
                             esperado="experiência ainda em formação (sem atuação profissional)",
                             encontrado=verbo)]
    return []


def validar_entidades_texto(texto: str, facts: CandidateFacts) -> list:
    """Nome próprio de EMPRESA/CERTIFICAÇÃO introduzido por conectivo explícito e
    ausente do inventário → invenção. Conservador para não gerar falso positivo."""
    vocab = _vocabulario_permitido(facts)
    viol, ja = [], set()
    tokens = re.findall(r"[A-Za-zÀ-ÿ0-9.#+]+", texto)
    for i in range(len(tokens) - 1):
        conector = _sem_acento(tokens[i]).strip(".")
        if conector in _CTX_EMPRESA:
            tipo, campo = "empresa_inventada", "empresa"
        elif conector in _CTX_CERT:
            tipo, campo = "certificacao_inventada", "cursos_certificacoes"
        else:
            continue
        prox = tokens[i + 1]
        pn = _sem_acento(prox).strip(".")
        if not prox[:1].isupper() or len(pn) < 3 or not pn.isalnum():
            continue
        if pn in vocab or pn in ja:
            continue
        ja.add(pn)
        viol.append(Violacao(tipo=tipo, campo=campo,
                             esperado="entidade do inventário", encontrado=prox))
    return viol


# ---------------------------------------------------------------------------
# BLOQUEADOR 2 (Sprint 5.3.3): métricas e resultados inventados.
# Toda métrica (percentual, valor monetário, multiplicador, quantidade) presente
# no texto gerado precisa existir em `CandidateFacts.resultados` OU na descrição
# factual original (experiências/projetos/resumo). Caso contrário → violação dura
# `resultado_inventado`. Determinístico, sem IA.
# ---------------------------------------------------------------------------
_METRICA_RES = (
    re.compile(r'\d+(?:[.,]\d+)?\s*%'),                                   # percentual
    re.compile(r'r\$\s*\d[\d.,]*', re.IGNORECASE),                        # reais
    re.compile(r'us\$\s*\d[\d.,]*', re.IGNORECASE),                       # dólar
    re.compile(r'(?<![\w])\$\s*\d[\d.,]*'),
    re.compile(r'\b\d+(?:[.,]\d+)?\s*x\b', re.IGNORECASE),                # multiplicador
    re.compile(r'\b\d[\d.,]*\s*(?:mil|milh(?:ao|oes|ão|ões)|bilh(?:ao|oes|ão|ões)|k)\b',
               re.IGNORECASE),                                            # quantidades
)
# Palavras de resultado; um número próximo a elas também é tratado como métrica.
_RESULTADO_KW = ("aumentei", "aumento", "aumentou", "aumentar", "reduzi", "reducao",
                 "reduziu", "reduzir", "economizei", "economia", "economizou",
                 "cresci", "crescimento", "cresceu", "produtividade", "dobrei",
                 "dobrou", "tripliquei", "otimizei", "otimizacao", "ganho",
                 "faturamento", "receita", "conversao", "desempenho")


def _norm_metrica(s: str) -> str:
    return re.sub(r'\s+', '', _sem_acento(s))


def _tokens_metrica(texto: str) -> set:
    n = _sem_acento(texto)
    achados = set()
    for rgx in _METRICA_RES:
        for m in rgx.finditer(n):
            achados.add(_norm_metrica(m.group(0)))
    for m in re.finditer(r'\b\d[\d.,]*\b', n):
        janela = n[max(0, m.start() - 40):m.end() + 15]
        if any(kw in janela for kw in _RESULTADO_KW):
            achados.add(_norm_metrica(m.group(0)))
    return achados


def _fonte_metricas(facts: CandidateFacts) -> str:
    partes = [getattr(r, "texto", "") for r in facts.resultados]
    partes.append(facts.resumo_oficial or "")
    for e in facts.experiencias:
        partes += list(e.descricoes) + [e.cargo]
    for p in facts.projetos:
        partes += [p.nome, p.descricao]
    return _norm_metrica(" ".join(x for x in partes if x))


def validar_resultados_texto(texto: str, facts: CandidateFacts) -> list:
    """Toda métrica citada no texto gerado deve existir na fonte factual."""
    fonte = _fonte_metricas(facts)
    viol, vistos = [], set()
    for tok in _tokens_metrica(texto):
        if tok in vistos:
            continue
        if tok not in fonte:
            vistos.add(tok)
            viol.append(Violacao(tipo="resultado_inventado", campo="curriculo_adaptado",
                                 esperado="métrica/resultado comprovado na fonte", encontrado=tok))
    return viol


# ---------------------------------------------------------------------------
# BLOQUEADOR 1 (Sprint 8.1): conhecimento/estudo/interesse → experiência/atuação.
# ---------------------------------------------------------------------------
# Cues que, na FONTE, marcam um tema como apenas conhecimento/estudo (não atuação).
_CONHECIMENTO_CTX = ("conhecimento", "conhecimentos", "nocoes", "nocao", "estudo",
                     "estudos", "estudando", "aprendizado", "interesse", "interessado",
                     "familiaridade", "curso", "cursando", "basico", "aprender",
                     "buscando", "busco")


def validar_conhecimento_como_experiencia(texto: str, facts: CandidateFacts) -> list:
    """Barra afirmar 'experiência em/com/de <tema>' quando a FONTE trata <tema>
    apenas como conhecimento/estudo/interesse (e não como experiência)."""
    n = _sem_acento(texto)
    fonte = _texto_fonte_facts(facts)
    viol, vistos = [], set()
    for m in re.finditer(
            r"experienc\w*\s+(?:pratica\s+|profissional\s+)?(?:em|com|de|na|no)\s+"
            r"([a-z0-9][a-z0-9]{2,25})", n):
        raiz = m.group(1)
        if raiz in vistos:
            continue
        # A fonte já sustenta EXPERIÊNCIA nesse tema? (experienc... perto do termo)
        if re.search(r"experienc\w*[^.]{0,40}" + re.escape(raiz), fonte) or \
           re.search(re.escape(raiz) + r"[^.]{0,40}experienc\w*", fonte):
            continue
        # A fonte cita o tema num contexto de conhecimento/estudo?
        for mm in re.finditer(re.escape(raiz), fonte):
            jan = fonte[max(0, mm.start() - 70):mm.start() + len(raiz) + 25]
            if any(c in jan for c in _CONHECIMENTO_CTX):
                vistos.add(raiz)
                viol.append(Violacao(
                    "conhecimento_como_experiencia", "curriculo_adaptado",
                    "conhecimento/estudo declarado na fonte",
                    "experiência afirmada sobre: " + raiz))
                break
    return viol


# ---------------------------------------------------------------------------
# BLOQUEADOR 1 (Sprint 8.1): atividade/afirmação acrescentada sem evidência.
# Toda palavra de conteúdo de um bloco REESCRITO pela IA (resumo, bullets) precisa
# ter raiz presente na fonte factual. Se a IA acrescenta atividade/qualificador que
# não existe no inventário (ex.: "atendimento a solicitações", "comunicação interna
# e externa", "manipulação de dados"), a reescrita é rejeitada e usa-se o fallback
# determinístico. Comparação por prefixo (5 chars) tolera flexão/plural.
# ---------------------------------------------------------------------------
_PREFIXO = 5
# Palavras estruturais/enquadramento (conectivos + vocabulário dos fallbacks
# determinísticos) que NÃO precisam estar na fonte.
_STOPWORDS_PT = {
    "para", "como", "mais", "menos", "muito", "pouco", "sobre", "entre", "cada",
    "pelos", "pelas", "pelo", "pela", "seus", "suas", "este", "esta", "esse",
    "essa", "isso", "aquilo", "quando", "onde", "porque", "tambem", "todos",
    "todas", "outro", "outra", "outros", "outras", "mesmo", "mesma", "sendo",
    "ainda", "apenas", "sempre", "nunca", "desde", "ate", "com", "sem", "por",
    "que", "dos", "das", "uma", "uns", "umas", "nos", "nas", "num", "numa",
    "foco", "voce", "meu", "minha", "minhas", "meus", "sua", "seu",
    # framing dos resumos/mensagens determinísticos:
    "profissional", "profissionais", "experiencia", "experiencias", "pratica",
    "praticas", "competencia", "competencias", "principais", "principal",
    "perfil", "formacao", "construcao", "aprendizado", "continuo", "continua",
    "desenvolvimento", "interesse", "grande", "disposicao", "conversar",
    "contribuir", "comprovada", "comprovadas", "oportunidade", "vaga", "vagas",
    "atuar", "area", "areas", "sobretudo", "focar", "buscar", "posso", "tenho",
    "fico", "sou", "estou", "possuo", "atuando", "relevante", "relevantes",
}


def _prefixos_fonte(facts: CandidateFacts) -> set:
    pref = set()
    for t in re.findall(r"[a-z]+", _texto_fonte_facts(facts)):
        pref.add(t[:_PREFIXO] if len(t) >= _PREFIXO else t)
    return pref


def validar_grounding_texto(texto: str, facts: CandidateFacts) -> list:
    """Palavras de conteúdo (≥4 letras) do texto reescrito sem raiz na fonte →
    `atividade_sem_evidencia`. Usada só em blocos reescritos (resumo/bullets)."""
    pref = _prefixos_fonte(facts)
    viol, vistos = [], set()
    for tok in re.findall(r"[a-z]+", _sem_acento(texto)):
        if len(tok) < 4 or tok in _STOPWORDS_PT or tok in vistos:
            continue
        chave = tok[:_PREFIXO] if len(tok) >= _PREFIXO else tok
        if chave in pref:
            continue
        vistos.add(tok)
        viol.append(Violacao("atividade_sem_evidencia", "curriculo_adaptado",
                             "termo sustentado pela fonte", tok))
    return viol


def validar_claims(texto: str, facts: CandidateFacts, tech_ausentes=()) -> list:
    """Verificações de um bloco-afirmação da IA (resumo, bullets, mensagem).

    NÃO inclui o grounding por prefixo (`validar_grounding_texto`), que é aplicado
    apenas aos blocos REESCRITOS (resumo/bullets) — a mensagem de apresentação usa
    linguagem de enquadramento e é coberta pelos demais validadores."""
    return (validar_tecnologias_texto(texto, facts, tech_ausentes)
            + validar_datas_texto(texto, facts)
            + validar_niveis_texto(texto, facts)
            + validar_cargos_texto(texto, facts)
            + validar_experiencia_texto(texto, facts)
            + validar_conhecimento_como_experiencia(texto, facts)
            + validar_entidades_texto(texto, facts)
            + validar_resultados_texto(texto, facts))


def validar_claims_reescrito(texto: str, facts: CandidateFacts, tech_ausentes=()) -> list:
    """Como `validar_claims` + grounding por prefixo. Para blocos reescritos pela IA
    (resumo/bullets), onde qualquer termo fora da fonte é adição indevida."""
    return validar_claims(texto, facts, tech_ausentes) + validar_grounding_texto(texto, facts)


def validar_resumo_contra_fatos(texto: str, facts: CandidateFacts, tech_ausentes=()) -> "ValidationReport":
    """Validação determinística adicional (Sprint 5.3.1): compara o texto redigido
    (resumo/bullets/mensagem) com o `CandidateFacts` e devolve um `ValidationReport`.
    Se `ok` for False, a geração introduziu fato inexistente e deve ser descartada
    e refeita (o `resume_builder` cai para o texto-fonte determinístico)."""
    rep = ValidationReport()
    for v in validar_claims(texto, facts, tech_ausentes):
        rep.adicionar(v)
    return rep


# ---------------------------------------------------------------------------
# Validação do inventário (etapa 4)
# ---------------------------------------------------------------------------
_HEADER_LIXO = {"competencia", "competencias", "nivel oficial", "nivel", "campo",
                "informacao", "item"}


def _competencia_malformada(nome: str) -> bool:
    n = _sem_acento(nome)
    return ("|" in nome or not n or set(n) <= set("- :") or n in _HEADER_LIXO
            or bool(re.match(r'^:?-{2,}:?$', nome.strip())))


def _email_malformado(email: str) -> bool:
    return any(ch in email for ch in "|<>") or " " in email or "@" not in email


def _link_malformado(url: str) -> bool:
    return (not re.match(r'^https?://\S+$', url or "")
            or url[:2] == "//" or url[:1] in "<|")


def _fonte_tem_secao(texto: str, chave: str) -> bool:
    """True se o texto-fonte contém um cabeçalho/rótulo de dada seção."""
    for linha in (texto or "").splitlines():
        s = linha.strip()
        m = re.match(r'^#{1,6}\s+(.+)$', s)
        alvo = m.group(1) if m else (s.split(":", 1)[0] if ":" in s and len(s.split(":", 1)[0]) <= 40 else "")
        if alvo and _classificar_secao(alvo) == chave:
            return True
    return False


def validar_inventario(facts: CandidateFacts, texto: str = "") -> ValidationReport:
    """Valida o inventário (etapa 4).

    Correção 5.3: além do "inventário vazio", detecta extração determinística
    *incompleta ou malformada* (linhas de tabela viradas competência, e-mail/links
    sujos, seção presente na fonte mas vazia no inventário). Uma extração inválida
    marca o inventário como não-`ok`, o que faz o pipeline acionar o fallback
    IA-constrito (quando há Ollama) em vez de aceitar lixo como fato.
    """
    rep = ValidationReport()
    if not facts.fonte_hash:
        rep.adicionar(Violacao("inventario_invalido", "fonte_hash", "hash", "vazio"))
    if not (facts.experiencias or facts.competencias or facts.formacao):
        rep.adicionar(Violacao("inventario_vazio", "facts",
                               "ao menos experiências/competências/formação", "vazio"))
    for c in facts.competencias:
        if c.nivel not in ("basico", "intermediario", "avancado", "declarado"):
            rep.adicionar(Violacao("nivel_invalido", "competencia", "nível canônico", c.nivel))
        if _competencia_malformada(c.nome):
            rep.adicionar(Violacao("competencia_malformada", "competencia",
                                   "nome de competência", c.nome))
    email = facts.contato.get("email", "") if facts.contato else ""
    if email and _email_malformado(email):
        rep.adicionar(Violacao("email_invalido", "contato", "e-mail limpo", email))
    for u in facts.links:
        if _link_malformado(u):
            rep.adicionar(Violacao("link_invalido", "links", "URL http válida", u))
    # Seção presente na fonte, porém sem nada extraído → extração incompleta.
    if texto:
        if _fonte_tem_secao(texto, "experiencias") and not facts.experiencias:
            rep.adicionar(Violacao("experiencia_ausente_na_fonte", "experiencias",
                                   "experiências extraídas", "nenhuma"))
        if _fonte_tem_secao(texto, "formacao") and not facts.formacao:
            rep.adicionar(Violacao("formacao_ausente_na_fonte", "formacao",
                                   "formação extraída", "nenhuma"))
        if _fonte_tem_secao(texto, "projetos") and not facts.projetos:
            rep.adicionar(Violacao("projeto_ausente_na_fonte", "projetos",
                                   "projetos extraídos", "nenhum"))
    return rep


# ---------------------------------------------------------------------------
# Validação estrutural + factual do pacote montado (etapas 12 e 13)
# ---------------------------------------------------------------------------
_OBRIGATORIAS_PACOTE = ("curriculo_adaptado", "mensagem_apresentacao",
                        "perguntas_entrevista", "recomendacoes")
_MARCA_TRUNCAMENTO = ("...", "…")


def validar_estrutura_pacote(pacote: dict) -> ValidationReport:
    rep = ValidationReport()
    for secao in _OBRIGATORIAS_PACOTE:
        valor = pacote.get(secao)
        vazio = (valor is None or (isinstance(valor, str) and not valor.strip())
                 or (isinstance(valor, (list, tuple)) and len(valor) == 0))
        if vazio:
            rep.adicionar(Violacao("secao_ausente", secao, "seção não vazia", "vazio"))
    return rep


_AFIRMA_EXPERTISE = re.compile(
    r'(?:experi[eê]ncia(?:\s+[\wçãáéíóúâê-]+){0,2}\s+(?:em|com)|'
    r'especializ[ao]d[ao]\s+em|expert(?:ise)?\s+(?:em|in)|'
    r'dom[ií]nio\s+(?:de|em)|profici[eê]ncia\s+em|s[óo]lid[ao]\s+experi[eê]ncia\s+em|'
    r'atua[çc][aã]o\s+(?:estrat[eé]gica\s+)?em)\s+'
    r'([a-zç0-9][\wçãáéíóúâê\s-]{2,45})', re.IGNORECASE)
_STOP_TERMO = re.compile(r'\b(e|com|para|de forma|visando|no|na|que|como|sua|suas|onde|dos|das)\b',
                         re.IGNORECASE)


def validar_experiencia_afirmada_texto(texto, facts) -> list:
    """Sprint 11 (QA factual): afirmações de EXPERIÊNCIA/EXPERTISE/domínio em <X> onde <X> NÃO
    é sustentado pela fonte congelada = invenção. Determinístico. Alvo principal: a MENSAGEM
    (linguagem de enquadramento), capturando 'experiência relevante em análise de dados' ou
    'especializado em soluções de otimização processual' SEM barrar interesse/intenção
    (que não usam padrão de experiência/expertise em <X>)."""
    fonte = _texto_fonte_facts(facts)
    viol = []
    for m in _AFIRMA_EXPERTISE.finditer(texto or ""):
        termo = _STOP_TERMO.split(m.group(1).strip(), 1)[0].strip(" .,;:")
        if len(termo) < 3:
            continue
        if _sem_acento(termo) not in fonte:      # o domínio afirmado não existe na fonte
            viol.append(Violacao(tipo="experiencia_afirmada_sem_evidencia",
                                 campo="mensagem_apresentacao",
                                 esperado="fato sustentado pela fonte", encontrado=termo))
    return viol


_PLACEHOLDER_RE = re.compile(r"\[[^\]\n]{2,80}\]")
_OBJ_ALVO_RE = re.compile(r"(?:atuar|vaga|est[aá]gio|programa|oportunidade)\b[^.\n]{0,80}",
                          re.IGNORECASE)
_PALAVRAS_OBJ = frozenset({"atuar", "vaga", "estagio", "programa", "oportunidade", "de", "no",
                           "na", "do", "da", "em", "para", "com", "area", "tecnologia", "ti"})


def _objetivo_de_candidatura_anterior(curriculo: str, vaga: str) -> str:
    """Heurística determinística: trecho de OBJETIVO que nomeia uma organização/programa
    (nome próprio) que NÃO aparece na vaga atual → objetivo de candidatura anterior vazado.
    Genérico (sem hardcode de empresa)."""
    vn = _sem_acento(vaga or "")
    for m in _OBJ_ALVO_RE.finditer(curriculo or ""):
        trecho = m.group(0)
        for pn in re.findall(r"\b[A-ZÀ-Ý][a-zà-ÿ]{2,}", trecho):
            base = _sem_acento(pn)
            if base in _PALAVRAS_OBJ:
                continue
            if base not in vn:                      # org/programa não citado na vaga corrente
                return trecho.strip()
    return ""


def validar_qualidade_final(curriculo_texto: str, mensagem: str, perguntas, facts,
                            req_tecnologias=(), vaga_texto: str = "") -> list:
    """Sprint 11 (QA C): GATE determinístico de qualidade FINAL. Detecta o que NUNCA pode
    chegar como 'pronto' — placeholders `[...]` não resolvidos, afirmações sem lastro, objetivo
    de candidatura anterior incompatível, perguntas sem vínculo com a vaga. Devolve lista de
    Violacao; se não-vazia, o pacote é RASCUNHO INCOMPLETO / requer revisão (nunca pronto)."""
    issues = []
    for txt, campo in ((curriculo_texto, "curriculo_adaptado"), (mensagem, "mensagem_apresentacao")):
        for m in _PLACEHOLDER_RE.finditer(txt or ""):
            issues.append(Violacao("placeholder_nao_resolvido", campo,
                                   "sem placeholders", m.group(0)))
    for v in validar_experiencia_afirmada_texto(
            (curriculo_texto or "") + " " + (mensagem or ""), facts):
        issues.append(Violacao("afirmacao_sem_evidencia", v.campo,
                               "fato sustentado pela fonte", v.encontrado))
    obj = _objetivo_de_candidatura_anterior(curriculo_texto or "", vaga_texto or "")
    if obj:
        issues.append(Violacao("objetivo_de_candidatura_anterior", "curriculo_adaptado",
                               "objetivo compatível com a vaga atual", obj))
    reqset = {_sem_acento(t) for t in (req_tecnologias or [])}
    for p in (perguntas or []):
        techs_p = {_sem_acento(t) for t in detectar_tecnologias(p)}
        if techs_p and not (techs_p & reqset):      # pergunta cita tech fora da vaga
            issues.append(Violacao("pergunta_sem_vinculo_com_vaga", "perguntas_entrevista",
                                   "pergunta ligada a requisito/evidência", p[:80]))
    return issues


def validar_pacote(resume, mensagem: str, perguntas, recomendacoes,
                   facts: CandidateFacts, tech_ausentes=()) -> ValidationReport:
    """Validação factual + estrutural final. `resume` é um AdaptedResume."""
    rep = ValidationReport()

    # -- factual: experiências preservadas ------------------------------
    ids_facts = {e.id for e in facts.experiencias}
    ids_resume = {e.id for e in resume.experiencias}
    justificadas = {o.get("id") for o in resume.secoes_omitidas if isinstance(o, dict)}
    for eid in ids_facts - ids_resume:
        if eid not in justificadas:
            rep.adicionar(Violacao("experiencia_omitida", "experiencias",
                                   f"experiência {eid} presente", "ausente sem justificativa"))

    # -- formação preservada --------------------------------------------
    if {f.id for f in facts.formacao} - {f.id for f in resume.formacao}:
        rep.adicionar(Violacao("formacao_alterada", "formacao",
                               "toda a formação preservada", "formação omitida"))

    # -- certificações e projetos ---------------------------------------
    if {c.id for c in facts.cursos_certificacoes} - {c.id for c in resume.cursos_certificacoes}:
        rep.adicionar(Violacao("certificacao_omitida", "cursos_certificacoes",
                               "todas as certificações", "certificação omitida"))
    if {p.id for p in facts.projetos} - {p.id for p in resume.projetos}:
        rep.adicionar(Violacao("projeto_omitido", "projetos",
                               "todos os projetos", "projeto omitido"))

    # -- links preservados (auto-correção na montagem → aviso) ----------
    faltando_links = [u for u in facts.links if u not in set(resume.links)]
    if faltando_links:
        rep.adicionar(Violacao("link_removido", "links", "todos os links da fonte",
                               ", ".join(faltando_links), severidade="baixa"))
        rep.aviso("Links reanexados a partir do inventário: " + ", ".join(faltando_links))

    # -- competências e níveis preservados (Bloqueador 1) ---------------
    # A competência oficial (com nível) não pode sumir nem ter o nível alterado no
    # currículo adaptado exibido ao usuário.
    nivel_fonte = {_sem_acento(c.nome): c.nivel for c in facts.competencias}
    nivel_resume = {_sem_acento(c.nome): c.nivel for c in getattr(resume, "competencias", [])}
    # Bug 1 (8.1.1): o TEXTO ORIGINAL do nível também precisa ser preservado.
    orig_fonte = {_sem_acento(c.nome): (getattr(c, "nivel_original", "") or "")
                  for c in facts.competencias}
    orig_resume = {_sem_acento(c.nome): (getattr(c, "nivel_original", "") or "")
                   for c in getattr(resume, "competencias", [])}
    for nome_norm, nivel in nivel_fonte.items():
        if nome_norm not in nivel_resume:
            rep.adicionar(Violacao("competencia_omitida", "competencias",
                                   "competência da fonte preservada", nome_norm))
            continue
        if nivel_resume[nome_norm] != nivel:
            rep.adicionar(Violacao("nivel_omitido_ou_alterado", "competencias",
                                   f"nível '{nivel}' preservado",
                                   f"'{nivel_resume[nome_norm]}' em {nome_norm}"))
        # Um nível explícito da fonte não pode desaparecer da saída adaptada.
        if orig_fonte.get(nome_norm) and not orig_resume.get(nome_norm):
            rep.adicionar(Violacao("nivel_omitido_ou_alterado", "competencias",
                                   f"nível original '{orig_fonte[nome_norm]}' preservado",
                                   f"nível original ausente em {nome_norm}"))

    # -- factual em texto redigido (resumo, bullets, mensagem) ----------
    texto_resume = " ".join([resume.resumo_profissional]
                            + [d for e in resume.experiencias for d in e.descricoes])
    claim = texto_resume + " " + (mensagem or "")
    for v in validar_claims(claim, facts, tech_ausentes):
        rep.adicionar(v)
    # Grounding (Bloqueador 1): só sobre o conteúdo REESCRITO/exibido do currículo
    # (resumo + bullets), NÃO sobre a mensagem (que usa linguagem de enquadramento).
    for v in validar_grounding_texto(texto_resume, facts):
        rep.adicionar(v)
    # Sprint 11 (QA factual): experiência/expertise/domínio afirmados na MENSAGEM sem lastro na
    # fonte viram AVISO (lacuna/recomendação) — não bloqueiam enquadramento legítimo, mas
    # sinalizam ao revisor humano. O Jarvis pode destacar fatos, não inventar experiência.
    for v in validar_experiencia_afirmada_texto(mensagem or "", facts):
        rep.aviso("Afirmação sem evidência na carta (revisar/remover): experiência/expertise em "
                  "'%s' não consta na fonte." % v.encontrado)

    # -- truncamento -----------------------------------------------------
    if isinstance(resume.resumo_profissional, str) and resume.resumo_profissional.rstrip().endswith(("…",)):
        rep.adicionar(Violacao("truncado", "resumo_profissional", "texto completo", "terminou com reticências"))

    # -- estrutura -------------------------------------------------------
    rep.estender(validar_estrutura_pacote({
        "curriculo_adaptado": resume.resumo_profissional or (resume.experiencias and "x"),
        "mensagem_apresentacao": mensagem,
        "perguntas_entrevista": list(perguntas or []),
        "recomendacoes": list(recomendacoes or []),
    }))
    return rep
