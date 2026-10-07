"""Candidatura Assistida — camada fina (Sprint 5.3).

Redesenho da Sprint 5.2: em vez de uma única geração longa, esta camada apenas
faz a ENTRADA/SAÍDA (ler currículo = etapa 1, resolver a vaga, reunir fontes) e
delega TODO o processamento orientado a fatos ao `ApplicationPipeline` (etapas
2–14). Os fatos são responsabilidade do Jarvis; a IA só redige; toda saída passa
por validação determinística. NÃO envia, não candidata, não persiste.

Reaproveita DocumentReader, ResearchSpecialist (vaga por link), MKB e Working
Memory. Contrato de saída mantém `tipo == "candidatura_assistida"` para o
mapeamento de eventos do Core.
"""
from __future__ import annotations

import os
import re

from .contract import Solicitacao, Resposta
from .application_pipeline import ApplicationPipeline, PipelineErro, Limites
from .candidate_facts import extrair_facts_markdown
from .document_reader import lacunas_de_falha, mensagem_de_falha
from .extrator_caminhos import caminhos_no_texto, remover_caminhos
from .specialists import _contexto_mkb, _historico_recente

_MAX_CV = 8000
_MAX_VAGA = 3000
_MAX_MKB = 1500
_SEM_LIMITE = 10 ** 9


def _secoes_perdidas(texto_full: str, texto_trunc: str) -> list:
    """Seções factuais essenciais presentes no texto completo mas perdidas após o
    truncamento (extração determinística, sem IA). Sprint 5.3.3."""
    ff = extrair_facts_markdown(texto_full)
    ft = extrair_facts_markdown(texto_trunc)
    perdidas = []
    if ff.experiencias and not ft.experiencias:
        perdidas.append("experiencias")
    if ff.formacao and not ft.formacao:
        perdidas.append("formacao")
    if ff.competencias and not ft.competencias:
        perdidas.append("competencias")
    return perdidas


class _VagaRecusada(Exception):
    """M1A.4: documento da vaga recusado (fora das pastas autorizadas, leitor seguro ausente,
    arquivo inválido) — `preparar` explica a recusa em vez de cair calado no texto livre."""

    def __init__(self, lacunas) -> None:
        super().__init__(lacunas)
        self.lacunas = list(lacunas)


class AssistedApplication:
    _URL_RE = re.compile(r'(https?://\S+)', re.IGNORECASE)
    _CMD_STOP = {"prepare", "preparar", "candidatura", "assistida", "meu", "minha",
                 "curriculo", "curriculum", "para", "vaga", "base", "monte", "gere",
                 "adapte", "pacote", "com", "esta", "este"}

    def __init__(self, ollama=None, doc_reader=None, research=None, working=None,
                 limites: Limites = None) -> None:
        self.ollama = ollama
        self.doc_reader = doc_reader
        self.research = research
        self.working = working
        self.limites = limites or Limites()

    # -- entrada principal ------------------------------------------------
    def preparar(self, sol: Solicitacao, texto_usuario: str = "") -> Resposta:
        inputs = self._inputs(texto_usuario)
        if not inputs["curriculo"]:
            return self._erro(sol, ["curriculo_ausente"],
                              "Forneça o currículo-base (PDF, DOCX, TXT ou MD).")
        rc = self.doc_reader.ler(inputs["curriculo"])
        if rc.status != "sucesso":
            return self._erro(sol, lacunas_de_falha(rc.lacunas, "documento_invalido"),
                              mensagem_de_falha(rc.lacunas, "o currículo-base")
                              or "Não consegui ler o currículo-base.")
        cv_full, *_ = rc.texto_paginado(_SEM_LIMITE)
        curriculo_texto, *_ = rc.texto_paginado(_MAX_CV)
        cv_truncado = len(curriculo_texto) < len(cv_full)
        # Truncamento explícito (Sprint 5.3.3): se atingir uma seção factual
        # essencial, retorna erro estruturado em vez de um pacote incompleto.
        if cv_truncado:
            perdidas = _secoes_perdidas(cv_full, curriculo_texto)
            if perdidas:
                return self._erro(
                    sol, ["curriculo_truncado_secao_essencial"] + perdidas,
                    f"Currículo truncado em {_MAX_CV} caracteres (original {len(cv_full)}); o corte "
                    f"removeu seção(ões) factual(is) essencial(is): {', '.join(perdidas)}. "
                    "Reduza o currículo ou mova as seções essenciais para o início.")

        try:
            vaga_full, vaga_fonte, usou_pesquisa = self._resolver_vaga(sol, texto_usuario, inputs)
        except _VagaRecusada as e:
            return self._erro(sol, lacunas_de_falha(e.lacunas, "documento_invalido"),
                              mensagem_de_falha(e.lacunas, "a descrição da vaga"))
        if not vaga_full:
            return self._erro(sol, ["vaga_ausente"],
                              "Forneça a descrição da vaga (texto, link ou documento).")
        vaga_texto = vaga_full[:_MAX_VAGA]
        vaga_truncada = len(vaga_texto) < len(vaga_full)

        truncamento = []
        if cv_truncado:
            truncamento.append({"fonte": "curriculo", "tamanho_original": len(cv_full),
                                "limite_aplicado": _MAX_CV,
                                "aviso": "Currículo truncado; pode haver perda de informações."})
        if vaga_truncada:
            truncamento.append({"fonte": "vaga", "tamanho_original": len(vaga_full),
                                "limite_aplicado": _MAX_VAGA,
                                "aviso": "Descrição da vaga truncada; pode haver perda de informações."})

        if self.ollama is None:
            return self._erro(sol, ["ia_local_nao_conectada"],
                              "A candidatura assistida depende da IA local (Ollama), não conectada.")

        # MKB (fonte adicional de fatos do próprio usuário) e histórico (só flag).
        itens = _contexto_mkb(sol)
        if itens:
            trechos = "\n".join(f"{d.get('trecho')}" for d in itens)[:_MAX_MKB]
            curriculo_texto = curriculo_texto + "\n\n" + trechos
        historico = _historico_recente(self.working, "job_hunter")

        cv_fonte = f"{rc.tipo}:{os.path.basename(inputs['curriculo'])}"
        mkb_fontes = [f"mkb:{d.get('arquivo')}" for d in itens]
        fontes = [f for f in dict.fromkeys([cv_fonte, vaga_fonte] + mkb_fontes) if f]
        flags = {"mkb_utilizada": bool(itens), "historico_utilizado": bool(historico),
                 "pesquisa_utilizada": usou_pesquisa}

        pipeline = ApplicationPipeline(self.ollama, self.limites)
        try:
            pacote = pipeline.executar(curriculo_texto, vaga_texto, fontes, flags)
        except PipelineErro as e:
            lacunas = list(e.lacunas)
            mensagem = e.mensagem
            if truncamento:   # truncamento pode ter causado a falha — sinaliza, não silencia
                lacunas = lacunas + [f"{t['fonte']}_truncado" for t in truncamento]
                mensagem += " (Atenção: houve truncamento de " + \
                    ", ".join(t["fonte"] for t in truncamento) + " — possível causa.)"
            return self._erro(sol, lacunas, mensagem)

        resultado = pacote.to_resultado()
        # Truncamento nunca é descartado silenciosamente: entra na resposta.
        resultado["truncamento"] = truncamento
        if truncamento:
            resultado["observacoes"] = [t["aviso"] for t in truncamento] + list(resultado.get("observacoes", []))
        lacunas = ["rascunho_requer_aprovacao_humana"] + (["conteudo_truncado"] if truncamento else [])

        return Resposta(
            id=sol.id, status="sucesso", confianca="media", fontes=fontes, evidencias=[],
            lacunas=lacunas,
            resultado=resultado,
            proxima_acao_sugerida={"acao": "revisar_e_aprovar_pacote", "necessidade_aprovacao": True},
        )

    # -- entradas ---------------------------------------------------------
    def _inputs(self, texto: str) -> dict:
        curriculo, vaga_doc, soltos = None, None, []
        # M1A.4: caminho sob a raiz autorizada pode ter espaço/acento (`extrator_caminhos`).
        for inicio, _fim, caminho in caminhos_no_texto(texto):
            janela = (texto[max(0, inicio - 30):inicio]).lower()
            if any(k in janela for k in ("curriculo", "currículo", "cv", "curriculum")):
                curriculo = caminho
            elif any(k in janela for k in ("vaga", "descricao", "descrição", "job")):
                vaga_doc = caminho
            else:
                soltos.append(caminho)
        if curriculo is None and soltos:
            curriculo = soltos.pop(0)
        if vaga_doc is None and soltos:
            vaga_doc = soltos.pop(0)
        return {"curriculo": curriculo, "vaga_doc": vaga_doc}

    def _resolver_vaga(self, sol, texto, inputs):
        url = self._URL_RE.search(texto or "")
        if url and self.research is not None:
            rsol = Solicitacao("pesquisa e sintese", sol.contexto_autorizado, "research", [], "baixo", False)
            rr = self.research.atender(rsol, f"pesquise sobre a vaga {url.group(1)}")
            conteudo = (rr.resultado or {}).get("conteudo")
            if rr.status in ("sucesso", "parcial") and conteudo:
                return conteudo, f"vaga_link:{url.group(1)}", True
        if inputs["vaga_doc"]:
            rv = self.doc_reader.ler(inputs["vaga_doc"])
            if rv.status == "sucesso":
                # Texto completo; o truncamento (e seu aviso) é aplicado em `preparar`.
                t, *_ = rv.texto_paginado(_SEM_LIMITE)
                return t, f"{rv.tipo}:{os.path.basename(inputs['vaga_doc'])}", False
            if mensagem_de_falha(rv.lacunas) is not None:
                raise _VagaRecusada(rv.lacunas)
        livre = self._texto_livre(texto)
        significativas = [w for w in re.findall(r"\w+", livre.lower())
                          if len(w) >= 4 and w not in self._CMD_STOP]
        if len(significativas) >= 3:
            return livre, "vaga:texto", False
        return "", "", False

    # Fronteira comando→vaga: quando a mensagem é uma INSTRUÇÃO conversacional que
    # aponta para a descrição ("prepare candidatura ... considere a descrição da vaga
    # que está em: <VAGA>"), o que segue o marcador de introdução é a vaga. Só corta
    # se houver preâmbulo de comando ANTES do marcador (senão é uma vaga colada que
    # legitimamente começa com "Vaga:"). Genérico — não hardcoda o comando.
    _VAGA_INTRO_RE = re.compile(
        r"(?i)(?:a\s+)?(?:descri[cç][aã]o\s+(?:d[ao]s?\s+)?)?vagas?\b"
        r"(?:\s+(?:que\s+est[aá]\s+em|em|abaixo|a\s+seguir|segue))*\s*[:\-–—]?\s*")
    _CMD_CUES = ("prepare", "preparar", "monte", "montar", "gere", "gerar", "gera",
                 "adapte", "adaptar", "faca", "faça", "candidatura", "curriculo",
                 "currículo", "considere", "usando")

    def _texto_livre(self, texto: str) -> str:
        t = self._URL_RE.sub(" ", texto or "")
        t = remover_caminhos(t)          # o caminho inteiro sai, mesmo com espaço
        t = " ".join(t.split()).strip()
        m = self._VAGA_INTRO_RE.search(t)
        if m and m.end() < len(t):
            antes = t[:m.start()].lower()
            if any(c in antes for c in self._CMD_CUES):     # havia comando antes do marcador
                cauda = t[m.end():].strip(" :-—–\t")
                if len(cauda) >= 12:                        # a cauda é a descrição real da vaga
                    return cauda
        return t

    # -- erro estruturado -------------------------------------------------
    def _erro(self, sol, lacunas, mensagem):
        return Resposta(
            id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
            lacunas=list(lacunas),
            resultado={"tipo": "candidatura_assistida", "mensagem": mensagem},
            proxima_acao_sugerida={"acao": "corrigir_entrada", "necessidade_aprovacao": False},
        )
