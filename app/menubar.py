"""Jarvis.app — menu bar do macOS (Sprint 9.6; ambiente do bundle na 9.6.6).

Wrapper FINO em cima do AppController usando `rumps` (menu bar nativo). O `rumps`
(pyobjc) só existe no macOS, então é importado de forma PREGUIÇOSA: este módulo
importa sem rumps (para os testes rodarem em qualquer lugar) — o import real só
acontece dentro de `main()`, quando o app é executado no Mac. Nenhuma regra de negócio
aqui: tudo delega ao AppController, que delega ao RuntimeManager.

9.6.6 — quando EMPACOTADO (py2app), o app: (a) sobe Runtime/Dashboard como
`python -m core.<...>` usando o `sys.executable` REAL do bundle e exporta `PYTHONPATH`
(via `preparar_pythonpath`) para o subprocesso achar `core`; (b) usa um diretório de
dados GRAVÁVEL (`~/Library/Application Support/Jarvis`), pois o bundle é read-only e o
cwd pode ser `/`; (c) manda os logs do app para lá. FORA do bundle, tudo é idêntico ao
9.6 (dados em `data/` relativo à raiz do projeto)."""
import os

from app.launcher import (AppController, ABRIR_DASHBOARD, REINICIAR, PARAR, STATUS, SAIR,
                          INICIAR_COM_MAC, construir_runtime_manager, esta_empacotado,
                          base_dados_app, preparar_sys_path, preparar_pythonpath,
                          program_args_login, _raiz_projeto, DiagnosticoSpawn)
from app.icon import caminho_icone
from app.logs import AppLogger


def program_args_launch_agent(nome_app: str = "Jarvis") -> list:
    """Args do LaunchAgent para abrir este app no login (via /usr/bin/open)."""
    return ["/usr/bin/open", "-a", nome_app]


def _preparar_ambiente() -> dict:
    """Prepara sys.path, diretório de trabalho e (quando empacotado) o diretório de
    dados gravável + o PYTHONPATH dos subprocessos. Devolve as opções do manager/logger."""
    preparar_sys_path()
    if esta_empacotado():
        base = base_dados_app()
        os.makedirs(base, exist_ok=True)
        # O Runtime (subprocesso `python -m core.runtime`) herda estas env:
        banco_do_app = not os.environ.get("JARVIS_DB_PATH")
        os.environ.setdefault("JARVIS_DB_PATH", os.path.join(base, "jarvis_operational.db"))
        # M1A.4 (DEC-068): a raiz de uploads também fica explícita e absoluta (a mesma que o
        # cwd abaixo daria) — o RuntimeManager a repassa aos serviços sem depender do cwd.
        if not (os.environ.get("JARVIS_UPLOADS_DIR") or os.environ.get("JARVIS_UPLOAD_DIR")):
            os.environ["JARVIS_UPLOADS_DIR"] = os.path.join(base, "data", "uploads")
        # M1C.1 (DEC-067): a raiz de anexos, irmã da de uploads, explícita do mesmo jeito — só
        # junto com o banco do app; banco de fora exige a própria raiz (senão o Runtime recusa).
        if banco_do_app:
            os.environ.setdefault("JARVIS_ATTACHMENTS_DIR",
                                  os.path.join(base, "data", "attachments"))
        preparar_pythonpath()   # PYTHONPATH = sys.path atual → o subprocesso acha `core` (9.6.6)
        try:
            os.chdir(base)
        except OSError:
            pass
        return {"frozen": True,
                "dir_estado": os.path.join(base, "runtime_manager"),
                "dir_logs": os.path.join(base, "app_logs")}
    # Fora do bundle: comportamento do 9.6 (raiz do projeto; dados em data/).
    try:
        os.chdir(_raiz_projeto())
    except OSError:
        pass
    return {"frozen": False, "dir_estado": None, "dir_logs": None}


def main() -> int:   # pragma: no cover (GUI real — requer rumps/pyobjc no macOS)
    cfg = _preparar_ambiente()
    import rumps      # import preguiçoso: só no Mac empacotado

    # Spawn com captura de stdout/stderr/argv/exit code dos subprocessos → se o Runtime
    # ou o Dashboard morrer no init, o traceback COMPLETO fica em servico_<nome>.log e é
    # anexado ao log do app (a UI segue mostrando só a mensagem curta) — 9.6.5.
    dir_logs = cfg["dir_logs"] or os.path.join("data", "app_logs")
    diag = DiagnosticoSpawn(dir_logs)
    manager = construir_runtime_manager(frozen=cfg["frozen"], dir_estado=cfg["dir_estado"],
                                        spawn=diag)
    logger = AppLogger(dir_logs=cfg["dir_logs"]) if cfg["dir_logs"] else AppLogger()
    controller = AppController(manager=manager, logger=logger, diagnostico=diag.diagnostico)

    def _toggle_login(sender):
        # alterna com efeito imediato (launchctl) e reflete o estado real no checkmark
        novo = controller.alternar_login(program_args=program_args_login())
        sender.state = 1 if novo else 0
        rumps.notification("Jarvis", "",
                           "Iniciar com o Mac: " + ("ativado" if novo else "desativado"))

    class JarvisStatusApp(rumps.App):
        def __init__(self):
            super().__init__("Jarvis", icon=caminho_icone(), quit_button=None)
            item_login = rumps.MenuItem(INICIAR_COM_MAC, callback=_toggle_login)
            item_login.state = 1 if controller.login_ativo() else 0   # reflete o estado real
            self.menu = [ABRIR_DASHBOARD, REINICIAR, PARAR, STATUS, item_login, SAIR]

        @rumps.clicked(ABRIR_DASHBOARD)
        def _abrir(self, _):
            controller.acao_abrir_dashboard()

        @rumps.clicked(REINICIAR)
        def _reiniciar(self, _):
            r = controller.acao_reiniciar()
            rumps.notification("Jarvis", "", r.get("mensagem", r.get("acao", "Reiniciado.")))

        @rumps.clicked(PARAR)
        def _parar(self, _):
            controller.acao_parar()

        @rumps.clicked(STATUS)
        def _status(self, _):
            rumps.notification("Jarvis", "", controller.acao_status())

        @rumps.clicked(SAIR)
        def _sair(self, _):
            controller.acao_sair()
            rumps.quit_application()

    # Fluxo de abertura ANTES de entrar no loop do menu bar (duplo-clique no .app).
    # Se Runtime/Dashboard não subirem, a causa já fica registrada em data/app_logs
    # (AppController.abrir → logger.falha/crash) — não some só como Status=erro.
    resultado = controller.abrir()
    app = JarvisStatusApp()
    if resultado.get("acao") == "conectado":
        rumps.notification("Jarvis", "", resultado["mensagem"])     # "Jarvis já está em execução"
    elif resultado.get("acao") == "erro":
        rumps.notification("Jarvis", "Falha ao iniciar", resultado.get("mensagem", "Erro."))
    elif resultado.get("acao") == "foreign_instance":                # G0.3: não assume posse
        rumps.notification("Jarvis", "Instância não pertencente", resultado["mensagem"])
    app.run()
    return 0
