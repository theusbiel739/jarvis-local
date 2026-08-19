"""SkillRegistry — estado local, persistente e reversível das skills (Sprint 7 — Inc. 3).

Guarda, num JSON local FORA do bundle, o ciclo de vida de cada skill:
install → enable → disable → update → rollback. O registry NÃO importa, NÃO carrega o
entrypoint e NÃO executa skill alguma (isso é de incrementos futuros / SkillManager); ele
apenas registra ESTADO. Não usa SQLite e não altera o schema (`SCHEMA_VERSION` continua 7).

Princípios (fail-closed, local-first):
  - instalar ≠ ativar: `install` deixa `installed=true, enabled=false`;
  - permissões são visíveis ANTES de habilitar (`permissoes`);
  - concessão de capability é sempre o subconjunto seguro `declared ∩ granted ∩ allowlist`
    (reutiliza `SKILL_CAPABILITIES` do Inc. 1 e `calcular_effective` do Inc. 2);
  - `update` preserva a versão anterior para `rollback`; nova capability declarada NÃO é
    concedida automaticamente;
  - escrita ATÔMICA (tmp + fsync + os.replace); falha nunca deixa JSON parcial;
  - JSON inexistente → registry vazio; corrompido/incompatível → erro estruturado, sem
    sobrescrever silenciosamente.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from typing import Optional

from .manifest import SKILL_CAPABILITIES, SkillManifest, validar_manifesto
from .host import calcular_effective

REGISTRY_VERSION = 1
_REGISTRY_FILENAME = "skills_registry.json"

# env overrides (coerentes com o projeto: JARVIS_APP_DATA_DIR é a mesma do launcher).
_ENV_REGISTRY = "JARVIS_SKILLS_REGISTRY"    # caminho de ARQUIVO explícito
_ENV_SKILLS_DIR = "JARVIS_SKILLS_DIR"       # DIRETÓRIO do registry
_ENV_APP_DATA = "JARVIS_APP_DATA_DIR"       # diretório gravável do app (fora do bundle)

_CAPS = frozenset(SKILL_CAPABILITIES)


# -- erros estruturados (nunca vazam traceback como contrato) ----------------
class SkillRegistryError(Exception):
    """Falha estruturada do registry."""


class SkillNaoInstalada(SkillRegistryError):
    """Operação sobre uma skill que não está no registry."""


class RegistryCorrompido(SkillRegistryError):
    """Arquivo de registry ilegível/estruturalmente inválido — não é sobrescrito."""


class RegistryVersaoIncompativel(RegistryCorrompido):
    """registry_version diferente do suportado — fail-closed (não migra silenciosamente)."""


class RollbackIndisponivel(SkillRegistryError):
    """Rollback pedido sem versão anterior registrada."""


class SkillJaInstalada(SkillRegistryError):
    """install de uma skill já presente com conteúdo divergente — use update()."""


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def caminho_registry_padrao(env: Optional[dict] = None) -> str:
    """Resolve o caminho do registry (fora do bundle). Precedência:
    JARVIS_SKILLS_REGISTRY (arquivo) > JARVIS_SKILLS_DIR|JARVIS_APP_DATA_DIR (dir) >
    diretório do DB (`persistence.caminho_padrao`)."""
    env = env if env is not None else os.environ
    arquivo = env.get(_ENV_REGISTRY)
    if arquivo:
        return arquivo
    diretorio = env.get(_ENV_SKILLS_DIR) or env.get(_ENV_APP_DATA)
    if diretorio:
        return os.path.join(diretorio, _REGISTRY_FILENAME)
    from ..persistence import caminho_padrao   # lazy: evita custo/ciclo de import
    return os.path.join(os.path.dirname(caminho_padrao()) or ".", _REGISTRY_FILENAME)


def _estado_vazio() -> dict:
    return {"registry_version": REGISTRY_VERSION, "skills": {}}


def _manifest_dict(manifest) -> dict:
    """Normaliza manifest (SkillManifest ou dict) para um dict VÁLIDO e serializável."""
    if isinstance(manifest, SkillManifest):
        return manifest.to_dict()
    if isinstance(manifest, dict):
        ok, erros = validar_manifesto(manifest)
        if not ok:
            raise SkillRegistryError("manifesto inválido: %d erro(s)" % len(erros))
        # round-trip por SkillManifest garante forma canônica/serializável.
        return SkillManifest.from_dict(manifest).to_dict()
    raise SkillRegistryError("manifesto deve ser SkillManifest ou dict")


def _granted_seguro(declared, solicitado) -> list:
    """Subconjunto seguro concedível: declared ∩ solicitado ∩ allowlist (ordenado)."""
    return sorted(frozenset(declared) & frozenset(solicitado) & _CAPS)


class SkillRegistry:
    """Acesso ao estado persistente das skills. Cada operação lê e reescreve o arquivo
    atomicamente, então o estado sobrevive entre instâncias/processos (local-first)."""

    def __init__(self, caminho: Optional[str] = None) -> None:
        self.caminho = caminho or caminho_registry_padrao()

    # -- persistência ----------------------------------------------------
    def _carregar(self) -> dict:
        if not os.path.exists(self.caminho):
            return _estado_vazio()
        try:
            with open(self.caminho, "r", encoding="utf-8") as f:
                dados = json.load(f)
        except (OSError, ValueError) as ex:
            raise RegistryCorrompido("registry ilegível: %s" % type(ex).__name__)
        if not isinstance(dados, dict) or not isinstance(dados.get("skills"), dict):
            raise RegistryCorrompido("estrutura de registry inválida")
        if dados.get("registry_version") != REGISTRY_VERSION:
            raise RegistryVersaoIncompativel(
                "registry_version %r != %d" % (dados.get("registry_version"), REGISTRY_VERSION))
        return dados

    def _salvar(self, estado: dict) -> None:
        """Escrita atômica: tmp no mesmo diretório → flush+fsync → os.replace. Em falha,
        o arquivo anterior permanece íntegro e um erro estruturado é levantado."""
        destino = os.path.abspath(self.caminho)
        diretorio = os.path.dirname(destino) or "."
        os.makedirs(diretorio, exist_ok=True)
        texto = json.dumps(estado, ensure_ascii=False, indent=2, sort_keys=True)
        fd, tmp = tempfile.mkstemp(prefix=".skills_registry.", suffix=".tmp", dir=diretorio)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(texto)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, destino)   # atômico no mesmo filesystem
        except OSError as ex:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            raise SkillRegistryError("falha ao persistir registry: %s" % type(ex).__name__)

    # -- leitura ---------------------------------------------------------
    def listar(self) -> list:
        return sorted(self._carregar()["skills"].keys())

    def obter(self, name: str) -> dict:
        entrada = self._carregar()["skills"].get(name)
        if entrada is None:
            raise SkillNaoInstalada("skill não instalada: %r" % name)
        return entrada

    def _manifesto_ativo(self, entrada: dict) -> dict:
        return entrada["versions"][entrada["active_version"]]["manifest"]

    def permissoes(self, name: str) -> dict:
        """Visão de permissões ANTES/depois do enable: declared, granted e effective."""
        entrada = self.obter(name)
        declared = tuple(self._manifesto_ativo(entrada).get("capabilities", ()))
        granted = tuple(entrada.get("granted_capabilities", ()))
        return {
            "name": name,
            "installed": entrada.get("installed", False),
            "enabled": entrada.get("enabled", False),
            "active_version": entrada.get("active_version"),
            "declared": tuple(sorted(declared)),
            "granted": tuple(sorted(granted)),
            "effective": calcular_effective(declared, granted),
        }

    # -- lifecycle -------------------------------------------------------
    def install(self, manifest, granted_capabilities=()) -> dict:
        """Registra a skill (installed=true, enabled=false). NÃO ativa e NÃO executa nada.
        Re-instalar a MESMA versão com manifesto idêntico é idempotente; conteúdo divergente
        → SkillJaInstalada (use update)."""
        md = _manifest_dict(manifest)
        name, versao = md["name"], md["version"]
        declared = md.get("capabilities", ())
        granted = _granted_seguro(declared, granted_capabilities)

        estado = self._carregar()
        existente = estado["skills"].get(name)
        if existente is not None:
            if (existente.get("active_version") == versao
                    and self._manifesto_ativo(existente) == md
                    and list(existente.get("granted_capabilities", [])) == granted):
                return existente   # idempotente
            raise SkillJaInstalada("skill %r já instalada — use update()" % name)

        agora = _agora()
        estado["skills"][name] = {
            "name": name,
            "installed": True,
            "enabled": False,                 # instalar ≠ ativar
            "active_version": versao,
            "previous_version": None,         # candidato a rollback (nenhum ainda)
            "versions": {versao: {"manifest": md, "registered_at": agora}},
            "granted_capabilities": granted,
            "installed_at": agora,
            "updated_at": agora,
        }
        self._salvar(estado)
        return estado["skills"][name]

    def enable(self, name: str) -> dict:
        """Marca enabled=true (apenas estado). Revalida o manifesto ativo (inclui compat de
        api_version) — inválido → erro estruturado. NÃO carrega módulo nem entrypoint."""
        estado = self._carregar()
        entrada = estado["skills"].get(name)
        if entrada is None:
            raise SkillNaoInstalada("skill não instalada: %r" % name)
        ok, erros = validar_manifesto(self._manifesto_ativo(entrada))
        if not ok:
            raise SkillRegistryError(
                "manifesto ativo inválido (%d erro(s)); enable negado" % len(erros))
        if entrada.get("enabled") is True:
            return entrada   # idempotente
        entrada["enabled"] = True
        entrada["updated_at"] = _agora()
        self._salvar(estado)
        return entrada

    def disable(self, name: str) -> dict:
        """Marca enabled=false. Idempotente; preserva versões/histórico/granted. O
        comportamento 'sem a skill' volta ao anterior (nada da skill fica ativo)."""
        estado = self._carregar()
        entrada = estado["skills"].get(name)
        if entrada is None:
            raise SkillNaoInstalada("skill não instalada: %r" % name)
        if entrada.get("enabled") is False:
            return entrada   # idempotente
        entrada["enabled"] = False
        entrada["updated_at"] = _agora()
        self._salvar(estado)
        return entrada

    def update(self, name: str, novo_manifesto) -> dict:
        """Troca a versão ativa preservando a anterior para rollback. Valida o novo
        manifesto; `name` deve casar; nova capability declarada NÃO é concedida
        automaticamente (granted conservador = granted_atual ∩ novo_declared ∩ allowlist)."""
        md = _manifest_dict(novo_manifesto)
        if md["name"] != name:
            raise SkillRegistryError(
                "update de %r com manifesto de %r — nome divergente" % (name, md["name"]))
        estado = self._carregar()
        entrada = estado["skills"].get(name)
        if entrada is None:
            raise SkillNaoInstalada("skill não instalada: %r" % name)

        nova_versao = md["version"]
        declared_novo = md.get("capabilities", ())
        granted_conservador = _granted_seguro(declared_novo, entrada.get("granted_capabilities", []))

        entrada["previous_version"] = entrada["active_version"]        # candidato a rollback
        entrada.setdefault("versions", {})[nova_versao] = {"manifest": md, "registered_at": _agora()}
        entrada["active_version"] = nova_versao
        entrada["granted_capabilities"] = granted_conservador          # sem concessão nova implícita
        entrada["updated_at"] = _agora()
        # enabled permanece como estava (update não habilita nem desabilita).
        self._salvar(estado)
        return entrada

    def rollback(self, name: str) -> dict:
        """Restaura a versão anterior (single-level) e o granted daquela versão. enabled é
        preservado. Sem versão anterior → RollbackIndisponivel. Determinístico."""
        estado = self._carregar()
        entrada = estado["skills"].get(name)
        if entrada is None:
            raise SkillNaoInstalada("skill não instalada: %r" % name)
        anterior = entrada.get("previous_version")
        if not anterior or anterior not in entrada.get("versions", {}):
            raise RollbackIndisponivel("sem versão anterior para %r" % name)

        manifesto_anterior = entrada["versions"][anterior]["manifest"]
        declared_anterior = manifesto_anterior.get("capabilities", ())
        # conservador: não aumenta capabilities — reintersecta com o declared da versão restaurada.
        entrada["granted_capabilities"] = _granted_seguro(
            declared_anterior, entrada.get("granted_capabilities", []))
        entrada["active_version"] = anterior
        entrada["previous_version"] = None        # rollback single-level
        entrada["updated_at"] = _agora()
        self._salvar(estado)
        return entrada
