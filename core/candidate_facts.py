"""Inventário factual imutável do candidato (Sprint 5.3, Fase A).

Princípio central da Sprint 5.3: o Jarvis é responsável pelos FATOS; a IA só
redige. Este módulo extrai e **congela** um inventário factual (`CandidateFacts`)
a partir do currículo. Depois de congelado, nenhum modelo pode alterá-lo — a
imutabilidade é estrutural (dataclasses `frozen`, tuplas e `MappingProxyType`).

Extração é **determinística** (parse de Markdown/rótulos), preferencial, e cobre:
- Markdown com bullets/rótulos (`## Experiência` + listas / `Rótulo: valor`);
- **tabelas Markdown** (`| Campo | Informação |`) usadas pelo RESUME_MASTER.md real;
- **subseções `###`** dentro de uma seção principal (não encerram a seção).
A extração IA-constrita só entra como fallback para textos sem estrutura clara
(PDF/DOCX ruins) e, mesmo assim, cada campo é verificado contra a fonte.

Somente biblioteca padrão. Sem dependências externas.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from types import MappingProxyType

# ---------------------------------------------------------------------------
# Tecnologias canônicas (whitelist compartilhada). Fonte única de verdade para
# detectar "tecnologia inventada" em texto gerado pela IA.
# ---------------------------------------------------------------------------
_TECH_CANON = {
    "power bi": "power bi", "powerbi": "power bi", "python": "python",
    "sql": "sql", "mysql": "mysql", "postgresql": "postgresql", "postgres": "postgresql",
    "sqlite": "sqlite", "mongodb": "mongodb", "java": "java", "javascript": "javascript",
    "typescript": "typescript", "react": "react", "next.js": "next.js", "nextjs": "next.js",
    "node": "node", "node.js": "node", "nodejs": "node", "express": "express",
    "django": "django", "flask": "flask", "fastapi": "fastapi", "bootstrap": "bootstrap",
    "docker": "docker", "kubernetes": "kubernetes", "aws": "aws", "azure": "azure",
    "gcp": "gcp", "excel": "excel", "pandas": "pandas", "numpy": "numpy",
    "spark": "spark", "tableau": "tableau", "looker": "looker", "etl": "etl",
    "machine learning": "machine learning", "data science": "data science",
    "scrum": "scrum", "git": "git", "github": "github", "gitlab": "gitlab",
    "html": "html", "css": "css", "php": "php", "laravel": "laravel", "c#": "c#",
    "c++": "c++", "go": "go", "rust": "rust", "kotlin": "kotlin", "swift": "swift",
    "linux": "linux", "rest": "rest", "graphql": "graphql", "redis": "redis",
    "power query": "power query", "dax": "dax", "vba": "vba",
    # Sistemas operacionais universais (completude da whitelist; simétrico ao 'linux').
    "windows": "windows", "macos": "macos", "mac os": "macos", "macos x": "macos",
    "mac os x": "macos", "osx": "macos",
}
# Termos multi-palavra primeiro (match mais específico).
_TECH_TERMOS = sorted(_TECH_CANON.keys(), key=len, reverse=True)

# Níveis canônicos e sinônimos.
_NIVEL_SINONIMOS = {
    "basico": "basico", "básico": "basico", "iniciante": "basico", "fundamental": "basico",
    "intermediario": "intermediario", "intermediário": "intermediario", "medio": "intermediario",
    "médio": "intermediario", "pleno": "intermediario",
    "avancado": "avancado", "avançado": "avancado", "expert": "avancado",
    "especialista": "avancado", "senior": "avancado", "sênior": "avancado",
    "proficiente": "avancado",
}
NIVEIS_CANONICOS = ("basico", "intermediario", "avancado", "declarado")
# Ordem para comparar elevação de nível.
_NIVEL_ORDEM = {"basico": 1, "intermediario": 2, "avancado": 3, "declarado": 0}

_URL_RE = re.compile(r'https?://[^\s)\]}>"\']+', re.IGNORECASE)
# Ano (2000-2099) ou mês/ano (01/2021, jan/2021).
_ANO_RE = re.compile(r'\b(19|20)\d{2}\b')
_MESANO_RE = re.compile(r'\b(0[1-9]|1[0-2])[/-](19|20)\d{2}\b')

# Palavras que sinalizam elevação indevida de nível em prosa.
_ELEVACAO_PALAVRAS = ("avancado", "avançado", "especialista", "expert", "senior",
                      "sênior", "dominio total", "domínio total", "proficiencia avancada",
                      "profundo conhecimento", "amplo dominio", "amplo domínio")

# Rótulos de seção reconhecidos (normalizados sem acento).
_SECOES = {
    "contato": ("contato", "contatos", "dados pessoais", "informacoes pessoais", "informacoes de contato"),
    "resumo": ("resumo", "perfil", "objetivo", "sobre", "resumo profissional", "perfil profissional", "objetivo profissional"),
    "experiencias": ("experiencia", "experiencias", "experiencia profissional", "experiencias profissionais",
                     "historico profissional", "atuacao profissional", "vivencia profissional"),
    "formacao": ("formacao", "formacao academica", "educacao", "escolaridade", "formacao e educacao"),
    "competencias": ("competencia", "competencias", "habilidades", "skills", "competencias tecnicas",
                     "conhecimentos", "aptidoes"),
    "tecnologias": ("tecnologia", "tecnologias", "stack", "ferramentas", "stack tecnologica"),
    "projetos": ("projeto", "projetos", "portfolio", "projetos pessoais",
                 "projetos academicos", "projeto academico", "projetos academico",
                 "projetos e trabalhos"),
    "cursos": ("curso", "cursos", "certificacao", "certificacoes", "certificados", "cursos e certificacoes"),
    "idiomas": ("idioma", "idiomas", "languages", "linguas"),
    "links": ("links", "redes", "redes sociais", "links uteis"),
}
# Rótulos de contato inline (linha "GitHub: url", "Email: x").
_ROTULO_LINK = ("github", "linkedin", "portfolio", "site", "website", "gitlab", "behance")
_ROTULO_EMAIL = ("email", "e-mail")
_ROTULO_TEL = ("telefone", "fone", "celular", "whatsapp", "tel")
_ROTULO_NOME = ("nome",)
_ROTULO_LOCAL = ("local", "localizacao", "cidade", "endereco", "residencia", "pais", "cidade ou regiao", "regiao")

# Rótulos de campo que introduzem descrições/atividades (bullets a coletar).
_LABEL_DESC = ("atividade", "competenc", "conteudo", "descri", "responsabilidade", "resultado")
# Rótulos meta (regras de uso) cujas bullets NÃO são fatos do candidato.
_LABEL_META = ("regra", "uso em curriculo", "observ", "checklist", "preferencia")


def _sem_acento(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (texto or "").lower().strip())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def normalizar_nivel(bruto: str) -> str:
    """Mapeia um nível textual para a forma canônica; 'declarado' se ausente."""
    n = _sem_acento(bruto)
    for chave, canon in _NIVEL_SINONIMOS.items():
        if _sem_acento(chave) in n:
            return canon
    return "declarado"


def nivel_ordem(nivel: str) -> int:
    return _NIVEL_ORDEM.get(nivel, 0)


def normalizar_tech(bruto: str) -> str:
    return _TECH_CANON.get(_sem_acento(bruto).strip(), _sem_acento(bruto).strip())


def detectar_tecnologias(texto: str) -> list:
    """Retorna as tecnologias canônicas (da whitelist) encontradas no texto."""
    n = _sem_acento(texto)
    achados, usados = [], set()
    for termo in _TECH_TERMOS:
        # Fronteira simples para termos alfabéticos; símbolos (c#, c++) usam busca direta.
        if termo.isalpha():
            padrao = r'(?<![a-z0-9])' + re.escape(termo) + r'(?![a-z0-9])'
            existe = re.search(padrao, n) is not None
        else:
            existe = termo in n
        if existe:
            canon = _TECH_CANON[termo]
            if canon not in usados:
                usados.add(canon)
                achados.append(canon)
    return achados


def extrair_datas(texto: str) -> list:
    """Coleta tokens de data (ano e mês/ano) do texto, na forma canônica."""
    datas = []
    for m in _MESANO_RE.finditer(texto or ""):
        tok = m.group(0).replace("-", "/")
        mm, aa = tok.split("/")
        canon = f"{aa}-{mm}"
        if canon not in datas:
            datas.append(canon)
    for m in _ANO_RE.finditer(texto or ""):
        ano = m.group(0)
        if ano not in datas:
            datas.append(ano)
    return datas


# ---------------------------------------------------------------------------
# Subtipos imutáveis
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Competencia:
    id: str
    nome: str
    nivel: str          # basico|intermediario|avancado|declarado (imutável)
    evidencia_id: str = ""
    fonte: str = "curriculo"
    # Hotfix 8.1.1 (Bug 1): texto EXATO do nível como estava na fonte, quando houver
    # (ex.: "Conhecimento inicial", "Uso frequente"). Aditivo; "" quando não há nível
    # explícito. A apresentação prioriza este texto; nunca é inferido/convertido.
    nivel_original: str = ""


@dataclass(frozen=True)
class Experiencia:
    id: str
    empresa: str
    cargo: str
    inicio: str = ""
    fim: str = ""
    descricoes: tuple = ()
    evidencia: str = ""


@dataclass(frozen=True)
class Formacao:
    id: str
    instituicao: str
    curso: str
    nivel: str = ""
    inicio: str = ""
    fim: str = ""


@dataclass(frozen=True)
class Projeto:
    id: str
    nome: str
    descricao: str = ""
    links: tuple = ()


@dataclass(frozen=True)
class Curso:
    id: str
    nome: str
    instituicao: str = ""


@dataclass(frozen=True)
class Resultado:
    texto: str
    evidencia: str = ""


@dataclass(frozen=True)
class CandidateFacts:
    """Inventário factual congelado. Todos os campos-fato são imutáveis."""
    contato: MappingProxyType
    links: tuple
    resumo_oficial: str
    experiencias: tuple
    formacao: tuple
    cursos_certificacoes: tuple
    projetos: tuple
    competencias: tuple
    tecnologias: tuple
    datas: tuple
    resultados: tuple
    idiomas: tuple
    fonte_hash: str

    # -- consultas de conveniência (não alteram nada) --------------------
    def nivel_de(self, competencia_nome: str) -> str:
        alvo = _sem_acento(competencia_nome)
        for c in self.competencias:
            if _sem_acento(c.nome) == alvo:
                return c.nivel
        return ""

    def tem_tecnologia(self, tech: str) -> bool:
        return normalizar_tech(tech) in self.tecnologias

    def to_dict(self) -> dict:
        return {
            "contato": dict(self.contato),
            "links": list(self.links),
            "resumo_oficial": self.resumo_oficial,
            "experiencias": [vars(e) | {"descricoes": list(e.descricoes)} for e in self.experiencias],
            "formacao": [vars(f) for f in self.formacao],
            "cursos_certificacoes": [vars(c) for c in self.cursos_certificacoes],
            "projetos": [vars(p) | {"links": list(p.links)} for p in self.projetos],
            "competencias": [vars(c) for c in self.competencias],
            "tecnologias": list(self.tecnologias),
            "datas": list(self.datas),
            "resultados": [vars(r) for r in self.resultados],
            "idiomas": list(self.idiomas),
            "fonte_hash": self.fonte_hash,
        }


# ---------------------------------------------------------------------------
# Helpers de tabela Markdown (| a | b |)
# ---------------------------------------------------------------------------
_SEP_RE = re.compile(r'^\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$')
_SUBSEC_RE = re.compile(r'^#{3,}\s+(.+)$')


def _eh_linha_tabela(linha: str) -> bool:
    s = linha.strip()
    return s.startswith("|") and s.count("|") >= 2


def _linha_separadora(linha: str) -> bool:
    return bool(_SEP_RE.match(linha.strip()))


def _celulas_tabela(linha: str) -> list:
    s = linha.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _limpar_valor(v: str) -> str:
    v = (v or "").strip().strip("|").strip()
    v = re.sub(r'^<(.*)>$', r'\1', v).strip()   # <url> / <email> -> url / email
    v = v.strip("`").strip()
    return v


def _tem_estrutura_rica(bloco: list) -> bool:
    """True se o bloco usa tabelas ou subseções ### (formato do currículo real)."""
    return any(_eh_linha_tabela(l) or _SUBSEC_RE.match(l.strip()) for l in bloco)


def _entradas_por_subsecao(bloco: list) -> list:
    """Divide um bloco de seção em entradas por subseção ###. Conteúdo antes da
    primeira ### vira uma entrada de título vazio."""
    entradas, titulo, buf, aberto = [], "", [], False
    for ln in bloco:
        m = _SUBSEC_RE.match(ln.strip())
        if m:
            if aberto:
                entradas.append((titulo, buf))
            titulo, buf, aberto = m.group(1).strip(), [], True
        else:
            if not ln.strip() and not aberto:
                continue
            buf.append(ln)
            aberto = True
    if aberto:
        entradas.append((titulo, buf))
    return entradas


def _kv_e_descricoes(linhas: list, coletar_desc: bool = True):
    """Separa uma entrada em campos (linhas de tabela `| chave | valor |`) e
    descrições (bullets sob um rótulo de atividades, ignorando grupos meta)."""
    campos, descr, coletando = {}, [], coletar_desc
    for ln in linhas:
        s = ln.strip()
        if not s or _SUBSEC_RE.match(s) or _linha_separadora(s):
            continue
        if _eh_linha_tabela(s):
            cells = _celulas_tabela(s)
            if len(cells) >= 2:
                k = _sem_acento(cells[0])
                v = _limpar_valor(cells[1])
                if k in ("campo", "informacao", "item") or not k:
                    continue                      # cabeçalho de tabela
                if v and k not in campos:
                    campos[k] = v
            continue
        # linha fora de tabela: rótulo (termina em ':') ou bullet/parágrafo
        nline = _sem_acento(s)
        if s.endswith(":"):
            if any(t in nline for t in _LABEL_META):
                coletando = False
            elif any(t in nline for t in _LABEL_DESC):
                coletando = True
            continue
        if coletar_desc and coletando:
            s2 = re.sub(r'^[\-\*••]\s*', "", s).strip(" .·")
            if s2:
                descr.append(s2)
    return campos, descr


def _data_ini_fim(*textos: str):
    ds = extrair_datas(" ".join(t for t in textos if t))
    return (ds[0] if ds else ""), (ds[1] if len(ds) > 1 else "")


# ---------------------------------------------------------------------------
# Extração determinística (Markdown / rótulos / listas / tabelas)
# ---------------------------------------------------------------------------
def _classificar_secao(rotulo: str):
    n = _sem_acento(rotulo).strip(" :#*-").strip()
    for chave, termos in _SECOES.items():
        if n in termos:
            return chave
    return None


def _itens_de_bloco(linhas: list) -> list:
    """Separa linhas em itens: bullets viram itens; parágrafos soltos também."""
    itens = []
    for ln in linhas:
        s = ln.strip()
        if not s:
            continue
        s = re.sub(r'^[\-\*••]\s*', "", s)   # remove marcador de lista
        itens.append(s.strip())
    return itens


_ROTULOS_CONTATO = _ROTULO_LINK + _ROTULO_EMAIL + _ROTULO_TEL + _ROTULO_NOME + _ROTULO_LOCAL


def _eh_rotulo_contato(linha: str):
    """Se a linha é 'RótuloDeContato: valor', devolve o rótulo normalizado."""
    s = re.sub(r'^[\-\*••]\s*', "", linha.strip())
    if ":" not in s or _eh_linha_tabela(s):
        return None
    rot, _, _ = s.partition(":")
    if len(rot) > 30:
        return None
    nrot = _sem_acento(rot)
    if any(k == nrot or k in nrot.split() for k in _ROTULOS_CONTATO):
        return nrot
    return None


def _blocos_por_secao(texto: str) -> dict:
    """Agrupa as linhas por seção. Regras:
    - cabeçalho reconhecido (qualquer nível) troca a seção corrente;
    - cabeçalho `#`/`##` NÃO reconhecido encerra a seção corrente;
    - subseção `###`+ NÃO reconhecida NÃO encerra a seção — é preservada como
      marcador de entrada dentro da seção corrente (correção do bug 5.3)."""
    blocos = {}
    atual = None
    for linha in (texto or "").splitlines():
        bruta = linha.strip()
        m = re.match(r'^(#{1,6})\s+(.+)$', bruta)
        if m:
            profundidade, titulo = len(m.group(1)), m.group(2)
            chave = _classificar_secao(titulo)
            if chave is not None:
                atual = chave
                blocos.setdefault(atual, [])
            elif profundidade <= 2:
                atual = None                      # seção principal desconhecida encerra
            else:
                if atual is not None:             # subseção ### mantém a seção
                    blocos[atual].append(linha)
            continue
        # Rótulo de seção na mesma linha ("Rótulo: valor").
        if ":" in bruta and not _eh_linha_tabela(bruta):
            rotulo, _, resto = bruta.partition(":")
            if len(rotulo) <= 40:
                chave = _classificar_secao(rotulo)
                if chave is not None:
                    atual = chave
                    blocos.setdefault(atual, [])
                    if resto.strip():
                        blocos[atual].append(resto.strip())
                    continue
        # Linha curta em CAIXA ALTA como cabeçalho.
        if bruta.isupper() and 0 < len(bruta) <= 40 and _classificar_secao(bruta):
            atual = _classificar_secao(bruta)
            blocos.setdefault(atual, [])
            continue
        # Linha de contato/link avulsa: vai para 'contato' sem poluir a seção atual.
        if _eh_rotulo_contato(linha):
            blocos.setdefault("contato", []).append(linha)
            if atual not in ("contato", "experiencias", "formacao", "projetos", "cursos"):
                atual = None
            continue
        if atual is not None:
            blocos[atual].append(linha)
    return blocos


# -- contato -----------------------------------------------------------------
def _map_contato(contato: dict, nk: str, val: str) -> None:
    val = _limpar_valor(val)
    if not val:
        return
    if any(k in nk for k in _ROTULO_NOME) and "nome" not in contato:
        contato["nome"] = val
    elif any(k in nk for k in _ROTULO_EMAIL):
        contato["email"] = val
    elif any(k in nk for k in _ROTULO_TEL):
        contato.setdefault("telefone", val)
    elif any(k in nk for k in _ROTULO_LOCAL):
        contato.setdefault("local", val)


def _parse_contato(bloco: list) -> dict:
    contato = {}
    for ln in bloco:
        s = ln.strip()
        if not s or _linha_separadora(s):
            continue
        if _eh_linha_tabela(s):
            cells = _celulas_tabela(s)
            if len(cells) >= 2 and _sem_acento(cells[0]) not in ("campo", "item"):
                _map_contato(contato, _sem_acento(cells[0]), cells[1])
            continue
        s2 = re.sub(r'^[\-\*••]\s*', "", s)
        if ":" in s2:
            rot, _, val = s2.partition(":")
            _map_contato(contato, _sem_acento(rot), val)
        elif "@" in s2 and "email" not in contato:
            contato["email"] = _limpar_valor(s2)
    return contato


# -- competências ------------------------------------------------------------
def _add_competencia(comps: list, usados: set, nome: str, nivel: str,
                     nivel_original: str = "") -> None:
    nome = (nome or "").strip(" .·-–|:")
    chave = _sem_acento(nome)
    if not nome or chave in usados or len(nome) > 60:
        return
    if "|" in nome or set(chave) <= set("- :"):       # descarta lixo de tabela
        return
    if chave in ("competencia", "competencias", "nivel oficial", "nivel", "campo", "informacao"):
        return
    usados.add(chave)
    comps.append(Competencia(id=f"comp{len(comps) + 1}", nome=nome, nivel=nivel,
                             evidencia_id=f"ev-comp{len(comps) + 1}",
                             nivel_original=(nivel_original or "").strip()))


def _competencia_de_texto(comps: list, usados: set, p: str) -> None:
    # nível entre parênteses "Nome (nível)" ou após traço com espaços "Nome - nível".
    # Preserva o TEXTO ORIGINAL do nível (mesmo não-canônico, ex.: "Conhecimento
    # inicial") — Bug 1 do hotfix 8.1.1.
    m = re.match(r'^(.+?)\s*\(\s*(.+?)\s*\)\s*$', p) or re.match(r'^(.+?)\s+[\-–]\s+(.+?)\s*$', p)
    if m:
        nome_c, nivel_txt = m.group(1).strip(), m.group(2).strip()
        _add_competencia(comps, usados, nome_c, normalizar_nivel(nivel_txt), nivel_txt)
    else:
        _add_competencia(comps, usados, p, "declarado")


def _parse_competencias(bloco: list) -> list:
    comps, usados = [], set()
    for ln in bloco:
        s = ln.strip()
        if not s or _linha_separadora(s):
            continue
        if _eh_linha_tabela(s):
            cells = _celulas_tabela(s)
            if len(cells) >= 2:
                # preserva o texto original do nível da célula (Bug 1)
                _add_competencia(comps, usados, cells[0],
                                 normalizar_nivel(cells[1]), cells[1].strip())
            elif len(cells) == 1:
                _competencia_de_texto(comps, usados, cells[0])
            continue
        # formato antigo: "Python (avançado), SQL (intermediário), ..."
        limpa = re.sub(r'^[\-\*••]\s*', "", s)
        for parte in re.split(r'[,;/]', limpa):
            if parte.strip():
                _competencia_de_texto(comps, usados, parte.strip())
    return comps


# -- experiências ------------------------------------------------------------
_EXP_SEP = (" — ", " – ", " - ", " @ ", " | ", " na ")


def _parece_cabecalho_exp(s: str) -> bool:
    if extrair_datas(s):
        return True
    return any(sep in s for sep in _EXP_SEP)


def _empresa_cargo(linha: str):
    base = re.sub(r'\(?\b(19|20)\d{2}\b.*$', "", linha).strip(" -–—|")
    for sep in (" — ", " – ", " - ", " @ ", " | ", ", "):
        if sep in base:
            a, b = base.split(sep, 1)
            return a.strip(), b.strip()
    if " na " in base:
        cargo, emp = base.split(" na ", 1)
        return emp.strip(), cargo.strip()
    return "não informado", base.strip() or "não informado"


def _parse_experiencias_bullets(bloco: list) -> list:
    exps = []
    atual = None
    for ln in bloco:
        raw = ln.rstrip()
        s = raw.strip()
        if not s:
            continue
        indentado = (len(raw) - len(raw.lstrip())) >= 2
        s_limpa = re.sub(r'^[\-\*••]\s*', "", s).strip()
        eh_descricao = indentado or not _parece_cabecalho_exp(s_limpa)
        if eh_descricao and atual is not None:
            atual["descricoes"].append(s_limpa)
            continue
        if eh_descricao and atual is None:
            atual = {"empresa": "não informado", "cargo": "não informado",
                     "inicio": "", "fim": "", "descricoes": [s_limpa]}
            exps.append(atual)
            continue
        empresa, cargo = _empresa_cargo(s_limpa)
        datas = extrair_datas(s_limpa)
        atual = {"empresa": empresa, "cargo": cargo,
                 "inicio": datas[0] if datas else "", "fim": datas[1] if len(datas) > 1 else "",
                 "descricoes": []}
        exps.append(atual)
    out = []
    for i, e in enumerate(exps):
        out.append(Experiencia(id=f"exp{i + 1}", empresa=e["empresa"], cargo=e["cargo"],
                               inicio=e["inicio"], fim=e["fim"],
                               descricoes=tuple(e["descricoes"]), evidencia=f"ev-exp{i + 1}"))
    return out


def _parse_experiencias_tabela(bloco: list) -> list:
    exps = []
    for titulo, linhas in _entradas_por_subsecao(bloco):
        campos, descr = _kv_e_descricoes(linhas, coletar_desc=True)
        empresa = campos.get("empresa", "")
        cargo = campos.get("cargo", "")
        inicio, fim = _data_ini_fim(campos.get("inicio", ""), campos.get("periodo", ""))
        if campos.get("fim") or campos.get("termino") or campos.get("saida"):
            _, f2 = _data_ini_fim(campos.get("fim", ""), campos.get("termino", ""), campos.get("saida", ""))
            fim = f2 or fim
        if not (empresa or cargo):
            empresa, cargo = _empresa_cargo(titulo) if titulo else ("", "")
        if not (empresa or cargo or descr):
            continue
        exps.append(Experiencia(
            id=f"exp{len(exps) + 1}", empresa=empresa or "não informado",
            cargo=cargo or "não informado", inicio=inicio, fim=fim,
            descricoes=tuple(descr), evidencia=f"ev-exp{len(exps) + 1}"))
    return exps


def _parse_experiencias(bloco: list) -> list:
    if _tem_estrutura_rica(bloco):
        return _parse_experiencias_tabela(bloco)
    return _parse_experiencias_bullets(bloco)


# -- formação ----------------------------------------------------------------
# Palavras que iniciam um CURSO (para desambiguar "instituição - curso" de "curso -
# instituição") e rótulos de período (linhas só-de-data não são uma nova formação).
_CURSO_INI = frozenset((
    "graduacao", "graduando", "bacharel", "bacharelado", "licenciatura", "tecnologo",
    "tecnologia", "tecnico", "curso", "pos", "pos-graduacao", "mba", "mestrado",
    "doutorado", "especializacao", "ensino", "superior", "formacao"))
_DATA_LABEL_RE = re.compile(
    r"(?i)\b(in[ií]cio|fim|per[ií]odo|conclus\w*|previs\w*|status|data)\b\s*[:|\-]?")


def _eh_curso_txt(txt: str) -> bool:
    palavras = _sem_acento((txt or "").strip().lower()).split()
    return bool(palavras) and palavras[0] in _CURSO_INI


def _parse_formacao_bullets(bloco: list) -> list:
    from dataclasses import replace
    out = []
    for ln in _itens_de_bloco(bloco):
        datas = extrair_datas(ln)
        base = re.sub(r'\(?\b(19|20)\d{2}\b.*$', "", ln).strip(" -–—|")
        # Linha SÓ de período ("Início: 2020 | Fim: 2023"): NÃO é uma nova formação —
        # anexa as datas à formação anterior (corrige a entrada bogus 'curso=Início:').
        conteudo = _DATA_LABEL_RE.sub("", base).strip(" -–—|:")
        if len(re.sub(r"[^A-Za-zÀ-ÿ]", "", conteudo)) < 3:
            if out and datas:
                ult = out[-1]
                out[-1] = replace(ult, inicio=ult.inicio or datas[0],
                                  fim=ult.fim or (datas[1] if len(datas) > 1 else ult.fim))
            continue
        inst, curso = "não informado", base
        for sep in (" — ", " – ", " - ", " @ ", " | ", ", "):
            if sep in base:
                curso, inst = base.split(sep, 1)
                curso, inst = curso.strip(), inst.strip()
                break
        # "Instituição - Curso" (2º campo parece curso e 1º não) → desfaz a inversão.
        if _eh_curso_txt(inst) and not _eh_curso_txt(curso):
            curso, inst = inst, curso
        out.append(Formacao(id=f"form{len(out) + 1}", instituicao=inst, curso=curso,
                            inicio=datas[0] if datas else "",
                            fim=datas[1] if len(datas) > 1 else ""))
    return out


def _parse_formacao_tabela(bloco: list) -> list:
    out = []
    for titulo, linhas in _entradas_por_subsecao(bloco):
        campos, _ = _kv_e_descricoes(linhas, coletar_desc=False)
        inst = titulo.strip() or campos.get("instituicao", "") or "não informado"
        curso = campos.get("curso", "") or campos.get("formacao", "")
        nivel = campos.get("nivel", "")
        inicio, fim = _data_ini_fim(campos.get("periodo", ""), campos.get("inicio", ""),
                                    campos.get("conclusao", ""), campos.get("conclusao prevista", ""),
                                    campos.get("status", ""))
        if not (curso or (inst and inst != "não informado")):
            continue
        out.append(Formacao(id=f"form{len(out) + 1}", instituicao=inst,
                            curso=curso or "não informado", nivel=nivel, inicio=inicio, fim=fim))
    return out


def _parse_formacao(bloco: list) -> list:
    if _tem_estrutura_rica(bloco):
        return _parse_formacao_tabela(bloco)
    return _parse_formacao_bullets(bloco)


# -- projetos ----------------------------------------------------------------
def _parse_projetos_bullets(bloco: list) -> list:
    out = []
    for ln in _itens_de_bloco(bloco):
        links = tuple(_URL_RE.findall(ln))
        nome = _URL_RE.sub("", ln).strip(" -–—:|")
        if not nome and links:
            nome = "projeto"
        if nome:
            out.append(Projeto(id=f"proj{len(out) + 1}", nome=nome[:120], links=links))
    return out


def _parse_projetos_tabela(bloco: list) -> list:
    out = []
    for titulo, linhas in _entradas_por_subsecao(bloco):
        campos, descr = _kv_e_descricoes(linhas, coletar_desc=False)
        nome = titulo.strip() or campos.get("nome", "") or "projeto"
        partes = [campos[k] for k in ("descricao", "objetivo", "tecnologias", "status", "tipo")
                  if campos.get(k)]
        descricao = " — ".join(partes)
        links = []
        for v in list(campos.values()) + [nome]:
            for u in _URL_RE.findall(v or ""):
                if u not in links:
                    links.append(u)
        out.append(Projeto(id=f"proj{len(out) + 1}", nome=nome[:120],
                           descricao=descricao[:400], links=tuple(links)))
    return out


def _parse_projetos(bloco: list) -> list:
    if _tem_estrutura_rica(bloco):
        return _parse_projetos_tabela(bloco)
    return _parse_projetos_bullets(bloco)


# -- cursos / certificações --------------------------------------------------
def _parse_cursos_bullets(bloco: list) -> list:
    out = []
    for ln in _itens_de_bloco(bloco):
        for sep in (" — ", " – ", " - ", " @ ", " | "):
            if sep in ln:
                nome, inst = ln.split(sep, 1)
                out.append(Curso(id=f"cert{len(out) + 1}", nome=nome.strip(), instituicao=inst.strip()))
                break
        else:
            out.append(Curso(id=f"cert{len(out) + 1}", nome=ln.strip()))
    return out


def _parse_cursos_tabela(bloco: list) -> list:
    out = []
    for titulo, linhas in _entradas_por_subsecao(bloco):
        campos, _ = _kv_e_descricoes(linhas, coletar_desc=False)
        nome = titulo.strip() or campos.get("nome", "") or campos.get("curso", "")
        inst = (campos.get("emissor", "") or campos.get("plataforma", "")
                or campos.get("instituicao", ""))
        if nome:
            out.append(Curso(id=f"cert{len(out) + 1}", nome=nome[:120], instituicao=inst))
    return out


def _parse_cursos(bloco: list) -> list:
    if _tem_estrutura_rica(bloco):
        return _parse_cursos_tabela(bloco)
    return _parse_cursos_bullets(bloco)


# -- idiomas -----------------------------------------------------------------
def _parse_idiomas(bloco: list) -> list:
    if _tem_estrutura_rica(bloco):
        out = []
        for ln in bloco:
            s = ln.strip()
            if not s or _linha_separadora(s) or _SUBSEC_RE.match(s):
                continue
            if _eh_linha_tabela(s):
                cells = _celulas_tabela(s)
                nome = cells[0] if cells else ""
                nk = _sem_acento(nome)
                if nome and nk not in ("idioma", "idiomas", "campo", "item", "language"):
                    out.append(nome)
            elif s.endswith(":"):
                continue
        return out
    return _itens_de_bloco(bloco)


# ---------------------------------------------------------------------------
def _coletar_links(texto: str) -> list:
    """Coleta URLs http(s) limpas do texto inteiro (sem pipes/`<>`/lixo)."""
    links = []
    for u in _URL_RE.findall(texto or ""):
        u = u.rstrip('.,;:)>]}|"\'' + " ")
        if re.match(r'^https?://\S+', u) and u not in links:
            links.append(u)
    return links


# ---------------------------------------------------------------------------
# Normalização determinística de currículo em TEXTO PURO (Sprint 5.3.2).
#
# PDFs/DOCX reais trazem cabeçalhos SEM Markdown ("Formação Acadêmica"), bullets
# Unicode ("• ") e marcadores de página ("[Página 1]"). O parser determinístico
# entende Markdown/rótulos/tabelas — então convertemos o texto puro PARA esse
# formato, sem IA e sem inferir fatos. Cabeçalhos conhecidos viram
# "## <cabeçalho>"; cabeçalhos apenas-de-borda (Competências Comportamentais,
# Diferenciais) também viram "## ..." e, por não mapearem a nenhuma seção-fato,
# encerram a seção corrente (seu conteúdo não é transformado em fato). O nome no
# topo (linha sem rótulo) vira "Nome: ...". Idempotente sobre Markdown já
# formatado. É preferencial; o fallback IA só entra se ISTO ainda falhar.
# ---------------------------------------------------------------------------
_MARCADOR_PAGINA_RE = re.compile(r'^\[(?:página|pagina|parte)\s+\d+\]$', re.IGNORECASE)
_BULLET_RE = re.compile(
    r'^(\s*)[•‣●◦⁃∙·–—•▪◦‣·\-\*]\s+(.*)$')
# Cabeçalhos reconhecidos, porém que NÃO mapeiam para fato (só delimitam seção).
_CABECALHOS_BORDA = ("competencias comportamentais", "habilidades comportamentais",
                     "soft skills", "diferenciais", "diferencial")


def _cabecalho_plano(linha: str):
    """Se a linha é um cabeçalho de seção em texto puro, devolve o rótulo limpo."""
    base = linha.strip().rstrip(":").strip()
    if not base or len(base) > 45:
        return None
    if _classificar_secao(base) is not None:
        return base
    if _sem_acento(base) in _CABECALHOS_BORDA:
        return base
    return None


def _parece_nome(linha: str) -> bool:
    """Heurística conservadora: 2–5 palavras capitalizadas, sem dígito/rótulo/@."""
    s = linha.strip()
    if not s or ":" in s or "@" in s or any(c.isdigit() for c in s) or len(s) > 50:
        return False
    toks = s.split()
    return 2 <= len(toks) <= 5 and all(t[:1].isupper() for t in toks)


def normalizar_texto_curriculo(texto: str) -> str:
    """Converte texto puro de currículo ao formato entendido pelo parser DET.

    Determinística, sem IA, não inventa nem infere fatos. Preserva os fatos
    exatamente como aparecem; apenas reconhece cabeçalhos/bullets/marcadores."""
    out, nome_marcado, viu_secao, viu_conteudo = [], False, False, False
    ultimo = -1                     # índice em `out` da linha "aberta" p/ junção
    for raw in (texto or "").splitlines():
        s = raw.strip()
        if not s:
            out.append(raw)
            ultimo = -1
            continue
        if _MARCADOR_PAGINA_RE.match(s):
            continue                                  # remove [Página N]/[Parte N]
        if s.startswith("#") or s.startswith("|"):
            out.append(raw)
            ultimo = -1
            viu_secao = viu_secao or s.startswith("#")
            viu_conteudo = True
            continue
        m = _BULLET_RE.match(raw)                      # bullets Unicode -> "- "
        if m:
            raw = m.group(1) + "- " + m.group(2)
            s = raw.strip()
        eh_bullet = raw.lstrip().startswith("- ")
        if not eh_bullet:
            rot = _cabecalho_plano(s)                  # cabeçalho plano -> "## X"
            if rot is not None:
                out.append("## " + rot)
                ultimo = -1
                viu_secao, viu_conteudo = True, True
                continue
            if (not nome_marcado and not viu_secao and not viu_conteudo
                    and _parece_nome(s)):              # nome no topo -> "Nome: X"
                out.append("Nome: " + s)
                ultimo = -1
                nome_marcado, viu_conteudo = True, True
                continue
        viu_conteudo = True
        rotulada = (not eh_bullet) and (":" in s and len(s.split(":", 1)[0]) <= 30)
        # Junção de linha quebrada pelo PDF: uma linha de conteúdo não-bullet e
        # não-rotulada que segue uma linha "aberta" (que não terminou em
        # pontuação final) é continuação da mesma — rejunta, preservando o fato.
        if (not eh_bullet and not rotulada and ultimo >= 0
                and not out[ultimo].rstrip().endswith((".", "!", "?", ":", ";"))):
            out[ultimo] = out[ultimo].rstrip() + " " + s
            continue
        out.append(raw)
        ultimo = -1 if rotulada else len(out) - 1
    return "\n".join(out)


def extrair_facts_markdown(texto: str) -> CandidateFacts:
    """Extrai `CandidateFacts` de texto estruturado (Markdown/rótulos/tabelas), sem IA.

    Aplica antes a normalização determinística (Sprint 5.3.2), que reconhece
    currículos em texto puro (cabeçalhos sem Markdown, bullets Unicode)."""
    texto = normalizar_texto_curriculo(texto or "")
    blocos = _blocos_por_secao(texto)

    contato = _parse_contato(blocos.get("contato", []))
    links = _coletar_links(texto)

    resumo = " ".join(_itens_de_bloco(blocos.get("resumo", []))).strip()
    experiencias = _parse_experiencias(blocos.get("experiencias", []))
    formacao = _parse_formacao(blocos.get("formacao", []))
    projetos = _parse_projetos(blocos.get("projetos", []))
    cursos = _parse_cursos(blocos.get("cursos", []))
    competencias = _parse_competencias(blocos.get("competencias", []))
    idiomas = _parse_idiomas(blocos.get("idiomas", []))

    # Tecnologias: seção explícita + tudo detectado em competências/experiências/
    # resumo/projetos.
    tech_explicitas = []
    for ln in _itens_de_bloco(blocos.get("tecnologias", [])):
        for p in re.split(r'[,;/|]', ln):
            t = normalizar_tech(p)
            if t and t not in tech_explicitas:
                tech_explicitas.append(t)
    # Sprint 11 (QA fix): inclui o TEXTO CRU dos blocos de competências/tecnologias — muitos
    # currículos listam techs pipe-separated ("Excel intermediário | Linux básico | ...") sob
    # "Competências técnicas", que o parser de competências não estrutura em itens. Assim
    # `detectar_tecnologias` (whitelist, literal na fonte — NUNCA inventa) captura essas techs.
    corpo_tech = " ".join(
        [resumo] + [c.nome for c in competencias]
        + [d for e in experiencias for d in e.descricoes]
        + [e.cargo for e in experiencias]
        + [p.nome + " " + p.descricao for p in projetos]
        + _itens_de_bloco(blocos.get("competencias", []))
        + _itens_de_bloco(blocos.get("tecnologias", [])))
    tecnologias = list(dict.fromkeys(
        tech_explicitas + detectar_tecnologias(corpo_tech)
        + detectar_tecnologias(" ".join(tech_explicitas))))

    datas = extrair_datas(texto)
    fonte_hash = hashlib.sha256(_sem_acento(texto).encode("utf-8")).hexdigest()[:16]

    return CandidateFacts(
        contato=MappingProxyType(dict(contato)),
        links=tuple(links),
        resumo_oficial=resumo,
        experiencias=tuple(experiencias),
        formacao=tuple(formacao),
        cursos_certificacoes=tuple(cursos),
        projetos=tuple(projetos),
        competencias=tuple(competencias),
        tecnologias=tuple(tecnologias),
        datas=tuple(datas),
        resultados=tuple(),
        idiomas=tuple(idiomas),
        fonte_hash=fonte_hash,
    )


def _core_vazio(facts: CandidateFacts) -> bool:
    """True se o inventário determinístico não capturou nada essencial."""
    return not (facts.experiencias or facts.competencias or facts.formacao)


def validar_inventario(facts: CandidateFacts, texto: str = ""):
    """Valida o inventário (etapa 4). Import tardio evita ciclo de módulos."""
    from .factual_validation import validar_inventario as _v
    return _v(facts, texto)


# ---------------------------------------------------------------------------
# Extração IA-constrita (fallback verificado contra a fonte)
# ---------------------------------------------------------------------------
def extrair_facts(texto: str, ollama=None) -> CandidateFacts:
    """Extrai fatos: determinístico primeiro; IA-constrita só se o DET for inválido.

    A decisão de acionar o fallback agora usa a validação de inventário (que
    detecta inventário vazio OU incompleto/malformado), não apenas "core vazio".
    Qualquer campo devolvido pela IA que NÃO seja localizável no texto-fonte é
    descartado — a IA nunca acrescenta fato, apenas ajuda a organizar.
    """
    facts = extrair_facts_markdown(texto)
    rep = validar_inventario(facts, texto)
    if rep.ok or ollama is None:
        return facts
    # Fallback IA-constrito (texto sem estrutura clara). Verifica cada string na fonte.
    try:
        from .prompts import build_extraction_prompt
        bruto = ollama.generate(build_extraction_prompt(texto))
        dados = _json_seguro(bruto)
    except Exception:
        return facts  # mantém o determinístico (possivelmente pobre) — nunca inventa
    if not isinstance(dados, dict):
        return facts
    return _facts_de_json_verificado(dados, texto, facts)


def _json_seguro(bruto: str):
    if not bruto:
        return None
    m = re.search(r'\{.*\}', bruto, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except (ValueError, json.JSONDecodeError):
        return None


def _na_fonte(valor: str, fonte_norm: str) -> bool:
    v = _sem_acento(valor).strip()
    return bool(v) and v in fonte_norm


def _nivel_na_fonte(nome: str, texto: str) -> str:
    """Nível canônico COMPROVADO na fonte, próximo à competência. '' se ausente.

    Sprint 5.3.3 (Bloqueador 1): o nível NUNCA vem da IA. Se a fonte declara um
    nível junto ao nome da competência, usamos esse; senão, `declarado`. Assim a
    IA jamais consegue elevar 'básico' para 'avançado'."""
    n = _sem_acento(texto)
    alvo = _sem_acento(nome).strip()
    if not alvo:
        return ""
    for m in re.finditer(re.escape(alvo), n):
        janela = n[max(0, m.start() - 30):m.end() + 40]
        for chave, canon in _NIVEL_SINONIMOS.items():
            if _sem_acento(chave) in janela:
                return canon
    return ""


def _facts_de_json_verificado(dados: dict, texto: str, base: CandidateFacts) -> CandidateFacts:
    fonte_norm = _sem_acento(texto)
    # Competências verificadas — o NÍVEL é sempre o comprovado na fonte (ou
    # `declarado`); o nível proposto pela IA é ignorado (Bloqueador 1).
    comps = list(base.competencias)
    usados = {_sem_acento(c.nome) for c in comps}
    for item in dados.get("competencias", []) if isinstance(dados.get("competencias"), list) else []:
        nome = item.get("nome") if isinstance(item, dict) else str(item)
        if not nome or not _na_fonte(nome, fonte_norm) or _sem_acento(nome) in usados:
            continue
        nivel = _nivel_na_fonte(nome, texto) or "declarado"   # jamais o nível da IA
        usados.add(_sem_acento(nome))
        comps.append(Competencia(id=f"comp{len(comps) + 1}", nome=nome.strip(), nivel=nivel,
                                 evidencia_id=f"ev-comp{len(comps) + 1}", fonte="modelo-verificado"))
    # Experiências verificadas — empresa, cargo, descrições e datas validados
    # SEPARADAMENTE contra a fonte (Bloqueador 1). Um campo não comprovado vira
    # 'não informado'/vazio; nunca é completado criativamente.
    exps = list(base.experiencias)
    for item in dados.get("experiencias", []) if isinstance(dados.get("experiencias"), list) else []:
        if not isinstance(item, dict):
            continue
        empresa = (item.get("empresa") or "").strip()
        cargo = (item.get("cargo") or "").strip()
        empresa = empresa if _na_fonte(empresa, fonte_norm) else ""
        cargo = cargo if _na_fonte(cargo, fonte_norm) else ""
        if not (empresa or cargo):        # nenhum campo comprovado → descarta a experiência
            continue
        descr = tuple(d for d in item.get("descricoes", []) if isinstance(d, str) and _na_fonte(d, fonte_norm))
        # datas só entram se o token existir na fonte E no inventário congelado.
        datas_item = [d for d in extrair_datas(str(item.get("inicio", "")) + " " + str(item.get("fim", "")))
                      if d in base.datas]
        inicio = datas_item[0] if datas_item else ""
        fim = datas_item[1] if len(datas_item) > 1 else ""
        exps.append(Experiencia(id=f"exp{len(exps) + 1}",
                               empresa=empresa or "não informado", cargo=cargo or "não informado",
                               inicio=inicio, fim=fim, descricoes=descr, evidencia=f"ev-exp{len(exps) + 1}"))
    corpo = " ".join([base.resumo_oficial] + [c.nome for c in comps]
                     + [d for e in exps for d in e.descricoes])
    tecnologias = list(dict.fromkeys(list(base.tecnologias) + detectar_tecnologias(corpo)))
    return CandidateFacts(
        contato=base.contato, links=base.links,
        resumo_oficial=base.resumo_oficial,
        experiencias=tuple(exps), formacao=base.formacao,
        cursos_certificacoes=base.cursos_certificacoes, projetos=base.projetos,
        competencias=tuple(comps), tecnologias=tuple(tecnologias),
        datas=base.datas, resultados=base.resultados, idiomas=base.idiomas,
        fonte_hash=base.fonte_hash,
    )
