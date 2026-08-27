"""Orquestrador do pipeline de candidatura orientado a fatos (Sprint 5.3, Fase E).

Executa as 14 etapas do plano, marcando o que é determinístico (DET) e o que é
IA curta. A garantia central é estrutural: os fatos vêm do inventário congelado
(`CandidateFacts`); a IA só redige texto curto; toda saída é validada de volta.
Se a validação factual/estrutural falhar, o pacote INTEIRO é rejeitado — nunca há
candidatura parcialmente válida (regra 8 da Sprint).

Chamadas de IA são pequenas e específicas, com limite de tokens por etapa, teto
de chamadas e retry-uma-vez-menor. Falha de geração obrigatória (mensagem /
perguntas) aborta o pacote com erro estruturado. Somente biblioteca padrão.
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from .candidate_facts import extrair_facts, validar_inventario, _sem_acento, detectar_tecnologias
from .job_requirements import extrair_requisitos
from .match_analysis import comparar
from .match_categories import analisar_categorias
from .resume_builder import montar_resume
from .factual_validation import validar_pacote
from .ollama import OllamaError
from .prompts import build_mensagem_prompt, build_perguntas_prompt


# Limites por etapa (num_predict aproximado). Teto de chamadas de IA configurável.
@dataclass(frozen=True)
class Limites:
    np_extracao: int = 1024
    np_resumo: int = 300
    np_bullets: int = 200
    np_mensagem: int = 250
    np_perguntas: int = 400
    max_bullets_ia: int = 3     # nº de experiências reescritas por IA (teto de chamadas)
    retries: int = 1


class PipelineErro(Exception):
    """Falha dura numa etapa obrigatória: aborta o pacote."""
    def __init__(self, lacunas, mensagem):
        super().__init__(mensagem)
        self.lacunas = list(lacunas)
        self.mensagem = mensagem


class _Gerador:
    """Encapsula as chamadas ao Ollama com limites, retry e orçamento de bullets."""

    def __init__(self, ollama, limites: Limites):
        self.ollama = ollama
        self.lim = limites
        self.chamadas = 0
        self._bullets_restantes = limites.max_bullets_ia
        self.avisos = []

    def _chamar(self, prompt: str, num_predict: int):
        self.chamadas += 1
        self.ollama.num_predict = num_predict  # limite por etapa (herda timeout do cliente)
        return self.ollama.generate(prompt)

    def opcional(self, prompt: str, num_predict: int):
        """Reescrita não-crítica: devolve texto ou None (None → fallback determinístico)."""
        try:
            txt = self._chamar(prompt, num_predict)
            return txt if (txt and txt.strip()) else None
        except OllamaError:
            return None

    def obrigatorio(self, prompt: str, num_predict: int, etapa: str) -> str:
        """Geração obrigatória: retry-uma-vez-menor; se falhar, aborta o pacote."""
        tentativas = self.lim.retries + 1
        np = num_predict
        ultimo = ""
        for i in range(tentativas):
            try:
                txt = self._chamar(prompt, np)
                if txt and txt.strip():
                    return txt.strip()
                ultimo = "resposta vazia"
            except OllamaError as e:
                ultimo = str(e)
            np = max(96, np // 2)   # retry com saída menor
        raise PipelineErro([f"etapa_falhou:{etapa}", "ia_local_indisponivel"],
                           f"Falha na etapa '{etapa}' após {tentativas} tentativas ({ultimo}).")

    def gerar_bloco(self, prompt: str, tag: str):
        """Callable passado ao resume_builder. Respeita o orçamento de bullets."""
        if tag == "resumo":
            return self.opcional(prompt, self.lim.np_resumo)
        if tag == "bullets":
            if self._bullets_restantes <= 0:
                return None
            self._bullets_restantes -= 1
            return self.opcional(prompt, self.lim.np_bullets)
        return None


@dataclass
class ApplicationPackage:
    vaga: str
    resumo_vaga: str
    requisitos: dict
    match: dict
    match_categorias: dict
    compatibilidade: str
    pontos_fortes: list
    gaps: list
    lacunas: list
    curriculo_adaptado: str
    curriculo_adaptado_estruturado: dict
    mensagem_apresentacao: str
    perguntas_entrevista: list
    recomendacoes: list
    fontes: list
    validacao: dict
    tempos: dict
    observacoes: list
    tempo_geracao_s: float
    flags: dict = field(default_factory=dict)

    def to_resultado(self) -> dict:
        aviso = ("RASCUNHO gerado a partir das suas fontes, com proteção factual "
                 "determinística. Nada foi enviado. Revise antes de usar.")
        return {
            "tipo": "candidatura_assistida",
            "vaga": self.vaga[:500],
            "resumo_vaga": self.resumo_vaga,
            "requisitos": self.requisitos,
            "match": self.match,
            "match_categorias": self.match_categorias,
            "compatibilidade": self.compatibilidade,
            "pontos_fortes": self.pontos_fortes,
            "gaps": self.gaps,
            "lacunas": self.lacunas,
            "curriculo_adaptado": self.curriculo_adaptado,
            "curriculo_adaptado_estruturado": self.curriculo_adaptado_estruturado,
            "mensagem_apresentacao": self.mensagem_apresentacao,
            "perguntas_entrevista": self.perguntas_entrevista,
            "recomendacoes": self.recomendacoes,
            "fontes": self.fontes,
            "validacao": self.validacao,
            "tempos": self.tempos,
            "requer_aprovacao_humana": True,
            "rascunho_incompleto": self.flags.get("rascunho_incompleto", False),
            "qualidade_issues": self.flags.get("qualidade_issues", []),
            "aviso": aviso,
            "observacoes": [aviso] + list(self.observacoes),
            "tempo_geracao_s": self.tempo_geracao_s,
            "mkb_utilizada": self.flags.get("mkb_utilizada", False),
            "historico_utilizado": self.flags.get("historico_utilizado", False),
            "pesquisa_utilizada": self.flags.get("pesquisa_utilizada", False),
            "mensagem": "Pacote de candidatura assistida gerado (rascunho para revisão humana).",
        }


# Rótulos vazios que a IA às vezes emite ("Pergunta 1:", "Questão 2 -"). Nunca são
# perguntas: removidos no parse (Bloqueador QA Sprint 11, item 5).
_PERGUNTA_PREFIXO_RE = re.compile(r"^\s*(?:pergunta|quest[aã]o|q)\s*\d*\s*[:.\-)]*\s*", re.IGNORECASE)


def _perguntas_lista(texto: str) -> list:
    out = []
    for ln in (texto or "").splitlines():
        s = ln.strip().lstrip("-*•·").strip()
        s = _PERGUNTA_PREFIXO_RE.sub("", s)                 # tira rótulo "Pergunta N:" se houver
        s = s.lstrip("0123456789).:- ").strip() if s[:1].isdigit() else s
        if s and len(s) >= 8:                                # descarta rótulos vazios / fragmentos
            out.append(s)
    return out


def _recomendacoes(match) -> list:
    """Recomendações determinísticas a partir dos gaps E das tecnologias ausentes.

    Bloqueador 3 (Sprint 5.3.3): nunca declarar "perfil bem aderente" quando há
    tecnologia ausente/gap. Considera gaps estruturados + tecnologias_ausentes."""
    recs = []
    for g in match.gaps:
        if not g.presente_no_candidato:
            recs.append(f"Estudar/aprofundar: {g.tecnologia or g.requisito}")
    for t in getattr(match, "tecnologias_ausentes", ()):    # techs exigidas e não comprovadas
        rec = f"Estudar/aprofundar: {t}"
        if rec not in recs:
            recs.append(rec)
    if not recs:
        recs.append("Perfil bem aderente à vaga; revise o material antes de enviar.")
    return list(dict.fromkeys(recs))


# ---------------------------------------------------------------------------
# Bloqueador 5 (Sprint 8.1): perguntas de entrevista não podem pressupor
# experiência/projeto numa tecnologia AUSENTE. Filtro determinístico + backfill.
# ---------------------------------------------------------------------------
# Enquadramentos de APRENDIZADO/transição são permitidos mesmo citando a lacuna.
_APRENDIZADO_CUES = (
    "pretende", "aprender", "aprendera", "desenvolver", "desenvolvera", "estudar",
    "estudara", "transicao", "conhecimento", "conhecimentos", "gostaria", "planeja",
    "interesse", "evoluir", "aprofundar", "melhorar", "comecar", "iniciar",
    "se capacitar", "capacitacao", "aprendizado", "como pretende", "familiarizar",
)
# Enquadramentos que PRESSUPÕEM posse/atuação pretérita (proibidos para lacunas).
_POSSE_CUES = (
    "seu ", "sua ", "seus ", "suas ", "projeto", "experiencia", "utilizou", "usou",
    "desenvolveu", "implementou", "criou", "construiu", " fez ", "trabalhou",
    "aplicou", "domina", "dominou", "realizou", "atuou", "que voce fez",
)


def _pergunta_pressupoe_ausente(pergunta: str, ausentes) -> bool:
    """True se a pergunta pressupõe posse/atuação numa tecnologia ausente (sem um
    enquadramento de aprendizado). Determinístico, sem IA."""
    n = _sem_acento(pergunta or "")
    for tech in ausentes or ():
        t = _sem_acento(tech)
        if not t:
            continue
        for m in re.finditer(re.escape(t), n):
            janela = n[max(0, m.start() - 48):m.start()]
            if any(c in janela for c in _APRENDIZADO_CUES):
                continue                       # transição/aprendizado é permitido
            if any(c in janela for c in _POSSE_CUES):
                return True
    return False


def _perguntas_seguras(ausentes, comprovadas) -> list:
    """Perguntas determinísticas seguras (sobre aprender lacunas / transição)."""
    out = []
    for t in list(ausentes or [])[:3]:
        out.append(f"Como você pretende desenvolver seus conhecimentos em {t}?")
    comp = [c for c in (comprovadas or [])][:3]
    if comp and ausentes:
        out.append(f"Como sua experiência com {', '.join(comp)} pode ajudar na "
                   f"transição para {list(ausentes)[0]}?")
    out.append("Conte sobre um desafio técnico que você resolveu recentemente e o que aprendeu com ele.")
    return out


def _sanitizar_perguntas(perguntas, match, req_tecnologias=(), minimo: int = 4):
    """Remove perguntas inválidas e completa com perguntas seguras até `minimo`.
    Descarta (item 5 QA Sprint 11):
      - rótulos vazios / fragmentos sem substância ("Pergunta 1:");
      - perguntas OFF-TOPIC: citam uma tecnologia que NÃO está na vaga e o candidato
        também não comprovou (ex.: React.js numa vaga de Helpdesk) — mesmo em
        enquadramento de aprendizado;
      - perguntas que pressupõem posse/atuação numa tecnologia AUSENTE da vaga.
    Devolve (perguntas, descartadas)."""
    ausentes = tuple(getattr(match, "tecnologias_ausentes", ()) or ())
    comprovadas = getattr(match, "tecnologias_comprovadas", ()) or ()
    comp = {_sem_acento(c) for c in comprovadas}
    permitido = comp | {_sem_acento(t) for t in (req_tecnologias or [])}   # techs que a pergunta pode citar
    mantidas, descartadas = [], []
    for p in perguntas or []:
        s = (p or "").strip()
        if len(s) < 8 or _PERGUNTA_PREFIXO_RE.match(s) and len(_PERGUNTA_PREFIXO_RE.sub("", s)) < 8:
            descartadas.append(p); continue                 # rótulo vazio / fragmento
        techs_p = {_sem_acento(t) for t in detectar_tecnologias(p)}
        if techs_p and not techs_p <= permitido:            # cita tech fora da vaga → off-topic
            descartadas.append(p); continue
        # tecnologias citadas que o candidato não comprovou entram na guarda de posse.
        extra = tuple(t for t in detectar_tecnologias(p) if _sem_acento(t) not in comp)
        (descartadas if _pergunta_pressupoe_ausente(p, ausentes + extra) else mantidas).append(p)
    if len(mantidas) < minimo:
        for s in _perguntas_seguras(ausentes, comprovadas):
            if s not in mantidas:
                mantidas.append(s)
            if len(mantidas) >= minimo:
                break
    return mantidas, descartadas


def _resumo_vaga(req) -> str:
    partes = []
    if req.cargo:
        partes.append(req.cargo)
    if req.tecnologias_vaga:
        partes.append("stack: " + ", ".join(req.tecnologias_vaga))
    return " — ".join(partes) if partes else "Vaga informada."


class ApplicationPipeline:
    """Orquestra as 14 etapas. Recebe textos já lidos e resolvidos (leitura = etapa 1)."""

    def __init__(self, ollama, limites: Limites = None):
        self.ollama = ollama
        self.limites = limites or Limites()

    def executar(self, curriculo_texto: str, vaga_texto: str, fontes: list,
                 flags: dict = None) -> ApplicationPackage:
        tempos = {}
        t_ini = time.perf_counter()

        # Etapas 2-3: extração factual + normalização (DET; IA-constrita só se preciso).
        t = time.perf_counter()
        facts = extrair_facts(curriculo_texto, self.ollama)
        tempos["extracao"] = round(time.perf_counter() - t, 2)

        # Etapa 4: validação do inventário (DET) — com a fonte, para detectar
        # extração incompleta/malformada (correção 5.3).
        inv = validar_inventario(facts, curriculo_texto)
        if not inv.ok:
            raise PipelineErro(["inventario_invalido"] + [v.tipo for v in inv.violacoes],
                               "Não consegui extrair um inventário factual mínimo do currículo.")

        # Etapa 5: requisitos da vaga (DET).
        t = time.perf_counter()
        req = extrair_requisitos(vaga_texto)
        tempos["requisitos"] = round(time.perf_counter() - t, 2)

        # Etapas 6-8: comparação, aderências, lacunas (DET).
        t = time.perf_counter()
        match = comparar(facts, req)
        # Sprint 11 (Fluxo B): análise por CATEGORIAS (6 categorias explícitas, status
        # comprovado/parcial/nao_comprovado/nao_aplicavel, pesos uniformes documentados).
        # Aditiva — não altera `match`/`compatibilidade` (aderência técnica) legados.
        categorias = analisar_categorias(facts, req)
        tempos["match"] = round(time.perf_counter() - t, 2)

        gerador = _Gerador(self.ollama, self.limites)

        # Etapa 9: currículo adaptado (montagem DET + reescrita curta validada).
        t = time.perf_counter()
        resume = montar_resume(facts, match, req, gerar=gerador.gerar_bloco)
        tempos["curriculo"] = round(time.perf_counter() - t, 2)

        # Etapa 10: mensagem de apresentação (IA obrigatória, validada).
        t = time.perf_counter()
        comps_top = [c.nome for c in resume.competencias[:3]]
        nome = facts.contato.get("nome", "") if facts.contato else ""
        msg_bruta = gerador.obrigatorio(
            build_mensagem_prompt(nome, comps_top, req.cargo, ""),
            self.limites.np_mensagem, "mensagem")
        from .factual_validation import validar_claims, validar_experiencia_afirmada_texto
        # Sanitização (item 3 QA Sprint 11): a mensagem cai para o modelo factual seguro
        # se a IA introduziu fato inexistente (validar_claims) OU afirmou experiência/domínio
        # em algo sem lastro no inventário (ex.: "experiência em análise de dados" num CV que
        # não sustenta isso). Mesmo detector do gate de qualidade — não só sinaliza: substitui.
        if validar_claims(msg_bruta, facts, match.tecnologias_ausentes) or \
                validar_experiencia_afirmada_texto(msg_bruta, facts):
            mensagem = _mensagem_deterministica(nome, comps_top, req.cargo)
            gerador.avisos.append("Mensagem da IA descartada por afirmar fato/experiência sem "
                                  "lastro na fonte; usada versão factual segura.")
        else:
            mensagem = msg_bruta
        tempos["mensagem"] = round(time.perf_counter() - t, 2)

        # Etapa 11: perguntas de entrevista (IA obrigatória; não são fatos do candidato).
        t = time.perf_counter()
        # Requisitos para o prompt de perguntas. Vaga em prosa (sem "Requisitos:")
        # tem req.todos() vazio → a IA alegava "você não forneceu os requisitos".
        # Fallback determinístico: responsabilidades + tecnologias da vaga (o mesmo
        # sinal que alimenta as categorias). Nunca fica vazio quando há descrição.
        reqs_txt = [r.texto for r in req.todos()][:8]
        if not reqs_txt:
            reqs_txt = (list(req.responsabilidades)[:6] + list(req.tecnologias_vaga))[:8]
        gaps_txt = [g.requisito for g in match.gaps if not g.presente_no_candidato][:6]
        perg_bruta = gerador.obrigatorio(
            build_perguntas_prompt(reqs_txt, gaps_txt), self.limites.np_perguntas, "perguntas")
        perguntas = _perguntas_lista(perg_bruta)
        # Bloqueador 5: descarta perguntas que pressupõem tecnologia ausente e
        # completa com perguntas seguras (aprendizado/transição). Determinístico.
        perguntas, perg_descartadas = _sanitizar_perguntas(
            perguntas, match, req_tecnologias=list(req.tecnologias_vaga))
        if perg_descartadas:
            gerador.avisos.append(
                f"{len(perg_descartadas)} pergunta(s) descartada(s) por pressupor tecnologia "
                "ausente; substituídas por perguntas seguras sobre aprendizado/transição.")
        if not perguntas:
            raise PipelineErro(["etapa_falhou:perguntas"], "Não consegui gerar perguntas de entrevista.")
        tempos["perguntas"] = round(time.perf_counter() - t, 2)

        # Recomendações (DET, derivadas dos gaps).
        recomendacoes = _recomendacoes(match)

        # Etapas 12-13: validação factual + estrutural (DET).
        t = time.perf_counter()
        rep = validar_pacote(resume, mensagem, perguntas, recomendacoes, facts,
                             match.tecnologias_ausentes)
        tempos["validacao"] = round(time.perf_counter() - t, 2)
        if not rep.ok:
            raise PipelineErro(
                ["pacote_invalido"] + [f"violacao:{v.tipo}" for v in rep.violacoes],
                "Pacote rejeitado pela validação factual/estrutural: "
                + ", ".join(sorted({v.tipo for v in rep.violacoes})))

        # Etapa 14: montagem do pacote final (só com validações OK).
        pontos_fortes = [a.requisito for a in match.aderencias] or list(match.tecnologias_comprovadas)
        gaps = [g.to_dict() for g in match.gaps]
        lacunas = [g.requisito for g in match.gaps if not g.presente_no_candidato]
        # Bloqueador 2: relatório final registra os fallbacks aplicados (reescritas
        # descartadas) e os avisos da validação, sem expor raciocínio do modelo.
        observacoes = list(gerador.avisos) + list(getattr(resume, "avisos", [])) + list(rep.avisos)
        # Sprint 11 (QA C): GATE de qualidade FINAL determinístico. Placeholders `[...]`,
        # afirmações sem lastro, objetivo de candidatura anterior e perguntas off-topic →
        # RASCUNHO INCOMPLETO (nunca "pronto"). Não bloqueia a geração; sinaliza o estado.
        from .factual_validation import validar_qualidade_final
        q_issues = validar_qualidade_final(resume.texto(), mensagem, perguntas, facts,
                                           req_tecnologias=list(req.tecnologias_vaga),
                                           vaga_texto=vaga_texto)
        flags = dict(flags or {})
        flags["rascunho_incompleto"] = bool(q_issues)
        flags["qualidade_issues"] = [{"tipo": v.tipo, "campo": v.campo, "encontrado": v.encontrado}
                                     for v in q_issues]
        if q_issues:
            observacoes = observacoes + [
                "Qualidade final: " + ", ".join(sorted({v.tipo for v in q_issues}))
                + " — RASCUNHO INCOMPLETO, requer revisão humana antes de qualquer uso."]
        tempo_total = round(time.perf_counter() - t_ini, 2)

        return ApplicationPackage(
            vaga=vaga_texto,
            resumo_vaga=_resumo_vaga(req),
            requisitos={"obrigatorios": [r.texto for r in req.obrigatorios],
                        "desejaveis": [r.texto for r in req.desejaveis],
                        "diferenciais": [r.texto for r in req.diferenciais]},
            match=match.to_dict(),
            match_categorias=categorias.to_dict(),
            compatibilidade=f"{int(round(match.score * 100))}%",
            pontos_fortes=pontos_fortes,
            gaps=gaps,
            lacunas=lacunas,
            curriculo_adaptado=resume.texto(),
            curriculo_adaptado_estruturado=resume.to_dict(),
            mensagem_apresentacao=mensagem,
            perguntas_entrevista=perguntas,
            recomendacoes=recomendacoes,
            fontes=list(fontes),
            validacao=rep.to_dict(),
            tempos=tempos,
            observacoes=observacoes,
            tempo_geracao_s=tempo_total,
            flags=flags or {},
        )


def _mensagem_deterministica(nome: str, competencias_top: list, cargo: str = "") -> str:
    """Fallback determinístico da mensagem de apresentação, baseado EXCLUSIVAMENTE
    em CandidateFacts (nome + competências comprovadas).

    Correção do bug de homologação 5.3.1: não injeta mais o cargo da vaga
    (`cargo`) no texto. O cargo da vaga NÃO é um fato do candidato; quando o
    candidato não o possui (ex.: "Auxiliar Administrativo" candidatando-se a
    "Desenvolvedor"), embuti-lo fazia a validação factual acusar `cargo_inventado`
    e o pacote INTEIRO era rejeitado. A referência à vaga passa a ser genérica, o
    que mantém o fallback 100% factual e sempre aprovado na validação. O parâmetro
    `cargo` é mantido por compatibilidade de assinatura (não é mais usado)."""
    quem = f"Sou {nome} e tenho" if nome else "Tenho"
    # Sem competências comprovadas → NÃO emite a frase tautológica
    # ("competências comprovadas são: minhas competências"). Mantém factual e neutro.
    if competencias_top:
        meio = f"Minhas principais competências comprovadas são: {', '.join(competencias_top)}. "
    else:
        meio = ("Coloco à disposição minha experiência e formação, conforme o currículo, "
                "para os requisitos da vaga. ")
    return (f"{quem} grande interesse nesta vaga. " + meio +
            "Fico à disposição para conversar sobre como posso contribuir.")
