"""Especialistas do Jarvis (Sprint 2.4).

Interface `Specialist` e o primeiro especialista funcional, `StudySpecialist`.

O StudySpecialist funciona SEM IA: ele identifica o tipo de estudo pedido
e responde de forma estruturada. Tarefas que não exigem IA (montar plano de
estudos) são atendidas localmente por regras. Tarefas que exigem IA (resumo,
explicação, questionário) ou leitura de PDF informam que o Ollama ainda não
está conectado — nada é inventado.

Fora de escopo (não implementado aqui): Ollama, MKB, n8n, leitura real de PDF,
upload de arquivos, memória e chamadas externas.
"""
from __future__ import annotations

from typing import Protocol
from datetime import date
import os
import re
import unicodedata

from .brain_contract import TASK_ORIGIN_USER, BrainRequest
from .proveniencia import (FONTE_ANEXO, FONTE_ARQUIVO_LOCAL, FONTE_MKB, PRODUTOR_CLAUDE,
                           PRODUTOR_LOCAL, SYSTEM_FLOW, Linhagem, derivada, sistema)
from .roteamento_conversa import RESTRICAO_TRANSFORMACAO, transformacao
from .contract import Solicitacao, Resposta
from .context_contract import CONTINUATION_CUE_RE, EXPLICIT_TOPIC_SWITCH_RE, MORE_CUE_RE
from .specialist_contract import (SpecialistBase, SpecialistResult, Evidencia, Limite)
from .ollama import OllamaError
from .prompts import (
    build_explanation_prompt, build_summary_prompt, build_quiz_prompt,
    build_research_prompt, build_career_prompt, build_study_answer_prompt,
    montar_blocos_anexos,
)
from .attachment_contract import (LACUNA_OPERACAO_NAO_SUPORTADA, LACUNA_WEB_BLOQUEADA,
                                  RESTRICAO_CONVERSA_PROTEGIDA, TEXTO_ANEXOS_TRUNCADOS,
                                  TEXTO_CLAUDE_COM_ANEXOS, TEXTO_CLAUDE_PROTEGIDA,
                                  TEXTO_PLANO_COM_ANEXOS, TEXTO_PLANO_PROTEGIDA,
                                  TEXTO_WEB_PROTEGIDA)
from .document_reader import DocumentReader, lacunas_de_falha, mensagem_de_falha
from .extrator_caminhos import primeiro_caminho
from .web_search import WebSearcher, WebSearchError, busca_bloqueada
from .candidate_facts import _sem_acento


class Specialist(Protocol):
    """Interface de um especialista.

    Recebe a Solicitação (campos do contrato) e o texto original do usuário,
    que o especialista analisa no seu domínio; devolve uma Resposta.
    """

    def atender(self, solicitacao: Solicitacao, texto_usuario: str) -> Resposta: ...


def _normalizar(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (texto or "").lower().strip())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


# -- Sprint 1.5.4 (DEC-051): Claude pela assinatura no Study, só com opt-in explícito ----
# O usuário pede NESTA mensagem começando com "@claude". Sem o marcador, nada muda (local).
_CLAUDE_OPT_IN_RE = re.compile(r"^\s*@claude\b[\s,:;.\-]*", re.IGNORECASE)
# Pergunta pública INDEPENDENTE: na dúvida, local. Posse/1ª pessoa pessoal, referência a
# documento, arquivo ou contexto anterior (demonstrativos) tornam o pedido inelegível.
_PESSOAL_RE = re.compile(r"\b(meu|minha|meus|minhas|nosso|nossa|nossos|nossas|comigo|"
                         r"me chamo|moro|trabalho na|trabalho no)\b")
_DEPENDENTE_RE = re.compile(r"\b(isso|isto|esse|essa|esses|essas|este|estes|aquilo|"
                            r"aquele|aquela|acima|abaixo|anterior|anexo|anexado|arquivo|"
                            r"documento|pdf|docx|planilha|curriculo|slide|slides|imagem|foto|"
                            r"print|texto a seguir|seguinte texto)\b")
_CLAUDE_MAX_CHARS = 400
CLAUDE_TIPOS = ("explicacao", "resposta_academica")       # só perguntas, nunca resumo/arquivo
CLAUDE_USADO = "claude"
CLAUDE_PRIVACIDADE = "claude_bloqueado_privacidade"
CLAUDE_COTA = "claude_cota_esgotada"
CLAUDE_INDISPONIVEL = "claude_indisponivel_fallback_local"
CLAUDE_DESABILITADO = "claude_desabilitado"
_RODAPE = {
    CLAUDE_PRIVACIDADE: "Claude não foi usado: o pedido não é uma pergunta pública independente.",
    CLAUDE_COTA: "Claude não foi usado: limite diário de chamadas atingido.",
    CLAUDE_INDISPONIVEL: "Claude indisponível nesta tentativa; resposta local.",
    CLAUDE_DESABILITADO: "Claude não está habilitado neste Jarvis.",
}


def extrair_opt_in_claude(texto: str):
    """("@claude ..."): (True, texto sem o marcador). Senão (False, texto intacto)."""
    m = _CLAUDE_OPT_IN_RE.match(texto or "")
    return (True, texto[m.end():]) if m else (False, texto)


def pergunta_publica_independente(texto: str) -> bool:
    norm = _normalizar(texto)
    return bool(norm) and len(norm) <= _CLAUDE_MAX_CHARS and not (
        _PESSOAL_RE.search(norm) or _DEPENDENTE_RE.search(norm)
        or CONTINUATION_CUE_RE.search(norm) or MORE_CUE_RE.search(norm))


def _estado_claude(reason: str) -> str:
    if reason == "privacy_blocked":
        return CLAUDE_PRIVACIDADE
    if reason == "quota_exhausted":
        return CLAUDE_COTA
    if reason in ("cloud_unavailable", "budget_blocked"):     # sem provider (flag/modelo)
        return CLAUDE_DESABILITADO
    return CLAUDE_INDISPONIVEL                                # circuito, timeout, erro, cota ilegível


# -- helpers compartilhados entre especialistas (reuso, sem framework) --------
# Tipo de pergunta de pesquisa → resposta proporcional + teto de tokens (latência).
_MC_ALT_RE = re.compile(r"(?im)^\s*[a-eA-E][)\.\-]\s+\S")     # linhas de alternativa "A) ..."
_MC_CUES = ("assinale", "alternativa correta", "opcao correta", "afirmacoes",
            "verdadeiro ou falso", "julgue os itens")
_DISC_CUES = ("explique", "explicar", "disserte", "discorra", "descreva", "analise",
              "comente", "compare", "disserta", "elabore")
# Sinais de CONTINUAÇÃO/follow-up: a mensagem depende do turno ANTERIOR (o histórico da
# conversa ajuda). Uma pergunta NOVA e autossuficiente NÃO traz esses sinais — e não pode
# herdar o assunto anterior (senão a resposta é contaminada pelo tópico prévio). Sem acento.
_CONTINUACAO_CUES = (
    "explique melhor", "explica melhor", "explique de novo", "explique novamente",
    "resuma novamente", "resuma isso", "resuma de novo", "de novo", "novamente",
    "detalhe isso", "detalhe mais", "mais detalhes", "mais sobre isso", "fale mais",
    "aprofunde", "aprofundar", "elabore", "continue", "continua", "sobre isso",
    "nesse caso", "nesse ponto", "esse ponto", "esse conceito", "e quanto a",
    "e a respeito", "como assim", "e sobre isso", "disso",
)
# Tetos calibrados por medição no modelo local (qwen2.5:7b ~9 tok/s): mantêm a síntese
# folgadamente abaixo do timeout do Ollama (120s), com margem p/ máquina mais lenta.
# factual≈14s, mc≈35s, discursiva≈55s medidos; NÃO é "aumentar timeout" — é limitar a geração.
_NUM_PREDICT_TIPO = {"factual": 256, "mc": 384, "discursiva": 512}


def _tipo_pergunta(texto: str) -> str:
    """Classifica a pergunta de pesquisa: 'mc' (múltipla escolha/afirmações), 'discursiva'
    (explique/analise/longa) ou 'factual' (curta e direta). Determinístico."""
    t = texto or ""
    n = _sem_acento(t.lower())
    alts = len(_MC_ALT_RE.findall(t))
    if alts >= 2 or (alts >= 1 and any(c in n for c in _MC_CUES)) or "assinale" in n:
        return "mc"
    if len(t) > 220 or any(c in n for c in _DISC_CUES):
        return "discursiva"
    return "factual"


def _contexto_mkb(sol: Solicitacao) -> list:
    ctx = sol.contexto_autorizado if isinstance(sol.contexto_autorizado, dict) else {}
    itens = ctx.get("contexto_disponivel", [])
    return itens if isinstance(itens, list) else []


def _turnos_historico(working, modulo: str, limite_itens: int = 3, max_chars: int = 300) -> list:
    """(texto, proveniência) dos turnos recentes do módulo. Reaproveita a Working Memory (já
    limitada a 5 turnos). O turno atual ainda não foi registrado quando o especialista roda, então
    não se duplica. DEC-081: a proveniência que o Runtime decidiu para aquele turno viaja junto,
    para que a resposta que o usar como contexto herde a linhagem dele (`None` = desconhecida)."""
    if not working:
        return []
    itens = []
    for inter in working.turnos:
        if modulo is not None and inter.solicitacao.modulo != modulo:   # None = qualquer módulo
            continue
        res = inter.resposta.resultado or {}
        txt = res.get("conteudo") or res.get("mensagem")
        if txt:
            itens.append((txt[:max_chars], getattr(inter, "proveniencia", None)))
    return itens[-limite_itens:]


def _historico_recente(working, modulo: str, limite_itens: int = 3, max_chars: int = 300) -> list:
    return [txt for txt, _ in _turnos_historico(working, modulo, limite_itens, max_chars)]


def _linhagem_local(usou_mkb: bool, usou_doc: bool, insumos=()) -> Linhagem:
    """DEC-081 — resposta da IA local do Study. O prompt recebe SÓ o pedido, os trechos da MKB, o
    histórico e o documento (`_BUILDERS`/`build_study_answer_prompt`): MKB e documento são fontes
    proibidas, e cada turno de histórico usado entra como insumo, com a proveniência que tinha.
    Por isso a linhagem é declarada completa."""
    fontes = set()
    if usou_mkb:
        fontes.add(FONTE_MKB)
    if usou_doc:
        fontes.add(FONTE_ARQUIVO_LOCAL)
    return Linhagem(PRODUTOR_LOCAL, frozenset(fontes), tuple(insumos), True)


def _com_texto_do_sistema(resposta: Resposta) -> Resposta:
    """Resposta que ganhou um rodapé ou aviso fixo do Jarvis: a mistura com fluxo do sistema
    entra na linhagem (DEC-081: na precedência, fonte proibida e cérebros externos vencem)."""
    if isinstance(resposta.linhagem, Linhagem):
        resposta.linhagem = resposta.linhagem.com(insumos=(SYSTEM_FLOW,))
    return resposta


# ---------------------------------------------------------------------------
# Sprint 9.3.2 — Integridade temporal da síntese de pesquisa (determinística).
# A IA local às vezes transforma um fato PASSADO em previsão futura ("Python 3.14,
# previsto para lançamento em 7 de outubro de 2025", quando a fonte diz que FOI
# lançado nessa data). Estas funções detectam contradições temporais simples,
# sem IA; se a síntese contradiz as fontes/o calendário, ela é DESCARTADA e a
# pesquisa cai num fallback ancorado diretamente nos trechos.
# ---------------------------------------------------------------------------
_MESES = {"janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5,
          "junho": 6, "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10,
          "novembro": 11, "dezembro": 12}
_DATA_DIA_MES_ANO = re.compile(
    r"\b(\d{1,2})\s+de\s+(" + "|".join(_MESES) + r")\s+de\s+(\d{4})\b")
_DATA_MES_ANO = re.compile(r"\b(" + "|".join(_MESES) + r")\s+de\s+(\d{4})\b")
_DATA_ISO = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DATA_BR = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_ANO = re.compile(r"\b(20\d{2})\b")
# Marcadores de FUTURO/previsão (texto normalizado, sem acento).
_PRED_RE = re.compile(
    r"previst[oa]s?|sera lancad|serao lancad|vai ser lancad|vao ser lancad|"
    r"a ser lancad|dever[a]? ser lancad|planejad[oa]s? para|esta previst|"
    r"lancamento previsto|previsto para|saira\b|chegara\b|sera liberad")
# Marcadores de PASSADO/lançamento efetivado nas fontes.
_PASSADO_RE = re.compile(
    r"foi lancad|foram lancad|lancad[oa]s? em|ja (esta |esto |)disponivel|"
    r"lancou|foi liberad|chegou em|disponivel desde|released|foi anunciad.*lancad")
_VERSAO_RE = re.compile(r"\b\d+\.\d+(?:\.\d+)?\b")


def _datas(texto_norm: str) -> list:
    """Extrai datas (ano, mes, dia|None) de um texto normalizado (sem acento)."""
    out = []
    for d, mes, ano in _DATA_DIA_MES_ANO.findall(texto_norm):
        out.append((int(ano), _MESES[mes], int(d)))
    for mes, ano in _DATA_MES_ANO.findall(texto_norm):
        out.append((int(ano), _MESES[mes], None))
    for ano, mm, dd in _DATA_ISO.findall(texto_norm):
        out.append((int(ano), int(mm), int(dd)))
    for dd, mm, ano in _DATA_BR.findall(texto_norm):
        if 1 <= int(mm) <= 12:
            out.append((int(ano), int(mm), int(dd)))
    for ano in _ANO.findall(texto_norm):
        out.append((int(ano), None, None))
    return out


def _passou(data_tupla, hoje: date) -> bool:
    """True se (ano, mes|None, dia|None) já ficou no passado em relação a `hoje`."""
    ano, mes, dia = data_tupla
    if ano != hoje.year:
        return ano < hoje.year
    if mes is None:
        return False                      # só o ano atual: não afirmamos passado
    if mes != hoje.month:
        return mes < hoje.month
    if dia is None:
        return False
    return dia < hoje.day


def _chaves_ano_mes(texto_norm: str) -> set:
    chaves = set()
    for ano, mes, _dia in _datas(texto_norm):
        chaves.add(f"{ano}-{mes:02d}" if mes else str(ano))
    return chaves


def validar_integridade_temporal(resposta: str, referencias: list, hoje: date = None):
    """Valida a síntese contra as fontes e o calendário. Devolve (valido, motivos).

    Contradições detectadas (determinísticas):
      - futuro_para_data_passada: a resposta prevê/planeja algo para uma data que já passou;
      - fonte_passado_resposta_futuro: a fonte diz que algo FOI lançado e a resposta o
        trata como futuro (mesma data/versão)."""
    hoje = hoje or date.today()
    resp = _normalizar(resposta or "")
    motivos = []

    # Regra 1: marcador de previsão apontando para uma data que já passou.
    for m in _PRED_RE.finditer(resp):
        janela = resp[m.start():m.start() + 90]
        if any(_passou(d, hoje) for d in _datas(janela)):
            motivos.append("futuro_para_data_passada")
            break

    # Regra 2: fonte no passado x resposta no futuro, sobre a MESMA data ou versão.
    fontes_norm = " ".join(
        _normalizar((r.get("trecho") or "") + " " + (r.get("titulo") or ""))
        for r in (referencias or []))
    if _PASSADO_RE.search(fontes_norm) and _PRED_RE.search(resp):
        datas_comuns = _chaves_ano_mes(fontes_norm) & _chaves_ano_mes(resp)
        versoes_comuns = set(_VERSAO_RE.findall(fontes_norm)) & set(_VERSAO_RE.findall(resp))
        if datas_comuns or versoes_comuns:
            motivos.append("fonte_passado_resposta_futuro")

    return (not motivos, sorted(set(motivos)))


def _fontes_divergem(referencias: list) -> bool:
    """True se, entre as fontes, umas dizem 'lançado' (passado) e outras 'previsto'
    (futuro) — divergência a ser sinalizada no fallback."""
    tem_passado = tem_futuro = False
    for r in (referencias or []):
        t = _normalizar((r.get("trecho") or "") + " " + (r.get("titulo") or ""))
        if _PASSADO_RE.search(t):
            tem_passado = True
        if _PRED_RE.search(t):
            tem_futuro = True
    return tem_passado and tem_futuro


class StudySpecialist:
    """Study Assistant — versão funcional sem IA (Sprint 2.4)."""

    modulo = "study"

    # Ação pedida (o QUE fazer). O PDF é uma FONTE, detectada à parte pelo caminho.
    _ACOES = [
        ("plano_estudos", ["plano de estudo", "plano de estudos", "cronograma", "roteiro de estudo"]),
        ("questionario", ["questionario", "quiz", "exercicio", "teste", "simulado"]),
        ("resumo", ["resum"]),
        ("explicacao", ["explic", "explique", "o que e", "entender", "conceito"]),
    ]

    # Uma função de prompt por tarefa (ver core/prompts.py).
    _BUILDERS = {
        "explicacao": build_explanation_prompt,
        "resumo": build_summary_prompt,
        "questionario": build_quiz_prompt,
    }

    def __init__(self, ollama=None, working=None, doc_reader=None, max_doc_chars: int = 8000,
                 memory=None) -> None:
        # Cliente Ollama injetado. Se None, tarefas de IA respondem "não conectada".
        self.ollama = ollama
        # Working memory disponível para consulta (histórico da conversa).
        self.working = working
        # Leitor de documentos (pdf/docx/txt/md). Construção não faz I/O.
        self.doc_reader = doc_reader or DocumentReader()
        self.max_doc_chars = max_doc_chars
        # Sprint 9.4 — MemoryEngine OPCIONAL (default None: funciona sem memória).
        self.memory = memory

    def atender(self, solicitacao: Solicitacao, texto_usuario: str = "") -> Resposta:
        # DEC-051: "@claude" no início = o usuário pede Claude NESTA mensagem (opt-in).
        claude, texto_usuario = extrair_opt_in_claude(texto_usuario)
        if RESTRICAO_CONVERSA_PROTEGIDA in (solicitacao.restricoes or ()):
            # DEC-078 — conversa protegida: tudo local. O Claude nunca é chamado (nem tentado)
            # e nada que dependa de escrita fora da conversa (plano de estudos) é atendido.
            resposta = self._atender(solicitacao, texto_usuario, claude=False, protegida=True)
            return (self._claude_recusado(resposta, TEXTO_CLAUDE_PROTEGIDA) if claude
                    else resposta)
        return self._atender(solicitacao, texto_usuario, claude)

    def _atender(self, solicitacao: Solicitacao, texto_usuario: str, claude: bool,
                 protegida: bool = False) -> Resposta:
        norm = _normalizar(texto_usuario)
        caminho_doc = self._detectar_documento(texto_usuario)
        acao = self._identificar_acao(norm)

        if acao == "plano_estudos":
            if protegida:
                return self._operacao_nao_suportada(solicitacao, TEXTO_PLANO_PROTEGIDA)
            return self._plano_estudos(solicitacao, norm, caminho_doc)
        if acao in ("resumo", "explicacao", "questionario"):
            return self._via_ollama(solicitacao, acao, texto_usuario, caminho_doc, claude=claude)
        if caminho_doc:
            # Documento citado sem ação clara: por padrão, resume.
            return self._via_ollama(solicitacao, "resumo", texto_usuario, caminho_doc,
                                    claude=claude)
        # Nenhuma OPERAÇÃO especializada foi pedida (plano/resumo/explicação/questionário/
        # PDF). Se a mensagem já é uma PERGUNTA acadêmica respondível (múltipla escolha,
        # V/F, discursiva, estudo de caso, definição, comparação, código/SQL...), responde
        # diretamente — o modo Estudos não pode ser mais limitado que o Automático. Só pede
        # detalhamento quando o pedido é realmente vago/incompleto ("me ajuda a estudar").
        if self._eh_pergunta_academica(texto_usuario):
            return self._responder_academico(solicitacao, texto_usuario, claude=claude)
        # Follow-up sem ação ("continua", "fale mais sobre o assunto"): continua a MESMA
        # atividade de estudo já atendida, se houver evidência inequívoca; senão, clarifica.
        anterior = self._atividade_para_continuar(texto_usuario, norm)
        if anterior is not None:
            acao_anterior, conteudo_anterior, prov_anterior = anterior
            pedido = (f"continuação do {self._ROTULO[acao_anterior]} anterior, trazendo pontos "
                      "novos sobre o mesmo assunto, sem repetir o que já foi dito")
            return self._via_ollama(solicitacao, acao_anterior, pedido,
                                    historico=[conteudo_anterior[:300]],
                                    insumos_historico=[prov_anterior])
        return self._indefinido(solicitacao)

    # -- M1C.3 (DEC-077): anexos da Conversa — fluxo LOCAL de documentos ------------------
    _MOTIVO_ANEXO_NAO_LIDO = {
        "pdf_sem_texto": "PDF sem texto extraível (escaneado ou só imagem)",
        "documento_sem_texto": "arquivo sem texto",
        "leitor_xml_seguro_indisponivel": "leitor seguro de DOCX/XLSX indisponível nesta instalação",
        "openpyxl_indisponivel": "leitor de planilhas indisponível nesta instalação",
        "leitor_pdf_indisponivel": "leitor de PDF indisponível nesta instalação",
    }

    def atender_anexos(self, solicitacao: Solicitacao, texto_usuario: str, anexos) -> Resposta:
        """Pedido com anexos já lidos e extraídos pelo Runtime (`AnexoExtraido`, na ordem do
        pedido). Atende só resumo, explicação, perguntas e respostas e questionário/exercícios,
        como resposta efêmera da conversa. Sempre local: `@claude` nunca chama a cloud aqui. A
        operação sai do texto DIGITADO; o texto dos anexos só entra no prompt, como dado
        delimitado. Sem MKB, sem histórico, sem `doc_reader` e sem plano persistente."""
        from .openai_general import anotar_resposta, extrair_opt_in_openai
        openai, texto_usuario = extrair_opt_in_openai(texto_usuario)
        claude, texto = extrair_opt_in_claude(texto_usuario)
        ilegivel = next((a for a in anexos if a.lacunas), None)
        if ilegivel is not None:
            resposta = self._anexo_nao_lido(solicitacao, ilegivel)
        else:
            acao = self._identificar_acao(_normalizar(texto))
            if acao == "plano_estudos":
                resposta = self._operacao_nao_suportada(solicitacao, TEXTO_PLANO_COM_ANEXOS)
            else:
                if acao == "indefinido":       # sem ação clara: pergunta → responde; senão resume
                    acao = ("resposta_academica" if self._eh_pergunta_academica(texto)
                            else "resumo")
                resposta = self._anexos_via_ollama(solicitacao, acao, texto, anexos)
        if claude:                             # pedido explícito de Claude: recusado às claras
            self._claude_recusado(resposta, TEXTO_CLAUDE_COM_ANEXOS)
        if openai:                             # M1D.4: idem para o OpenAI — anexos são locais
            anotar_resposta(resposta, "pedido_com_anexos")
        return resposta

    @staticmethod
    def _claude_recusado(resposta: Resposta, texto: str) -> Resposta:
        """`@claude` num pedido que é somente local (anexos, DEC-077; conversa protegida,
        DEC-078): o Claude não foi chamado e a resposta local diz por quê."""
        res = resposta.resultado
        res["cerebro"] = {"solicitado": "claude", "usado": "local", "estado": CLAUDE_PRIVACIDADE}
        chave = "conteudo" if isinstance(res.get("conteudo"), str) else "mensagem"
        res[chave] = res[chave].rstrip() + "\n\n" + texto
        return _com_texto_do_sistema(resposta)

    def _anexos_via_ollama(self, sol: Solicitacao, tipo: str, texto: str, anexos) -> Resposta:
        if self.ollama is None:
            return self._ia_nao_conectada(sol, tipo)
        documento = montar_blocos_anexos(anexos)
        formato = _tipo_pergunta(texto) if tipo == "resposta_academica" else None
        try:
            if formato:
                prompt = build_study_answer_prompt(texto, formato, documento=documento)
                try:
                    conteudo = self.ollama.generate(prompt,
                                                    num_predict=_NUM_PREDICT_TIPO.get(formato))
                except TypeError:
                    conteudo = self.ollama.generate(prompt)   # compat: cliente sem `num_predict`
            else:
                conteudo = self.ollama.generate(self._BUILDERS[tipo](texto, documento=documento))
        except OllamaError as e:
            return self._ia_indisponivel(sol, tipo, str(e))
        if not conteudo or not conteudo.strip():
            return self._ia_indisponivel(sol, tipo, "a IA local retornou resposta vazia")
        truncado = any(a.truncado for a in anexos)
        if truncado:                           # o Jarvis nunca afirma ter lido tudo
            conteudo = conteudo.rstrip() + "\n\n" + TEXTO_ANEXOS_TRUNCADOS
        resultado = {
            "tipo": tipo,
            "depende_ia": True,
            "como_sera_tratado": "gerado pela IA local (Ollama)",
            "mkb_utilizada": False,
            "historico_utilizado": False,
            "anexos": {"quantidade": len(anexos), "truncado": truncado},
            "conteudo": conteudo,
            "mensagem": f"Resultado ({self._ROTULO[tipo]}) gerado pela IA local (Ollama) com o "
                        "conteúdo dos anexos.",
        }
        if formato:
            resultado["formato"] = formato
        return Resposta(
            linhagem=derivada(FONTE_ANEXO),
            id=sol.id, status="sucesso", confianca="media", fontes=[], evidencias=[],
            lacunas=["conteudo_gerado_por_ia_local_sem_validacao_mkb"], resultado=resultado,
            proxima_acao_sugerida={"acao": "revisar_conteudo", "necessidade_aprovacao": False})

    def _anexo_nao_lido(self, sol: Solicitacao, anexo) -> Resposta:
        motivo = next((self._MOTIVO_ANEXO_NAO_LIDO[l] for l in anexo.lacunas
                       if l in self._MOTIVO_ANEXO_NAO_LIDO),
                      "arquivo inválido ou recusado na validação de segurança")
        return Resposta(
            linhagem=sistema(),
            id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
            lacunas=list(anexo.lacunas),
            resultado={"tipo": "anexo_nao_lido", "depende_ia": False,
                       "mensagem": f"Não consegui ler o anexo {anexo.nome} ({motivo}). Nenhum "
                                   "conteúdo dos anexos foi enviado ao modelo."},
            proxima_acao_sugerida={"acao": "reenviar_anexo", "necessidade_aprovacao": False})

    @staticmethod
    def _operacao_nao_suportada(sol: Solicitacao, mensagem: str) -> Resposta:
        return Resposta(
            linhagem=sistema(),
            id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
            lacunas=[LACUNA_OPERACAO_NAO_SUPORTADA],
            resultado={"tipo": "anexos_operacao_nao_suportada", "depende_ia": False,
                       "mensagem": mensagem},
            proxima_acao_sugerida={"acao": "reformular_pedido", "necessidade_aprovacao": False})

    # -- identificação ----------------------------------------------------
    def _identificar_acao(self, norm: str) -> str:
        for acao, termos in self._ACOES:
            if any(t in norm for t in termos):
                return acao
        # M1D.4 — transformação da resposta anterior sem assunto próprio ("agora faça uma lista",
        # "me faça 5 perguntas"): é a mesma atividade sobre o que acabou de ser respondido.
        return transformacao(norm) or "indefinido"

    # Sinais de que a mensagem já É uma pergunta acadêmica respondível (não um pedido
    # vago de "me ajuda a estudar"). Sem acento — o texto é normalizado por `_sem_acento`.
    _INTERROGATIVAS = (
        "qual", "quais", "o que", "por que", "porque", "por quê", "como", "quando",
        "onde", "quem", "diferenca", "compare", "comparar", "analise", "analisar",
        "defina", "definir", "resolva", "resolver", "responda", "verdadeiro ou falso",
        "certo ou errado", "assinale", "alternativa", "cite", "descreva", "discorra",
        "comente", "justifique", "calcule", "demonstre", "prove", "quantos", "quantas",
    )

    def _eh_pergunta_academica(self, texto: str) -> bool:
        """True quando a mensagem já traz uma pergunta/tarefa acadêmica concreta (com
        substância para responder). False para pedidos genuinamente vagos ("me ajuda a
        estudar", "quero estudar") — esses seguem para clarificação. Determinístico."""
        t = (texto or "").strip()
        if not t:
            return False
        if _MC_ALT_RE.search(t):               # alternativas "A) ... B) ..." → questão objetiva
            return True
        if "?" in t:                           # pergunta explícita
            return True
        n = _sem_acento(t.lower())
        if any(c in n for c in self._INTERROGATIVAS):
            return True
        return len(t) >= 80                    # enunciado longo (estudo de caso) tem conteúdo

    def _eh_continuacao(self, texto: str) -> bool:
        """True quando a mensagem CONTINUA o turno anterior (follow-up: 'explique melhor',
        'resuma novamente', 'detalhe isso') e o histórico da conversa é relevante. Uma
        pergunta NOVA e autossuficiente devolve False — não herda o assunto anterior.
        Determinístico: cue de continuação, ou mensagem curta com referência anafórica."""
        t = (texto or "").strip()
        if not t:
            return False
        n = _sem_acento(t.lower())
        if any(c in n for c in _CONTINUACAO_CUES) or transformacao(t) is not None:
            return True
        if len(t) <= 80:                       # curta + referência anafórica ('ele', 'isso')
            from .conversation_memory import _detectar_referencia
            if _detectar_referencia(t) is not None:
                return True
        return False

    # Ações cujo conteúdo pode ser continuado (já existentes no contrato do Study). Plano de
    # estudos fica de fora: seus follow-ups já são da memória de estudo (Sprint 9.3).
    _ACOES_CONTINUAVEIS = ("resumo", "explicacao", "questionario")
    # Palavras de um follow-up que NÃO nomeiam assunto (cues, preenchimento, "o assunto").
    _SEM_ASSUNTO = frozenset((
        "continua", "continue", "continuar", "continuando", "segue", "prossiga", "fale",
        "fala", "falar", "falando", "explique", "explica", "explicar", "explicando", "conte",
        "conta", "detalhe", "detalha", "aprofunde", "aprofundar", "elabore", "mais", "sobre",
        "assunto", "tema", "topico", "isso", "disso", "nisso", "esse", "essa", "este", "esta",
        "desse", "dessa", "deste", "desta", "ponto", "conceito", "quero", "queria", "estudar",
        "estudo", "estudando", "aprender", "por", "favor", "entao", "dai", "aqui", "mesmo",
        "pouco", "novo", "novamente", "melhor", "caso", "quanto", "respeito", "como", "assim",
        "pode", "podes", "voce", "pra", "para", "com", "uma", "uns", "umas", "dos", "das"))

    def _atividade_para_continuar(self, texto: str, norm: str):
        """(ação, conteúdo) da ÚLTIMA atividade de estudo atendida, ou None.

        Só quando: há sinal de continuação; não há troca explícita de assunto; o turno mais
        recente do domínio study (tentativas não reconhecidas pelo legado são ignoradas) foi
        um resumo/explicação/questionário bem-sucedido; e toda palavra de conteúdo do
        follow-up já aparece nesse conteúdo (senão é assunto novo ou outro assunto).
        """
        if not self.working or not self._eh_continuacao(texto):
            return None
        if EXPLICIT_TOPIC_SWITCH_RE.search(norm):
            return None
        for inter in reversed(self.working.turnos):
            sol, resp = inter.solicitacao, inter.resposta
            if getattr(sol, "intencao", None) == "intencao_nao_reconhecida":
                continue                    # tentativa não entendida não apaga o estudo
            if sol.modulo != self.modulo:
                return None                 # último domínio atendido não é Study
            res = resp.resultado if isinstance(resp.resultado, dict) else {}
            conteudo = res.get("conteudo")
            if (resp.status != "sucesso" or res.get("tipo") not in self._ACOES_CONTINUAVEIS
                    or not isinstance(conteudo, str) or not conteudo.strip()):
                return None                 # último Study não é atividade válida
            anterior = _normalizar(conteudo)
            palavras = [p for p in re.findall(r"[a-z0-9]+", norm)
                        if len(p) >= 3 and p not in self._SEM_ASSUNTO]
            if any(p not in anterior for p in palavras):
                return None                 # assunto novo/diferente escrito no follow-up
            return res["tipo"], conteudo, getattr(inter, "proveniencia", None)
        return None

    def _historico_conversa(self, texto: str) -> list:
        """Histórico do domínio study — apenas quando a mensagem é uma CONTINUAÇÃO, e SÓ o
        turno IMEDIATAMENTE anterior. Um follow-up ('explique melhor a segunda forma')
        refere-se ao último turno; puxar 3 turnos arrastava assuntos antigos não relacionados
        (contaminação). Pergunta nova e independente → [] (sem contaminação)."""
        return self._historico_conversa_linhagem(texto)[0]

    def _historico_conversa_linhagem(self, texto: str, sol=None):
        """O mesmo histórico de `_historico_conversa` e a proveniência de cada turno (DEC-081).
        M1D.4 — turno de TRANSFORMAÇÃO roteado pelo Core (`followup_transformacao`): o contexto é
        a resposta imediatamente anterior desta conversa, de QUALQUER módulo (uma pesquisa, uma
        resposta do OpenAI), com a proveniência dela."""
        if RESTRICAO_TRANSFORMACAO in (getattr(sol, "restricoes", None) or ()):
            pares = _turnos_historico(self.working, None, limite_itens=1)
            return [txt for txt, _ in pares], [prov for _, prov in pares]
        if self._eh_continuacao(texto):
            pares = _turnos_historico(self.working, "study", limite_itens=1)
            return [txt for txt, _ in pares], [prov for _, prov in pares]
        return [], []

    @classmethod
    def _detectar_documento(cls, texto: str):
        # M1A.4: sob a raiz autorizada o caminho pode ter espaço/acento (`extrator_caminhos`).
        return primeiro_caminho(texto)

    def _tema(self, norm: str) -> str:
        for prep in (" para ", " sobre ", " em "):
            if prep in norm:
                cand = norm.split(prep)[-1].strip(" .?!")
                if cand:
                    return cand
        if " de " in norm:
            cand = norm.split(" de ")[-1].strip(" .?!")
            if cand and cand not in ("estudo", "estudos"):
                return cand
        return ""

    # -- respostas por tipo ----------------------------------------------
    def _plano_estudos(self, sol: Solicitacao, norm: str, caminho_doc=None) -> Resposta:
        if caminho_doc:
            res = self.doc_reader.ler(caminho_doc)
            if res.status != "sucesso":
                return self._documento_invalido(sol, "plano_estudos", res.tipo, caminho_doc, res.lacunas)
            return self._plano_documento(sol, caminho_doc, res.tipo, res.total)
        tema = self._tema(norm)
        tema_disp = tema.title() if tema else "o tema escolhido"
        plano = [
            {"etapa": 1, "titulo": f"Fundamentos de {tema_disp}",
             "foco": "conceitos essenciais e primeiros exemplos"},
            {"etapa": 2, "titulo": "Prática guiada",
             "foco": f"exercícios curtos e diários sobre {tema_disp}"},
            {"etapa": 3, "titulo": "Aprofundamento",
             "foco": "tópicos intermediários e boas práticas"},
            {"etapa": 4, "titulo": "Projeto aplicado",
             "foco": f"construir algo pequeno usando {tema_disp} para consolidar"},
        ]
        return Resposta(
            linhagem=sistema(),
            id=sol.id,
            status="sucesso",
            confianca="media",
            fontes=[],
            evidencias=[],
            lacunas=["plano_generico_sem_personalizacao_mkb"],
            resultado={
                "tipo": "plano_estudos",
                "tema": tema_disp,
                "depende_ia": False,
                "como_sera_tratado": "gerado localmente por regras, sem IA local",
                "plano": plano,
                "cadencia_sugerida": "sessões curtas e regulares (ex.: 30–45 min/dia)",
                "mensagem": f"Plano de estudos básico para {tema_disp} gerado localmente "
                            f"(4 etapas). Sem IA nesta fase.",
            },
            proxima_acao_sugerida={
                "acao": "revisar_ou_detalhar_plano",
                "necessidade_aprovacao": False,
            },
        )

    _ROTULO = {"resumo": "resumo", "explicacao": "explicação", "questionario": "questionário",
               "resposta_academica": "resposta"}

    def _plano_documento(self, sol: Solicitacao, caminho: str, tipo: str, total: int) -> Resposta:
        # Plano determinístico (sem IA) baseado no documento.
        nome = os.path.basename(caminho)
        if total > 1:
            rotulo = "páginas" if tipo == "pdf" else "partes"
            faixas = _dividir_paginas(total, 4)
            plano = [
                {"etapa": i + 1, "titulo": f"Estudar {rotulo} {a}–{b} de {nome}",
                 "foco": "leitura ativa, anotações e dúvidas"}
                for i, (a, b) in enumerate(faixas)
            ]
        else:
            fases = [
                ("Leitura inicial", "ler {n} por inteiro, marcando dúvidas"),
                ("Releitura ativa", "reler anotando os conceitos-chave"),
                ("Prática", "exercícios e autoexplicação do conteúdo"),
                ("Síntese", "resumo próprio e revisão final"),
            ]
            plano = [{"etapa": i + 1, "titulo": t, "foco": f.format(n=nome)}
                     for i, (t, f) in enumerate(fases)]
        resultado = {
            "tipo": "plano_estudos",
            "depende_ia": False,
            "documento_utilizado": True,
            "documento": {"arquivo": nome, "tipo": tipo, "total_partes": total},
            "como_sera_tratado": "gerado localmente por regras, sem IA local",
            "plano": plano,
            "mensagem": f"Plano de estudos para o documento {nome} ({tipo}, {total} "
                        f"{'páginas' if tipo == 'pdf' else 'parte(s)'}), em {len(plano)} etapas. Sem IA.",
        }
        if tipo == "pdf":  # compatibilidade com a Sprint 4.1
            resultado["pdf_utilizada"] = True
            resultado["pdf"] = {"arquivo": nome, "total_paginas": total}
        return Resposta(
            linhagem=derivada(FONTE_ARQUIVO_LOCAL),
            id=sol.id,
            status="sucesso",
            confianca="media",
            fontes=[f"{tipo}:{nome}"],
            evidencias=[],
            lacunas=["plano_generico_sem_personalizacao_mkb"],
            resultado=resultado,
            proxima_acao_sugerida={"acao": "revisar_ou_detalhar_plano", "necessidade_aprovacao": False},
        )

    def _via_ollama(self, sol: Solicitacao, tipo: str, texto_usuario: str, caminho_doc=None,
                    historico=None, claude: bool = False, insumos_historico=None) -> Resposta:
        estado = None
        if claude:
            if caminho_doc or historico is not None:          # documento ou continuação
                estado = CLAUDE_PRIVACIDADE
            else:
                feito, estado = self._tentar_claude(sol, tipo, texto_usuario)
                if feito is not None:
                    return feito
        if estado:
            return self._anotar_claude(self._via_ollama(sol, tipo, texto_usuario, caminho_doc,
                                                        historico,
                                                        insumos_historico=insumos_historico),
                                       estado)
        if self.ollama is None:
            return self._ia_nao_conectada(sol, tipo)
        itens = _contexto_mkb(sol)
        trechos = [f"[{d.get('arquivo')}] {d.get('trecho')}" for d in itens]
        fontes = list(dict.fromkeys(f"mkb:{d.get('arquivo')}" for d in itens))
        if historico is None:
            historico, insumos_historico = self._historico_conversa_linhagem(texto_usuario, sol)
        elif insumos_historico is None:          # histórico sem proveniência conhecida
            insumos_historico = [None] * len(historico)

        doc_texto, doc_meta = None, None
        if caminho_doc:
            res = self.doc_reader.ler(caminho_doc)
            if res.status != "sucesso":
                return self._documento_invalido(sol, tipo, res.tipo, caminho_doc, res.lacunas)
            doc_texto, usadas, total, truncado = res.texto_paginado(self.max_doc_chars)
            fontes.append(f"{res.tipo}:{os.path.basename(caminho_doc)}")
            doc_meta = {"arquivo": os.path.basename(caminho_doc), "tipo": res.tipo,
                        "partes_usadas": usadas, "total_partes": total, "truncado": truncado}

        prompt = self._BUILDERS[tipo](texto_usuario, trechos, historico, doc_texto)
        try:
            conteudo = self.ollama.generate(prompt)
        except OllamaError as e:
            return self._ia_indisponivel(sol, tipo, str(e))
        return self._ia_sucesso(sol, tipo, conteudo, usou_mkb=bool(itens), fontes=fontes,
                                usou_historico=bool(historico), usou_doc=bool(doc_texto), doc_meta=doc_meta,
                                insumos=insumos_historico or ())

    def _responder_academico(self, sol: Solicitacao, texto_usuario: str,
                             claude: bool = False) -> Resposta:
        if claude:
            feito, estado = self._tentar_claude(sol, "resposta_academica", texto_usuario)
            if feito is not None:
                return feito
            return self._anotar_claude(self._responder_academico(sol, texto_usuario), estado)
        return self._responder_academico_local(sol, texto_usuario)

    def _responder_academico_local(self, sol: Solicitacao, texto_usuario: str) -> Resposta:
        """Default acadêmico: responde diretamente a pergunta, com a IA local, quando
        nenhuma operação especializada (plano/resumo/questionário/PDF) foi pedida. A
        resposta é PROPORCIONAL ao tipo da pergunta (mc/discursiva/factual), com o mesmo
        teto de tokens do research. Reutiliza MKB e histórico do domínio study."""
        if self.ollama is None:
            return self._ia_nao_conectada(sol, "resposta_academica")
        itens = _contexto_mkb(sol)
        trechos = [f"[{d.get('arquivo')}] {d.get('trecho')}" for d in itens]
        fontes = list(dict.fromkeys(f"mkb:{d.get('arquivo')}" for d in itens))
        historico, insumos_hist = self._historico_conversa_linhagem(texto_usuario, sol)
        tipo_q = _tipo_pergunta(texto_usuario)
        prompt = build_study_answer_prompt(texto_usuario, tipo_q, trechos, historico)
        try:
            try:
                conteudo = self.ollama.generate(prompt, num_predict=_NUM_PREDICT_TIPO.get(tipo_q))
            except TypeError:
                conteudo = self.ollama.generate(prompt)   # compat: cliente sem `num_predict`
        except OllamaError as e:
            return self._ia_indisponivel(sol, "resposta_academica", str(e))
        if not conteudo or not conteudo.strip():
            return self._ia_indisponivel(sol, "resposta_academica",
                                         "a IA local retornou resposta vazia")
        usou_mkb, usou_hist = bool(itens), bool(historico)
        extras = []
        if usou_hist:
            extras.append("contexto da conversa")
        if usou_mkb:
            extras.append("contexto da MKB")
        sufixo = f" (com {' e '.join(extras)})" if extras else ""
        return Resposta(
            linhagem=_linhagem_local(usou_mkb, False, insumos_hist if usou_hist else ()),
            id=sol.id,
            status="sucesso",
            confianca="media",
            fontes=fontes or [],
            evidencias=[],
            lacunas=["conteudo_gerado_por_ia_local_sem_validacao_mkb"],
            resultado={
                "tipo": "resposta_academica",
                "formato": tipo_q,                 # mc | discursiva | factual (resposta proporcional)
                "depende_ia": True,
                "como_sera_tratado": "gerado pela IA local (Ollama)",
                "mkb_utilizada": usou_mkb,
                "historico_utilizado": usou_hist,
                "documento_utilizado": False,
                "conteudo": conteudo,
                "mensagem": f"Resposta acadêmica gerada pela IA local (Ollama){sufixo}.",
            },
            proxima_acao_sugerida={"acao": "revisar_conteudo", "necessidade_aprovacao": False},
        )

    def _tentar_claude(self, sol: Solicitacao, tipo: str, texto: str):
        """DEC-051. Devolve (Resposta do Claude, None) ou (None, estado). Contexto
        ESTRUTURADO e público: só a instrução fixa do Study + a pergunta — nunca MKB,
        histórico, documento ou perfil. Uma chamada; sem geração local no Gateway."""
        gateway = getattr(self.ollama, "gateway", None)
        if gateway is None:
            return None, CLAUDE_DESABILITADO
        if tipo not in CLAUDE_TIPOS or not pergunta_publica_independente(texto):
            return None, CLAUDE_PRIVACIDADE
        tipo_q = _tipo_pergunta(texto) if tipo == "resposta_academica" else None
        tarefa = (build_study_answer_prompt(texto, tipo_q) if tipo_q
                  else self._BUILDERS[tipo](texto))
        try:
            r = gateway.think(BrainRequest(
                task=tarefa, caller="study", task_origin=TASK_ORIGIN_USER, allow_cloud=True,
                cloud_only=True, request_id=sol.id,
                max_output_tokens=_NUM_PREDICT_TIPO.get(tipo_q) if tipo_q else None))
        except Exception:  # noqa: BLE001 — qualquer falha: caminho local de sempre
            return None, CLAUDE_INDISPONIVEL
        if r.status != "success" or not r.text:
            return None, _estado_claude(r.reason)
        modelo = r.model or "Claude"
        rodape = f"\n\n— Respondido por Claude ({modelo}, assinatura)."
        resultado = {
            "tipo": tipo, "depende_ia": True,
            "como_sera_tratado": "gerado por Claude (assinatura Claude), a pedido explícito",
            "mkb_utilizada": False, "historico_utilizado": False, "documento_utilizado": False,
            "conteudo": r.text.strip() + rodape,
            "mensagem": f"{self._ROTULO[tipo].capitalize()} gerada por Claude ({modelo}).",
            "cerebro": {"solicitado": "claude", "usado": "claude", "estado": CLAUDE_USADO,
                        "modelo": modelo},
        }
        if tipo_q:
            resultado["formato"] = tipo_q
        return Resposta(id=sol.id, status="sucesso", confianca="media", fontes=[], evidencias=[],
                        linhagem=Linhagem(PRODUTOR_CLAUDE, completa=True),
                        lacunas=["conteudo_gerado_por_ia_externa_sem_validacao_mkb"],
                        resultado=resultado,
                        proxima_acao_sugerida={"acao": "revisar_conteudo",
                                               "necessidade_aprovacao": False}), None

    @staticmethod
    def _anotar_claude(resposta: Resposta, estado: str) -> Resposta:
        """Claude pedido mas não usado: a resposta é a local de sempre + o motivo visível."""
        res = resposta.resultado
        if isinstance(res, dict):
            res["cerebro"] = {"solicitado": "claude", "usado": "local", "estado": estado}
            nota = "\n\n— Respondido localmente (Ollama). " + _RODAPE.get(estado, "")
            if isinstance(res.get("conteudo"), str):
                res["conteudo"] = res["conteudo"] + nota
            elif isinstance(res.get("mensagem"), str):
                res["mensagem"] = res["mensagem"] + nota
        return _com_texto_do_sistema(resposta)

    def _ia_sucesso(self, sol: Solicitacao, tipo: str, conteudo: str,
                    usou_mkb: bool = False, fontes=None, usou_historico: bool = False,
                    usou_doc: bool = False, doc_meta=None, insumos=()) -> Resposta:
        extras = []
        if usou_doc:
            extras.append("conteúdo do documento")
        if usou_historico:
            extras.append("contexto da conversa")
        if usou_mkb:
            extras.append("contexto da MKB")
        sufixo = f" (com {' e '.join(extras)})" if extras else ""
        resultado = {
            "tipo": tipo,
            "depende_ia": True,
            "como_sera_tratado": "gerado pela IA local (Ollama)",
            "mkb_utilizada": usou_mkb,
            "historico_utilizado": usou_historico,
            "documento_utilizado": usou_doc,
            "documento": doc_meta,
            "conteudo": conteudo,
            "mensagem": f"{self._ROTULO[tipo].capitalize()} gerado pela IA local (Ollama){sufixo}.",
        }
        if usou_doc and doc_meta and doc_meta.get("tipo") == "pdf":  # compat Sprint 4.1
            resultado["pdf_utilizada"] = True
            resultado["pdf"] = {"arquivo": doc_meta["arquivo"],
                                "paginas_usadas": doc_meta.get("partes_usadas"),
                                "total_paginas": doc_meta.get("total_partes"),
                                "truncado": doc_meta.get("truncado")}
        return Resposta(
            linhagem=_linhagem_local(usou_mkb, usou_doc, insumos if usou_historico else ()),
            id=sol.id,
            status="sucesso",
            confianca="media",
            fontes=fontes or [],
            evidencias=[],
            lacunas=["conteudo_gerado_por_ia_local_sem_validacao_mkb"],
            resultado=resultado,
            proxima_acao_sugerida={"acao": "revisar_conteudo", "necessidade_aprovacao": False},
        )

    def _ia_indisponivel(self, sol: Solicitacao, tipo: str, motivo: str) -> Resposta:
        return Resposta(
            linhagem=sistema(),
            id=sol.id,
            status="erro",
            confianca="alta",
            fontes=[],
            evidencias=[],
            lacunas=["ia_local_indisponivel"],
            resultado={
                "tipo": tipo,
                "depende_ia": True,
                "como_sera_tratado": "requer IA local (Ollama)",
                "motivo": motivo,
                "mensagem": f"Não consegui usar a IA local para o {self._ROTULO[tipo]}: {motivo}",
            },
            proxima_acao_sugerida={"acao": "verificar_ollama", "necessidade_aprovacao": False},
        )

    def _ia_nao_conectada(self, sol: Solicitacao, tipo: str) -> Resposta:
        return Resposta(
            linhagem=sistema(),
            id=sol.id,
            status="erro",
            confianca="alta",
            fontes=[],
            evidencias=[],
            lacunas=["ia_local_nao_conectada"],
            resultado={
                "tipo": tipo,
                "depende_ia": True,
                "como_sera_tratado": "requer IA local (Ollama) para gerar conteúdo",
                "mensagem": f"Identifiquei um pedido de {self._ROTULO[tipo]}. Essa tarefa depende "
                            f"da IA local, que ainda não está conectada (Ollama).",
            },
            proxima_acao_sugerida={
                "acao": "aguardar_integracao_ollama",
                "necessidade_aprovacao": False,
            },
        )

    def _documento_invalido(self, sol: Solicitacao, tipo_tarefa: str, tipo_doc: str,
                            caminho: str, lacunas: list) -> Resposta:
        # PDF mantém a lacuna "pdf_invalido" (compat 4.1); demais usam "documento_invalido".
        # M1A.4: fora das pastas autorizadas / leitor seguro ausente viram a primária, e
        # essas recusas (e o arquivo inválido) ganham mensagem honesta.
        primaria = "pdf_invalido" if tipo_doc == "pdf" else "documento_invalido"
        motivos = ", ".join(lacunas) if lacunas else "erro de leitura"
        mensagem = mensagem_de_falha(lacunas) or (
            f"Não consegui ler o documento ({motivos}). Formatos suportados: "
            f"PDF de texto, DOCX, TXT e Markdown (escaneados/imagem não são suportados).")
        return Resposta(
            linhagem=sistema(),
            id=sol.id,
            status="erro",
            confianca="alta",
            fontes=[],
            evidencias=[],
            lacunas=lacunas_de_falha(lacunas, primaria),
            resultado={
                "tipo": tipo_tarefa,
                "depende_ia": tipo_tarefa in self._ROTULO,
                "documento_utilizado": False,
                "pdf_utilizada": False,
                "como_sera_tratado": "requer um documento legível (.pdf de texto, .docx, .txt, .md)",
                "mensagem": mensagem,
            },
            proxima_acao_sugerida={"acao": "verificar_documento", "necessidade_aprovacao": False},
        )

    def _indefinido(self, sol: Solicitacao) -> Resposta:
        return Resposta(
            linhagem=sistema(),
            id=sol.id,
            status="erro",
            confianca="baixa",
            fontes=[],
            evidencias=[],
            lacunas=["tipo_estudo_nao_identificado"],
            resultado={
                "tipo": "indefinido",
                "depende_ia": None,
                "como_sera_tratado": "aguardando detalhamento",
                "mensagem": "Não identifiquei o tipo de estudo. Você quer um plano de "
                            "estudos, um resumo, uma explicação, um questionário ou algo com PDF?",
            },
            proxima_acao_sugerida={
                "acao": "detalhar_pedido_de_estudo",
                "necessidade_aprovacao": False,
            },
        )


def resposta_web_bloqueada(sol: Solicitacao, tipo: str = "pesquisa_web") -> Resposta:
    """DEC-078 — conversa protegida: a web não é consultada e a resposta diz por quê."""
    return Resposta(
        id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
        linhagem=sistema(), lacunas=[LACUNA_WEB_BLOQUEADA],
        resultado={"tipo": tipo, "depende_ia": False, "mensagem": TEXTO_WEB_PROTEGIDA},
        proxima_acao_sugerida={"acao": "usar_outra_conversa", "necessidade_aprovacao": False})


class ResearchSpecialist:
    """Research Assistant — pesquisa web, compara fontes e consolida com Ollama."""

    modulo = "research"

    _PREFIXOS = [
        "o que ha de novo sobre", "o que há de novo sobre", "encontre fontes sobre",
        "encontrar fontes sobre", "encontre fontes", "novidades sobre",
        "pesquise sobre", "pesquisar sobre", "busque sobre", "buscar sobre",
        "pesquise", "pesquisar", "compare", "comparar",
    ]

    def __init__(self, ollama=None, searcher=None, working=None, max_fontes: int = 5,
                 memory=None) -> None:
        self.ollama = ollama
        self.searcher = searcher or WebSearcher()
        self.working = working
        self.max_fontes = max_fontes
        # Sprint 9.4 — MemoryEngine OPCIONAL (default None). Quando presente, registra
        # a última pesquisa via engine (efeito colateral; não altera a resposta).
        self.memory = memory

    def atender(self, solicitacao: Solicitacao, texto_usuario: str = "") -> Resposta:
        if busca_bloqueada(self.searcher):       # DEC-078: nem perfil, nem clarificação, nem web
            return resposta_web_bloqueada(solicitacao)
        consulta = self._consulta(texto_usuario)
        if not consulta:
            return self._erro(solicitacao, ["consulta_vazia"],
                              "Não identifiquei o tema da pesquisa. Diga o que pesquisar.")
        # Item 7 (QA Sprint 11): resolve referência anafórica do follow-up ("desse país",
        # "dele", "lá") usando a entidade saliente das pesquisas anteriores — preservando
        # a INTENÇÃO NOVA. Ambiguidade (2+ antecedentes) → pergunta (fail-closed).
        status_ref, consulta_res, opcoes = self._resolver_referencia(consulta)
        if status_ref == "ambiguo":
            # Registra CLARIFICAÇÃO PENDENTE: a próxima mensagem do usuário ("Guido",
            # "o primeiro"…) será interpretada como a escolha e a pergunta original
            # continua automaticamente (resolvida no JarvisCore). Fail-closed até resolver.
            if self.working is not None:
                self.working.definir_clarificacao(consulta, opcoes)
            lista = " ou ".join(opcoes)
            return self._erro(solicitacao, ["referencia_ambigua"],
                              "Sua pergunta usa uma referência que pode apontar para mais de um "
                              f"assunto anterior. Você está se referindo a {lista}?")
        consulta = consulta_res
        # Efeito colateral seguro (9.4): registra a última pesquisa no perfil, se o
        # MemoryEngine estiver injetado. Cobre todos os caminhos (inclusive erro/rede).
        if self.memory is not None:
            self.memory.registrar_pesquisa(consulta)
        # Fix QA pós-Sprint-11: a query da BUSCA é derivada dos conceitos da pergunta,
        # não o enunciado inteiro. Perguntas acadêmicas longas (aspas, quebras de linha,
        # afirmações I/II, alternativas A–E) não casam num buscador; a `consulta` completa
        # continua sendo o TÓPICO da síntese (o LLM raciocina sobre a questão inteira).
        termo_busca = self._termo_busca(consulta)
        try:
            fontes = self.searcher.buscar(termo_busca, self.max_fontes)
        except WebSearchError as e:
            return self._erro(solicitacao, ["pesquisa_web_falhou"], f"Falha na busca web: {e}")
        if not fontes:
            return self._erro(solicitacao, ["fontes_insuficientes"],
                              "Não encontrei fontes suficientes para essa pesquisa.")

        referencias = [f.to_dict() for f in fontes]
        if self.ollama is None:
            return self._sem_consolidacao(solicitacao, consulta, referencias, "ia_local_nao_conectada")

        itens = _contexto_mkb(solicitacao)
        trechos = [f"[{d.get('arquivo')}] {d.get('trecho')}" for d in itens]
        historico = _historico_recente(self.working, "research")
        # Resposta PROPORCIONAL ao tipo da pergunta + TETO de tokens (limita a latência da
        # geração — causa do timeout do Ollama em questões longas). Factual é curto/rápido.
        tipo = _tipo_pergunta(consulta)
        prompt = build_research_prompt(consulta, referencias, trechos, historico, tipo=tipo)
        try:
            try:
                conteudo = self.ollama.generate(prompt, num_predict=_NUM_PREDICT_TIPO.get(tipo))
            except TypeError:
                conteudo = self.ollama.generate(prompt)   # compat: cliente sem `num_predict`
        except OllamaError as e:
            return self._sem_consolidacao(solicitacao, consulta, referencias, "ia_local_indisponivel", str(e))
        # Síntese vazia (modelo não produziu texto) → trata como não-consolidada (mensagem
        # humana), nunca como sucesso com conteúdo vazio (que virava fallback opaco na UI).
        if not conteudo or not conteudo.strip():
            return self._sem_consolidacao(solicitacao, consulta, referencias, "sintese_vazia",
                                          "a IA local retornou resposta vazia")
        # Sprint 9.3.2 — integridade temporal: se a síntese contradiz as datas/o tempo
        # verbal das fontes (ex.: trata um lançamento passado como futuro), DESCARTA a
        # síntese da IA e usa o fallback ancorado diretamente nos trechos.
        valido, motivos = validar_integridade_temporal(conteudo, referencias)
        if not valido:
            return self._fallback_temporal(solicitacao, consulta, referencias, motivos,
                                           usou_mkb=bool(itens), usou_historico=bool(historico))
        return self._sucesso(solicitacao, consulta, conteudo, referencias,
                             usou_mkb=bool(itens), usou_historico=bool(historico))

    def _resolver_referencia(self, consulta: str):
        """Resolve a anáfora usando o antecedente do turno de research MAIS RECENTE
        (janela = 1). Acumular vários turnos gerava falsa ambiguidade (ex.: 'Guido van
        Rossum' vs assunto antigo 'Python'); o antecedente relevante de um follow-up é
        o do último turno. Sem working memory → consulta inalterada."""
        from .conversation_memory import (resolver_referencia_pesquisa,
                                           extrair_entidade_saliente, entidades_da_resposta)
        ants, ants_resp = [], []
        if self.working:
            for inter in reversed(self.working.turnos):          # mais recente primeiro
                if getattr(inter.solicitacao, "modulo", "") != "research":
                    continue
                res = inter.resposta.resultado or {}
                prev = res.get("consulta") or ""
                ent = extrair_entidade_saliente(prev)
                if ent:
                    ants.append(ent)
                # Entidades DESCOBERTAS na RESPOSTA anterior (para "o criador", "ele"…),
                # ranqueadas por relevância (mais citada vence).
                ants_resp = entidades_da_resposta(res.get("conteudo") or "", prev)
                break                                             # só o turno de research recente
        return resolver_referencia_pesquisa(consulta, ants_query=ants, ants_resposta=ants_resp)

    # "pesquise e responda", "pesquise e explique", "busque e me diga" → a instrução de
    # RESPONDER cola no verbo de busca. Removida do tópico (não é o assunto da pergunta).
    _RESP_INFIX_RE = re.compile(
        r"(?i)^e?\s*(?:me\s+)?(?:responda|responder|explique|explicar|diga|dizer|analise|"
        r"analisar|resolva|resolver|comente|comentar|avalie|avaliar)\b\s*[:,]?\s*")
    # Verbos/rótulos de INSTRUÇÃO de questão (não são conceitos a buscar). Genérico —
    # não são as alternativas nem o tema específico.
    _INSTRUCAO_STOP = frozenset(
        "assinale considerando analise analisar marque escolha avalie julgue responda "
        "indique identifique explique descreva comente discorra leia observe afirmacoes "
        "afirmacao opcao opcoes alternativa alternativas correta correto incorreta questao "
        "enunciado sobre segundo conforme portanto sendo assim".split())
    _MAX_BUSCA = 160          # acima disto a query vira derivação por conceitos

    def _consulta(self, texto_usuario: str) -> str:
        t = (texto_usuario or "").strip()
        low = t.lower()
        for p in sorted(self._PREFIXOS, key=len, reverse=True):
            if low.startswith(p):
                t = t[len(p):].strip(" :?.-")
                break
        # remove a instrução "e responda/explique/…" colada após o verbo de busca
        t = self._RESP_INFIX_RE.sub("", t).strip(" :?.-“”\"'")
        return t

    def _termo_busca(self, consulta: str) -> str:
        """Deriva a QUERY de busca a partir da pergunta. Curtas passam intactas; longas/
        estruturadas (aspas, quebras de linha, alternativas) viram os CONCEITOS salientes
        (acrônimos entre parênteses + termos capitalizados), sem verbos de instrução.
        Reusa o extrator de conceitos canônico. Determinístico, sem hardcode de prova."""
        t = " ".join(consulta.replace('"', " ").replace("“", " ")
                     .replace("”", " ").split()).strip()
        if len(t) <= self._MAX_BUSCA and "\n" not in (consulta or ""):
            return t
        termos = []
        for m in re.findall(r"\(([A-Za-zÀ-ÿ]{2,6})\)", t):     # acrônimos: (PC), (ROI)
            if m not in termos:
                termos.append(m)
        from .concept_extractor import extrair_conceitos
        for c in extrair_conceitos(t, min_freq=1, limite=10):
            primeira = _sem_acento(c.split()[0].lower())
            if primeira in self._INSTRUCAO_STOP:
                continue
            if c not in termos:
                termos.append(c)
        if termos:
            return " ".join(termos)[:self._MAX_BUSCA].strip()
        corte = t[:self._MAX_BUSCA]
        return corte.rsplit(" ", 1)[0] if " " in corte else corte

    @staticmethod
    def _fontes_contrato(referencias: list, extra=None) -> list:
        urls = [r["url"] for r in referencias if r.get("url")]
        return urls + list(extra or [])

    def _sucesso(self, sol, consulta, conteudo, referencias, usou_mkb=False, usou_historico=False):
        mkb_fontes = []
        if usou_mkb:
            mkb_fontes = list(dict.fromkeys(
                f"mkb:{d.get('arquivo')}" for d in _contexto_mkb(sol)))
        return Resposta(
            id=sol.id,
            status="sucesso",
            confianca="media",
            fontes=self._fontes_contrato(referencias, mkb_fontes),
            evidencias=[],
            lacunas=["conteudo_gerado_por_ia_local_a_partir_das_fontes"],
            resultado={
                "tipo": "pesquisa_web",
                "consulta": consulta,
                "conteudo": conteudo,
                "referencias": referencias,
                "mkb_utilizada": usou_mkb,
                "historico_utilizado": usou_historico,
                "mensagem": f"Pesquisa sobre '{consulta}' consolidada a partir de "
                            f"{len(referencias)} fontes.",
            },
            proxima_acao_sugerida={"acao": "revisar_referencias", "necessidade_aprovacao": False},
        )

    def _fallback_temporal(self, sol, consulta, referencias, motivos,
                           usou_mkb=False, usou_historico=False):
        """Síntese descartada por inconsistência temporal → resposta ANCORADA nos
        trechos, preservando o sentido temporal de cada fonte (sem inventar). Sinaliza
        quando as fontes divergem entre si."""
        linhas = [
            f"- {r.get('titulo') or r.get('dominio')} ({r.get('dominio')}): "
            f"{r.get('trecho') or '(sem trecho)'}\n  {r.get('url')}"
            for r in referencias
        ]
        diverge = _fontes_divergem(referencias)
        aviso = (" As fontes divergem sobre o status/datas — compare os trechos originais."
                 if diverge else "")
        conteudo = ("Não consolidei automaticamente: a síntese da IA contradizia as datas/o "
                    "tempo verbal das fontes. Mostro as fontes exatamente como estão:\n\n"
                    + "\n".join(linhas) + aviso)
        lacunas = ["sintese_descartada_por_inconsistencia_temporal"] + list(motivos)
        if diverge:
            lacunas.append("fontes_divergentes")
        return Resposta(
            id=sol.id,
            status="parcial",
            confianca="media",
            fontes=self._fontes_contrato(referencias),
            evidencias=[],
            lacunas=lacunas,
            resultado={
                "tipo": "pesquisa_web",
                "consulta": consulta,
                "conteudo": conteudo,
                "referencias": referencias,
                "sintese_descartada": True,
                "motivos_temporais": list(motivos),
                "fontes_divergentes": diverge,
                "mkb_utilizada": usou_mkb,
                "historico_utilizado": usou_historico,
                "mensagem": (f"Pesquisa sobre '{consulta}': a síntese automática foi descartada "
                             f"por inconsistência temporal; {len(referencias)} fontes exibidas "
                             f"na íntegra, sem alterar datas."),
            },
            proxima_acao_sugerida={"acao": "revisar_referencias", "necessidade_aprovacao": False},
        )

    def _sem_consolidacao(self, sol, consulta, referencias, lacuna, motivo=""):
        # A busca funcionou, mas não foi possível consolidar com a IA local.
        return Resposta(
            id=sol.id,
            status="parcial",
            confianca="media",
            fontes=self._fontes_contrato(referencias),
            evidencias=[],
            lacunas=[lacuna],
            resultado={
                "tipo": "pesquisa_web",
                "consulta": consulta,
                "conteudo": None,
                "referencias": referencias,
                "mensagem": f"Encontrei {len(referencias)} fontes sobre '{consulta}', mas não "
                            f"consegui consolidar com a IA local"
                            + (f" ({motivo})" if motivo else "") + ".",
            },
            proxima_acao_sugerida={"acao": "revisar_referencias", "necessidade_aprovacao": False},
        )

    def _erro(self, sol, lacunas, mensagem):
        return Resposta(
            id=sol.id,
            status="erro",
            confianca="alta",
            fontes=[],
            evidencias=[],
            lacunas=list(lacunas),
            resultado={"tipo": "pesquisa_web", "referencias": [], "mensagem": mensagem},
            proxima_acao_sugerida={"acao": "refazer_pesquisa", "necessidade_aprovacao": False},
        )


class CareerSpecialist:
    """Career Assistant — analisa vaga/currículo, aderência, entrevista e plano.

    Reutiliza DocumentReader, MKB (contexto_autorizado), Working Memory e,
    quando há um link, o ResearchSpecialist. Não faz candidatura, envio,
    edição automática nem integrações externas.
    """

    modulo = "career"
    _URL_RE = re.compile(r'(https?://\S+)', re.IGNORECASE)

    def __init__(self, ollama=None, doc_reader=None, working=None, research=None,
                 max_doc_chars: int = 8000, memory=None) -> None:
        self.ollama = ollama
        self.doc_reader = doc_reader or DocumentReader()
        self.working = working
        self.research = research
        self.max_doc_chars = max_doc_chars
        self.memory = memory   # Sprint 9.4 — MemoryEngine OPCIONAL (default None).

    def atender(self, solicitacao: Solicitacao, texto_usuario: str = "") -> Resposta:
        acao = self._acao(_normalizar(texto_usuario))
        fontes = []

        # Documento (vaga ou currículo) — um por pedido, como no restante do sistema.
        doc_texto, doc_meta = None, None
        caminho = primeiro_caminho(texto_usuario)      # M1A.4: aceita espaço sob a raiz
        if caminho:
            res = self.doc_reader.ler(caminho)
            if res.status != "sucesso":
                return self._erro_documento(solicitacao, acao, res.tipo, res.lacunas)
            doc_texto, usadas, total, truncado = res.texto_paginado(self.max_doc_chars)
            fontes.append(f"{res.tipo}:{os.path.basename(caminho)}")
            doc_meta = {"arquivo": os.path.basename(caminho), "tipo": res.tipo,
                        "partes_usadas": usadas, "total_partes": total, "truncado": truncado}

        # Link de vaga -> usa o ResearchSpecialist para reunir contexto web.
        pesquisa_texto, usou_pesquisa = None, False
        url_match = self._URL_RE.search(texto_usuario or "")
        if url_match and self.research is not None:
            rsol = Solicitacao("pesquisa e sintese", solicitacao.contexto_autorizado,
                               "research", [], "baixo", False)
            rresp = self.research.atender(rsol, f"pesquise sobre {url_match.group(1)}")
            rres = rresp.resultado or {}
            if rresp.status in ("sucesso", "parcial"):
                usou_pesquisa = True
                pesquisa_texto = rres.get("conteudo") or ""
                fontes += [ref["url"] for ref in rres.get("referencias", []) if ref.get("url")]

        itens = _contexto_mkb(solicitacao)
        trechos = [f"[{d.get('arquivo')}] {d.get('trecho')}" for d in itens]
        fontes += [f"mkb:{d.get('arquivo')}" for d in itens]
        historico = _historico_recente(self.working, "career")

        if self.ollama is None:
            return self._erro(solicitacao, acao, ["ia_local_nao_conectada"],
                              "A análise de carreira depende da IA local (Ollama), não conectada.")
        prompt = build_career_prompt(acao, texto_usuario, doc_texto, trechos, historico, pesquisa_texto)
        try:
            conteudo = self.ollama.generate(prompt)
        except OllamaError as e:
            return self._erro(solicitacao, acao, ["ia_local_indisponivel"],
                              f"Não consegui usar a IA local: {e}")
        return self._sucesso(solicitacao, acao, conteudo, fontes, doc_meta,
                             bool(itens), bool(historico), usou_pesquisa)

    @staticmethod
    def _acao(norm: str) -> str:
        if "entrevista" in norm:
            return "entrevista"
        if "curriculo" in norm or "resume" in norm or " cv" in f" {norm}":
            return "curriculo"
        return "carreira"

    def _sucesso(self, sol, acao, conteudo, fontes, doc_meta,
                 usou_mkb, usou_historico, usou_pesquisa):
        return Resposta(
            id=sol.id,
            status="sucesso",
            confianca="media",
            fontes=list(dict.fromkeys(fontes)),
            evidencias=[],
            lacunas=["conteudo_gerado_por_ia_local_sem_validacao"],
            resultado={
                "tipo": "carreira",
                "acao": acao,
                "conteudo": conteudo,
                "documento": doc_meta,
                "documento_utilizado": bool(doc_meta),
                "mkb_utilizada": usou_mkb,
                "historico_utilizado": usou_historico,
                "pesquisa_utilizada": usou_pesquisa,
                "mensagem": f"Análise de carreira ({acao}) gerada pela IA local.",
            },
            proxima_acao_sugerida={"acao": "revisar_analise", "necessidade_aprovacao": False},
        )

    def _erro(self, sol, acao, lacunas, mensagem):
        return Resposta(
            id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
            lacunas=list(lacunas),
            resultado={"tipo": "carreira", "acao": acao, "documento_utilizado": False,
                       "mensagem": mensagem},
            proxima_acao_sugerida={"acao": "verificar_entrada", "necessidade_aprovacao": False},
        )

    def _erro_documento(self, sol, acao, tipo_doc, lacunas):
        primaria = "pdf_invalido" if tipo_doc == "pdf" else "documento_invalido"
        mensagem = mensagem_de_falha(lacunas) or \
            "Não consegui ler o documento fornecido (PDF de texto, DOCX, TXT ou MD)."
        return Resposta(
            id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
            lacunas=lacunas_de_falha(lacunas, primaria),   # M1A.4: recusa honesta na frente
            resultado={"tipo": "carreira", "acao": acao, "documento_utilizado": False,
                       "mensagem": mensagem},
            proxima_acao_sugerida={"acao": "verificar_documento", "necessidade_aprovacao": False},
        )


class JobHunterSpecialist(SpecialistBase):
    """Job Hunter — localiza vagas na web, estrutura e remove duplicidades.

    Reutiliza WebSearcher (busca), MKB e Working Memory (melhoram a consulta),
    e o ResearchSpecialist (contexto de mercado no caso de perfil). NÃO faz
    candidatura, login, envio de currículo nem integrações externas.

    Sprint 8.3: adota o Specialist SDK (`SpecialistBase`) de forma ADITIVA — `executar`
    produz um `SpecialistResult` estruturado (evidências + limites reais), enquanto
    `atender` (contrato antigo do Core) permanece inalterado. Reutiliza os MESMOS
    `searcher`/memória/contexto/Approval do Core: não cria Approval Gate, persistência
    nem memória paralelos.
    """

    modulo = "job_hunter"
    capability = "job_hunter"
    capabilities = ("job_hunter.search",)

    _PREFIXOS = [
        "ache vagas para", "ache vagas de", "procure vagas para", "procure vagas de",
        "encontre vagas remotas de", "encontre vagas de", "encontre vagas para",
        "buscar vagas de", "procurar vagas de", "ache vagas", "procure vagas",
        "encontre vagas", "buscar vagas", "procurar vagas", "vagas remotas de",
        "vagas de", "vagas para", "vagas em", "vagas",
    ]
    _MODALIDADES = [
        ("remoto", ["remoto", "remota", "home office", "teletrabalho"]),
        ("hibrido", ["hibrido", "hibrida"]),
        ("presencial", ["presencial"]),
    ]
    _TECHS = ["power bi", "powerbi", "python", "sql", "java", "javascript", "typescript",
              "react", "node", "django", "flask", "docker", "kubernetes", "aws", "azure",
              "gcp", "excel", "pandas", "spark", "tableau", "looker", "etl",
              "machine learning", "data science", "scrum", "git"]
    _STOP = {"para", "com", "meu", "minha", "que", "vaga", "vagas", "perfil", "combinam"}

    def __init__(self, searcher=None, working=None, research=None, assistente=None,
                 max_vagas: int = 6, memory=None) -> None:
        self.searcher = searcher or WebSearcher()
        self.working = working
        self.research = research
        self.assistente = assistente  # AssistedApplication (candidatura assistida)
        self.max_vagas = max_vagas
        self.memory = memory   # Sprint 9.4 — MemoryEngine OPCIONAL (default None).

    def atender(self, solicitacao: Solicitacao, texto_usuario: str = "") -> Resposta:
        if busca_bloqueada(self.searcher):       # DEC-078: conversa protegida, nada sai
            return resposta_web_bloqueada(solicitacao, "vagas")
        norm = _normalizar(texto_usuario)
        # Candidatura assistida: há um currículo (documento) ou intenção explícita.
        if self.assistente is not None and (primeiro_caminho(texto_usuario) or "candidatura" in norm):
            return self.assistente.preparar(solicitacao, texto_usuario)
        itens = _contexto_mkb(solicitacao)
        filtros = self._filtros(norm, itens)
        try:
            fontes = self.searcher.buscar(filtros["query"], self.max_vagas * 2)
        except WebSearchError as e:
            return self._resposta(solicitacao, "erro", filtros, [],
                                  ["pesquisa_web_falhou"], f"Falha na busca web: {e}")
        vagas = self._estruturar(fontes, filtros)
        if not vagas:
            return self._resposta(solicitacao, "erro", filtros, [],
                                  ["vagas_nao_encontradas"], "Nenhuma vaga encontrada para os filtros informados.")
        return self._resposta(solicitacao, "sucesso", filtros, vagas, [], None)

    # -- Specialist SDK (Sprint 8.3): fronteira estruturada, ADITIVA -----
    def executar(self, request: SpecialistRequest) -> SpecialistResult:
        """Busca de vagas devolvendo `SpecialistResult` com EVIDÊNCIAS e LIMITES reais.
        Reutiliza o MESMO `searcher`/contexto/memória do Core; não cria Approval Gate,
        persistência ou memória paralelos. Não resolve follow-up/referências (fora de escopo)."""
        norm = _normalizar(request.texto_usuario)
        itens = []
        if isinstance(request.contexto, dict):
            disponivel = request.contexto.get("contexto_disponivel", [])
            itens = disponivel if isinstance(disponivel, list) else []
        filtros = self._filtros(norm, itens)
        if busca_bloqueada(self.searcher):       # DEC-078: conversa protegida, nada sai
            return SpecialistResult.erro(LACUNA_WEB_BLOQUEADA, TEXTO_WEB_PROTEGIDA,
                                         limites=[Limite(TEXTO_WEB_PROTEGIDA)])
        try:
            fontes = self.searcher.buscar(filtros["query"], self.max_vagas * 2)
        except WebSearchError:
            return SpecialistResult.erro(
                "pesquisa_web_falhou", "a busca web está indisponível no momento",
                limites=[Limite("busca web indisponível — resultado não pôde ser obtido")])
        vagas = self._estruturar(fontes, filtros)
        if not vagas:
            return SpecialistResult.erro(
                "vagas_nao_encontradas", "nenhuma vaga para os filtros informados",
                limites=[Limite("nenhuma vaga encontrada para os filtros informados")])
        evidencias = [Evidencia(fonte=v["link"], localizador=v.get("empresa") or "")
                      for v in vagas if v.get("link")]
        conteudo = {
            "tipo": "vagas", "quantidade": len(vagas), "vagas": vagas,
            "filtros": {k: filtros[k] for k in ("cargo", "modalidade", "localizacao", "tecnologias")},
            "resumo": self._resumo(vagas, filtros),
            "mkb_utilizada": filtros["mkb_utilizada"],
            "historico_utilizado": filtros["historico_utilizado"],
        }
        return SpecialistResult.sucesso(conteudo, evidencias=evidencias,
                                        limites=self._limites(vagas, filtros), confianca="media")

    def _resumo(self, vagas: list, filtros: dict) -> str:
        return (f"Encontrei {len(vagas)} vaga(s) para '{filtros['cargo']}'"
                + (f", modalidade {filtros['modalidade']}" if filtros["modalidade"] else "")
                + (f", em {filtros['localizacao']}" if filtros["localizacao"] else "") + ".")

    def _limites(self, vagas: list, filtros: dict) -> list:
        """Limites REAIS derivados do estado da busca (não texto genérico de preenchimento)."""
        lims = [Limite("links das fontes preservados, sem validação de conteúdo além da fonte"),
                Limite("dados obtidos da web podem mudar")]
        if len(vagas) >= self.max_vagas:
            lims.append(Limite(f"resultados limitados a {self.max_vagas}"))
        if any(v["localizacao"] == "não informado" for v in vagas):
            lims.append(Limite("algumas vagas não trazem localização explícita"))
        if any(v["modalidade"] == "não informado" for v in vagas):
            lims.append(Limite("algumas vagas não trazem modalidade explícita"))
        lims.append(Limite("salário não informado pelas fontes consultadas"))
        return lims

    # -- filtros / consulta ----------------------------------------------
    def _filtros(self, norm: str, itens: list) -> dict:
        base = self._sem_prefixo(norm)
        modalidade = next((m for m, ks in self._MODALIDADES if any(k in norm for k in ks)), None)
        local = self._local(norm)
        techs = [t for t in self._TECHS if t in norm]
        mkb_used, mkb_fontes = False, []
        if ("perfil" in norm or not base) and itens:
            termos = self._mkb_termos(itens)
            if termos:
                base = " ".join(termos)
                mkb_used = True
                mkb_fontes = list(dict.fromkeys(f"mkb:{d.get('arquivo')}" for d in itens))
        historico = _historico_recente(self.working, "job_hunter")
        partes = [base] + ([modalidade] if modalidade else []) + ([local] if local else [])
        query = (" ".join(p for p in partes if p).strip() + " vaga emprego").strip()
        return {"query": query, "cargo": base.strip() or "vagas", "modalidade": modalidade,
                "localizacao": local, "tecnologias": techs, "mkb_utilizada": mkb_used,
                "mkb_fontes": mkb_fontes, "historico_utilizado": bool(historico)}

    def _sem_prefixo(self, norm: str) -> str:
        for p in self._PREFIXOS:  # já ordenados do mais específico ao mais curto
            idx = norm.find(p)
            if idx >= 0:
                return norm[idx + len(p):].strip(" :,-")
        return norm.strip()

    @staticmethod
    def _local(norm: str) -> str:
        if " em " in norm:
            trecho = norm.split(" em ", 1)[1]
            for corte in (" para ", " de ", " com "):
                trecho = trecho.split(corte)[0]
            return trecho.strip()[:40]
        return ""

    def _mkb_termos(self, itens: list) -> list:
        palavras = []
        for d in itens:
            for w in re.findall(r"\w+", (d.get("trecho") or "").lower()):
                if len(w) >= 4 and w not in self._STOP and w not in palavras:
                    palavras.append(w)
        return palavras[:5]

    # -- estruturação / dedupe -------------------------------------------
    def _estruturar(self, fontes: list, filtros: dict) -> list:
        vagas, vistos = [], set()
        for f in fontes:
            chave = (f.url or (f.dominio + f.titulo)).lower()
            if chave in vistos:
                continue
            vistos.add(chave)
            cargo, empresa = self._cargo_empresa(f.titulo, f.dominio)
            ntexto = _normalizar(f.titulo + " " + f.trecho)
            techs = [t for t in self._TECHS if t in ntexto] or filtros["tecnologias"]
            modalidade = (filtros["modalidade"]
                          or next((m for m, ks in self._MODALIDADES if any(k in ntexto for k in ks)), None)
                          or "não informado")
            vagas.append({
                "cargo": cargo or "não informado",
                "empresa": empresa or "não informado",
                "localizacao": filtros["localizacao"] or "não informado",
                "modalidade": modalidade,
                "link": f.url,
                "descricao": f.trecho,
                "tecnologias": sorted(set(techs)),
            })
            if len(vagas) >= self.max_vagas:
                break
        return vagas

    @staticmethod
    def _cargo_empresa(titulo: str, dominio: str):
        for sep in (" - ", " | ", " – ", " — "):
            if sep in titulo:
                a, b = titulo.split(sep, 1)
                return a.strip(), b.strip()
        return titulo.strip(), dominio

    # -- resposta ---------------------------------------------------------
    def _resposta(self, sol, status, filtros, vagas, lacunas, msg_erro):
        filtros_out = {k: filtros[k] for k in ("cargo", "modalidade", "localizacao", "tecnologias")}
        if status != "sucesso":
            return Resposta(
                id=sol.id, status="erro", confianca="alta", fontes=[], evidencias=[],
                lacunas=list(lacunas),
                resultado={"tipo": "vagas", "quantidade": 0, "vagas": [], "filtros": filtros_out,
                           "resumo": msg_erro, "mensagem": msg_erro},
                proxima_acao_sugerida={"acao": "refazer_pesquisa", "necessidade_aprovacao": False},
            )
        resumo = (f"Encontrei {len(vagas)} vaga(s) para '{filtros['cargo']}'"
                  + (f", modalidade {filtros['modalidade']}" if filtros["modalidade"] else "")
                  + (f", em {filtros['localizacao']}" if filtros["localizacao"] else "") + ".")
        observacoes = ["Links preservados das fontes originais; nada foi inventado."]
        if any(v["localizacao"] == "não informado" for v in vagas):
            observacoes.append("Algumas vagas não trazem localização explícita.")
        if any(v["modalidade"] == "não informado" for v in vagas):
            observacoes.append("Algumas vagas não trazem modalidade explícita.")
        # Reutiliza o ResearchSpecialist para contexto de mercado no caso de perfil.
        if filtros["mkb_utilizada"] and self.research is not None:
            rsol = Solicitacao("pesquisa e sintese", sol.contexto_autorizado, "research", [], "baixo", False)
            rr = self.research.atender(rsol, f"pesquise sobre mercado de trabalho {filtros['cargo']}")
            rconteudo = (rr.resultado or {}).get("conteudo")
            if rr.status in ("sucesso", "parcial") and rconteudo:
                observacoes.append("Contexto de mercado: " + rconteudo[:200])
        fontes = list(dict.fromkeys([v["link"] for v in vagas if v["link"]] + filtros["mkb_fontes"]))
        return Resposta(
            id=sol.id, status="sucesso", confianca="media", fontes=fontes, evidencias=[],
            lacunas=["links_reais_das_fontes_sem_validacao_de_conteudo"],
            resultado={
                "tipo": "vagas", "quantidade": len(vagas), "vagas": vagas, "filtros": filtros_out,
                "resumo": resumo, "observacoes": observacoes,
                "mkb_utilizada": filtros["mkb_utilizada"],
                "historico_utilizado": filtros["historico_utilizado"],
                "mensagem": resumo,
            },
            proxima_acao_sugerida={"acao": "revisar_vagas", "necessidade_aprovacao": False},
        )


def _dividir_paginas(total: int, partes: int) -> list:
    """Divide 1..total em até `partes` faixas contíguas [(inicio, fim), ...]."""
    if total <= 0:
        return [(1, 1)]
    partes = max(1, min(partes, total))
    base, resto = divmod(total, partes)
    faixas, inicio = [], 1
    for i in range(partes):
        tam = base + (1 if i < resto else 0)
        faixas.append((inicio, inicio + tam - 1))
        inicio += tam
    return faixas
