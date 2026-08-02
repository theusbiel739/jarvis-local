"""Comparação determinística candidato × vaga (Sprint 5.3, Fase B).

Produz `MatchAnalysis` inteiramente sem IA: cruza `CandidateFacts` (congelado)
com `JobRequirements`. Cada aderência aponta para uma evidência real do
inventário; cada `Gap` é um dado estruturado (substitui o antigo `[LACUNA]` em
texto). Nunca promove um requisito da vaga a competência do candidato.

Somente biblioteca padrão.
"""
from __future__ import annotations

from dataclasses import dataclass

from .candidate_facts import (
    CandidateFacts, _sem_acento, detectar_tecnologias, normalizar_tech,
)
from .job_requirements import JobRequirements, Requisito

# Pesos por classe de requisito para o cálculo de aderência (obrigatório vale
# mais que desejável, que vale mais que diferencial). Determinístico.
_PESO_CLASSE = {"obrigatorios": 3, "desejaveis": 2, "diferenciais": 1}
_PESO_TECH_VAGA = 1     # tecnologia citada só em responsabilidades/corpo da vaga


@dataclass(frozen=True)
class Aderencia:
    requisito: str
    evidencia_id: str
    nivel_candidato: str = ""
    tecnologia: str = ""


@dataclass(frozen=True)
class Gap:
    requisito: str
    presente_no_candidato: bool
    severidade: str            # baixa | media | alta
    evidencia_id: str = ""
    tecnologia: str = ""

    def to_dict(self) -> dict:
        return {
            "requisito": self.requisito,
            "presente_no_candidato": self.presente_no_candidato,
            "severidade": self.severidade,
            "evidencia_id": self.evidencia_id,
            "tecnologia": self.tecnologia,
        }


@dataclass(frozen=True)
class MatchAnalysis:
    aderencias: tuple
    gaps: tuple
    score: float
    tecnologias_comprovadas: tuple
    tecnologias_ausentes: tuple
    requisitos_sem_evidencia: tuple

    def to_dict(self) -> dict:
        return {
            "aderencias": [vars(a) for a in self.aderencias],
            "gaps": [g.to_dict() for g in self.gaps],
            "score": self.score,
            "tecnologias_comprovadas": list(self.tecnologias_comprovadas),
            "tecnologias_ausentes": list(self.tecnologias_ausentes),
            "requisitos_sem_evidencia": list(self.requisitos_sem_evidencia),
        }


def _evidencia_para_requisito(req: Requisito, facts: CandidateFacts):
    """Procura no inventário uma evidência real para o requisito. DET."""
    # 1) por tecnologia canônica
    if req.tecnologia and req.tecnologia in facts.tecnologias:
        # tenta achar a competência correspondente para citar nível/id
        for c in facts.competencias:
            if normalizar_tech(c.nome) == req.tecnologia or _sem_acento(c.nome) == req.tecnologia:
                return c.evidencia_id or f"tech:{req.tecnologia}", c.nivel, req.tecnologia
        return f"tech:{req.tecnologia}", "declarado", req.tecnologia
    # 2) por nome de competência contido no texto do requisito
    nreq = _sem_acento(req.texto)
    for c in facts.competencias:
        nome = _sem_acento(c.nome)
        if nome and len(nome) >= 3 and nome in nreq:
            return c.evidencia_id or f"comp:{c.id}", c.nivel, req.tecnologia
    # 3) por termo do requisito aparecendo em descrições de experiência
    for e in facts.experiencias:
        corpo = _sem_acento(" ".join(e.descricoes) + " " + e.cargo)
        # match de palavra técnica principal do requisito
        chave = _palavra_chave(req.texto)
        if chave and len(chave) >= 4 and chave in corpo:
            return e.evidencia or f"exp:{e.id}", "declarado", req.tecnologia
    return None, "", req.tecnologia


def _palavra_chave(texto: str) -> str:
    palavras = [w for w in _sem_acento(texto).split() if len(w) >= 4]
    return palavras[0] if palavras else ""


def _evidencia_de_tech(tech: str, facts: CandidateFacts):
    """Evidência de UMA tecnologia específica no inventário. DET.

    Bloqueador 3 (Sprint 5.3.3): cada tecnologia de um requisito multitecnologia
    é avaliada isoladamente, então aderências e gaps ficam coerentes com o score
    (que já era por tecnologia) e com tecnologias_comprovadas/ausentes."""
    if tech and tech in facts.tecnologias:
        for c in facts.competencias:
            if normalizar_tech(c.nome) == tech or _sem_acento(c.nome) == tech:
                return c.evidencia_id or f"tech:{tech}", c.nivel
        return f"tech:{tech}", "declarado"
    return None, ""


def _severidade(classe: str) -> str:
    return {"obrigatorios": "alta", "desejaveis": "media", "diferenciais": "baixa"}.get(classe, "media")


def _calcular_score(facts: CandidateFacts, req: JobRequirements,
                    classes) -> float:
    """Aderência determinística, ponderada por classe e sensível a tecnologia.

    Correção do BUG 1 (Sprint 5.3.1). O cálculo antigo contava 1 unidade por
    *linha* de requisito usando apenas a primeira tecnologia detectada, o que
    causava dois erros observados na homologação:
    - subcontagem (0% mesmo com tecnologias em comum) quando os requisitos vinham
      em prosa ou a tecnologia comum não era a `techs[0]` da linha;
    - supercontagem (100% com tecnologia faltando) quando várias tecnologias
      apareciam numa única linha e só uma delas era exigida para "atender".

    Agora cada tecnologia exigida é uma unidade avaliada individualmente contra a
    whitelist do candidato (`facts.tecnologias`); requisitos sem tecnologia (ex.:
    comportamentais) contam como uma unidade avaliada por evidência real. Cada
    unidade é ponderada pela classe do requisito. 100% determinístico, sem IA.
    """
    unidades = []            # (peso, atendido)
    techs_vistas = set()
    for classe, lista in classes:
        peso = _PESO_CLASSE.get(classe, 1)
        for r in lista:
            techs_r = detectar_tecnologias(r.texto)
            if techs_r:
                for t in techs_r:
                    techs_vistas.add(t)
                    unidades.append((peso, t in facts.tecnologias))
            else:
                ev_id, _, _ = _evidencia_para_requisito(r, facts)
                unidades.append((peso, bool(ev_id)))
    # Tecnologias da vaga citadas fora dos requisitos (ex.: só em responsabilidades)
    # ainda contam como aderência quando o candidato as possui.
    for t in req.tecnologias_vaga:
        if t not in techs_vistas:
            techs_vistas.add(t)
            unidades.append((_PESO_TECH_VAGA, t in facts.tecnologias))
    denominador = sum(p for p, _ in unidades)
    if not denominador:
        return 0.0
    numerador = sum(p for p, atendido in unidades if atendido)
    return round(numerador / denominador, 2)


def comparar(facts: CandidateFacts, req: JobRequirements) -> MatchAnalysis:
    """Compara inventário × requisitos de forma determinística."""
    aderencias, gaps, sem_evidencia = [], [], []
    classes = (("obrigatorios", req.obrigatorios),
               ("desejaveis", req.desejaveis),
               ("diferenciais", req.diferenciais))
    for classe, lista in classes:
        sev = _severidade(classe)
        for r in lista:
            techs_r = detectar_tecnologias(r.texto)
            if techs_r:
                # Requisito (mono ou multi) tecnológico: uma unidade por tecnologia.
                algum = False
                for t in techs_r:
                    ev_id, nivel = _evidencia_de_tech(t, facts)
                    if ev_id:
                        algum = True
                        aderencias.append(Aderencia(requisito=r.texto, evidencia_id=ev_id,
                                                    nivel_candidato=nivel, tecnologia=t))
                        gaps.append(Gap(requisito=r.texto, presente_no_candidato=True,
                                        severidade=sev, evidencia_id=ev_id, tecnologia=t))
                    else:
                        gaps.append(Gap(requisito=r.texto, presente_no_candidato=False,
                                        severidade=sev, evidencia_id="", tecnologia=t))
                if not algum:
                    sem_evidencia.append(r.texto)
            else:
                # Requisito sem tecnologia (ex.: comportamental): evidência única.
                ev_id, nivel, _ = _evidencia_para_requisito(r, facts)
                if ev_id:
                    aderencias.append(Aderencia(requisito=r.texto, evidencia_id=ev_id,
                                                nivel_candidato=nivel, tecnologia=r.tecnologia))
                    gaps.append(Gap(requisito=r.texto, presente_no_candidato=True,
                                    severidade=sev, evidencia_id=ev_id, tecnologia=r.tecnologia))
                else:
                    sem_evidencia.append(r.texto)
                    gaps.append(Gap(requisito=r.texto, presente_no_candidato=False,
                                    severidade=sev, evidencia_id="", tecnologia=r.tecnologia))

    tech_vaga = list(req.tecnologias_vaga)
    comprovadas = tuple(t for t in tech_vaga if t in facts.tecnologias)
    ausentes = tuple(t for t in tech_vaga if t not in facts.tecnologias)
    score = _calcular_score(facts, req, classes)

    return MatchAnalysis(
        aderencias=tuple(aderencias),
        gaps=tuple(gaps),
        score=score,
        tecnologias_comprovadas=comprovadas,
        tecnologias_ausentes=ausentes,
        requisitos_sem_evidencia=tuple(sem_evidencia),
    )
