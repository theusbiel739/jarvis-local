"""Montagem do currículo adaptado (Sprint 5.3, Fase D).

O currículo adaptado é **montado deterministicamente** a partir do inventário
congelado (`CandidateFacts`): cabeçalho, competências, experiências, formação,
projetos, cursos e links vêm todos do inventário — nunca são "gerados". A IA só
**reescreve texto curto** (o parágrafo de resumo e os bullets de cada
experiência), e cada reescrita é validada de volta contra os fatos: se
introduzir qualquer violação (tecnologia inexistente, nível elevado, data
alterada), o texto da IA é descartado e mantém-se o texto-fonte determinístico.

Assim, a IA nunca consegue injetar um fato: no pior caso, o currículo fica com o
texto original. Somente biblioteca padrão.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .candidate_facts import CandidateFacts, _sem_acento, normalizar_tech
from .factual_validation import validar_claims


@dataclass
class AdaptedResume:
    cabecalho: dict
    resumo_profissional: str
    competencias: list       # list[Competencia] (subconjunto ordenado do inventário)
    experiencias: list       # list[Experiencia] (todas; descrições podem ser reescritas)
    projetos: list
    formacao: list
    cursos_certificacoes: list
    links: list
    secoes_omitidas: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "cabecalho": dict(self.cabecalho),
            "resumo_profissional": self.resumo_profissional,
            "competencias": [{"nome": c.nome, "nivel": c.nivel} for c in self.competencias],
            "experiencias": [{
                "empresa": e.empresa, "cargo": e.cargo, "inicio": e.inicio, "fim": e.fim,
                "descricoes": list(e.descricoes),
            } for e in self.experiencias],
            "projetos": [{"nome": p.nome, "links": list(p.links)} for p in self.projetos],
            "formacao": [{"curso": f.curso, "instituicao": f.instituicao,
                          "inicio": f.inicio, "fim": f.fim} for f in self.formacao],
            "cursos_certificacoes": [{"nome": c.nome, "instituicao": c.instituicao}
                                     for c in self.cursos_certificacoes],
            "links": list(self.links),
            "secoes_omitidas": list(self.secoes_omitidas),
        }

    def texto(self) -> str:
        """Renderização textual simples do currículo adaptado (para exibição)."""
        linhas = []
        if self.cabecalho:
            linhas.append(" | ".join(f"{k}: {v}" for k, v in self.cabecalho.items()))
        if self.resumo_profissional:
            linhas.append("\nResumo profissional:\n" + self.resumo_profissional)
        if self.competencias:
            linhas.append("\nCompetências:\n" + ", ".join(
                f"{c.nome} ({c.nivel})" if c.nivel != "declarado" else c.nome
                for c in self.competencias))
        if self.experiencias:
            linhas.append("\nExperiência:")
            for e in self.experiencias:
                periodo = f" ({e.inicio}–{e.fim})" if (e.inicio or e.fim) else ""
                cab = " — ".join(x for x in (e.empresa, e.cargo) if x and x != "não informado")
                linhas.append(f"- {cab or 'Experiência'}{periodo}")
                for d in e.descricoes:
                    linhas.append(f"  - {d}")
        if self.formacao:
            linhas.append("\nFormação:")
            for f in self.formacao:
                periodo = f" ({f.inicio}–{f.fim})" if (f.inicio or f.fim) else ""
                inst = f" — {f.instituicao}" if f.instituicao and f.instituicao != "não informado" else ""
                linhas.append(f"- {f.curso}{inst}{periodo}")
        if self.projetos:
            linhas.append("\nProjetos:")
            for p in self.projetos:
                ls = (" " + " ".join(p.links)) if p.links else ""
                linhas.append(f"- {p.nome}{ls}")
        if self.cursos_certificacoes:
            linhas.append("\nCursos e certificações:")
            for c in self.cursos_certificacoes:
                inst = f" — {c.instituicao}" if c.instituicao else ""
                linhas.append(f"- {c.nome}{inst}")
        if self.links:
            linhas.append("\nLinks: " + " ; ".join(self.links))
        return "\n".join(linhas).strip()


def _ordenar_competencias(facts: CandidateFacts, match) -> list:
    """Todas as competências do inventário, com as relevantes à vaga primeiro."""
    relevantes = set(getattr(match, "tecnologias_comprovadas", ()) or ())
    for a in getattr(match, "aderencias", ()) or ():
        if a.tecnologia:
            relevantes.add(a.tecnologia)

    def chave(c):
        tech = normalizar_tech(c.nome)
        return (0 if (tech in relevantes or _sem_acento(c.nome) in relevantes) else 1)
    return sorted(facts.competencias, key=chave)


def _reescrever_bullets(texto_ia: str) -> list:
    linhas = []
    for ln in (texto_ia or "").splitlines():
        s = ln.strip().lstrip("-*•· ").strip()
        if s:
            linhas.append(s)
    return linhas


def montar_resume(facts: CandidateFacts, match, req, gerar=None) -> AdaptedResume:
    """Monta o `AdaptedResume` (DET) e reescreve resumo/bullets via IA, se `gerar`.

    `gerar(prompt, tag)` deve devolver texto (str) ou None em caso de falha; None
    faz o bloco cair no texto-fonte determinístico. `req` pode ser None.
    """
    tech_ausentes = getattr(match, "tecnologias_ausentes", ()) if match else ()
    cargo = getattr(req, "cargo", "") if req else ""

    competencias = _ordenar_competencias(facts, match) if match else list(facts.competencias)

    # -- resumo profissional -------------------------------------------
    resumo = facts.resumo_oficial or _resumo_sintetico(facts, competencias)
    if gerar is not None:
        aderencias = [a.tecnologia or a.requisito for a in (getattr(match, "aderencias", ()) or [])][:5]
        from .prompts import build_resumo_prompt
        ia = gerar(build_resumo_prompt(facts.resumo_oficial, aderencias, cargo), "resumo")
        if ia and not validar_claims(ia, facts, tech_ausentes):
            resumo = ia.strip()

    # -- experiências: estrutura do inventário, descrições reescritas --
    from .candidate_facts import Experiencia
    experiencias = []
    for e in facts.experiencias:
        descr = list(e.descricoes)
        if gerar is not None and e.descricoes:
            from .prompts import build_bullets_prompt
            reqs = [r.texto for r in (req.todos() if req else [])][:6]
            cab = " — ".join(x for x in (e.empresa, e.cargo) if x and x != "não informado")
            ia = gerar(build_bullets_prompt(cab, list(e.descricoes), reqs), "bullets")
            novos = _reescrever_bullets(ia) if ia else []
            if novos and not validar_claims(" ".join(novos), facts, tech_ausentes):
                descr = novos
        experiencias.append(Experiencia(id=e.id, empresa=e.empresa, cargo=e.cargo,
                                        inicio=e.inicio, fim=e.fim,
                                        descricoes=tuple(descr), evidencia=e.evidencia))

    return AdaptedResume(
        cabecalho=dict(facts.contato),
        resumo_profissional=resumo,
        competencias=competencias,
        experiencias=experiencias,
        projetos=list(facts.projetos),
        formacao=list(facts.formacao),
        cursos_certificacoes=list(facts.cursos_certificacoes),
        links=list(facts.links),
        secoes_omitidas=[],
    )


def _resumo_sintetico(facts: CandidateFacts, competencias: list) -> str:
    """Resumo determinístico mínimo quando a fonte não traz um resumo explícito.

    BUG 2 (Sprint 5.3.1): se o candidato não tem experiência profissional real, o
    resumo NÃO pode afirmar "experiência prática". Diz explicitamente que a
    experiência ainda está em formação, em vez de preencher a lacuna com
    criatividade (Princípio 2 / regra do Approval Gate factual)."""
    from .factual_validation import _tem_experiencia_profissional
    nomes = ", ".join(c.nome for c in competencias[:5])
    if _tem_experiencia_profissional(facts):
        base = "Profissional com experiência prática."
        rotulo_comp = "Competências principais"
    else:
        base = ("Perfil em formação: experiência profissional ainda em construção, "
                "com foco em aprendizado contínuo.")
        rotulo_comp = "Competências em desenvolvimento"
    if not nomes:
        return base
    return f"{base} {rotulo_comp}: {nomes}."
