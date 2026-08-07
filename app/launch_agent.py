"""LaunchAgent do Jarvis.app (Sprint 9.6) — abrir automaticamente no login (OPCIONAL).

Cria/remove o `.plist` em `~/Library/LaunchAgents`. A Sprint NÃO ativa nada
automaticamente: fornece só "instalar" (escreve o arquivo) e "remover" (apaga o
arquivo). Nada aqui chama `launchctl`. Caminho do plist e argumentos são injetáveis
para teste."""
import os

LABEL_PADRAO = "com.jarvislocal.app"


def _plist_dir_padrao() -> str:
    return os.path.join(os.path.expanduser("~"), "Library", "LaunchAgents")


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
    """Instalador/removedor do LaunchAgent. Idempotente e testável (só escreve/apaga
    um arquivo — nunca ativa o agente por conta própria)."""

    def __init__(self, label: str = LABEL_PADRAO, plist_dir: str = None) -> None:
        self.label = label
        self.plist_dir = plist_dir or _plist_dir_padrao()

    def caminho(self) -> str:
        return os.path.join(self.plist_dir, f"{self.label}.plist")

    def instalado(self) -> bool:
        return os.path.exists(self.caminho())

    def instalar(self, program_args=None, run_at_load: bool = True) -> str:
        """Cria o `.plist` (não chama launchctl). Devolve o caminho escrito."""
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
