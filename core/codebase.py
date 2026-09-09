"""Jarvis Developer / Autonomous Workspace — Fase 2 (CODEBASE INTELLIGENCE, SOMENTE LEITURA).

Compreensão ESTRUTURAL de um projeto já autorizado pela Fase 1, sem NUNCA executar, importar,
buildar ou mutar nada. Recebe um `ProjectIdentity` (Fase 1) e opera dentro do mesmo boundary
(`PathPolicy`), com os mesmos `IGNORE_DIRS` e varredura que pula symlinks — não cria um
segundo registry nem um boundary paralelo.

Evidência, não execução:
  - Python → `ast` da stdlib (evidência FORTE; parse, nunca `exec`/`eval`/import).
  - Java / JS / TS → heurística textual conservadora (evidência HEURÍSTICA, confiança marcada).
Código-fonte é DADO: comentários/README/strings jamais são interpretados como instrução,
policy, rede, segredo ou ampliação de boundary.

Freshness: cada arquivo carrega o `sha256` do conteúdo indexado; se o arquivo mudar,
`verificar_frescor()` sinaliza STALE/indisponível — o índice nunca se apresenta como atual
silenciosamente.

Fora de escopo (Fase 3+): edição/patch, terminal, Git mutável, embeddings/RAG/vector db,
watcher/daemon, LSP, execução de projeto. Sem subprocess: a indexação é Python puro.
"""
from __future__ import annotations

import ast
import hashlib
import os
import re
import time
from dataclasses import dataclass, field
from typing import Optional

from .audit import AuditTrail, NEGADO, PERMITIDO, redigir
from .workspace import IGNORE_DIRS, ProjectIdentity, WorkspaceError

CODEBASE_PHASE = "2"

# -- Limites explícitos (fail-closed; ao atingir → warning estruturado) -------
MAX_INDEX_FILES = 5000            # máximo de arquivos-fonte indexados
MAX_FILE_BYTES = 1_000_000        # acima disso o conteúdo é truncado (não parseado a fundo)
MAX_TOTAL_BYTES = 64 * 1024 * 1024  # orçamento total de leitura por índice
MAX_INDEX_DEPTH = 12              # profundidade da varredura (código Java aninha fundo)
MAX_SYMBOLS_PER_FILE = 2000
MAX_SEARCH_RESULTS = 200
MAX_CONTEXT_FILES = 20
MAX_CONTEXT_CHARS = 20_000
MAX_SNIPPET_LINES = 40

# -- Linguagens suportadas ----------------------------------------------------
LANG_BY_EXT = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".java": "java",
}
STRUCTURAL_FILES = frozenset({
    "package.json", "tsconfig.json", "jsconfig.json", "pyproject.toml", "setup.py",
    "setup.cfg", "pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle",
    "settings.gradle.kts", "Pipfile",
})
STRUCTURAL_PREFIX = ("requirements",)

# -- Vocabulário de evidência -------------------------------------------------
CONF_AST = "ast"                  # evidência forte (parser da linguagem)
CONF_HEURISTICA = "heuristica"    # evidência textual conservadora

SYM_CLASS = "class"
SYM_FUNCTION = "function"
SYM_ASYNC = "async_function"
SYM_METHOD = "method"
SYM_INTERFACE = "interface"
SYM_ENUM = "enum"
SYM_TYPE = "type"
SYM_ANNOTATION = "annotation"
SYM_IMPORT = "import"
SYM_PACKAGE = "package"
SYM_EXPORT = "export"
SYM_ENTRYPOINT = "entrypoint"

REF_DEFINICAO = "definicao"
REF_IMPORT = "import"
REF_TEXTUAL = "textual"
REF_INFERENCIA = "inferencia"

_BINARIO = b"\x00"


class CodebaseError(WorkspaceError):
    """Falha fail-closed da camada de Codebase Intelligence (herda WorkspaceError)."""


# ===========================================================================
# Estruturas de evidência
# ===========================================================================
@dataclass(frozen=True)
class Symbol:
    kind: str
    nome: str
    linha: int
    linha_fim: Optional[int]
    confianca: str                # CONF_AST | CONF_HEURISTICA
    proveniencia: str
    detalhe: str = ""             # ex.: classe pai do método, módulo do import

    def to_dict(self) -> dict:
        return {"kind": self.kind, "nome": self.nome, "linha": self.linha,
                "linha_fim": self.linha_fim, "confianca": self.confianca,
                "proveniencia": self.proveniencia, "detalhe": self.detalhe}


@dataclass(frozen=True)
class SourceFile:
    project_id: str
    caminho_rel: str
    linguagem: str
    tamanho: int
    sha256: str
    truncado: bool
    simbolos: tuple = ()
    avisos: tuple = ()
    linhas_total: int = 0

    def to_dict(self) -> dict:
        return {"project_id": self.project_id, "caminho_rel": self.caminho_rel,
                "linguagem": self.linguagem, "tamanho": self.tamanho, "sha256": self.sha256,
                "truncado": self.truncado, "linhas_total": self.linhas_total,
                "simbolos": [s.to_dict() for s in self.simbolos], "avisos": list(self.avisos)}


@dataclass(frozen=True)
class SymbolReference:
    caminho_rel: str
    nome: str
    linha: int
    tipo: str                     # REF_DEFINICAO | REF_IMPORT | REF_TEXTUAL | REF_INFERENCIA
    confianca: str

    def to_dict(self) -> dict:
        return {"caminho_rel": self.caminho_rel, "nome": self.nome, "linha": self.linha,
                "tipo": self.tipo, "confianca": self.confianca}


@dataclass(frozen=True)
class CodeSearchResult:
    caminho_rel: str
    linhas: tuple
    tipo_evidencia: str
    confianca: str
    motivo: str
    trecho: str = ""

    def to_dict(self) -> dict:
        return {"caminho_rel": self.caminho_rel, "linhas": list(self.linhas),
                "tipo_evidencia": self.tipo_evidencia, "confianca": self.confianca,
                "motivo": self.motivo, "trecho": self.trecho}


@dataclass(frozen=True)
class RankedFile:
    caminho_rel: str
    score: int
    motivos: tuple

    def to_dict(self) -> dict:
        return {"caminho_rel": self.caminho_rel, "score": self.score,
                "motivos": list(self.motivos)}


@dataclass(frozen=True)
class CodeContext:
    pergunta: str
    arquivos: tuple               # cada item: dict com caminho_rel/motivo/sha256/trecho/truncado
    total_chars: int
    limite_atingido: bool
    avisos: tuple

    def to_dict(self) -> dict:
        return {"pergunta": self.pergunta, "arquivos": list(self.arquivos),
                "total_chars": self.total_chars, "limite_atingido": self.limite_atingido,
                "avisos": list(self.avisos)}


# ===========================================================================
# Leitura segura de conteúdo (sem executar; hash de freshness por streaming)
# ===========================================================================
def _hash_streaming(caminho: str) -> str:
    h = hashlib.sha256()
    with open(caminho, "rb", buffering=0) as fh:
        while True:
            bloco = fh.read(65536)
            if not bloco:
                break
            h.update(bloco)
    return h.hexdigest()


def _ler_texto(caminho: str):
    """Lê conteúdo como DADO. Retorna (texto|None, tamanho, truncado, binario, avisos)."""
    avisos = []
    tamanho = os.path.getsize(caminho)
    with open(caminho, "rb") as fh:
        bruto = fh.read(MAX_FILE_BYTES + 1)
    if _BINARIO in bruto[:8192]:
        return None, tamanho, False, True, ["arquivo binário: não parseado"]
    truncado = len(bruto) > MAX_FILE_BYTES
    if truncado:
        bruto = bruto[:MAX_FILE_BYTES]
        avisos.append("arquivo truncado em %d bytes: parsing parcial suprimido" % MAX_FILE_BYTES)
    try:
        texto = bruto.decode("utf-8")
    except UnicodeDecodeError:
        return None, tamanho, truncado, False, avisos + ["encoding inválido (não utf-8)"]
    return texto, tamanho, truncado, False, avisos


# ===========================================================================
# Extração de símbolos — Python (AST) e Java/JS/TS (heurística)
# ===========================================================================
def _simbolos_python(texto: str):
    """AST da stdlib: evidência FORTE, sem executar. SyntaxError → erro controlado."""
    avisos = []
    try:
        arvore = ast.parse(texto)
    except (SyntaxError, ValueError) as exc:
        return (), ["sintaxe Python inválida: %s (nenhum símbolo, nada executado)"
                    % redigir(str(exc))]
    simbolos = []

    def _add(kind, nome, no, detalhe=""):
        simbolos.append(Symbol(kind, nome, getattr(no, "lineno", 0),
                               getattr(no, "end_lineno", None), CONF_AST,
                               "ast.%s" % type(no).__name__, detalhe))

    for no in arvore.body:
        if isinstance(no, ast.ClassDef):
            _add(SYM_CLASS, no.name, no)
            for filho in no.body:
                if isinstance(filho, ast.AsyncFunctionDef):
                    _add(SYM_METHOD, filho.name, filho, detalhe="async;classe=%s" % no.name)
                elif isinstance(filho, ast.FunctionDef):
                    _add(SYM_METHOD, filho.name, filho, detalhe="classe=%s" % no.name)
        elif isinstance(no, ast.AsyncFunctionDef):
            _add(SYM_ASYNC, no.name, no)
        elif isinstance(no, ast.FunctionDef):
            _add(SYM_FUNCTION, no.name, no)
        elif isinstance(no, ast.Import):
            for alias in no.names:
                _add(SYM_IMPORT, alias.name, no, detalhe="import")
        elif isinstance(no, ast.ImportFrom):
            base = no.module or ""
            for alias in no.names:
                _add(SYM_IMPORT, (base + "." + alias.name) if base else alias.name, no,
                     detalhe="from %s" % base)
        elif isinstance(no, ast.If) and _eh_main_guard(no):
            _add(SYM_ENTRYPOINT, "__main__", no, detalhe='if __name__ == "__main__"')
        if len(simbolos) >= MAX_SYMBOLS_PER_FILE:
            avisos.append("limite de símbolos atingido (%d)" % MAX_SYMBOLS_PER_FILE)
            break
    return tuple(simbolos[:MAX_SYMBOLS_PER_FILE]), avisos


def _eh_main_guard(no: ast.If) -> bool:
    t = no.test
    return (isinstance(t, ast.Compare) and isinstance(t.left, ast.Name)
            and t.left.id == "__name__")


_RE_JAVA_PACKAGE = re.compile(r"^\s*package\s+([\w.]+)\s*;")
_RE_JAVA_IMPORT = re.compile(r"^\s*import\s+(?:static\s+)?([\w.*]+)\s*;")
_RE_JAVA_CLASS = re.compile(r"\b(?:public\s+|final\s+|abstract\s+)*class\s+(\w+)")
_RE_JAVA_IFACE = re.compile(r"\b(?:public\s+)?interface\s+(\w+)")
_RE_JAVA_ENUM = re.compile(r"\b(?:public\s+)?enum\s+(\w+)")
_RE_JAVA_ANNOT = re.compile(r"^\s*@(\w+)")
_RE_JAVA_MAIN = re.compile(r"\bpublic\s+static\s+void\s+main\s*\(")

_RE_JS_IMPORT = re.compile(r"""^\s*import\b[^'"]*from\s+['"]([^'"]+)['"]""")
_RE_JS_REQUIRE = re.compile(r"""require\(\s*['"]([^'"]+)['"]\s*\)""")
_RE_JS_CLASS = re.compile(r"\bclass\s+(\w+)")
_RE_JS_FUNC = re.compile(r"\bfunction\s+(\w+)")
_RE_JS_ARROW = re.compile(r"\b(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>")
_RE_JS_EXPORT = re.compile(r"^\s*export\s+(?:default\s+)?(?:(class|function|const|let|var|interface|enum|type)\s+)?(\w+)?")
_RE_TS_IFACE = re.compile(r"\binterface\s+(\w+)")
_RE_TS_ENUM = re.compile(r"\benum\s+(\w+)")
_RE_TS_TYPE = re.compile(r"\btype\s+(\w+)\s*=")


def _sym(kind, nome, linha, detalhe=""):
    return Symbol(kind, nome, linha, None, CONF_HEURISTICA, "regex", detalhe)


def _simbolos_java(texto: str):
    simbolos, avisos = [], []
    tem_main = tem_springboot = False
    for i, linha in enumerate(texto.splitlines(), start=1):
        for rx, kind in ((_RE_JAVA_CLASS, SYM_CLASS), (_RE_JAVA_IFACE, SYM_INTERFACE),
                         (_RE_JAVA_ENUM, SYM_ENUM)):
            m = rx.search(linha)
            if m:
                simbolos.append(_sym(kind, m.group(1), i))
        m = _RE_JAVA_PACKAGE.match(linha)
        if m:
            simbolos.append(_sym(SYM_PACKAGE, m.group(1), i))
        m = _RE_JAVA_IMPORT.match(linha)
        if m:
            simbolos.append(_sym(SYM_IMPORT, m.group(1), i))
        m = _RE_JAVA_ANNOT.match(linha)
        if m:
            simbolos.append(_sym(SYM_ANNOTATION, "@" + m.group(1), i))
            if m.group(1) == "SpringBootApplication":
                tem_springboot = True
        if _RE_JAVA_MAIN.search(linha):
            tem_main = True
            simbolos.append(_sym(SYM_ENTRYPOINT, "main", i, detalhe="public static void main"))
        if len(simbolos) >= MAX_SYMBOLS_PER_FILE:
            avisos.append("limite de símbolos atingido (%d)" % MAX_SYMBOLS_PER_FILE)
            break
    if tem_springboot and not tem_main:
        # evidência de entrypoint por anotação, mesmo sem main() literal na varredura
        simbolos.append(_sym(SYM_ENTRYPOINT, "SpringBootApplication", 0,
                             detalhe="@SpringBootApplication"))
    return tuple(simbolos[:MAX_SYMBOLS_PER_FILE]), avisos


def _simbolos_js_ts(texto: str, ts: bool):
    simbolos, avisos = [], []
    for i, linha in enumerate(texto.splitlines(), start=1):
        for rx in (_RE_JS_IMPORT, _RE_JS_REQUIRE):
            m = rx.search(linha)
            if m:
                simbolos.append(_sym(SYM_IMPORT, m.group(1), i))
        m = _RE_JS_CLASS.search(linha)
        if m:
            simbolos.append(_sym(SYM_CLASS, m.group(1), i))
        m = _RE_JS_FUNC.search(linha)
        if m:
            simbolos.append(_sym(SYM_FUNCTION, m.group(1), i))
        m = _RE_JS_ARROW.search(linha)
        if m:
            simbolos.append(_sym(SYM_FUNCTION, m.group(1), i, detalhe="arrow"))
        m = _RE_JS_EXPORT.match(linha)
        if m and (m.group(2) or m.group(1)):
            simbolos.append(_sym(SYM_EXPORT, m.group(2) or m.group(1), i))
        if ts:
            for rx, kind in ((_RE_TS_IFACE, SYM_INTERFACE), (_RE_TS_ENUM, SYM_ENUM),
                             (_RE_TS_TYPE, SYM_TYPE)):
                m = rx.search(linha)
                if m:
                    simbolos.append(_sym(kind, m.group(1), i))
        if len(simbolos) >= MAX_SYMBOLS_PER_FILE:
            avisos.append("limite de símbolos atingido (%d)" % MAX_SYMBOLS_PER_FILE)
            break
    return tuple(simbolos[:MAX_SYMBOLS_PER_FILE]), avisos


def _extrair(linguagem: str, texto: str):
    if linguagem == "python":
        return _simbolos_python(texto)
    if linguagem == "java":
        return _simbolos_java(texto)
    if linguagem in ("javascript", "typescript"):
        return _simbolos_js_ts(texto, ts=(linguagem == "typescript"))
    return (), []                 # arquivos estruturais: sem extração de símbolos


# ===========================================================================
# Índice
# ===========================================================================
class CodebaseIndex:
    """Índice ESTRUTURAL somente-leitura de um projeto autorizado. Guarda SourceFiles,
    símbolos, linhas (para busca/contexto) e o hash de cada arquivo (freshness)."""

    def __init__(self, identidade: ProjectIdentity, indexado_em: float) -> None:
        self.identidade = identidade
        self.project_id = identidade.project_id
        self.indexado_em = indexado_em
        self.arquivos = {}            # rel -> SourceFile
        self._linhas = {}             # rel -> tuple[str]  (conteúdo indexado, capado)
        self._por_simbolo = {}        # nome -> list[SymbolReference]  (definições)
        self.avisos = []
        self.limite_atingido = False

    # -- consultas de estrutura ------------------------------------------------
    def linguagens(self) -> dict:
        d = {}
        for sf in self.arquivos.values():
            d[sf.linguagem] = d.get(sf.linguagem, 0) + 1
        return d

    def por_linguagem(self, linguagem: str) -> tuple:
        return tuple(sorted(rel for rel, sf in self.arquivos.items()
                            if sf.linguagem == linguagem))

    def simbolos_de(self, caminho_rel: str) -> tuple:
        sf = self.arquivos.get(caminho_rel)
        return sf.simbolos if sf else ()

    def entrypoints(self) -> tuple:
        out = []
        for rel, sf in self.arquivos.items():
            for s in sf.simbolos:
                if s.kind == SYM_ENTRYPOINT:
                    out.append({"caminho_rel": rel, "nome": s.nome, "evidencia": s.detalhe,
                                "confianca": s.confianca})
        return tuple(sorted(out, key=lambda d: d["caminho_rel"]))

    # -- busca -----------------------------------------------------------------
    def buscar_simbolo(self, nome: str, *, max_resultados=MAX_SEARCH_RESULTS) -> tuple:
        alvo = nome.strip()
        res = []
        for rel in sorted(self.arquivos):
            for s in self.arquivos[rel].simbolos:
                if s.nome == alvo or s.nome.split(".")[-1] == alvo:
                    res.append(CodeSearchResult(
                        rel, (s.linha,), REF_DEFINICAO if s.kind not in (SYM_IMPORT,) else REF_IMPORT,
                        s.confianca, "símbolo %s '%s'" % (s.kind, s.nome),
                        self._trecho(rel, s.linha)))
                    if len(res) >= max_resultados:
                        return tuple(res)
        return tuple(res)

    def buscar_texto(self, termo: str, *, max_resultados=MAX_SEARCH_RESULTS,
                     linguagem: Optional[str] = None) -> tuple:
        alvo = termo.lower()
        res = []
        for rel in sorted(self.arquivos):
            sf = self.arquivos[rel]
            if linguagem and sf.linguagem != linguagem:
                continue
            linhas_match = [i for i, ln in enumerate(self._linhas.get(rel, ()), start=1)
                            if alvo in ln.lower()]
            if linhas_match:
                res.append(CodeSearchResult(
                    rel, tuple(linhas_match[:20]), REF_TEXTUAL, CONF_HEURISTICA,
                    "texto %r encontrado (%d linha(s))" % (termo, len(linhas_match)),
                    self._trecho(rel, linhas_match[0])))
                if len(res) >= max_resultados:
                    break
        return tuple(res)

    def buscar_por_kind(self, kind: str, filtro: Optional[str] = None,
                        *, max_resultados=MAX_SEARCH_RESULTS) -> tuple:
        """Busca símbolos por kind (import/annotation/package/class/...), com filtro opcional."""
        res = []
        for rel in sorted(self.arquivos):
            for s in self.arquivos[rel].simbolos:
                if s.kind != kind:
                    continue
                if filtro and filtro.lower() not in s.nome.lower():
                    continue
                res.append(CodeSearchResult(
                    rel, (s.linha,), s.kind, s.confianca,
                    "%s '%s'" % (s.kind, s.nome), self._trecho(rel, s.linha)))
                if len(res) >= max_resultados:
                    return tuple(res)
        return tuple(res)

    def buscar_import(self, modulo, **kw):
        return self.buscar_por_kind(SYM_IMPORT, modulo, **kw)

    def buscar_annotation(self, nome, **kw):
        alvo = nome if nome.startswith("@") else "@" + nome
        return self.buscar_por_kind(SYM_ANNOTATION, alvo.lstrip("@"), **kw)

    def buscar_package(self, pkg, **kw):
        return self.buscar_por_kind(SYM_PACKAGE, pkg, **kw)

    def referencias(self, nome: str, *, max_resultados=MAX_SEARCH_RESULTS) -> tuple:
        """Definições (evidência forte) + referências textuais (evidência fraca), diferenciadas."""
        out = list(self.buscar_simbolo(nome, max_resultados=max_resultados))
        vistos = {(r.caminho_rel, r.linhas) for r in out}
        for rel in sorted(self.arquivos):
            for i, ln in enumerate(self._linhas.get(rel, ()), start=1):
                if re.search(r"\b%s\b" % re.escape(nome), ln):
                    chave = (rel, (i,))
                    if chave in vistos:
                        continue
                    out.append(CodeSearchResult(rel, (i,), REF_TEXTUAL, CONF_HEURISTICA,
                                                "referência textual a '%s'" % nome,
                                                self._trecho(rel, i)))
                    if len(out) >= max_resultados:
                        return tuple(out)
        return tuple(out)

    # -- relevância determinística --------------------------------------------
    def arquivos_relevantes(self, pergunta: str, *, max_arquivos=MAX_CONTEXT_FILES) -> tuple:
        tokens = [t for t in re.split(r"[^\w]+", pergunta.lower()) if len(t) >= 2]
        if not tokens:
            return ()
        ranked = []
        for rel in sorted(self.arquivos):
            sf = self.arquivos[rel]
            score, motivos = 0, []
            rel_l = rel.lower()
            for t in tokens:
                if t in rel_l:
                    score += 3
                    motivos.append("caminho contém %r" % t)
            for s in sf.simbolos:
                nl = s.nome.lower()
                for t in tokens:
                    if t in nl:
                        peso = {SYM_IMPORT: 2, SYM_ANNOTATION: 2, SYM_PACKAGE: 2}.get(s.kind, 2)
                        score += peso
                        motivos.append("%s '%s' casa %r" % (s.kind, s.nome, t))
            # texto (evidência fraca, conta 1x por token presente)
            corpo = "\n".join(self._linhas.get(rel, ())).lower()
            for t in tokens:
                if t in corpo and not any(t in m for m in motivos):
                    score += 1
                    motivos.append("texto contém %r" % t)
            if score > 0:
                ranked.append(RankedFile(rel, score, tuple(dict.fromkeys(motivos))))
        ranked.sort(key=lambda r: (-r.score, r.caminho_rel))  # determinístico
        return tuple(ranked[:max_arquivos])

    # -- montagem de contexto --------------------------------------------------
    def build_context(self, pergunta: str, *, max_files=MAX_CONTEXT_FILES,
                      max_chars=MAX_CONTEXT_CHARS) -> CodeContext:
        max_files = min(max_files, MAX_CONTEXT_FILES)
        max_chars = min(max_chars, MAX_CONTEXT_CHARS)
        # ranqueia até o teto para poder sinalizar quando há mais relevantes que os incluídos
        ranked = self.arquivos_relevantes(pergunta, max_arquivos=MAX_CONTEXT_FILES)
        escolhidos, total, limite, avisos = [], 0, False, []
        termos = [t for t in re.split(r"[^\w]+", pergunta.lower()) if len(t) >= 2]
        for rf in ranked:
            if len(escolhidos) >= max_files:
                limite = True
                break
            sf = self.arquivos[rf.caminho_rel]
            linhas = self._linhas.get(rf.caminho_rel, ())
            alvo = next((i for i, ln in enumerate(linhas, start=1)
                         if any(t in ln.lower() for t in termos)), 1)
            trecho = self._trecho(rf.caminho_rel, alvo, contexto=6)
            if total + len(trecho) > max_chars:
                limite = True
                avisos.append("max_chars atingido antes de incluir %s" % rf.caminho_rel)
                break
            total += len(trecho)
            escolhidos.append({"caminho_rel": rf.caminho_rel, "motivo": list(rf.motivos),
                               "sha256": sf.sha256, "truncado": sf.truncado,
                               "linha_inicial": alvo, "trecho": trecho})
        if len(ranked) > len(escolhidos):
            limite = True
        return CodeContext(pergunta, tuple(escolhidos), total, limite, tuple(avisos))

    # -- freshness -------------------------------------------------------------
    def verificar_frescor(self, identidade: Optional[ProjectIdentity] = None) -> dict:
        """Recomputa hashes no disco e sinaliza atual/stale/indisponível por arquivo.
        NÃO reindexa nem atualiza: só reporta o frescor honesto do índice."""
        ident = identidade or self.identidade
        politica = ident.politica()
        estado = {}
        for rel, sf in self.arquivos.items():
            alvo = politica.resolver_leitura(rel)
            if alvo is None or not os.path.isfile(alvo) or os.path.islink(alvo):
                estado[rel] = "indisponivel"
                continue
            try:
                atual = _hash_streaming(alvo)
            except OSError:
                estado[rel] = "indisponivel"
                continue
            estado[rel] = "atual" if atual == sf.sha256 else "stale"
        return estado

    def esta_atualizado(self, identidade: Optional[ProjectIdentity] = None) -> bool:
        return all(v == "atual" for v in self.verificar_frescor(identidade).values())

    # -- interno ---------------------------------------------------------------
    def _trecho(self, rel: str, linha: int, contexto: int = 3) -> str:
        linhas = self._linhas.get(rel, ())
        if not linhas:
            return ""
        ini = max(1, linha - contexto)
        fim = min(len(linhas), linha + contexto)
        fim = min(fim, ini + MAX_SNIPPET_LINES - 1)
        return "\n".join("%d: %s" % (n, linhas[n - 1]) for n in range(ini, fim + 1))

    def to_dict(self) -> dict:
        return {"project_id": self.project_id, "indexado_em": self.indexado_em,
                "n_arquivos": len(self.arquivos), "linguagens": self.linguagens(),
                "limite_atingido": self.limite_atingido, "avisos": list(self.avisos),
                "arquivos": {rel: sf.to_dict() for rel, sf in self.arquivos.items()}}


def _eh_fonte(nome: str):
    ext = os.path.splitext(nome)[1].lower()
    if ext in LANG_BY_EXT:
        return LANG_BY_EXT[ext]
    if nome in STRUCTURAL_FILES or any(
            nome.lower().startswith(p) and nome.lower().endswith(".txt")
            for p in STRUCTURAL_PREFIX):
        return "config"
    return None


def indexar(identidade: ProjectIdentity, *, clock=time.time,
            audit: Optional[AuditTrail] = None) -> CodebaseIndex:
    """Indexa ESTRUTURALMENTE um projeto autorizado. Somente leitura, sem subprocess, sem
    executar/importar código do projeto. Respeita o boundary e os limites da Fase 1/2."""
    politica = identidade.politica()
    idx = CodebaseIndex(identidade, clock())
    total_bytes = 0
    pilha = [(identidade.caminho, 0)]
    while pilha:
        atual, prof = pilha.pop()
        try:
            entradas = list(os.scandir(atual))
        except OSError as exc:
            idx.avisos.append("diretório inacessível: %s" % redigir(str(exc)))
            continue
        for e in entradas:
            if len(idx.arquivos) >= MAX_INDEX_FILES:
                idx.limite_atingido = True
                idx.avisos.append("limite de arquivos atingido (%d)" % MAX_INDEX_FILES)
                break
            try:
                if e.is_symlink():                       # nunca segue symlink (anti-escape)
                    continue
                if e.is_dir():
                    if e.name not in identidade.ignore_dirs and prof < MAX_INDEX_DEPTH:
                        pilha.append((e.path, prof + 1))
                    continue
                if not e.is_file():
                    continue
            except OSError:
                continue
            linguagem = _eh_fonte(e.name)
            if linguagem is None:
                continue
            rel = os.path.relpath(e.path, identidade.caminho)
            alvo = politica.resolver_leitura(rel)         # boundary da Fase 1 (defesa)
            if alvo is None:
                continue
            if total_bytes >= MAX_TOTAL_BYTES:
                idx.limite_atingido = True
                idx.avisos.append("orçamento total de bytes atingido (%d)" % MAX_TOTAL_BYTES)
                break
            try:
                sha = _hash_streaming(alvo)
                texto, tamanho, truncado, binario, avisos = _ler_texto(alvo)
            except OSError as exc:
                idx.avisos.append("arquivo ilegível %s: %s" % (rel, redigir(str(exc))))
                continue
            total_bytes += min(tamanho, MAX_FILE_BYTES)
            if binario or texto is None or truncado:
                simbolos, av2 = (), []                    # não parseia binário/truncado/inválido
            else:
                simbolos, av2 = _extrair(linguagem, texto)
            linhas = tuple(texto.splitlines()) if texto is not None else ()
            sf = SourceFile(identidade.project_id, rel, linguagem, tamanho, sha, truncado,
                            tuple(simbolos), tuple(avisos + av2), len(linhas))
            idx.arquivos[rel] = sf
            idx._linhas[rel] = linhas
            for s in simbolos:
                if s.kind in (SYM_CLASS, SYM_FUNCTION, SYM_ASYNC, SYM_METHOD,
                              SYM_INTERFACE, SYM_ENUM):
                    idx._por_simbolo.setdefault(s.nome, []).append(
                        SymbolReference(rel, s.nome, s.linha, REF_DEFINICAO, s.confianca))
        if idx.limite_atingido:
            break
    if audit is not None:
        audit.registrar(correlation_id=identidade.project_id, task_id=identidade.project_id,
                        actor="developer_codebase", intent="developer.codebase.index",
                        capability="workspace.read", risk="baixo", decision=PERMITIDO,
                        status="sucesso", error=None)
    return idx
