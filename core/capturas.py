"""Captura iPhone → rotina do Jarvis (Product Slice 01).

Fonte: SÓ a lista "Jarvis" da conta iCloud do Lembretes, itens NÃO concluídos, lida por um único
`osascript` JXA somente leitura que devolve id, título e criação de cada item. O script não
conhece outra lista nem verbo de escrita: o Lembretes nunca é alterado (Product Proof 0: o atalho
"Anotar no Jarvis" grava a frase ditada inteira em um lembrete, sem data nem alerta).

Interpretação: o Qwen LOCAL (`OllamaClient`, host loopback, temperatura 0) devolve só estrutura —
compromissos e tarefas, títulos, relação entre eles e as expressões de dia e hora COMO DITAS. O
modelo não recebe a data de hoje e nunca decide data ou hora absoluta (no Proof ele errou datas:
"sexta" → 27/10, "segunda" → um dia passado). A resolução é determinística e mínima, relativa à
criação do lembrete: hoje, amanhã, depois de amanhã e segunda…domingo — o próprio dia da semana
da criação não é suportado (hoje ou daqui a 7 dias?) —; hora 24h explícita ("19h", "19:30") e
número com "da manhã/tarde/noite". "sete" sozinho vira escolha 07:00/19:00 do usuário, e "12"
sozinho, meia-noite/meio-dia; o que não é suportado ("oito e meia", "meio-dia") exige informação
humana antes da confirmação. Tarefa sem compromisso precisa de data: a do prazo dito, se a mesma
tabela de dias resolver, ou a que a pessoa escolher. Nunca chuta.

Persistência: só a proposta CONFIRMADA, pela chave do lembrete (`capturas_confirmadas`, sem o
texto bruto). Lembrete confirmado não volta ao modelo; confirmar de novo não duplica. Propostas
pendentes vivem num cache em memória, descartável: um restart só reinterpreta as pendentes.
Sem cloud, sem scheduler e sem escrita além dessa tabela.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import threading
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Optional, Tuple
from urllib.parse import urlsplit

OSASCRIPT = "/usr/bin/osascript"
TIMEOUT_LEITURA_S = 20.0     # o primeiro acesso abre o Lembretes (Proof: ~6–20 s; depois ~2 s)
TIMEOUT_MODELO_S = 30.0      # Qwen medido entre 6 e 25 s por anotação
MAX_INTERPRETACOES = 2       # anotações novas por execução; as demais ficam para a próxima
MAX_LEMBRETES = 50
MAX_TEXTO = 500
MAX_SAIDA = 64 * 1024
MAX_ITENS = 3                # compromissos e tarefas VÁLIDOS por anotação
MAX_BRUTOS = 10              # entradas da saída do modelo examinadas por lista
MAX_TITULO = 80
MAX_DITO = 40
LIMITE_CONFIRMADAS = 200     # capturas confirmadas lidas para o Próximos
MAX_PROXIMOS = 12
MAX_PARA_HOJE = 3
MAX_ATENCAO = 3
DURACAO_SESSAO_ESTUDO_MINUTOS = 25
EVENTO_SESSAO_ESTUDO = "study_session.started"

# Leitura do Lembretes
LEITURA_OK = "ok"
LISTA_NAO_ENCONTRADA = "lista_nao_encontrada"
LISTA_AMBIGUA = "lista_ambigua"
SEM_PERMISSAO = "sem_permissao"
INDISPONIVEL = "indisponivel"

# Proposta
PRONTA = "pronta"            # tem ao menos um item; pode exigir escolha antes de confirmar
SEM_ITENS = "sem_itens"      # o modelo não achou compromisso nem tarefa
FALHOU = "falhou"            # o modelo local não respondeu ou respondeu fora do contrato

# Data e hora de um compromisso
DEFINIDA = "definida"
AMBIGUA = "ambigua"          # só hora: "sete" → 07:00 ou 19:00
NAO_SUPORTADA = "nao_suportada"
AUSENTE = "ausente"

EM_EXECUCAO = "already_running"
OK = "ok"

# Um JXA, só leitura: a conta "iCloud", a lista "Jarvis" e, nela, os itens não concluídos.
SCRIPT_LEITURA = """
function run() {
  const R = Application("Reminders");
  let listas = [];
  for (const conta of R.accounts.whose({ name: "iCloud" })()) {
    listas = listas.concat(conta.lists.whose({ name: "Jarvis" })());
  }
  if (listas.length !== 1) {
    return JSON.stringify({ estado: listas.length ? "lista_ambigua" : "lista_nao_encontrada", itens: [] });
  }
  const pendentes = listas[0].reminders.whose({ completed: false });
  const ids = pendentes.id(), titulos = pendentes.name(), criados = pendentes.creationDate();
  const itens = [];
  for (let i = 0; i < ids.length && i < 50; i++) {
    itens.push({ id: ids[i], titulo: titulos[i], criado: criados[i] ? criados[i].toISOString() : null });
  }
  return JSON.stringify({ estado: "ok", itens: itens });
}
"""

PROMPT = """Você organiza anotações curtas de uma pessoa.
Extraia da anotação SOMENTE o que estiver escrito. Não invente item, dia nem hora. Não calcule datas.
Responda só com JSON neste formato:
{{"compromissos": [{{"titulo": "...", "dia_dito": "dia exatamente como escrito, ou null",
  "hora_dita": "hora exatamente como escrita (ex.: 'sete', '19h', 'sete da noite'), ou null"}}],
 "tarefas": [{{"titulo": "...", "prazo_dito": "prazo como escrito (ex.: 'antes'), ou null",
  "relacionada_a": "título do compromisso relacionado, ou null"}}]}}
Títulos curtos e completos em português (ex.: "Prova", "Comprar pão"), só a primeira letra
maiúscula.

Anotação: {texto}"""

_ENV_PERMITIDO = ("HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR")
_REF = re.compile(r"^x-apple-reminder://[A-Za-z0-9-]{1,100}$")
_ID_PROPOSTA = re.compile(r"^cap-[0-9a-f]{16}$")
_HHMM = re.compile(r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
_AAAAMMDD = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_HOSTS_LOCAIS = ("localhost", "127.0.0.1", "::1")
_DIAS = ("segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo")
_RELATIVOS = {"hoje": 0, "amanha": 1, "depois de amanha": 2}
_NUMEROS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4, "cinco": 5,
            "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12}
_HORA_24 = re.compile(r"^([0-9]{1,2}) ?(?:h|:|horas?) ?([0-9]{2})?$")      # 19h · 19h30 · 19:00
_HORA_FALADA = re.compile(r"^([0-9]{1,2}|[a-z]+)(?: horas?)?(?: da (manha|tarde|noite))?$")
# período aceito para cada hora falada de 1 a 11 (fora disso não é suportado)
_PERIODOS = {"manha": (range(5, 12), 0), "tarde": (range(1, 7), 12), "noite": (range(6, 12), 12)}


class CapturaError(Exception):
    """Pedido de confirmação recusado. `codigo` é um código curto e seguro."""

    def __init__(self, codigo: str) -> None:
        super().__init__(codigo)
        self.codigo = codigo


@dataclass(frozen=True)
class Lembrete:
    ref: str            # id do lembrete na origem (x-apple-reminder://…)
    texto: str
    criado: datetime


def _norm(valor) -> str:
    """Minúsculas, sem acento e com espaços simples (só para comparar)."""
    texto = unicodedata.normalize("NFKD", str(valor or "")).encode("ascii", "ignore").decode()
    return " ".join(texto.lower().split())


def _texto(valor, limite: int) -> Optional[str]:
    if not isinstance(valor, str):
        return None
    texto = " ".join(valor.split())
    if not texto or texto.lower() == "null":
        return None
    return texto[:limite]


def _instante_local(data_valor, hora_valor, agora: datetime) -> Optional[datetime]:
    try:
        dia = date.fromisoformat(data_valor)
        hora, minuto = (23, 59) if not hora_valor else map(int, hora_valor.split(":"))
        return datetime(dia.year, dia.month, dia.day, hora, minuto,
                        59 if not hora_valor else 0, tzinfo=agora.tzinfo)
    except (TypeError, ValueError):
        return None


def para_hoje(proximos, agora: datetime) -> dict:
    """Projeção canônica e determinística do Dashboard; o frontend apenas a apresenta."""
    if not isinstance(agora, datetime):
        return {"tarefas": [], "atencao": []}
    hoje, amanha = agora.date(), agora.date() + timedelta(days=1)
    tarefas, atencao = [], []
    for ordem, item in enumerate(proximos if isinstance(proximos, list) else []):
        if not isinstance(item, dict):
            continue
        try:
            dia = date.fromisoformat(item.get("data"))
        except (TypeError, ValueError):
            continue
        if dia not in (hoje, amanha):
            continue
        prazo = _instante_local(item.get("data"), item.get("hora"), agora)
        if prazo is None or prazo <= agora:
            continue
        if item.get("tipo") == "compromisso":
            titulo = _texto(item.get("titulo"), MAX_TITULO)
            if not titulo:
                continue
            quando = ("Hoje" if dia == hoje else "Amanhã")
            if item.get("hora"):
                quando += " · " + item["hora"]
            atencao.append((prazo, ordem, {"titulo": titulo, "quando": quando}))
            for subordem, tarefa in enumerate(item.get("tarefas") or []):
                if not isinstance(tarefa, dict) or tarefa.get("relacao") == "depois":
                    continue
                nome = _texto(tarefa.get("titulo"), MAX_TITULO)
                if not nome:
                    continue
                relacao = tarefa.get("relacao") if tarefa.get("relacao") in ("antes", "depois") else None
                ligacao = ("Antes de" if relacao == "antes" else "Para") + ": " + titulo
                tarefas.append((prazo, ordem, subordem, {
                    "titulo": nome, "relacao": relacao, "contexto": titulo,
                    "data": item["data"], "hora": item.get("hora"), "ligacao": ligacao}))
        elif item.get("tipo") == "tarefa":
            nome = _texto(item.get("titulo"), MAX_TITULO)
            if nome:
                tarefas.append((prazo, ordem, 0, {
                    "titulo": nome, "relacao": None, "contexto": None,
                    "data": item["data"], "hora": None, "ligacao": None}))

    def com_prazo(entrada):
        prazo, _, _, tarefa = entrada
        if tarefa["hora"]:
            minutos = max(1, int((prazo - agora).total_seconds() / 60 + 0.999999))
            restante = (f"faltam {minutos} min" if minutos < 60
                         else f"faltam {minutos // 60} h")
            tarefa["prazo"] = (f"Até {tarefa['hora']} · {restante}" if tarefa["data"] == hoje.isoformat()
                               else f"Até {tarefa['hora']} · vence amanhã")
        else:
            tarefa["prazo"] = "Vence hoje" if tarefa["data"] == hoje.isoformat() else "Vence amanhã"
        return tarefa

    tarefas.sort(key=lambda e: (e[0], e[1], e[2]))
    atencao.sort(key=lambda e: (e[0], e[1]))
    return {"tarefas": [com_prazo(e) for e in tarefas[:MAX_PARA_HOJE]],
            "atencao": [e[2] for e in atencao[:MAX_ATENCAO]]}


def prioridades_estudo(plano) -> list:
    """Candidatos explícitos de estudo; nunca usa modelo nem escolhe entre empates."""
    raizes = ("estud", "revis", "pratic", "exerc", "simulad", "leitura", "ler ")
    tarefas = plano.get("tarefas", []) if isinstance(plano, dict) else []
    return [dict(t) for t in tarefas if isinstance(t, dict)
            and any(r in (_norm(t.get("titulo")) + " ") for r in raizes)]


def sessao_estudo_atual(store, agora: datetime):
    linha = store.ultimo_evento(EVENTO_SESSAO_ESTUDO)
    if not linha:
        return None
    try:
        dados = json.loads(linha.get("detalhe") or "")
        inicio = datetime.fromisoformat(dados["started_at"])
        fim = datetime.fromisoformat(dados["ends_at"])
        tarefa = dados["tarefa"]
    except (ValueError, TypeError, KeyError):
        return None
    return {"tarefa": tarefa.get("titulo"), "relacao": tarefa.get("ligacao"),
            "started_at": inicio.isoformat(), "ends_at": fim.isoformat(),
            "duracao_minutos": DURACAO_SESSAO_ESTUDO_MINUTOS,
            "status": "ativa" if agora < fim else "concluida"}


def iniciar_sessao_estudo(store, tarefa: dict, agora: datetime, solicitacao_id: str) -> dict:
    atual = sessao_estudo_atual(store, agora)
    if atual and atual["status"] == "ativa":
        raise CapturaError("sessao_ativa")
    fim = agora + timedelta(minutes=DURACAO_SESSAO_ESTUDO_MINUTOS)
    detalhe = json.dumps({"versao": 1, "tarefa": dict(tarefa),
                          "started_at": agora.isoformat(), "ends_at": fim.isoformat()},
                         ensure_ascii=False, sort_keys=True)
    store.salvar_evento(solicitacao_id, solicitacao_id, "study", EVENTO_SESSAO_ESTUDO, detalhe)
    return sessao_estudo_atual(store, agora)


def _instante(valor) -> Optional[datetime]:
    if not isinstance(valor, str):
        return None
    try:
        quando = datetime.fromisoformat(valor.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return quando if quando.utcoffset() is not None else None


# -- leitura do Lembretes ------------------------------------------------------------------

def _executar(argv, env, timeout):
    r = subprocess.run(argv, capture_output=True, timeout=timeout, env=env, check=False)
    return r.returncode, r.stdout, r.stderr


def ler_lembretes(executar: Optional[Callable] = None,
                  timeout: float = TIMEOUT_LEITURA_S) -> Tuple[str, Tuple[Lembrete, ...]]:
    """(estado, lembretes) da lista "Jarvis" (iCloud), em ordem de criação. Só leitura; falha
    nunca vira exceção nem item: vira estado (`sem_permissao`, `indisponivel`...)."""
    env = {k: os.environ[k] for k in _ENV_PERMITIDO if k in os.environ}
    env["PATH"] = "/usr/bin:/bin"
    try:
        rc, saida, erro = (executar or _executar)(
            [OSASCRIPT, "-l", "JavaScript", "-e", SCRIPT_LEITURA], env, timeout)
    except (subprocess.TimeoutExpired, OSError):
        return INDISPONIVEL, ()
    if rc != 0:
        motivo = (erro or b"").decode("utf-8", "replace").lower()
        negado = "-1743" in motivo or "not authorized" in motivo or "não autoriz" in motivo
        return (SEM_PERMISSAO if negado else INDISPONIVEL), ()
    try:
        if not isinstance(saida, bytes) or len(saida) > MAX_SAIDA:
            raise ValueError("saída inválida")
        dados = json.loads(saida.decode("utf-8"))
        estado, itens = dados["estado"], dados["itens"]
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        return INDISPONIVEL, ()
    if estado in (LISTA_NAO_ENCONTRADA, LISTA_AMBIGUA):
        return estado, ()
    if estado != LEITURA_OK or not isinstance(itens, list):
        return INDISPONIVEL, ()
    lembretes = []
    for item in itens[:MAX_LEMBRETES]:
        if not isinstance(item, dict):
            continue
        ref, texto, criado = item.get("id"), _texto(item.get("titulo"), MAX_TEXTO), \
            _instante(item.get("criado"))
        if isinstance(ref, str) and _REF.match(ref) and texto and criado:
            lembretes.append(Lembrete(ref, texto, criado))
    lembretes.sort(key=lambda l: l.criado)
    return LEITURA_OK, tuple(lembretes)


# -- interpretação (estrutura) ---------------------------------------------------------------

def modelo_local(cliente) -> bool:
    """O cliente só é usado se o host for loopback: a anotação nunca sai da máquina."""
    host = getattr(cliente, "host", None)
    try:
        return isinstance(host, str) and urlsplit(host).hostname in _HOSTS_LOCAIS
    except ValueError:
        return False


def estruturar(dados) -> Tuple[tuple, tuple]:
    """Saída do modelo → (compromissos, tarefas), só com os campos do contrato. Item sem título
    sai; qualquer outro campo (inclusive uma data que o modelo invente) é ignorado."""
    if not isinstance(dados, dict):
        raise ValueError("saída do modelo não é objeto")

    def itens(chave):
        lista = dados.get(chave)
        return [i for i in lista[:MAX_BRUTOS] if isinstance(i, dict)] if isinstance(lista, list) else []

    compromissos = []
    for c in itens("compromissos"):
        titulo = _texto(c.get("titulo"), MAX_TITULO)
        if titulo and len(compromissos) < MAX_ITENS:
            compromissos.append({"titulo": titulo, "dia_dito": _texto(c.get("dia_dito"), MAX_DITO),
                                 "hora_dita": _texto(c.get("hora_dita"), MAX_DITO)})
    indices = {_norm(c["titulo"]): i for i, c in enumerate(compromissos)}
    tarefas = []
    for t in itens("tarefas"):
        titulo = _texto(t.get("titulo"), MAX_TITULO)
        if not titulo or len(tarefas) == MAX_ITENS:
            continue
        compromisso = indices.get(_norm(t.get("relacionada_a"))) if t.get("relacionada_a") else None
        prazo = _texto(t.get("prazo_dito"), MAX_DITO)
        relacao = _norm(prazo) if compromisso is not None and _norm(prazo) in ("antes", "depois") \
            else None
        tarefas.append({"titulo": titulo, "compromisso": compromisso, "relacao": relacao,
                        "prazo_dito": None if relacao else prazo})
    return tuple(compromissos), tuple(tarefas)


# -- resolução determinística ----------------------------------------------------------------

def resolver_dia(dito, criado: datetime, fuso=None) -> Tuple[Optional[date], str]:
    """Dia dito → data, relativa ao dia LOCAL da criação do lembrete."""
    if dito is None:
        return None, AUSENTE
    d = re.sub(r"[- ]feira$", "", _norm(dito))
    base = criado.astimezone(fuso).date()
    if d in _RELATIVOS:
        return base + timedelta(days=_RELATIVOS[d]), DEFINIDA
    if d in _DIAS:
        delta = (_DIAS.index(d) - base.weekday()) % 7
        return (base + timedelta(days=delta), DEFINIDA) if delta else (None, NAO_SUPORTADA)
    return None, NAO_SUPORTADA


def resolver_hora(dita) -> Tuple[Optional[str], Tuple[str, ...], str]:
    """Hora dita → (hora, opções, estado). Opções só quando ambígua."""
    if dita is None:
        return None, (), AUSENTE
    d = re.sub(r"^(?:as|a) ", "", _norm(dita))
    m = _HORA_24.match(d)
    if m:
        hh, mm = int(m.group(1)), int(m.group(2) or 0)
        return ("%02d:%02d" % (hh, mm), (), DEFINIDA) if hh < 24 and mm < 60 else \
            (None, (), NAO_SUPORTADA)
    m = _HORA_FALADA.match(d)
    if not m:
        return None, (), NAO_SUPORTADA
    bruto, periodo = m.group(1), m.group(2)
    h = int(bruto) if bruto.isdigit() else _NUMEROS.get(bruto)
    if bruto.isdigit() and periodo is None and h is not None and 13 <= h <= 23:
        return "%02d:00" % h, (), DEFINIDA
    if h == 12 and periodo is None:                   # "12"/"doze": meia-noite ou meio-dia
        return None, ("00:00", "12:00"), AMBIGUA
    if h is None or not 1 <= h <= 11:
        return None, (), NAO_SUPORTADA
    if periodo:
        faixa, soma = _PERIODOS[periodo]
        return ("%02d:00" % (h + soma), (), DEFINIDA) if h in faixa else (None, (), NAO_SUPORTADA)
    return None, ("%02d:00" % h, "%02d:00" % (h + 12)), AMBIGUA


def montar_proposta(lembrete: Lembrete, estrutura, fuso=None) -> dict:
    """Proposta pública (sem ref nem texto bruto), identificada por um id do servidor."""
    compromissos, tarefas = estrutura
    itens = []
    for c in compromissos:
        dia, estado_dia = resolver_dia(c["dia_dito"], lembrete.criado, fuso)
        hora, opcoes, estado_hora = resolver_hora(c["hora_dita"])
        itens.append({"titulo": c["titulo"], "data": dia.isoformat() if dia else None,
                      "data_status": estado_dia, "hora": hora, "hora_status": estado_hora,
                      "opcoes_hora": list(opcoes)})
    afazeres = []
    for t in tarefas:
        # ligada a um compromisso: a data é a dele; solta: a do prazo dito ou a da pessoa
        dia, estado_dia = (None, None) if t["compromisso"] is not None else \
            resolver_dia(t["prazo_dito"], lembrete.criado, fuso)
        afazeres.append(dict(t, data=dia.isoformat() if dia else None, data_status=estado_dia))
    return {"id": _id_proposta(lembrete), "estado": PRONTA if itens or afazeres else SEM_ITENS,
            "criado": lembrete.criado.isoformat(), "compromissos": itens, "tarefas": afazeres}


def _id_proposta(lembrete: Lembrete) -> str:
    return "cap-" + hashlib.sha256(
        (lembrete.ref + "\n" + lembrete.texto).encode("utf-8")).hexdigest()[:16]


def _falha(lembrete: Lembrete) -> dict:
    return {"id": _id_proposta(lembrete), "estado": FALHOU, "criado": lembrete.criado.isoformat(),
            "compromissos": [], "tarefas": []}


def _data_humana(d) -> str:
    """Data informada pela pessoa (AAAA-MM-DD válida) ou `escolha_invalida`."""
    try:
        if not isinstance(d, str) or not _AAAAMMDD.match(d):
            raise ValueError
        date.fromisoformat(d)
    except ValueError:
        raise CapturaError("escolha_invalida") from None
    return d


def completar(proposta: dict, horas, datas, datas_tarefas=None) -> dict:
    """Proposta + escolhas humanas → itens finais. O cliente só preenche o que a proposta pede:
    hora ambígua (uma das opções), hora não suportada (HH:MM) e data não determinada
    (AAAA-MM-DD) de compromisso ou de tarefa solta. Qualquer outro valor é recusado
    (`escolha_invalida`)."""
    comps, tarefas = proposta["compromissos"], proposta["tarefas"]
    for lista, itens in ((horas, comps), (datas, comps), (datas_tarefas, tarefas)):
        if lista is not None and (not isinstance(lista, list) or len(lista) != len(itens)):
            raise CapturaError("escolha_invalida")
    finais = []
    for i, c in enumerate(comps):
        h = horas[i] if horas is not None else None
        d = datas[i] if datas is not None else None
        if c["hora_status"] == AMBIGUA:
            if h not in c["opcoes_hora"]:
                raise CapturaError("escolha_invalida")
        elif c["hora_status"] == NAO_SUPORTADA:
            if not isinstance(h, str) or not _HHMM.match(h):
                raise CapturaError("escolha_invalida")
        elif h is not None:
            raise CapturaError("escolha_invalida")
        if c["data_status"] in (NAO_SUPORTADA, AUSENTE):
            d = _data_humana(d)
        elif d is not None:
            raise CapturaError("escolha_invalida")
        finais.append({"titulo": c["titulo"], "data": c["data"] if c["data_status"] == DEFINIDA else d,
                       "hora": c["hora"] if c["hora_status"] == DEFINIDA else h})
    afazeres = []
    for i, t in enumerate(tarefas):
        d = datas_tarefas[i] if datas_tarefas is not None else None
        if t["data_status"] in (NAO_SUPORTADA, AUSENTE):
            d = _data_humana(d)
        elif d is not None:                               # ligada ou já definida: não se troca
            raise CapturaError("escolha_invalida")
        afazeres.append({"titulo": t["titulo"], "compromisso": t["compromisso"],
                         "relacao": t["relacao"], "prazo_dito": t["prazo_dito"],
                         "data": t["data"] if t["data_status"] == DEFINIDA else d})
    return {"compromissos": finais, "tarefas": afazeres}


# -- execução no Runtime ---------------------------------------------------------------------

class CapturasLembretes:
    """Lê a lista, interpreta só o que é novo, guarda pendentes em RAM e persiste confirmações.
    `ler`, `modelo`, `fuso` e `relogio` são injetáveis (os testes nunca tocam o Lembretes)."""

    def __init__(self, store, *, ler: Optional[Callable] = None, modelo=None, fuso=None,
                 relogio: Optional[Callable] = None) -> None:
        self._store = store
        self._ler = ler or ler_lembretes
        self._modelo = modelo
        self._fuso = fuso
        self._relogio = relogio or (lambda: datetime.now(timezone.utc))
        self._execucao = threading.Lock()     # uma execução por vez (a segunda recebe 409)
        self._mutex = threading.Lock()        # cache e propostas, trocados de uma vez
        self._cache = {}                      # (ref, texto) → proposta interpretada
        self._propostas = {}                  # id → (ref, proposta) da última execução

    def run(self) -> Tuple[str, Optional[dict]]:
        if not self._execucao.acquire(blocking=False):
            return EM_EXECUCAO, None
        try:
            estado, lembretes = self._ler()
            pendentes, aguardando = [], 0
            if estado == LEITURA_OK:
                confirmados = self._store.capturas_ja_confirmadas([l.ref for l in lembretes])
                with self._mutex:
                    cache = dict(self._cache)
                vivos, propostas, novas = {}, {}, 0
                for lembrete in lembretes:
                    if lembrete.ref in confirmados:
                        continue                          # confirmado: nunca volta ao modelo
                    chave = (lembrete.ref, lembrete.texto)
                    proposta = cache.get(chave)
                    if proposta is None:
                        if novas >= MAX_INTERPRETACOES:
                            aguardando += 1
                            continue
                        novas += 1
                        proposta = self._interpretar(lembrete)
                        if proposta["estado"] != FALHOU:  # falha não fica no cache: tenta de novo
                            vivos[chave] = proposta
                    else:
                        vivos[chave] = proposta
                    propostas[proposta["id"]] = (lembrete.ref, proposta)
                    pendentes.append(proposta)
                with self._mutex:                         # sai quem foi apagado, editado ou confirmado
                    self._cache, self._propostas = vivos, propostas
            proximos = self.proximos()
            agora = self._relogio().astimezone(self._fuso)
            return OK, {"estado": estado, "pendentes": pendentes, "aguardando": aguardando,
                        "proximos": proximos, "para_hoje": para_hoje(proximos, agora),
                        "sessao_estudo": sessao_estudo_atual(self._store, agora)}
        finally:
            self._execucao.release()

    def _interpretar(self, lembrete: Lembrete) -> dict:
        if self._modelo is None or not modelo_local(self._modelo):
            return _falha(lembrete)
        try:
            bruto = self._modelo.generate(PROMPT.format(texto=lembrete.texto), format_json=True)
            return montar_proposta(lembrete, estruturar(json.loads(bruto)), self._fuso)
        except Exception:  # noqa: BLE001 — modelo fora do ar ou fora do contrato: estado, não exceção
            return _falha(lembrete)

    def confirmar(self, proposta_id, horas=None, datas=None, datas_tarefas=None) -> dict:
        if not isinstance(proposta_id, str) or not _ID_PROPOSTA.match(proposta_id):
            raise CapturaError("pedido_invalido")
        with self._mutex:
            achada = self._propostas.get(proposta_id)
        if achada is None:
            raise CapturaError("proposta_desconhecida")
        ref, proposta = achada
        if proposta["estado"] != PRONTA:
            raise CapturaError("nada_para_confirmar")
        if ref in self._store.capturas_ja_confirmadas([ref]):
            return {"confirmada": True, "ja_confirmada": True, "proximos": self.proximos()}
        finais = completar(proposta, horas, datas, datas_tarefas)
        inserida = self._store.captura_confirmar(
            ref, json.dumps(finais, ensure_ascii=False, sort_keys=True),
            self._relogio().isoformat())
        with self._mutex:
            self._cache = {k: v for k, v in self._cache.items() if k[0] != ref}
        return {"confirmada": True, "ja_confirmada": not inserida, "proximos": self.proximos()}

    def proximos(self) -> list:
        """Itens confirmados ainda por vir, de hoje em diante, em ordem de data e hora:
        compromissos (com as tarefas ligadas a eles) e tarefas soltas, cada uma na sua data."""
        hoje = self._relogio().astimezone(self._fuso).date()

        def futura(valor):
            try:
                return date.fromisoformat(valor) >= hoje
            except (TypeError, ValueError):
                return False

        datados = []
        for linha in self._store.listar_capturas_confirmadas(LIMITE_CONFIRMADAS):
            try:
                itens = json.loads(linha["itens_json"])
                comps, tarefas = itens["compromissos"], itens["tarefas"]
            except (ValueError, KeyError, TypeError):
                continue
            for i, c in enumerate(comps):
                if futura(c.get("data")):
                    datados.append(((c["data"], c.get("hora") or "24:00", linha["confirmado_em"]), {
                        "tipo": "compromisso", "titulo": c.get("titulo"), "data": c["data"],
                        "hora": c.get("hora"),
                        "tarefas": [{"titulo": t.get("titulo"), "relacao": t.get("relacao")}
                                    for t in tarefas if t.get("compromisso") == i]}))
            for t in tarefas:
                if t.get("compromisso") is None and futura(t.get("data")):
                    datados.append(((t["data"], "24:00", linha["confirmado_em"]),
                                    {"tipo": "tarefa", "titulo": t.get("titulo"), "data": t["data"]}))
        datados.sort(key=lambda e: e[0])
        return [e for _, e in datados][:MAX_PROXIMOS]

    def prioridades_estudo(self) -> list:
        agora = self.agora()
        return prioridades_estudo(para_hoje(self.proximos(), agora))

    def agora(self) -> datetime:
        return self._relogio().astimezone(self._fuso)

    def sessao_estudo(self):
        return sessao_estudo_atual(self._store, self.agora())

    def iniciar_sessao_estudo(self, tarefa: dict, solicitacao_id: str) -> dict:
        return iniciar_sessao_estudo(
            self._store, tarefa, self.agora(), solicitacao_id)


def criar_capturas_producao(store, env=None) -> Optional[CapturasLembretes]:
    """Instância do Runtime produtivo: Lembretes real e Qwen local (OLLAMA_MODEL), temperatura
    0. `JARVIS_CAPTURAS=off` desliga (a suíte offline usa); sem persistência não há captura."""
    env = os.environ if env is None else env
    if store is None or str(env.get("JARVIS_CAPTURAS", "")).strip().lower() == "off":
        return None
    from .ollama import OllamaClient
    return CapturasLembretes(store, modelo=OllamaClient(timeout=TIMEOUT_MODELO_S, temperature=0,
                                                        num_predict=256))
