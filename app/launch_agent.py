"""LaunchAgent do Jarvis.app — "Iniciar com o Mac" (Sprint 9.6; launchctl na 9.7).

Cria/remove o `.plist` em `~/Library/LaunchAgents` E o carrega/descarrega no `launchd`
(via `launchctl`) para que habilitar/desabilitar tenha **efeito imediato** — sem esperar
o próximo login. O estado real é "o plist existe" (`instalado()`), que é o que o menu
reflete. `plist_dir`, o `runner` (executor de comando) e o `uid` são injetáveis: os testes
não tocam no `launchd` real."""
import os
import subprocess

LABEL_PADRAO = "com.jarvislocal.app"


def _plist_dir_padrao() -> str:
    return os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents")


def _runner_padrao(cmd: list):
    """Executa um comando e devolve (returncode, stdout, stderr). Nunca levanta."""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True)
        return (p.returncode, p.stdout, p.stderr)
    except OSError as e:   # launchctl ausente/erro de exec — trata como falha silenciosa
        return (127, "", str(e))


def program_args_padrao(nome_app: str = "Jarvis") -> list:
    """Args que abrem o app no login, sem depender do caminho absoluto do bundle."""
    return ["/usr/bin/open", "-a", nome_app]


def conteudo_plist(program_args, label: str = LABEL_PADRAO,
                   run_at_load: bool = True) -> str:
    """Monta o XML do LaunchAgent para os argumentos dados."""
    args_xml = "".join(f"    <string>{a}</string>\n" for a in program_args)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
        '<plist version="1.0">\n'
        '<dict>\n'
        '  <key>Label</key>\n'
        f'  <string>{label}</string>\n'
        '  <key>ProgramArguments</key>\n'
        f'  <array>\n{args_xml}  </array>\n'
        '  <key>RunAtLoad</key>\n'
        f'  <{"true" if run_at_load else "false"}/>\n'
        '</dict>\n'
        '</plist>\n'
    )


class LaunchAgent:
    """Instalador/removedor do LaunchAgent + carga/descarga no launchd. Idempotente e
    testável (I/O de arquivo + `runner` injetável — nunca chama o launchd de verdade nos
    testes)."""

    def __init__(self, label: str = LABEL_PADRAO, plist_dir: str = None,
                 runner=None, uid: int = None) -> None:
        self.label = label
        self.plist_dir = plist_dir or _plist_dir_padrao()
        self.runner = runner or _runner_padrao
        self.uid = uid if uid is not None else _uid_atual()

    # -- arquivo do plist -------------------------------------------------
    def caminho(self) -> str:
        return os.path.join(self.plist_dir, f"{self.label}.plist")

    def instalado(self) -> bool:
        """Estado REAL refletido no menu: o LaunchAgent está habilitado?"""
        return os.path.exists(self.caminho())

    def instalar(self, program_args=None, run_at_load: bool = True) -> str:
        """Escreve o `.plist` (não carrega no launchd). Devolve o caminho escrito."""
        args = program_args or program_args_padrao()
        os.makedirs(self.plist_dir, exist_ok=True)
        with open(self.caminho(), "w", encoding="utf-8") as f:
            f.write(conteudo_plist(args, self.label, run_at_load))
        return self.caminho()

    def remover(self) -> bool:
        """Remove o `.plist` se existir. Idempotente (False se já não havia)."""
        try:
            os.remove(self.caminho())
            return True
        except OSError:
            return False

    # -- launchd (efeito imediato) ---------------------------------------
    def _dominio(self) -> str:
        return f"gui/{self.uid}"

    def carregar(self) -> bool:
        """Carrega o agente no launchd (efeito imediato). Usa `bootstrap` (moderno) e cai
        para `load -w` se necessário. Erros (ex.: já carregado) são tolerados."""
        rc, _o, _e = self.runner(["launchctl", "bootstrap", self._dominio(), self.caminho()])
        if rc != 0:
            self.runner(["launchctl", "load", "-w", self.caminho()])
        return True

    def descarregar(self) -> bool:
        """Descarrega do launchd. `bootout` (moderno) + fallback `unload -w`. Tolera erro
        de 'não carregado'."""
        rc, _o, _e = self.runner(["launchctl", "bootout", self._dominio(), self.caminho()])
        if rc != 0:
            self.runner(["launchctl", "unload", "-w", self.caminho()])
        return True

    # -- API de alto nível usada pelo menu -------------------------------
    def ativar(self, program_args=None, run_at_load: bool = True) -> bool:
        """Habilita "Iniciar com o Mac": escreve o plist E carrega no launchd (imediato)."""
        self.instalar(program_args=program_args, run_at_load=run_at_load)
        self.carregar()
        return True

    def desativar(self) -> bool:
        """Desabilita: descarrega do launchd (se havia plist) E remove o plist."""
        if self.instalado():
            self.descarregar()
        return self.remover()


def _uid_atual() -> int:
    """UID do usuário (POSIX). Fallback 0 se indisponível."""
    try:
        return os.getuid()
    except AttributeError:   # pragma: no cover — só em plataformas sem getuid
        return 0
