"""SkillManager — orquestrador FINO de descoberta, carregamento e execução (Sprint 7 — Inc. 4).

Junta os contratos já homologados sem reimplementá-los:
  - Registry (Inc. 3) é a ÚNICA fonte do lifecycle (installed/enabled/active_version/granted);
  - Manifesto (Inc. 1) valida forma/api_version/dependencies;
  - Host (Inc. 2) constrói o SkillContext (capabilities efetivas) e isola falhas;
  - SDK (Inc. 4) define o contrato `Skill`.

Regras fail-closed: só carrega/executa uma skill INSTALADA + ENABLED, com manifesto ativo
VÁLIDO, `api_version` compatível, entrypoint resolvível para uma `Skill`, e dependencies
satisfeitas (instaladas+enabled+versão exata quando declarada; sem ciclos). Descoberta é
SEPARADA de ativação: nunca instala, habilita ou executa nada por conta própria.

Sandbox desta sprint = capability confinement + fault isolation para código LOCAL confiável.
O import dinâmico executa código Python local; NÃO há isolamento contra plugin hostil.
Apenas stdlib (`importlib`). Sem schema novo.
"""
from __future__ import annotations

import importlib
import json
import os
import sys
from typing import Optional

from .manifest import SKILL_API_VERSION, SkillManifest, validar_manifesto
from .host import SkillHost, calcular_effective
from .sdk import Skill, e_classe_skill
from .registry import SkillRegistry, SkillNaoInstalada, _ENV_APP_DATA, _ENV_SKILLS_DIR

_MANIFEST_FILENAME = "skill.json"

# -- códigos de erro estruturados (nunca vazam traceback) --------------------
COD_NAO_INSTALADA = "skill_nao_instalada"
COD_NAO_HABILITADA = "skill_nao_habilitada"
COD_INCOMPATIVEL = "skill_incompativel"
COD_ENTRYPOINT = "entrypoint_invalido"
COD_DEP_NAO_SATISFEITA = "dependency_nao_satisfeita"
COD_DEP_CICLICA = "dependency_ciclica"
COD_CODIGO_AUSENTE = "codigo_da_skill_ausente"


class SkillManagerError(Exception):
    """Falha estruturada do Manager. `codigo` é estável; a mensagem nunca traz traceback."""

    codigo = "skill_manager_error"

    def __init__(self, motivo: str, codigo: Optional[str] = None) -> None:
        self.motivo = motivo
        if codigo is not None:
            self.codigo = codigo
        super().__init__(motivo)


class SkillNaoHabilitada(SkillManagerError):
    codigo = COD_NAO_HABILITADA


class SkillIncompativel(SkillManagerError):
    codigo = COD_INCOMPATIVEL


class EntrypointInvalido(SkillManagerError):
    codigo = COD_ENTRYPOINT


class DependencyNaoSatisfeita(SkillManagerError):
    codigo = COD_DEP_NAO_SATISFEITA


class DependencyCiclica(SkillManagerError):
    codigo = COD_DEP_CICLICA


def roots_padrao(env: Optional[dict] = None) -> list:
    """Diretórios-fonte de skills (sem criá-los): refs empacotadas + skills externas do app.
    Externas: JARVIS_SKILLS_DIR/JARVIS_APP_DATA_DIR (…/skills). Refs: core/skills/refs (Inc. 5)."""
    env = env if env is not None else os.environ
    roots = []
    refs = os.path.join(os.path.dirname(os.path.abspath(__file__)), "refs")
    if os.path.isdir(refs):
        roots.append(refs)
    base = env.get(_ENV_SKILLS_DIR) or env.get(_ENV_APP_DATA)
    if base:
        externas = os.path.join(base, "skills")
        if os.path.isdir(externas):
            roots.append(externas)
    return roots


class SkillManager:
    """Orquestrador fino. NÃO persiste estado próprio; o Registry é a fonte do lifecycle."""

    def __init__(self, registry: SkillRegistry, roots=None, *, graph_store=None,
                 hybrid_search=None, store=None, mkb_access=None) -> None:
        self.registry = registry
        self.roots = list(roots) if roots is not None else roots_padrao()
        self._host = SkillHost(graph_store=graph_store, hybrid_search=hybrid_search,
                               store=store, mkb_access=mkb_access)

    # -- descoberta (SEPARADA de ativação) -------------------------------
    def descobrir(self, *diretorios) -> list:
        """Varre `<root>/<slug>/skill.json` em ordem determinística. Valida cada manifesto;
        entradas inválidas viram resultado de erro estruturado SEM derrubar a varredura.
        NÃO instala, NÃO habilita, NÃO executa e NÃO altera o registry."""
        dirs = list(diretorios) if diretorios else self.roots
        resultados = []
        for root in dirs:
            if not os.path.isdir(root):
                continue
            for slug in sorted(os.listdir(root)):
                sub = os.path.join(root, slug)
                manifesto_path = os.path.join(sub, _MANIFEST_FILENAME)
                if not (os.path.isdir(sub) and os.path.isfile(manifesto_path)):
                    continue
                resultados.append(self._descobrir_um(root, slug, sub, manifesto_path))
        # ordem determinística total: (root, slug)
        resultados.sort(key=lambda r: (r["root"], r["slug"]))
        return resultados

    def _descobrir_um(self, root, slug, sub, manifesto_path) -> dict:
        base = {"root": root, "slug": slug, "path": sub, "manifest": None, "erro": None}
        try:
            with open(manifesto_path, "r", encoding="utf-8") as f:
                dados = json.load(f)
        except (OSError, ValueError) as ex:
            base["erro"] = {"codigo": "manifesto_ilegivel", "detalhe": type(ex).__name__}
            return base
        ok, erros = validar_manifesto(dados)
        if not ok:
            base["erro"] = {"codigo": "manifesto_invalido", "detalhe": "%d erro(s)" % len(erros)}
            return base
        base["manifest"] = dados
        base["name"] = dados["name"]
        return base

    # -- resolução de código (entrypoint → objeto) -----------------------
    def _root_para_pacote(self, top_pkg: str) -> Optional[str]:
        for root in self.roots:
            if os.path.isdir(os.path.join(root, top_pkg)):
                return root
        return None

    def _carregar_classe(self, entrypoint: str):
        """Resolve `pacote.modulo:Classe` para uma classe de Skill (importlib). Falhas de
        formato/import/atributo/tipo NÃO derrubam o Manager — viram erro estruturado."""
        if not isinstance(entrypoint, str) or entrypoint.count(":") != 1:
            raise EntrypointInvalido("entrypoint malformado: %r" % (entrypoint,))
        mod_path, obj_name = entrypoint.split(":")
        if not mod_path or not obj_name:
            raise EntrypointInvalido("entrypoint incompleto: %r" % (entrypoint,))
        top = mod_path.split(".")[0]
        root = self._root_para_pacote(top)
        inserido = False
        if root and root not in sys.path:
            sys.path.insert(0, root)
            inserido = True
        try:
            modulo = importlib.import_module(mod_path)
        except Exception as ex:   # noqa: BLE001 — import falho não pode derrubar o Manager
            raise EntrypointInvalido("import falhou (%s)" % type(ex).__name__)
        finally:
            if inserido:
                try:
                    sys.path.remove(root)
                except ValueError:
                    pass
        obj = getattr(modulo, obj_name, None)
        if obj is None:
            raise EntrypointInvalido("objeto %r inexistente no módulo" % obj_name)
        if not e_classe_skill(obj):
            raise SkillIncompativel("objeto %r não implementa o contrato Skill" % obj_name)
        return obj

    # -- estado / manifesto ativo ----------------------------------------
    def _entrada(self, name: str) -> dict:
        try:
            return self.registry.obter(name)
        except SkillNaoInstalada:
            raise SkillManagerError("skill não instalada: %r" % name, codigo=COD_NAO_INSTALADA)

    @staticmethod
    def _manifesto_ativo(entrada: dict) -> dict:
        return entrada["versions"][entrada["active_version"]]["manifest"]

    # -- dependencies (registry-based, com detecção de ciclo) ------------
    def _validar_dependencias(self, name: str, cadeia: tuple) -> None:
        if name in cadeia:
            raise DependencyCiclica("ciclo de dependência: %s" % " -> ".join(cadeia + (name,)))
        cadeia = cadeia + (name,)
        entrada = self._entrada(name)
        deps = self._manifesto_ativo(entrada).get("dependencies", [])
        for dep in sorted(deps, key=lambda d: d.get("name", "")):   # ordem determinística
            dep_name = dep.get("name")
            dep_ver = dep.get("version")
            try:
                dep_entrada = self.registry.obter(dep_name)
            except SkillNaoInstalada:
                raise DependencyNaoSatisfeita("dependência %r não instalada" % dep_name)
            if not dep_entrada.get("enabled"):
                raise DependencyNaoSatisfeita("dependência %r não habilitada" % dep_name)
            if dep_ver is not None and dep_entrada.get("active_version") != dep_ver:
                raise DependencyNaoSatisfeita(
                    "dependência %r versão %s != %s"
                    % (dep_name, dep_entrada.get("active_version"), dep_ver))
            self._validar_dependencias(dep_name, cadeia)   # recursivo: cadeia + ciclo

    # -- carga controlada -------------------------------------------------
    def carregar(self, name: str) -> Skill:
        """Valida estado/compatibilidade/dependencies e instancia a skill. Fail-closed:
        qualquer falha levanta um SkillManagerError estruturado (Manager segue vivo)."""
        entrada = self._entrada(name)
        if not entrada.get("enabled"):
            raise SkillNaoHabilitada("skill %r instalada mas desabilitada" % name)
        manifesto = self._manifesto_ativo(entrada)
        ok, erros = validar_manifesto(manifesto)
        if not ok:
            raise SkillIncompativel("manifesto ativo inválido (%d erro(s))" % len(erros))
        if manifesto.get("api_version") != SKILL_API_VERSION:
            raise SkillIncompativel(
                "api_version %r != %s" % (manifesto.get("api_version"), SKILL_API_VERSION))
        self._validar_dependencias(name, ())
        classe = self._carregar_classe(manifesto["entrypoint"])
        try:
            instancia = classe()
        except Exception as ex:   # noqa: BLE001 — instanciar não pode derrubar o Manager
            raise SkillIncompativel("falha ao instanciar (%s)" % type(ex).__name__)
        instancia.manifest = SkillManifest.from_dict(manifesto)
        return instancia

    # -- contexto (reusa Host; nunca amplia granted) ---------------------
    def _contexto(self, name: str):
        entrada = self._entrada(name)
        manifesto = self._manifesto_ativo(entrada)
        declared = manifesto.get("capabilities", ())
        granted = entrada.get("granted_capabilities", ())
        return self._host.build_context(declared, granted)

    def permissoes(self, name: str) -> dict:
        """Delega ao Registry (fonte das permissões declared/granted/effective)."""
        return self.registry.permissoes(name)

    # -- execução isolada -------------------------------------------------
    def executar(self, name: str, entrada: Optional[dict] = None):
        """Carrega e executa a skill sob fault isolation. Retorna SkillExecutionResult.
        Falhas de gating (não instalada/desabilitada/incompatível/dependência/entrypoint)
        viram resultado estruturado com `error_code` próprio; falhas do corpo da skill
        seguem o contrato homologado do Host (ERRO_CAPABILITY/ERRO_INTERNO)."""
        from .host import executar_skill, SkillExecutionResult
        try:
            skill = self.carregar(name)
            ctx = self._contexto(name)
        except SkillManagerError as ex:
            return SkillExecutionResult(False, None, ex.codigo, ex.motivo)
        return executar_skill(lambda c: skill.executar(c, entrada or {}), ctx)
