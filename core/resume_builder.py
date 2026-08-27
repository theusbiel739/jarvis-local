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
from .factual_validation import validar_claims, validar_claims_reescrito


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
    avisos: list = field(default_factory=list)   # fallbacks aplicados (Bloqueador 2)

    def to_dict(self) -> dict:
        return {
            "cabecalho": dict(self.cabecalho),
            "resumo_profissional": self.resumo_profissional,
            "competencias": [{"nome": c.nome, "nivel": c.nivel,
                              "nivel_original": getattr(c, "nivel_original", "")}
                             for c in self.competencias],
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
                _rotulo_competencia(c) for c in self.competencias))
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


def _rotulo_competencia(c) -> str:
    """Rótulo de exibição da competência. Prioriza o TEXTO ORIGINAL do nível
    (Bug 1 do hotfix 8.1.1); senão o nível canônico (se houver); senão só o nome.
    Nunca infere/converte a expressão da fonte."""
    orig = (getattr(c, "nivel_original", "") or "").strip()
    if orig:
        return f"{c.nome} ({orig})"
    if c.nivel and c.nivel != "declarado":
        return f"{c.nome} ({c.nivel})"
    return c.nome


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
    avisos = []

    competencias = _ordenar_competencias(facts, match) if match else list(facts.competencias)

    # -- resumo profissional -------------------------------------------
    # Item 4 (QA Sprint 11): o "objetivo" do CV pode ser de uma candidatura ANTERIOR
    # (nomeia uma organização/programa que não pertence à vaga atual). Isso NÃO pode
    # vazar para o currículo adaptado nem alimentar a reescrita da IA. Detector genérico
    # (sem hardcode de empresa); se disparar, o objetivo vazado é descartado como fonte
    # e o resumo cai no determinístico neutro baseado nas competências.
    resumo_fonte = facts.resumo_oficial
    if resumo_fonte and req is not None:
        from .factual_validation import _objetivo_de_candidatura_anterior
        vaga_sig = " ".join([cargo] + [r.texto for r in (req.todos() if req else [])]
                            + list(getattr(req, "responsabilidades", ()) or []))
        if _objetivo_de_candidatura_anterior(resumo_fonte, vaga_sig):
            resumo_fonte = ""
            avisos.append("Objetivo de candidatura anterior removido do resumo; "
                          "usado resumo factual neutro baseado nas competências comprovadas.")
    resumo = resumo_fonte or _resumo_sintetico(facts, competencias)
    if gerar is not None:
        aderencias = [a.tecnologia or a.requisito for a in (getattr(match, "aderencias", ()) or [])][:5]
        from .prompts import build_resumo_prompt
        ia = gerar(build_resumo_prompt(resumo_fonte, aderencias, cargo), "resumo")
        # Bloqueador 1: além dos validadores factuais, exige grounding — a reescrita
        # não pode introduzir termo/atividade sem raiz na fonte. Se falhar, mantém o
        # resumo determinístico (fonte) e registra o fallback.
        if ia:
            v = validar_claims_reescrito(ia, facts, tech_ausentes)
            if not v:
                resumo = ia.strip()
            else:
                avisos.append("Resumo reescrito descartado (" + _tipos_violacao(v)
                              + "); mantido o texto-fonte determinístico.")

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
            # Bloqueador 1: bullets reescritos passam pelo grounding — nada de
            # atividade acrescentada. Se falhar, mantém as descrições da fonte.
            if novos:
                v = validar_claims_reescrito(" ".join(novos), facts, tech_ausentes)
                if not v:
                    descr = novos
                else:
                    avisos.append("Bullets de '" + (cab or "experiência")
                                  + "' descartados (" + _tipos_violacao(v)
                                  + "); mantidas as descrições da fonte.")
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
        avisos=avisos,
    )


def _tipos_violacao(violacoes) -> str:
    """Resumo dos TIPOS de violação (sem expor texto do modelo)."""
    return ", ".join(sorted({v.tipo for v in violacoes})) or "violação factual"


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
