"""Jarvis.app — controlador do launcher (Sprint 9.6).

Camada FINA sobre o RuntimeManager headless (Sprint 9.5): não reimplementa nada da
orquestração — só decide "conectar ou iniciar", expõe as ações do menu bar e registra
os eventos. Toda a lógica de processos/PID/health/POSSE dos processos continua no
RuntimeManager (o `encerrar()` reutilizado aqui só derruba o que o próprio manager
subiu — nunca um processo externo).

Testável sem GUI: o RuntimeManager, o relógio e o logger são injetáveis; o menu bar
real (rumps) fica em `app/menubar.py` e só é importado quando o app roda de verdade.

Como o Jarvis.app sobe Runtime/Dashboard quando EMPACOTADO (py2app) — validado na 9.6.6:
dentro do bundle, `sys.executable` aponta para `.../Jarvis.app/Contents/MacOS/python`,
que é um **interpretador Python REAL** (aceita `-c`/`-m`/`file`). Portanto o comando certo
é o MESMO do headless: `[sys.executable, "-m", "core.runtime", ...]`. Basta garantir que
`core` seja importável pelo subprocesso — o app exporta `PYTHONPATH` (via
`preparar_pythonpath`). A tentativa da 9.6.2 (re-exec com a flag `--jarvis-service`) estava
ERRADA: o Python real interpretava `--jarvis-service` como opção dele
("unknown option --jarvis-service") — removida. Fora do bundle nada muda."""
import os
import subprocess
import sys
import time

from core.runtime_manager import (RuntimeManager, RuntimeManagerError,
                                   url_dashboard, ONLINE, FOREIGN_INSTANCE, RESTARTED, STARTED,
                                   _MARK_RUNTIME, _MARK_DASHBOARD, _EMOJI)
from app.logs import AppLogger

# Serviços OBRIGATÓRIOS: se os três estão verdes, o Jarvis está online de fato
# (Ollama/n8n são opcionais e NUNCA derrubam o estado geral).
_OBRIGATORIOS = ("runtime", "dashboard", "sqlite")

# Rótulos EXATOS dos itens do menu bar (a spec 9.6 define estes cinco).
ABRIR_DASHBOARD = "Abrir Dashboard"
REINICIAR = "Reiniciar Jarvis"
PARAR = "Parar Jarvis"
STATUS = "Status"
SAIR = "Sair"
ITENS_MENU = (ABRIR_DASHBOARD, REINICIAR, PARAR, STATUS, SAIR)

# Item de estado (checkmark) — separado das 5 AÇÕES acima (9.7).
INICIAR_COM_MAC = "Iniciar com o Mac"

MSG_JA_RODANDO = "Jarvis já está em execução"
MSG_FOREIGN = ("Há um Jarvis em execução que não pertence a este app (iniciado por outro "
               "caminho). Ele não foi assumido nem encerrado.")


class AppController:
    """Orquestra o launcher delegando TUDO ao RuntimeManager (composição, não herança).
    Nenhum acesso a estado interno do manager: usa só a API pública 9.5
    (`porta_status`, `iniciar`, `encerrar`, `abrir_dashboard`, `health`, `estado`,
    `status_texto`)."""

    def __init__(self, manager: RuntimeManager = None, logger: AppLogger = None,
                 agora=None, diagnostico=None, login_agent=None) -> None:
        self.manager = manager if manager is not None else RuntimeManager()
        self.logger = logger if logger is not None else AppLogger()
        self._agora = agora or time.monotonic
        # Callable opcional (ex.: DiagnosticoSpawn.diagnostico) que devolve o
        # argv/exit code/tail-de-log de cada subprocesso — anexado ao log em caso de
        # falha, para diagnosticar por que Runtime/Dashboard morreu (9.6.5).
        self.diagnostico = diagnostico
        # LaunchAgent para "Iniciar com o Mac" (9.7); injetável nos testes, lazy por padrão.
        self._login_agent = login_agent

    def _logar_falha(self, motivo: str, crash: bool = False, **extra) -> None:
        """Registra a falha CURTA e, se houver diagnóstico do subprocesso, anexa o
        traceback/argv/exit code completos ao log (a UI segue mostrando só a mensagem)."""
        if self.diagnostico is not None:
            try:
                extra.setdefault("servicos", self.diagnostico())
            except Exception:   # noqa: BLE001 — diagnóstico nunca pode derrubar o log
                pass
        (self.logger.crash if crash else self.logger.falha)(motivo, **extra)

    # -- detecção (sem efeitos colaterais) -------------------------------
    def runtime_ativo(self) -> bool:
        """True se Runtime E Dashboard já respondem como Jarvis. NÃO sobe nada:
        usa `porta_status` (que só faz um health-check de leitura)."""
        try:
            return (self.manager.porta_status("runtime") == "jarvis"
                    and self.manager.porta_status("dashboard") == "jarvis")
        except Exception:   # noqa: BLE001 — detecção nunca pode derrubar o app
            return False

    # -- fluxo de abertura (duplo-clique no .app) ------------------------
    def abrir(self) -> dict:
        """Fluxo do duplo-clique. Primeiro reconcilia a posse pelo registro do domínio do
        app (G0.3): depois de um crash, os processos registrados e com identidade conferida
        voltam a ser deste app. Rodando e com posse → só abre o Dashboard e avisa; senão →
        inicia o RuntimeManager (que recusa um Jarvis sem posse como `foreign_instance`),
        espera o health e registra o tempo de startup. Devolve a ação tomada."""
        self.logger.abertura()
        try:
            self.manager.reconciliar()
        except Exception:   # noqa: BLE001 — reconciliação nunca derruba a abertura
            pass
        if self.runtime_ativo() and self.manager.possui_todos():
            self.manager.abrir_dashboard()
            return {"acao": "conectado", "mensagem": MSG_JA_RODANDO}
        inicio = self._agora()
        try:
            saude = self.manager.iniciar()      # sobe o que falta, espera health, abre navegador
        except RuntimeManagerError as e:
            if getattr(e, "codigo", None) == FOREIGN_INSTANCE:
                self.logger.falha(str(e), codigo=FOREIGN_INSTANCE)
                return {"acao": FOREIGN_INSTANCE, "mensagem": MSG_FOREIGN}
            self._logar_falha(str(e))           # + diagnóstico do subprocesso (9.6.5)
            return {"acao": "erro", "mensagem": str(e)}
        except Exception as e:   # noqa: BLE001 — qualquer falha inesperada vira crash logado
            self._logar_falha(f"Falha inesperada: {e}", crash=True)
            return {"acao": "erro", "mensagem": f"Falha inesperada: {e}"}
        self.logger.startup(self._agora() - inicio)
        return {"acao": "iniciado", "mensagem": "Jarvis online.", "saude": saude}

    # -- ações do menu bar -----------------------------------------------
    def acao_abrir_dashboard(self) -> dict:
        self.manager.abrir_dashboard()
        return {"acao": "dashboard", "url": url_dashboard()}

    def acao_reiniciar(self) -> dict:
        """Só responde "reiniciado" quando o manager confirma: posse válida, instância
        anterior encerrada, nova iniciada, health ok e PIDs novos (G0.3)."""
        inicio = self._agora()
        try:
            r = self.manager.reiniciar()
        except RuntimeManagerError as e:
            if getattr(e, "codigo", None) == FOREIGN_INSTANCE:
                return {"acao": FOREIGN_INSTANCE, "mensagem": MSG_FOREIGN}
            self._logar_falha(str(e), contexto="reiniciar")   # + diagnóstico (9.6.5)
            return {"acao": "erro", "mensagem": str(e)}
        status = r.get("status")
        if status == RESTARTED:
            self.logger.startup(self._agora() - inicio, contexto="reiniciar")
            return {"acao": "reiniciado", "saude": r.get("saude")}
        if status == FOREIGN_INSTANCE:
            return {"acao": FOREIGN_INSTANCE, "mensagem": MSG_FOREIGN}
        if status == STARTED:
            return {"acao": "iniciado", "mensagem": "Jarvis não estava em execução; iniciado.",
                    "saude": r.get("saude")}
        self._logar_falha(r.get("mensagem", "reinício não confirmado"), contexto="reiniciar")
        return {"acao": "erro", "mensagem": r.get("mensagem", "Reinício não confirmado.")}

    def acao_parar(self) -> dict:
        rel = self.manager.encerrar()           # só posse comprovada; NUNCA mata externo
        return {"acao": "parado", "status": rel.get("status"), "relatorio": rel}

    def acao_status(self) -> str:
        return self.status_texto()

    def acao_sair(self) -> dict:
        rel = self.manager.encerrar()           # shutdown seguro antes de sair
        self.logger.fechamento()
        return {"acao": "saiu", "relatorio": rel}

    # -- "Iniciar com o Mac" (9.7) ---------------------------------------
    def _agente_login(self):
        if self._login_agent is None:
            from app.launch_agent import LaunchAgent
            self._login_agent = LaunchAgent()
        return self._login_agent

    def login_ativo(self) -> bool:
        """Estado REAL (o que o menu reflete): o LaunchAgent está instalado?"""
        try:
            return self._agente_login().instalado()
        except Exception:   # noqa: BLE001 — nunca derruba o menu
            return False

    def alternar_login(self, program_args=None) -> bool:
        """Alterna "Iniciar com o Mac" (com efeito imediato via launchctl) e devolve o
        NOVO estado (True = ativo). Registra no log do app."""
        ag = self._agente_login()
        if ag.instalado():
            ag.desativar()
            novo = False
        else:
            ag.ativar(program_args=program_args)
            novo = True
        try:
            self.logger.registrar("login_item", ativo=novo)
        except Exception:   # noqa: BLE001 — log é best-effort
            pass
        return novo

    # -- reconciliação de estado (9.6.3) ---------------------------------
    @staticmethod
    def _obrigatorios_verdes(saude: dict) -> bool:
        """True se Runtime + Dashboard + SQLite estão TODOS verdes no health real.
        Opcionais (Ollama/n8n) são ignorados de propósito."""
        if not isinstance(saude, dict):
            return False
        return all(isinstance(saude.get(k), dict) and saude[k].get("estado") == "verde"
                   for k in _OBRIGATORIOS)

    def estado_efetivo(self, saude: dict = None) -> str:
        """Estado REAL para exibição: consulta o health dos obrigatórios e, se os três
        estiverem verdes, devolve ONLINE — mesmo que `manager.estado` esteja
        stale/offline/erro. Caso contrário, mantém `manager.estado` (erro/offline/…
        conforme o contexto). Não muta o manager; não faz spawn; é só leitura."""
        if saude is None:
            try:
                saude = self.manager.health()
            except Exception:   # noqa: BLE001 — nunca deixa o Status derrubar o app
                saude = None
        if self._obrigatorios_verdes(saude):
            return ONLINE
        return self.manager.estado

    # -- status legível ---------------------------------------------------
    def status_texto(self, saude: dict = None) -> str:
        estado = self.estado_efetivo(saude)     # reconciliado com o health real (9.6.3)
        base = f"{_EMOJI.get(estado, '⚪')} {estado}"
        if estado == ONLINE:
            return f"{base} · Dashboard: {url_dashboard()}"
        return base

    # -- observabilidade mínima (Sprint 3) -------------------------------
    def saude_resumida(self) -> dict:
        """Resumo mínimo de saúde para a superfície de Status: app/runtime/dashboard/
        persistence em `ok|degraded|down`, com o último erro REDIGIDO e o `correlation_id`
        quando houver. COMPÕE `manager.health()` (não altera o health nem a UI). Read-only;
        nunca derruba o menu."""
        from core.health import resumir_saude
        try:
            saude = self.manager.health()
        except Exception:   # noqa: BLE001 — Status nunca pode derrubar o app
            saude = {}
        ultimo = getattr(self.manager, "ultimo_erro", "") or None
        # correlation_id da falha só existe onde a ação é rastreada (AuditTrail do Core);
        # no nível do manager pode não haver — reportado como None (quando disponível).
        cid = getattr(self.manager, "ultimo_correlation_id", None)
        return resumir_saude(saude, ultimo_erro=ultimo, correlation_id=cid)

    # -- dispatch do menu (usado pelo wrapper rumps e pelos testes) ------
    def _mapa_acoes(self) -> dict:
        return {ABRIR_DASHBOARD: self.acao_abrir_dashboard,
                REINICIAR: self.acao_reiniciar,
                PARAR: self.acao_parar,
                STATUS: self.acao_status,
                SAIR: self.acao_sair}

    def acionar(self, item: str):
        """Executa a ação de um item de menu pelo rótulo. KeyError se o item não existir."""
        return self._mapa_acoes()[item]()


# ===========================================================================
# 9.6.2 — lançamento dos serviços compatível com py2app + ambiente do app
# ===========================================================================
def esta_empacotado() -> bool:
    """True quando rodando dentro do bundle py2app (`sys.frozen` é setado pelo py2app)."""
    return bool(getattr(sys, "frozen", False))


def _raiz_projeto() -> str:
    """Pasta que contém `core/` e `app/` (para importar/subir os serviços)."""
    aqui = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(aqui)


def preparar_sys_path() -> str:
    """Garante que a raiz do projeto esteja importável. Devolve a raiz."""
    raiz = _raiz_projeto()
    if raiz not in sys.path:
        sys.path.insert(0, raiz)
    return raiz


def base_dados_app(env: dict = None) -> str:
    """Diretório GRAVÁVEL de dados do app quando empacotado (o bundle é read-only e o
    cwd pode ser `/`). Sem caminho pessoal hardcodado: usa `~` (expanduser) ou a env
    `JARVIS_APP_DATA_DIR`."""
    env = env if env is not None else os.environ
    override = env.get("JARVIS_APP_DATA_DIR")
    if override:
        return override
    return os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Jarvis")


def caminho_app_bundle(executavel: str = None) -> str:
    """Caminho do `.app` a partir do executável do bundle
    (`.../Jarvis.app/Contents/MacOS/python`). Devolve '' se não parecer um bundle `.app`."""
    p = executavel or sys.executable
    for _ in range(3):        # MacOS -> Contents -> Jarvis.app
        p = os.path.dirname(p)
    return p if p.endswith(".app") else ""


def program_args_login(executavel: str = None) -> list:
    """Args do LaunchAgent para reabrir ESTE app no login. Usa o caminho absoluto do
    `.app` quando empacotado; senão abre por nome (assume instalado em /Applications)."""
    app = caminho_app_bundle(executavel)
    if app:
        return ["/usr/bin/open", app]
    return ["/usr/bin/open", "-a", "Jarvis"]


def preparar_pythonpath(env: dict = None, caminhos: list = None) -> str:
    """Garante que o subprocesso (o `python` REAL do bundle) encontre o pacote `core`:
    exporta os caminhos de importação do processo atual em `PYTHONPATH`. Derivado de um
    invariante conhecido — o processo do app JÁ importa `core` — e não de hipótese sobre o
    layout interno do bundle. Idempotente; preserva um `PYTHONPATH` já existente (dedup,
    ordem preservada)."""
    env = env if env is not None else os.environ
    caminhos = caminhos if caminhos is not None else [p for p in sys.path if p]
    partes = list(caminhos)
    if env.get("PYTHONPATH"):
        partes += env["PYTHONPATH"].split(os.pathsep)
    visto, final = set(), []
    for p in partes:
        if p and p not in visto:
            visto.add(p)
            final.append(p)
    env["PYTHONPATH"] = os.pathsep.join(final)
    return env["PYTHONPATH"]


def construir_runtime_manager(frozen: bool = None, executavel: str = None,
                              dir_estado: str = None, spawn=None) -> RuntimeManager:
    """Cria o RuntimeManager para o contexto. FORA e DENTRO do bundle o comando é o
    MESMO — `[sys.executable, "-m", "core.<serviço>", ...]` — porque no py2app o
    `sys.executable` é um Python real (9.6.6). No bundle só muda o `dir_estado` (gravável)
    e o `PYTHONPATH` (exportado pelo app via `preparar_pythonpath`, para o subprocesso
    achar `core`). `spawn` opcional (DiagnosticoSpawn) captura a saída; sem ele, spawn
    padrão. `executavel` é aceito por compatibilidade e ignorado (usa-se `sys.executable`)."""
    frozen = esta_empacotado() if frozen is None else frozen
    kwargs = {}
    if spawn is not None:
        kwargs["spawn"] = spawn
    if frozen:
        kwargs["dir_estado"] = dir_estado      # bundle é read-only → dados num local gravável
    return RuntimeManager(**kwargs)             # comando_servico NÃO é injetado: usa o `-m` padrão


# ===========================================================================
# 9.6.5 — diagnóstico do subprocesso (por que Runtime/Dashboard morre no bundle)
# ===========================================================================
def _tail_arquivo(caminho: str, n: int = 50) -> str:
    """Últimas `n` linhas de um arquivo de log (para anexar ao diagnóstico)."""
    try:
        with open(caminho, "r", encoding="utf-8", errors="replace") as fh:
            return "".join(fh.readlines()[-n:])
    except OSError:
        return ""


class DiagnosticoSpawn:
    """`spawn` injetável que CAPTURA stdout+stderr, argv e exit code de cada serviço em
    arquivos de log — para descobrir por que o subprocesso morreu (o `_spawn_padrao` usa
    DEVNULL e engole o traceback). Semântica de processo idêntica (mesmo Popen, mesmo
    `.pid`/`.poll()`): só muda o destino da saída (arquivo em vez de DEVNULL)."""

    def __init__(self, dir_logs: str) -> None:
        self.dir_logs = dir_logs
        self.processos = []          # [{nome, argv, log, popen}]

    def _nome(self, cmd) -> str:
        if _MARK_RUNTIME in cmd:
            return "runtime"
        if _MARK_DASHBOARD in cmd:
            return "dashboard"
        return "servico"

    def __call__(self, cmd, env):
        os.makedirs(self.dir_logs, exist_ok=True)
        nome = self._nome(cmd)
        log_path = os.path.join(self.dir_logs, f"servico_{nome}.log")
        f = open(log_path, "w", encoding="utf-8", buffering=1)
        try:
            f.write(f"# servico: {nome}\n# argv: {cmd}\n# cwd: {os.getcwd()}\n")
            f.flush()
            popen = subprocess.Popen(cmd, env=env, stdout=f,
                                     stderr=subprocess.STDOUT, start_new_session=True)
        finally:
            try:
                f.close()            # o filho já tem seu próprio fd; o pai não precisa manter
            except OSError:
                pass
        self.processos.append({"nome": nome, "argv": list(cmd), "log": log_path,
                               "popen": popen})
        return popen

    def diagnostico(self) -> list:
        """Snapshot por serviço: argv, exit code (None se ainda vivo), caminho do log e o
        tail com o traceback. É isso que o AppController anexa ao log em caso de falha."""
        itens = []
        for p in self.processos:
            try:
                rc = p["popen"].poll()
            except Exception:   # noqa: BLE001
                rc = None
            itens.append({"servico": p["nome"], "argv": p["argv"], "exit_code": rc,
                          "log": p["log"], "tail": _tail_arquivo(p["log"], 60)})
        return itens
