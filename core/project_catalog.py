"""Project Catalog (Fase 5.3) — resolução SEGURA e EXPLÍCITA de projetos conhecidos.

Permite fluxos naturais ("Analise o TechBridge", "Abra o ByteBank") resolvendo nome/alias →
caminho CONHECIDO, SEM transformar isso em descoberta de filesystem. Princípios:

  - NÃO é scanner do Mac: só contém projetos adicionados EXPLICITAMENTE (config/ação humana).
    Nunca varre Home/Desktop/Documents/iCloud/GitHub/volumes para "encontrar" um nome.
  - Projeto desconhecido → fail-closed (não adivinha caminho).
  - Conceitualmente SEPARADO de: workspace autorizado na sessão, índice de codebase, memória
    semântica, Git e execução. Catalogado ≠ autorizado para mutação. Reusa o MESMO esquema de
    `project_id` (caminho canônico) de `workspace.py`, sem registry/boundary paralelo.
  - Persistência: arquivo JSON local, pequeno, determinístico, auditável, sem segredos. Arquivo
    corrompido → fail-closed (catálogo vazio, SEM apagar o arquivo). `ProjectCatalog(None)` é
    puramente em memória (sem I/O) — usado para manter a suíte hermética.
  - Aliases: explícitos OU derivados DETERMINISTICAMENTE do nome (sem fuzzy agressivo). Ambiguidade
    é explícita (pergunta), nunca escolha silenciosa.

Python 3.9 / stdlib. Sem dependências externas, sem rede, sem import dinâmico.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

__all__ = ["CatalogError", "CatalogEntry", "Resolucao", "ProjectCatalog",
           "caminho_catalogo_padrao"]

_ENV = "JARVIS_PROJECT_CATALOG"
_CAMINHO_PADRAO = os.path.join("data", "project_catalog.json")
_VERSAO = 1


class CatalogError(Exception):
    """Falha fail-closed do catálogo (caminho inválido, ambiguidade, catálogo corrompido)."""


def caminho_catalogo_padrao() -> str:
    """Caminho do catálogo: `JARVIS_PROJECT_CATALOG` se definido, senão data/project_catalog.json.
    Mesmo idioma de `persistence.caminho_padrao()` — reusa a convenção de diretório existente."""
    return os.environ.get(_ENV) or _CAMINHO_PADRAO


def _norm(texto: str) -> str:
    """Minúsculas + remoção de acentos (igual a developer_runtime._norm)."""
    nfkd = unicodedata.normalize("NFKD", (texto or "").lower())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _id_de_caminho(caminho_real: str) -> str:
    """project_id estável por caminho canônico — MESMO esquema de workspace._id_de_caminho."""
    return "proj-" + hashlib.sha256(caminho_real.encode("utf-8")).hexdigest()[:16]


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _camel_split(nome: str) -> str:
    """Quebra camelCase/PascalCase em palavras, de forma determinística: 'TechBridge' → 'Tech
    Bridge', 'FinanceAI' → 'Finance AI'. Não é fuzzy: só insere espaço em fronteira de caixa."""
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", nome)
    s = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    return s


def _derivar_aliases(nome: str) -> set:
    """Aliases DERIVADOS deterministicamente do nome (sem fuzzy): nome normalizado, variante sem
    espaços e variante com camelCase separado. Ex.: 'TechBridge' → {'techbridge','tech bridge'}."""
    base = _norm(nome)
    out = {base, base.replace(" ", "")}
    camel = _norm(_camel_split(nome))
    out.add(camel)
    out.add(camel.replace(" ", ""))
    return {a for a in out if a}


@dataclass(frozen=True)
class CatalogEntry:
    """Entrada imutável do catálogo. `caminho_canonico` é o realpath no cadastro; a disponibilidade
    é RE-checada ao vivo na resolução (um caminho pode sumir depois)."""
    project_id: str
    nome: str
    aliases: tuple
    caminho_config: str
    caminho_canonico: str
    origem: str
    cadastrado_em: str
    validado_em: str

    def chaves(self) -> set:
        """Chaves normalizadas de correspondência: nome + aliases explícitos + derivados."""
        ks = {_norm(self.nome)}
        ks |= {_norm(a) for a in self.aliases}
        ks |= _derivar_aliases(self.nome)
        return {k for k in ks if k}

    def disponivel(self) -> bool:
        """Checagem AO VIVO: o caminho ainda é um diretório acessível? (read-only, sem efeito)."""
        try:
            return os.path.isdir(os.path.realpath(self.caminho_config))
        except OSError:
            return False

    def to_dict(self) -> dict:
        return {"project_id": self.project_id, "nome": self.nome, "aliases": list(self.aliases),
                "caminho_config": self.caminho_config, "caminho_canonico": self.caminho_canonico,
                "origem": self.origem, "cadastrado_em": self.cadastrado_em,
                "validado_em": self.validado_em, "disponivel": self.disponivel()}


@dataclass(frozen=True)
class Resolucao:
    """Resultado de uma resolução. `status`: encontrado | ambiguo | indisponivel | desconhecido."""
    status: str
    entrada: Optional[CatalogEntry] = None
    candidatos: tuple = ()


class ProjectCatalog:
    """Lista EXPLÍCITA de projetos conhecidos (nome/alias → caminho). Não descobre nada."""

    def __init__(self, caminho: Optional[str] = None, *, carregar: bool = True) -> None:
        """`caminho=None` → catálogo puramente em memória (sem I/O; hermético para testes).
        `caminho=<path>` → catálogo persistido em JSON nesse arquivo."""
        self.caminho = caminho
        self._entradas: dict = {}          # project_id -> CatalogEntry
        self.corrompido = False
        if caminho and carregar:
            self._carregar()

    # -- persistência ---------------------------------------------------------
    def _carregar(self) -> None:
        """Carrega do arquivo JSON. Ausente → catálogo vazio. CORROMPIDO → fail-closed: catálogo
        vazio, flag `corrompido=True` e o arquivo é PRESERVADO (nunca apagado silenciosamente)."""
        if not os.path.exists(self.caminho):
            return
        try:
            with open(self.caminho, "r", encoding="utf-8") as fh:
                dados = json.load(fh)
            entradas = dados["entradas"] if isinstance(dados, dict) else None
            if not isinstance(entradas, list):
                raise ValueError("estrutura inválida")
            carregadas = {}
            for e in entradas:
                ent = self._entry_de_dict(e)      # levanta se faltar campo → corrompido
                carregadas[ent.project_id] = ent
            self._entradas = carregadas
        except (json.JSONDecodeError, ValueError, KeyError, TypeError, OSError):
            # Fail-closed: não deduz, não apaga, não sobrescreve. Catálogo = vazio + corrompido.
            self._entradas = {}
            self.corrompido = True

    @staticmethod
    def _entry_de_dict(e: dict) -> CatalogEntry:
        return CatalogEntry(
            project_id=str(e["project_id"]), nome=str(e["nome"]),
            aliases=tuple(e.get("aliases") or ()), caminho_config=str(e["caminho_config"]),
            caminho_canonico=str(e["caminho_canonico"]), origem=str(e.get("origem") or "desconhecida"),
            cadastrado_em=str(e.get("cadastrado_em") or ""),
            validado_em=str(e.get("validado_em") or ""))

    def _salvar(self) -> None:
        """Escreve o catálogo de forma ATÔMICA (tmp + os.replace). Só quando há arquivo."""
        if not self.caminho:
            return
        if self.corrompido:
            raise CatalogError("catálogo corrompido em %r: recusando escrita para não sobrescrever"
                               % self.caminho)
        pasta = os.path.dirname(os.path.abspath(self.caminho))
        os.makedirs(pasta, exist_ok=True)
        dados = {"versao": _VERSAO, "entradas": [e.to_dict() for e in self.listar()]}
        fd, tmp = tempfile.mkstemp(prefix=".catalog-", dir=pasta)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(dados, fh, ensure_ascii=False, indent=2, sort_keys=True)
            os.replace(tmp, self.caminho)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    # -- cadastro -------------------------------------------------------------
    def adicionar(self, nome: str, caminho: str, *, aliases=(), origem: str = "manual") -> CatalogEntry:
        """Adiciona um projeto EXPLICITAMENTE. Fail-closed: caminho inexistente/não-diretório →
        CatalogError (nunca adivinha). Alias/nome que colide com OUTRO projeto → CatalogError
        (ambiguidade explícita). Re-adicionar o MESMO caminho é idempotente (atualiza a entrada)."""
        if self.corrompido:
            raise CatalogError("catálogo corrompido: resolva/descarte o arquivo antes de cadastrar")
        if not (nome or "").strip():
            raise CatalogError("nome é obrigatório")
        if not (caminho or "").strip():
            raise CatalogError("caminho é obrigatório")
        real = os.path.realpath(caminho)
        if not os.path.isdir(real):
            raise CatalogError("caminho inexistente ou não é diretório: %s" % real)
        pid = _id_de_caminho(real)
        al_norm = tuple(sorted({_norm(a) for a in aliases if (a or "").strip()}))
        nova = CatalogEntry(project_id=pid, nome=nome.strip(), aliases=al_norm,
                            caminho_config=caminho, caminho_canonico=real, origem=origem,
                            cadastrado_em=_agora(), validado_em=_agora())
        # Conflito de chaves com OUTRO projeto → ambiguidade explícita (rejeita).
        chaves_novas = nova.chaves()
        for pid_existente, ent in self._entradas.items():
            if pid_existente == pid:
                continue
            colisao = chaves_novas & ent.chaves()
            if colisao:
                raise CatalogError("alias/nome %r já resolve para o projeto %r — ambiguidade; "
                                   "use um nome/alias distinto" % (sorted(colisao)[0], ent.nome))
        self._entradas[pid] = nova
        self._salvar()
        return nova

    def remover(self, chave: str) -> bool:
        """Remove por project_id ou nome canônico. True se removeu."""
        alvo = None
        if chave in self._entradas:
            alvo = chave
        else:
            n = _norm(chave)
            for pid, ent in self._entradas.items():
                if _norm(ent.nome) == n:
                    alvo = pid
                    break
        if alvo is None:
            return False
        self._entradas.pop(alvo)
        self._salvar()
        return True

    def listar(self) -> tuple:
        return tuple(sorted(self._entradas.values(), key=lambda e: _norm(e.nome)))

    # -- resolução ------------------------------------------------------------
    def _status_de(self, ent: CatalogEntry) -> Resolucao:
        if not ent.disponivel():
            return Resolucao("indisponivel", entrada=ent)
        return Resolucao("encontrado", entrada=ent)

    def resolver(self, nome: str) -> Resolucao:
        """Resolve por nome canônico OU alias (case-insensitive, acento-insensitive). Sem fuzzy.
        Correspondência em MAIS DE UM projeto → 'ambiguo' (pergunta). Nenhum → 'desconhecido'."""
        chave = _norm(nome)
        if not chave:
            return Resolucao("desconhecido")
        casam = [e for e in self.listar() if chave in e.chaves()]
        if not casam:
            return Resolucao("desconhecido")
        if len({e.project_id for e in casam}) > 1:
            return Resolucao("ambiguo", candidatos=tuple(e.nome for e in casam))
        return self._status_de(casam[0])

    def resolver_em_texto(self, texto: str) -> Resolucao:
        """Procura no TEXTO (livre) qualquer nome/alias conhecido, como palavra/fraseado inteiro
        (sem fuzzy, sem substring agressivo). >1 projeto citado → 'ambiguo'. Nenhum →
        'desconhecido'. Um → 'encontrado'/'indisponivel' conforme disponibilidade ao vivo."""
        norm = _norm(texto)
        if not norm:
            return Resolucao("desconhecido")
        casam = []
        for ent in self.listar():
            for chave in sorted(ent.chaves(), key=len, reverse=True):
                if re.search(r"(?<![\w])" + re.escape(chave) + r"(?![\w])", norm):
                    casam.append(ent)
                    break
        if not casam:
            return Resolucao("desconhecido")
        if len({e.project_id for e in casam}) > 1:
            return Resolucao("ambiguo", candidatos=tuple(e.nome for e in casam))
        return self._status_de(casam[0])
