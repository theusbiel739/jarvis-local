"""Manifesto de skill + validador PURO (Sprint 7 — Incremento interno 1).

Um "skill" do Jarvis/MKB é uma extensão LOCAL e CONFIÁVEL que declara, num manifesto,
o que é e de que recursos read-only precisa. Este módulo cobre APENAS a descrição e a
validação estática desse manifesto. Ele NÃO:
  - lê o disco (nenhum open/glob/descoberta);
  - importa ou resolve o entrypoint (nenhum import dinâmico);
  - executa qualquer código de skill;
  - registra, ativa ou autoriza skill (instalar ≠ ativar ≠ autorizar — fora deste incremento).

`validar_manifesto(dados)` é uma função PURA e FAIL-CLOSED: não muta a entrada, é
determinística (mesma entrada → mesma lista de erros, na mesma ordem) e, na dúvida,
reprova. O que não estiver explicitamente na allowlist é rejeitado.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

# -- versão da API de skills -------------------------------------------------
# String de MAJOR único. Um manifesto só é compatível se declarar exatamente esta versão.
SKILL_API_VERSION = "1"

# -- allowlist inicial de capabilities (todas READ-ONLY) ---------------------
# Um recurso fora desta lista é rejeitado (fail-closed). Nenhuma capability de escrita
# existe neste incremento.
SKILL_CAPABILITIES = (
    "graph.read",      # ler entidades/relações do Knowledge Graph (GraphStore)
    "search.hybrid",   # consultar a busca híbrida texto+grafo (HybridSearch)
    "memory.read",     # ler memória/contexto homologado da MKB
    "source.read",     # ler fontes ingeridas (conteúdo/proveniência)
)
_CAPABILITIES_SET = frozenset(SKILL_CAPABILITIES)

# -- allowlist inicial de hooks ----------------------------------------------
# Pontos de extensão onde um skill pode contribuir. Conjunto pequeno e fixo.
SKILL_HOOKS = (
    "query_context",   # contribuir contexto adicional na resolução de uma consulta
)
_HOOKS_SET = frozenset(SKILL_HOOKS)

# -- códigos de erro estruturados (determinísticos) --------------------------
CAMPO_AUSENTE = "campo_ausente"
CAMPO_TIPO = "campo_tipo_invalido"
CAMPO_VAZIO = "campo_vazio"
CAMPO_DESCONHECIDO = "campo_desconhecido"
NOME_INVALIDO = "nome_invalido"
VERSAO_INVALIDA = "versao_invalida"
API_INCOMPATIVEL = "api_incompativel"
ENTRYPOINT_INVALIDO = "entrypoint_invalido"
CAPABILITY_DESCONHECIDA = "capability_desconhecida"
HOOK_DESCONHECIDO = "hook_desconhecido"
DEPENDENCIA_MALFORMADA = "dependencia_malformada"

# -- campos do manifesto -----------------------------------------------------
# Ordem canônica de validação (garante ordem determinística dos erros).
_CAMPOS_ORDEM = (
    "name", "version", "api_version", "description", "entrypoint",
    "capabilities", "dependencies", "hooks",
)
_CAMPOS_OBRIGATORIOS = frozenset(
    {"name", "version", "api_version", "description", "entrypoint"}
)
_CAMPOS_PERMITIDOS = frozenset(_CAMPOS_ORDEM)

# -- regex de forma (puro; nunca importa/executa nada) -----------------------
# semver MÍNIMO: MAJOR.MINOR.PATCH, inteiros não-negativos, sem zeros à esquerda.
_SEMVER_RE = re.compile(r"^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)$")
# nome/id de skill: minúsculas, segmentos separados por . _ -
_NOME_RE = re.compile(r"^[a-z][a-z0-9]*(?:[._-][a-z0-9]+)*$")
# entrypoint: caminho de módulo pontilhado com :callable opcional (NÃO é importado).
_ENTRYPOINT_RE = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*(?::[A-Za-z_][A-Za-z0-9_]*)?$"
)
# chaves permitidas em uma dependência declarada.
_DEP_KEYS_PERMITIDAS = frozenset({"name", "version"})


def versao_valida(v) -> bool:
    """True se `v` é uma string semver mínima MAJOR.MINOR.PATCH válida."""
    return isinstance(v, str) and bool(_SEMVER_RE.match(v))


def api_compativel(api_version) -> bool:
    """True se o manifesto declara exatamente a API suportada pelo host (fail-closed)."""
    return api_version == SKILL_API_VERSION


class ManifestoInvalido(ValueError):
    """Erro estruturado ao construir um SkillManifest a partir de dados inválidos."""

    def __init__(self, erros) -> None:
        self.erros = list(erros)
        super().__init__("manifesto de skill inválido: %d erro(s)" % len(self.erros))


@dataclass(frozen=True)
class SkillDependency:
    """Dependência declarada entre skills (apenas FORMA; resolução é de incremento futuro)."""

    name: str
    version: Optional[str] = None

    def to_dict(self) -> dict:
        d = {"name": self.name}
        if self.version is not None:
            d["version"] = self.version
        return d


@dataclass(frozen=True)
class SkillManifest:
    """Descrição imutável de um skill. Não referencia nem carrega o código do skill."""

    name: str
    version: str
    api_version: str
    description: str
    entrypoint: str
    capabilities: tuple = ()
    dependencies: tuple = ()
    hooks: tuple = ()

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "version": self.version,
            "api_version": self.api_version,
            "description": self.description,
            "entrypoint": self.entrypoint,
            "capabilities": list(self.capabilities),
            "dependencies": [d.to_dict() for d in self.dependencies],
            "hooks": list(self.hooks),
        }

    @classmethod
    def from_dict(cls, dados) -> "SkillManifest":
        """Valida (fail-closed) e constrói. Levanta ManifestoInvalido se inválido."""
        ok, erros = validar_manifesto(dados)
        if not ok:
            raise ManifestoInvalido(erros)
        deps = tuple(
            SkillDependency(d["name"], d.get("version"))
            for d in dados.get("dependencies", ())
        )
        return cls(
            name=dados["name"],
            version=dados["version"],
            api_version=dados["api_version"],
            description=dados["description"],
            entrypoint=dados["entrypoint"],
            capabilities=tuple(dados.get("capabilities", ())),
            dependencies=deps,
            hooks=tuple(dados.get("hooks", ())),
        )


def _erro(campo: str, codigo: str, detalhe: str) -> dict:
    return {"campo": campo, "codigo": codigo, "detalhe": detalhe}


def _codigo_dependencia(dep) -> Optional[str]:
    """Valida a FORMA de uma dependência declarada. Retorna código de erro ou None."""
    if not isinstance(dep, dict):
        return DEPENDENCIA_MALFORMADA
    if set(dep) - _DEP_KEYS_PERMITIDAS:
        return DEPENDENCIA_MALFORMADA
    nome = dep.get("name")
    if not isinstance(nome, str) or not _NOME_RE.match(nome):
        return DEPENDENCIA_MALFORMADA
    if "version" in dep and not versao_valida(dep["version"]):
        return DEPENDENCIA_MALFORMADA
    return None


def _valida_campo(campo: str, valor) -> list:
    """Valida um campo presente. Retorna lista (possivelmente vazia) de erros."""
    if campo == "name":
        if not isinstance(valor, str):
            return [_erro(campo, CAMPO_TIPO, "name deve ser string")]
        if not valor:
            return [_erro(campo, CAMPO_VAZIO, "name não pode ser vazio")]
        if not _NOME_RE.match(valor):
            return [_erro(campo, NOME_INVALIDO, "name fora do padrão de id de skill")]
        return []

    if campo == "version":
        if not isinstance(valor, str):
            return [_erro(campo, CAMPO_TIPO, "version deve ser string")]
        if not versao_valida(valor):
            return [_erro(campo, VERSAO_INVALIDA, "version não é semver MAJOR.MINOR.PATCH")]
        return []

    if campo == "api_version":
        if not isinstance(valor, str):
            return [_erro(campo, CAMPO_TIPO, "api_version deve ser string")]
        if not api_compativel(valor):
            return [_erro(campo, API_INCOMPATIVEL,
                          "api_version %r incompatível (host suporta %r)"
                          % (valor, SKILL_API_VERSION))]
        return []

    if campo == "description":
        if not isinstance(valor, str):
            return [_erro(campo, CAMPO_TIPO, "description deve ser string")]
        if not valor.strip():
            return [_erro(campo, CAMPO_VAZIO, "description não pode ser vazia")]
        return []

    if campo == "entrypoint":
        if not isinstance(valor, str):
            return [_erro(campo, CAMPO_TIPO, "entrypoint deve ser string")]
        if not valor:
            return [_erro(campo, CAMPO_VAZIO, "entrypoint não pode ser vazio")]
        if not _ENTRYPOINT_RE.match(valor):
            return [_erro(campo, ENTRYPOINT_INVALIDO, "entrypoint fora do padrão modulo[:callable]")]
        return []

    if campo == "capabilities":
        if not isinstance(valor, (list, tuple)):
            return [_erro(campo, CAMPO_TIPO, "capabilities deve ser lista")]
        erros = []
        for i, item in enumerate(valor):
            sub = "capabilities[%d]" % i
            if not isinstance(item, str):
                erros.append(_erro(sub, CAMPO_TIPO, "capability deve ser string"))
            elif item not in _CAPABILITIES_SET:
                erros.append(_erro(sub, CAPABILITY_DESCONHECIDA,
                                   "capability %r fora da allowlist" % (item,)))
        return erros

    if campo == "hooks":
        if not isinstance(valor, (list, tuple)):
            return [_erro(campo, CAMPO_TIPO, "hooks deve ser lista")]
        erros = []
        for i, item in enumerate(valor):
            sub = "hooks[%d]" % i
            if not isinstance(item, str):
                erros.append(_erro(sub, CAMPO_TIPO, "hook deve ser string"))
            elif item not in _HOOKS_SET:
                erros.append(_erro(sub, HOOK_DESCONHECIDO, "hook %r fora da allowlist" % (item,)))
        return erros

    if campo == "dependencies":
        if not isinstance(valor, (list, tuple)):
            return [_erro(campo, CAMPO_TIPO, "dependencies deve ser lista")]
        erros = []
        for i, dep in enumerate(valor):
            codigo = _codigo_dependencia(dep)
            if codigo is not None:
                erros.append(_erro("dependencies[%d]" % i, codigo, "dependência malformada"))
        return erros

    return []   # inalcançável: só campos conhecidos chegam aqui


def validar_manifesto(dados):
    """Valida um manifesto de skill (dict). PURA, determinística e FAIL-CLOSED.

    Retorna (ok: bool, erros: list[dict]). Cada erro é {"campo", "codigo", "detalhe"}.
    Não muta `dados`; não toca disco; não importa nem executa nada.
    Ordem dos erros: campos na ordem canônica, depois campos desconhecidos (ordenados).
    """
    if not isinstance(dados, dict):
        return False, [_erro("<manifesto>", CAMPO_TIPO, "manifesto deve ser um objeto/dict")]

    erros = []
    for campo in _CAMPOS_ORDEM:
        if campo not in dados:
            if campo in _CAMPOS_OBRIGATORIOS:
                erros.append(_erro(campo, CAMPO_AUSENTE, "campo obrigatório ausente"))
            continue
        erros.extend(_valida_campo(campo, dados[campo]))

    for campo in sorted(dados):
        if campo not in _CAMPOS_PERMITIDOS:
            erros.append(_erro(campo, CAMPO_DESCONHECIDO, "campo não reconhecido"))

    return (len(erros) == 0), erros
