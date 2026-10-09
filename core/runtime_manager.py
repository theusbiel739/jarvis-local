"""Runtime Manager (Sprint 9.5) — inicialização e encerramento com um clique.

Sobe e derruba o Runtime (`python3 -m core.runtime`) e o Dashboard
(`python3 -m core.dashboard`) como se o Jarvis fosse um aplicativo. NÃO mexe no
JarvisCore, MemoryEngine, StudyMemory, ConversationMemory, WebSearcher, Approval
Gate nem no pipeline de candidatura — apenas orquestra os PROCESSOS.

Segurança de processos (requisito): registra PID + comando, prova a PROPRIEDADE
antes de encerrar (o PID ainda executa o módulo do Jarvis?), encerra SOMENTE o que
ele iniciou, nunca usa `pkill` genérico e nunca mata um serviço externo. Se a porta
estiver ocupada por outro processo, mostra erro claro; se já houver um Jarvis
reconhecido, apenas conecta.

Toda dependência com efeito colateral (subprocessos, HTTP, `ps`, portas, navegador,
relógio, sinais) é INJETÁVEL — os testes rodam sem abrir janela, navegador ou processos
reais. Somente biblioteca padrão.

G0.3 (DEC-062) — lifecycle confiável. Cada diretório de estado é um DOMÍNIO de lifecycle
(Terminal: `<repo>/data/runtime_manager`, absoluto e independente do cwd; Jarvis.app:
`~/Library/Application Support/Jarvis/runtime_manager`). O `manager.json` é um registro
persistente de posse (serviço, PID, porta, módulo, executável, argv e hora de início do
processo) que um manager NOVO do mesmo domínio carrega e reconcilia: processo vivo e com
identidade idêntica → continua `owned`; PID morto → entrada velha removida; PID vivo com
identidade diferente → PID reutilizado, nunca sinalizado. Posse nunca é inferida pela porta:
um Jarvis saudável sem registro válido no domínio é `foreign_instance` (não é iniciado outro,
não é assumido, não é encerrado). Encerrar: identidade → TERM → espera limitada → identidade
reconfirmada → KILL só do mesmo PID; `stop` é idempotente (`already_stopped`). Grupos de
processos (`killpg`) ficam fora do escopo.
"""
from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser

from .raizes_locais import ENV_ANEXOS, ENV_UPLOADS, banco_customizado, raiz_anexos, raiz_uploads

# --- estados da interface ---------------------------------------------------
OFFLINE = "offline"          # 🔴
INICIALIZANDO = "inicializando"  # 🟡
ONLINE = "online"            # 🟢
ENCERRANDO = "encerrando"    # 🟡
ERRO = "erro"                # 🔴

_EMOJI = {OFFLINE: "🔴", INICIALIZANDO: "🟡", ONLINE: "🟢", ENCERRANDO: "🟡", ERRO: "🔴"}

# Marcadores para PROVA DE PROPRIEDADE (o processo executa este módulo?).
_MARK_RUNTIME = "core.runtime"
_MARK_DASHBOARD = "core.dashboard"
_SERVICOS = ("runtime", "dashboard")

# Domínio DEV/Terminal: absoluto, ancorado na raiz do repositório (nunca relativo ao cwd).
_RAIZ_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DIR_ESTADO_PADRAO = os.path.join(_RAIZ_REPO, "data", "runtime_manager")
_ARQ_ESTADO = "manager.json"     # registro persistente de posse (G0.3)
_ARQ_LOCK = "manager.lock"       # instância única do manager
_REGISTRO_SCHEMA = 2
_CAMPOS_REGISTRO = ("servico", "pid", "porta", "modulo", "executavel", "argv", "inicio",
                    "cmd", "spawned", "owned")

# Resultados do lifecycle (G0.3).
FOREIGN_INSTANCE = "foreign_instance"   # Jarvis saudável sem posse comprovada neste domínio
ALREADY_STOPPED = "already_stopped"
STOPPED = "stopped"
RESTARTED = "restarted"
STARTED = "started"
FAILED = "failed"
_SAIDA_CLI = {STOPPED: 0, ALREADY_STOPPED: 0, RESTARTED: 0, STARTED: 0, FOREIGN_INSTANCE: 3}


# --- configuração (reaproveita env; adiciona só o necessário) ---------------
def _int_env(nome: str, padrao: int) -> int:
    try:
        return int(os.environ.get(nome, padrao))
    except (TypeError, ValueError):
        return padrao


def porta_runtime() -> int:
    return _int_env("JARVIS_RUNTIME_PORT", 8765)


def porta_dashboard() -> int:
    return _int_env("JARVIS_DASHBOARD_PORT", 3000)


def url_runtime() -> str:
    return os.environ.get("JARVIS_RUNTIME_URL") or f"http://127.0.0.1:{porta_runtime()}"


def url_dashboard() -> str:
    return os.environ.get("JARVIS_DASHBOARD_URL") or f"http://127.0.0.1:{porta_dashboard()}"


def auto_abrir_navegador() -> bool:
    return os.environ.get("JARVIS_AUTO_OPEN_BROWSER", "1").strip().lower() not in ("0", "false", "no", "")


def url_ollama() -> str:
    return os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434"


def url_n8n() -> str:
    return os.environ.get("JARVIS_N8N_URL", "").strip()


# --- implementações padrão das dependências (injetáveis nos testes) ---------
def _http_get_padrao(url: str, timeout: float = 2.0):
    """Devolve (status_int|None, corpo_dict|None). Nunca levanta."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            bruto = r.read().decode("utf-8", errors="ignore")
        try:
            return r.status, json.loads(bruto)
        except (ValueError, TypeError):
            return r.status, None
    except (urllib.error.URLError, urllib.error.HTTPError, OSError, ValueError):
        return None, None


def _porta_ocupada_padrao(port: int) -> bool:
    """True se algo já está escutando em 127.0.0.1:port."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.4)
    try:
        return s.connect_ex(("127.0.0.1", int(port))) == 0
    finally:
        s.close()


def _ps_args_padrao(pid: int) -> str:
    """Linha de comando do processo `pid` (vazia se não existir). macOS e Linux."""
    for flag in ("args", "command"):
        try:
            out = subprocess.run(["ps", "-p", str(pid), "-o", flag + "="],
                                 capture_output=True, text=True, timeout=3)
            if out.returncode == 0 and out.stdout.strip():
                return out.stdout.strip()
        except (OSError, subprocess.SubprocessError):
            continue
    return ""


def _pid_vivo_padrao(pid: int) -> bool:
    """O PID existe e NÃO é zumbi (um zumbi já terminou; só falta ser colhido pelo pai)."""
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError):
        return False
    try:
        r = subprocess.run(["ps", "-p", str(int(pid)), "-o", "stat="], capture_output=True,
                           text=True, timeout=3, env={"LC_ALL": "C", "PATH": "/bin:/usr/bin"})
        if r.stdout.strip().startswith("Z"):
            return False
    except (OSError, subprocess.SubprocessError):
        pass
    return True


def _ps_info_padrao(pid):
    """Identidade observável do processo: hora de início (`lstart`), executável (`comm`) e
    argv (`args`), com locale fixo. None se o processo não existe ou o `ps` falhou."""
    info = {}
    for campo, chave in (("lstart", "inicio"), ("comm", "executavel"), ("args", "argv")):
        try:
            r = subprocess.run(["ps", "-p", str(int(pid)), "-o", campo + "="],
                               capture_output=True, text=True, timeout=3,
                               env={"LC_ALL": "C", "PATH": "/bin:/usr/bin"})
        except (OSError, subprocess.SubprocessError, ValueError):
            return None
        valor = r.stdout.strip()
        if r.returncode != 0 or not valor:
            return None
        info[chave] = valor
    return info


def _spawn_padrao(cmd: list, env: dict):
    """Inicia um subprocesso silencioso e devolve o objeto Popen."""
    return subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)


def _tem_par(tokens, chave: str, valor) -> bool:
    """True se `chave` aparece em `tokens` seguida EXATAMENTE de `valor` (sem substring:
    `core.runtime_manager` não é `core.runtime`)."""
    return any(tokens[i] == chave and tokens[i + 1] == valor for i in range(len(tokens) - 1))


def _escrever_json_atomico(caminho: str, dados) -> None:
    pasta = os.path.dirname(caminho)
    temporario = os.path.join(pasta, ".%s.%d.tmp" % (os.path.basename(caminho), os.getpid()))
    with open(temporario, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temporario, caminho)


class RuntimeManagerError(Exception):
    """Falha estruturada do manager (porta ocupada, timeout, instância dupla...).
    `codigo` distingue `foreign_instance` de erro comum."""

    def __init__(self, mensagem: str = "", codigo: str = "erro") -> None:
        super().__init__(mensagem)
        self.codigo = codigo


class RuntimeManager:
    """Orquestra os processos do Jarvis. Reutilizável e testável (deps injetáveis)."""

    def __init__(self, *, spawn=None, http_get=None, abrir_navegador=None,
                 ps_args=None, porta_ocupada=None, pid_vivo=None,
                 sleep=None, agora=None, dir_estado=None, python=None,
                 comando_servico=None, ps_info=None, enviar_sinal=None) -> None:
        self.spawn = spawn or _spawn_padrao
        self.http_get = http_get or _http_get_padrao
        self.abrir_navegador = abrir_navegador or webbrowser.open
        self.ps_args = ps_args or _ps_args_padrao
        self.ps_info = ps_info or _ps_info_padrao
        self.enviar_sinal = enviar_sinal or os.kill        # injetável: testes nunca sinalizam
        self.porta_ocupada = porta_ocupada or _porta_ocupada_padrao
        self.pid_vivo = pid_vivo or _pid_vivo_padrao
        self.sleep = sleep or time.sleep
        self.agora = agora or time.monotonic
        self.python = python or sys.executable or "python3"
        # Estratégia INJETÁVEL de lançamento dos serviços (Runtime/Dashboard). Padrão
        # (None) = interpretador Python + `-m core.<serviço>` (execução normal). No app
        # empacotado (py2app) `sys.executable` NÃO é um Python, então o launcher injeta
        # um builder próprio (re-exec do bundle). FORA do bundle nada muda.
        self.comando_servico = comando_servico
        self.dir_estado = os.path.abspath(dir_estado or _DIR_ESTADO_PADRAO)
        self._procs = {}          # nome -> entrada do registro + "popen" (só nesta sessão)
        self.estado = OFFLINE
        self.ultimo_erro = ""

    # -- caminhos de estado ----------------------------------------------
    def _caminho(self, arquivo: str) -> str:
        return os.path.join(self.dir_estado, arquivo)

    def _garantir_dir(self) -> None:
        os.makedirs(self.dir_estado, exist_ok=True)

    # -- comandos dos serviços -------------------------------------------
    def _comando(self, nome: str) -> list:
        # Builder injetado (ex.: app empacotado) tem prioridade; senão, o padrão `-m`.
        if self.comando_servico is not None:
            return list(self.comando_servico(nome))
        if nome == "runtime":
            return [self.python, "-m", "core.runtime", "--port", str(porta_runtime())]
        return [self.python, "-m", "core.dashboard", "--port", str(porta_dashboard()),
                "--runtime", url_runtime()]

    def _marcador(self, nome: str) -> str:
        return _MARK_RUNTIME if nome == "runtime" else _MARK_DASHBOARD

    @staticmethod
    def _porta(nome: str) -> int:
        return porta_runtime() if nome == "runtime" else porta_dashboard()

    # -- identificação de "é Jarvis?" ------------------------------------
    def _health_runtime(self):
        return self.http_get(url_runtime() + "/health")

    def _health_dashboard(self):
        return self.http_get(url_dashboard() + "/health")

    @staticmethod
    def _corpo_eh_jarvis(nome: str, corpo) -> bool:
        if not isinstance(corpo, dict):
            return False
        if nome == "runtime":
            return corpo.get("service") == "jarvis-local"
        return ("online" in corpo) or (corpo.get("service") == "jarvis-local")

    def porta_status(self, nome: str) -> str:
        """'livre' | 'jarvis' (já rodando e reconhecido) | 'externa' (ocupada por outro)."""
        port = porta_runtime() if nome == "runtime" else porta_dashboard()
        if not self.porta_ocupada(port):
            return "livre"
        _st, corpo = (self._health_runtime() if nome == "runtime" else self._health_dashboard())
        return "jarvis" if self._corpo_eh_jarvis(nome, corpo) else "externa"

    # -- instância única (lock legítimo é preservado; lock velho é limpo) --
    def _ler_lock(self):
        """(pid, inicio|None) do lock, ou None. Aceita o formato antigo (só o PID)."""
        try:
            with open(self._caminho(_ARQ_LOCK), "r", encoding="utf-8") as f:
                bruto = f.read().strip()
        except OSError:
            return None
        try:
            dados = json.loads(bruto) if bruto else None
        except ValueError:
            return None
        if isinstance(dados, int) and not isinstance(dados, bool):
            return dados, None                                   # formato antigo (9.5)
        if isinstance(dados, dict) and isinstance(dados.get("pid"), int):
            return dados["pid"], dados.get("inicio")
        return None

    def _lock_legitimo(self, pid, inicio) -> bool:
        """O dono do lock ainda é o mesmo processo vivo (PID + hora de início, quando há)."""
        if not pid or pid <= 0 or not self.pid_vivo(pid):
            return False
        if inicio is None:
            return True
        info = self.ps_info(pid)
        return bool(info) and info.get("inicio") == inicio

    def _lock_ativo(self) -> bool:
        dono = self._ler_lock()
        if dono is None:
            return False
        pid, inicio = dono
        return pid != os.getpid() and self._lock_legitimo(pid, inicio)

    def _adquirir_lock(self) -> None:
        self._garantir_dir()
        info = self.ps_info(os.getpid()) or {}
        _escrever_json_atomico(self._caminho(_ARQ_LOCK),
                               {"pid": os.getpid(), "inicio": info.get("inicio")})

    def _liberar_lock(self) -> None:
        """Remove só o próprio lock ou um lock velho; nunca o de outro manager vivo."""
        dono = self._ler_lock()
        if dono is None:
            return
        pid, inicio = dono
        if pid == os.getpid() or not self._lock_legitimo(pid, inicio):
            try:
                os.remove(self._caminho(_ARQ_LOCK))
            except OSError:
                pass

    # -- registro persistente de posse (G0.3) ----------------------------
    def _ler_registro(self) -> dict:
        try:
            with open(self._caminho(_ARQ_ESTADO), "r", encoding="utf-8") as f:
                dados = json.load(f)
        except (OSError, ValueError):
            return {}
        servicos = dados.get("servicos") if isinstance(dados, dict) else None
        if not isinstance(servicos, dict):
            return {}
        return {n: e for n, e in servicos.items() if n in _SERVICOS and isinstance(e, dict)}

    def _gravar_registro(self) -> None:
        """Grava (atômico) só as entradas `owned`; sem nenhuma, remove o registro."""
        servicos = {n: {k: p.get(k) for k in _CAMPOS_REGISTRO}
                    for n, p in self._procs.items() if p.get("owned")}
        if not servicos:
            try:
                os.remove(self._caminho(_ARQ_ESTADO))
            except OSError:
                pass
            return
        self._garantir_dir()
        _escrever_json_atomico(self._caminho(_ARQ_ESTADO), {
            "schema": _REGISTRO_SCHEMA, "manager_pid": os.getpid(), "servicos": servicos})

    def _salvar_estado(self) -> None:          # nome mantido (9.5)
        self._gravar_registro()

    def _identidade_confere(self, nome: str, p: dict) -> bool:
        """Identidade forte: PID + hora de início + executável + argv exatos + módulo exato
        + porta. Qualquer campo ausente ou diferente → não é (mais) nosso."""
        pid, porta, modulo = p.get("pid"), p.get("porta"), self._marcador(nome)
        campos = (p.get("inicio"), p.get("executavel"), p.get("argv"))
        if (not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0
                or not isinstance(porta, int) or isinstance(porta, bool)
                or p.get("modulo") != modulo
                or not all(isinstance(c, str) and c for c in campos)):
            return False
        info = self.ps_info(pid)
        if not info:
            return False
        tokens = str(info.get("argv", "")).split()
        return (info.get("inicio") == p["inicio"] and info.get("executavel") == p["executavel"]
                and info.get("argv") == p["argv"] and _tem_par(tokens, "-m", modulo)
                and _tem_par(tokens, "--port", str(porta)))

    def _classificar(self, nome: str, e: dict) -> str:
        """'owned' | 'stale' (PID morto ou ausente) | 'invalido' (PID vivo, identidade outra)."""
        pid = e.get("pid")
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0 or not self.pid_vivo(pid):
            return "stale"
        return "owned" if self._identidade_confere(nome, e) else "invalido"

    def reconciliar(self) -> dict:
        """Carrega o registro do domínio: recupera a posse comprovada (ex.: depois que o
        processo que iniciou terminou, ou depois de um crash do app), remove entradas velhas
        e invalida PIDs reutilizados — sem sinalizar nada."""
        rel = {"owned": [], "stale": [], "invalidos": []}
        registro = self._ler_registro()
        for nome, e in registro.items():
            if nome in self._procs:
                continue                                         # já conhecido nesta sessão
            entrada = {k: e.get(k) for k in _CAMPOS_REGISTRO}
            entrada.update(servico=nome, spawned=True, owned=True, popen=None)
            classe = self._classificar(nome, entrada)
            if classe == "owned":
                self._procs[nome] = entrada
                rel["owned"].append(nome)
            else:
                rel["stale" if classe == "stale" else "invalidos"].append(nome)
        if registro:
            self._gravar_registro()
        return rel

    def situacao(self) -> dict:
        """Visão somente leitura do domínio (não altera registro nem processos)."""
        rel = {"dominio": self.dir_estado, "owned": [], "stale": [], "invalidos": []}
        for nome, e in self._ler_registro().items():
            classe = self._classificar(nome, e)
            rel["owned" if classe == "owned" else "stale" if classe == "stale"
                else "invalidos"].append(nome)
        return rel

    def possui_todos(self) -> bool:
        """True se Runtime E Dashboard têm posse comprovada neste domínio."""
        return all(n in self._procs and self._procs[n].get("owned") for n in _SERVICOS)

    def _limpar_estado(self) -> None:
        for arq in (_ARQ_ESTADO,):
            try:
                os.remove(self._caminho(arq))
            except OSError:
                pass

    # -- dependências locais ---------------------------------------------
    def verificar_dependencias(self) -> dict:
        """Checa o mínimo para subir. sqlite3 e o interpretador são obrigatórios;
        tkinter é necessário só para a janela (opcional aqui)."""
        dep = {}
        try:
            import sqlite3  # noqa: F401
            dep["sqlite3"] = True
        except ImportError:
            dep["sqlite3"] = False
        dep["python"] = bool(self.python)
        try:
            import tkinter  # noqa: F401
            dep["tkinter"] = True
        except Exception:   # noqa: BLE001 — Tk pode faltar sem impedir o manager
            dep["tkinter"] = False
        return dep

    # -- health agregado --------------------------------------------------
    def health(self) -> dict:
        """Estado individual dos 5 serviços. verde=disponível, amarelo=opcional/offline,
        vermelho=obrigatório com falha. Obrigatórios: runtime, dashboard, sqlite."""
        st_rt, corpo_rt = self._health_runtime()
        runtime_ok = self._corpo_eh_jarvis("runtime", corpo_rt)
        st_db, corpo_db = self._health_dashboard()
        dashboard_ok = self._corpo_eh_jarvis("dashboard", corpo_db)
        # SQLite: reportado pelo /health do runtime (persistencia).
        sqlite_ok = bool(isinstance(corpo_rt, dict) and corpo_rt.get("persistencia"))
        # Ollama (opcional).
        st_ol, _c = self.http_get(url_ollama() + "/api/tags")
        ollama_ok = st_ol is not None
        # n8n (opcional; só se configurado).
        n8n_conf = bool(url_n8n())
        n8n_ok = False
        if n8n_conf:
            st_n, _c2 = self.http_get(url_n8n())
            n8n_ok = st_n is not None

        def obrig(ok):
            return "verde" if ok else "vermelho"

        def opc(ok, conf=True):
            return "verde" if ok else ("amarelo")

        saude = {
            "runtime": {"estado": obrig(runtime_ok), "obrigatorio": True},
            "dashboard": {"estado": obrig(dashboard_ok), "obrigatorio": True},
            "sqlite": {"estado": obrig(sqlite_ok), "obrigatorio": True},
            "ollama": {"estado": opc(ollama_ok), "obrigatorio": False},
            "n8n": {"estado": ("verde" if n8n_ok else "amarelo"),
                    "obrigatorio": False, "configurado": n8n_conf},
        }
        saude["pronto"] = runtime_ok and dashboard_ok and sqlite_ok
        return saude

    # -- ciclo de vida ----------------------------------------------------
    def _capturar_identidade(self, pid: int, modulo: str, porta: int):
        """Identidade do processo recém-criado, depois que o executável estabiliza (o Python
        framework do macOS faz re-exec logo após o spawn). None se não estabilizar."""
        anterior = None
        for _ in range(30):
            info = self.ps_info(pid)
            tokens = str((info or {}).get("argv", "")).split()
            ok = (bool(info) and _tem_par(tokens, "-m", modulo)
                  and _tem_par(tokens, "--port", str(porta)))
            if ok and info == anterior:
                return info
            anterior = info if ok else None
            self.sleep(0.15)
        return None

    def iniciar(self, timeout: float = 25.0) -> dict:
        """Sobe os serviços que faltam e espera ficarem saudáveis. Devolve o health.
        Reconhece a instância já `owned` do próprio domínio; um Jarvis saudável SEM posse
        comprovada → `RuntimeManagerError(codigo=foreign_instance)`, sem iniciar outro e sem
        assumi-lo. Porta ocupada por outro processo → erro claro, nunca mata."""
        if self._lock_ativo():
            self.estado = ERRO
            self.ultimo_erro = "Outra instância do Runtime Manager já está em execução."
            raise RuntimeManagerError(self.ultimo_erro, codigo="instancia_dupla")

        dep = self.verificar_dependencias()
        if not dep.get("sqlite3"):
            self.estado = ERRO
            self.ultimo_erro = "Dependência obrigatória ausente: sqlite3."
            raise RuntimeManagerError(self.ultimo_erro)

        self.estado = INICIALIZANDO
        self.ultimo_erro = ""
        self._adquirir_lock()
        self.reconciliar()

        # Verifica portas ANTES de subir: externo → erro; Jarvis sem posse → foreign.
        for nome in _SERVICOS:
            if nome in self._procs:
                continue                                         # owned por registro válido
            status = self.porta_status(nome)
            port = self._porta(nome)
            if status == "externa":
                self.estado = ERRO
                self.ultimo_erro = (f"A porta {port} ({nome}) está ocupada por outro "
                                    f"processo que não é o Jarvis. Libere-a e tente novamente.")
                self._liberar_lock()
                raise RuntimeManagerError(self.ultimo_erro, codigo="porta_externa")
            if status == "jarvis":
                self.estado = ERRO
                self.ultimo_erro = (f"Há um Jarvis em execução na porta {port} ({nome}) que não "
                                    "pertence a este lifecycle; ele não foi assumido nem alterado.")
                self._liberar_lock()
                raise RuntimeManagerError(self.ultimo_erro, codigo=FOREIGN_INSTANCE)

        # Sobe só o que não tem posse comprovada (as portas estão livres).
        for nome in _SERVICOS:
            if nome in self._procs:
                continue
            cmd = self._comando(nome)
            env = dict(os.environ)
            env["JARVIS_RUNTIME_URL"] = url_runtime()
            # M1A.4 (DEC-068): a MESMA raiz de uploads, ABSOLUTA, para Runtime e Dashboard —
            # os serviços não dependem do próprio cwd para a File Boundary.
            env[ENV_UPLOADS] = raiz_uploads(env)
            # M1C.1 (DEC-067): idem para os anexos, mas a raiz PADRÃO só acompanha o banco
            # padrão. Banco customizado sem raiz explícita segue sem ela: o Runtime recusa.
            if env.get(ENV_ANEXOS) or not banco_customizado(env=env):
                env[ENV_ANEXOS] = raiz_anexos(env)
            else:
                env.pop(ENV_ANEXOS, None)
            try:
                popen = self.spawn(cmd, env)
            except OSError as e:
                self.ultimo_erro = f"Falha ao iniciar {nome}: {e}"
                self.encerrar()
                self.estado = ERRO
                raise RuntimeManagerError(self.ultimo_erro) from e
            port, modulo = self._porta(nome), self._marcador(nome)
            entrada = {"servico": nome, "pid": getattr(popen, "pid", None), "cmd": cmd,
                       "porta": port, "modulo": modulo, "inicio": None, "executavel": None,
                       "argv": None, "spawned": True, "owned": True, "popen": popen}
            info = self._capturar_identidade(entrada["pid"], modulo, port)
            if info:
                entrada.update(inicio=info["inicio"], executavel=info["executavel"],
                               argv=info["argv"])
            self._procs[nome] = entrada
            self._gravar_registro()

        # Aguarda health checks (runtime + dashboard) até o timeout.
        limite = self.agora() + float(timeout)
        while self.agora() < limite:
            # Se um subprocesso que iniciamos morreu, aborta com erro claro.
            for nome, p in self._procs.items():
                popen = p.get("popen")
                if p.get("spawned") and popen is not None and popen.poll() is not None:
                    self.ultimo_erro = f"O processo {nome} encerrou inesperadamente durante a inicialização."
                    self.encerrar()
                    self.estado = ERRO
                    raise RuntimeManagerError(self.ultimo_erro)
            saude = self.health()
            if saude["pronto"]:
                self._recapturar_identidades()
                self.estado = ONLINE
                if auto_abrir_navegador():
                    try:
                        self.abrir_navegador(url_dashboard())
                    except Exception:   # noqa: BLE001 — navegador é conveniência
                        pass
                return saude
            self.sleep(0.3)

        # Timeout: encerra o que iniciamos e reporta.
        self.ultimo_erro = ("Tempo esgotado aguardando Runtime/Dashboard ficarem online. "
                            "Verifique os logs e tente novamente.")
        self.encerrar()
        self.estado = ERRO
        raise RuntimeManagerError(self.ultimo_erro)

    def _recapturar_identidades(self) -> None:
        """Com o health ok, o processo já passou do re-exec: confirma a identidade dos filhos
        desta sessão (o Popen garante que o PID é o nosso) e atualiza o registro."""
        mudou = False
        for nome, p in self._procs.items():
            popen = p.get("popen")
            if popen is None or popen.poll() is not None:
                continue
            info = self.ps_info(p["pid"])
            tokens = str((info or {}).get("argv", "")).split()
            if (info and _tem_par(tokens, "-m", p["modulo"])
                    and _tem_par(tokens, "--port", str(p["porta"]))
                    and (info["inicio"], info["executavel"], info["argv"])
                    != (p.get("inicio"), p.get("executavel"), p.get("argv"))):
                p.update(inicio=info["inicio"], executavel=info["executavel"], argv=info["argv"])
                mudou = True
        if mudou:
            self._gravar_registro()

    def reiniciar(self, timeout: float = 25.0) -> dict:
        """Reinício só é `restarted` com posse válida, instância anterior encerrada, nova
        iniciada, health ok e PIDs realmente novos. Sem posse e com Jarvis no ar →
        `foreign_instance`; nada no ar → inicia, mas como `started` (não é reinício)."""
        self.reconciliar()
        antes = {n: p.get("pid") for n, p in self._procs.items()}
        if not antes:
            estrangeiros = [n for n in _SERVICOS if self.porta_status(n) == "jarvis"]
            if estrangeiros:
                return {"status": FOREIGN_INSTANCE, "reiniciado": False, "foreign": estrangeiros,
                        "mensagem": "Há um Jarvis em execução que não pertence a este lifecycle; "
                                    "nada foi reiniciado."}
            return {"status": STARTED, "reiniciado": False, "saude": self.iniciar(timeout)}
        parada = self.encerrar()
        if parada["falhas"] or parada["ignorados"] or set(parada["encerrados"]) != set(antes):
            return {"status": FAILED, "reiniciado": False, "parada": parada,
                    "mensagem": "Reinício não confirmado: a instância anterior não foi "
                                "encerrada por completo."}
        saude = self.iniciar(timeout)
        depois = {n: p.get("pid") for n, p in self._procs.items()}
        novos = all(depois.get(n) and depois[n] != antes[n] for n in antes)
        ok = bool(saude.get("pronto")) and novos
        return {"status": RESTARTED if ok else FAILED, "reiniciado": ok, "saude": saude}

    def abrir_dashboard(self) -> None:
        try:
            self.abrir_navegador(url_dashboard())
        except Exception:   # noqa: BLE001
            pass

    def _pertence_ao_jarvis(self, pid, marcador: str) -> bool:
        """Checagem leve (9.5), agora por token EXATO: `-m <marcador>` no argv. A decisão de
        sinalizar usa a identidade forte (`_identidade_confere`)."""
        if not pid:
            return False
        return _tem_par(str(self.ps_args(pid) or "").split(), "-m", marcador)

    def _vivo(self, p: dict) -> bool:
        popen = p.get("popen")
        if popen is not None:
            return popen.poll() is None                          # filho desta sessão (colhe zumbi)
        return bool(p.get("pid")) and self.pid_vivo(p["pid"])

    def _pode_sinalizar(self, nome: str, p: dict) -> bool:
        if p.get("inicio") is None and p.get("popen") is not None:
            return p["popen"].poll() is None                     # identidade não capturada: só o
        return self._identidade_confere(nome, p)                 # próprio filho vivo desta sessão

    def _terminar(self, nome: str, p: dict) -> str:
        """'encerrado' | 'ignorado' (identidade não confere: não é nosso) | 'falha'.
        TERM → espera limitada → identidade reconfirmada → KILL só do mesmo PID."""
        if not self._vivo(p):
            return "encerrado"
        if not self._pode_sinalizar(nome, p):
            return "ignorado"
        pid = p["pid"]
        for sinal, esperas in ((signal.SIGTERM, 20), (signal.SIGKILL, 10)):
            if sinal == signal.SIGKILL and not self._pode_sinalizar(nome, p):
                return "encerrado" if not self._vivo(p) else "ignorado"
            try:
                self.enviar_sinal(pid, sinal)
            except ProcessLookupError:
                return "encerrado"
            except (OSError, ValueError):
                return "falha"
            for _ in range(esperas):
                if not self._vivo(p):
                    return "encerrado"
                self.sleep(0.1)
        return "falha"

    def encerrar(self) -> dict:
        """Encerra SOMENTE processos com posse comprovada neste domínio (nesta sessão ou
        recuperados do registro). Idempotente: nada a encerrar → `already_stopped`; Jarvis no
        ar sem posse → `foreign_instance` (preservado, nunca sinalizado)."""
        self.estado = ENCERRANDO
        rec = self.reconciliar()
        relatorio = {"status": None, "encerrados": [], "preservados": [],
                     "ignorados": list(rec["invalidos"]), "stale": list(rec["stale"]),
                     "falhas": []}
        for nome, p in list(self._procs.items()):
            resultado = self._terminar(nome, p)
            if resultado == "falha":
                relatorio["falhas"].append(nome)                 # continua registrado
                continue
            relatorio["encerrados" if resultado == "encerrado" else "ignorados"].append(nome)
            del self._procs[nome]
        self._gravar_registro()
        self._liberar_lock()
        if relatorio["falhas"]:
            relatorio["status"] = "partial" if relatorio["encerrados"] else FAILED
            self.estado = ERRO
            return relatorio
        if relatorio["encerrados"]:
            relatorio["status"] = STOPPED
        else:
            relatorio["preservados"] = [n for n in _SERVICOS if self.porta_status(n) == "jarvis"]
            relatorio["status"] = FOREIGN_INSTANCE if relatorio["preservados"] else ALREADY_STOPPED
        self.estado = OFFLINE
        return relatorio

    def status_texto(self) -> str:
        return f"{_EMOJI.get(self.estado, '⚪')} {self.estado}"


# ---------------------------------------------------------------------------
# Interface Tkinter (Sprint 9.5.1) — CLASSIC tk + cores explícitas (não depende do
# tema Aqua do macOS, que renderizava a janela em branco/escuro). Layout único por
# container (pack), tamanho mínimo, widgets visíveis já no estado Offline. Start/stop
# rodam em THREAD (o mainloop nunca bloqueia); a UI é atualizada pela thread principal
# via `root.after`. A camada é TESTÁVEL: o módulo `tk` e o executor são injetáveis, os
# métodos de lógica são puros e os testes nunca abrem janela real.
# ---------------------------------------------------------------------------
# Paleta explícita e legível (sem depender de tema externo; nada de preto sobre preto).
_UI_BG = "#f3f4f6"
_UI_FG = "#1b1e26"
_UI_MUTED = "#5b6472"
_UI_ACCENT = "#1f6feb"
_UI_ACCENT_2 = "#e5e7eb"
_COR_SAUDE = {"verde": "#2ea043", "amarelo": "#d29922", "vermelho": "#da3633"}
_COR_ESTADO = {OFFLINE: "#da3633", INICIALIZANDO: "#d29922", ONLINE: "#2ea043",
               ENCERRANDO: "#d29922", ERRO: "#da3633"}
_ROTULO_ESTADO = {OFFLINE: "Offline", INICIALIZANDO: "Inicializando…", ONLINE: "Online",
                  ENCERRANDO: "Encerrando…", ERRO: "Erro"}
_SERVICOS_HEALTH = ("runtime", "dashboard", "sqlite", "ollama", "n8n")
_ROTULO_SERVICO = {"runtime": "Runtime", "dashboard": "Dashboard", "sqlite": "SQLite",
                   "ollama": "Ollama", "n8n": "n8n"}
_UI_BORDA_DEBUG = "#cc3333"   # borda visível dos frames no modo --ui-debug


def _importar_tk():
    import tkinter as tk
    return tk


def _executar_em_thread(fn) -> None:
    import threading
    threading.Thread(target=fn, daemon=True).start()


class LauncherUI:
    """Janela local do Jarvis. Classic tk + cores explícitas; start/stop em thread."""

    def __init__(self, manager: RuntimeManager = None, tk=None, runner=None) -> None:
        self.manager = manager or RuntimeManager()
        self._tk = tk if tk is not None else None   # importado tarde (lazy) em montar()
        self.runner = runner or _executar_em_thread
        self.root = None
        self.widgets = {}          # referências (também usadas nos testes)
        self._ocupado = False
        # Sprint 9.5.2 — o health é buscado em BACKGROUND e guardado aqui; a thread
        # principal (refletir) NUNCA faz HTTP. `_vivo` mantém o _tick reagendando
        # enquanto a janela existe; `_saude_em_curso` evita empilhar buscas.
        self._saude_cache = None
        self._vivo = True
        self._saude_em_curso = False

    # -- lógica PURA (testável sem Tk) -----------------------------------
    @staticmethod
    def texto_botao(estado: str) -> str:
        if estado == ONLINE:
            return "Encerrar Jarvis"
        if estado == ERRO:
            return "Tentar novamente"
        if estado in (INICIALIZANDO, ENCERRANDO):
            return "Aguarde…"
        return "Iniciar Jarvis"

    @staticmethod
    def mostrar_dashboard(estado: str) -> bool:
        return estado == ONLINE

    @staticmethod
    def indicador(estado: str):
        return _COR_ESTADO.get(estado, "#888888"), _ROTULO_ESTADO.get(estado, estado)

    @staticmethod
    def linhas_health(saude: dict) -> list:
        linhas = []
        for k in _SERVICOS_HEALTH:
            est = ((saude or {}).get(k) or {}).get("estado", "vermelho")
            linhas.append((k, _COR_SAUDE.get(est, "#888888"), est))
        return linhas

    # -- montagem dos widgets (Tk) — estrutura macOS-safe ----------------
    def _frame(self, master, debug=False):
        """Frame com bg explícito e (no modo debug) uma BORDA visível para inspeção."""
        tk = self._tk
        if debug:
            f = tk.Frame(master, bg=_UI_BG, highlightbackground=_UI_BORDA_DEBUG,
                         highlightthickness=1, bd=1, relief="solid")
        else:
            f = tk.Frame(master, bg=_UI_BG)
        return f

    def montar(self, debug: bool = False):
        """Constrói a janela com uma árvore simples e macOS-safe:
            root → main_frame → [titulo, header, services, diagnóstico, actions].
        Todos os containers usam SÓ `pack(fill="x")`; nada de place/Canvas; geometry
        próxima de 460×420; cores fg/bg explícitas; o painel de serviços, o diagnóstico
        e os dois botões ficam SEMPRE montados (o estado muda texto/cor/enabled, nunca
        esconde componentes)."""
        tk = self._tk or _importar_tk()
        self._tk = tk
        self.root = tk.Tk()
        self.root.title("Jarvis Local")
        try:
            self.root.geometry("460x420")
            self.root.minsize(420, 380)
            self.root.configure(bg=_UI_BG)
        except Exception:   # noqa: BLE001 — fakes de teste podem não ter esses métodos
            pass

        main = self._frame(self.root, debug)
        main.pack(fill="both", expand=True, padx=16, pady=14)
        self.widgets["main_frame"] = main

        # título (sempre visível)
        self.widgets["titulo"] = tk.Label(main, text="Jarvis Local", bg=_UI_BG, fg=_UI_FG,
                                          font=("Helvetica", 18, "bold"), anchor="w")
        self.widgets["titulo"].pack(fill="x", pady=(0, 8))

        # header: indicador de estado (● colorido + rótulo)
        header = self._frame(main, debug)
        header.pack(fill="x", pady=(0, 8))
        self.widgets["header_frame"] = header
        self.widgets["dot"] = tk.Label(header, text="●", bg=_UI_BG, fg=_COR_ESTADO[OFFLINE],
                                       font=("Helvetica", 16))
        self.widgets["dot"].pack(side="left")
        self.widgets["status"] = tk.Label(header, text=_ROTULO_ESTADO[OFFLINE], bg=_UI_BG,
                                          fg=_UI_FG, font=("Helvetica", 13, "bold"))
        self.widgets["status"].pack(side="left", padx=6)

        # serviços (SEMPRE visível — nunca escondido para representar estado)
        servicos = self._frame(main, debug)
        servicos.pack(fill="x", pady=(0, 8))
        self.widgets["services_frame"] = servicos
        self.widgets["health"] = {}
        for k in _SERVICOS_HEALTH:
            row = self._frame(servicos, debug)
            row.pack(fill="x")
            dot = tk.Label(row, text="●", bg=_UI_BG, fg="#888888", font=("Helvetica", 12))
            dot.pack(side="left")
            nome = tk.Label(row, text=_ROTULO_SERVICO.get(k, k), bg=_UI_BG, fg=_UI_FG,
                            font=("Helvetica", 12), anchor="w")
            nome.pack(side="left", padx=6)
            self.widgets["health"][k] = (dot, nome)

        # diagnóstico (SEMPRE montado)
        self.widgets["diag"] = tk.Label(main, text="Pronto para iniciar.", bg=_UI_BG, fg=_UI_MUTED,
                                        wraplength=420, justify="left", anchor="w")
        self.widgets["diag"].pack(fill="x", pady=(4, 10))

        # ações (os dois botões SEMPRE montados; o Dashboard só habilita quando Online)
        acoes = self._frame(main, debug)
        acoes.pack(fill="x")
        self.widgets["actions_frame"] = acoes
        self.widgets["botao"] = tk.Button(acoes, text="Iniciar Jarvis", command=self._acao_principal,
                                          bg=_UI_ACCENT, fg="#ffffff", activebackground="#1a5fd0",
                                          activeforeground="#ffffff", highlightbackground=_UI_BG,
                                          font=("Helvetica", 13, "bold"))
        self.widgets["botao"].pack(side="left")
        self.widgets["botao_dash"] = tk.Button(acoes, text="Abrir Dashboard",
                                               command=self.manager.abrir_dashboard, bg=_UI_ACCENT_2,
                                               fg=_UI_FG, highlightbackground=_UI_BG,
                                               font=("Helvetica", 12))
        self.widgets["botao_dash"].pack(side="left", padx=8)

        try:
            self.root.protocol("WM_DELETE_WINDOW", self._ao_fechar)
        except Exception:   # noqa: BLE001
            pass
        self.refletir()
        return self.root

    # -- atualização de estado (thread principal) ------------------------
    def refletir(self, saude: dict = None) -> None:
        estado = self.manager.estado
        cor, rotulo = self.indicador(estado)
        self.widgets["dot"].config(fg=cor)
        self.widgets["status"].config(text=rotulo)
        self.widgets["botao"].config(text=self.texto_botao(estado))
        try:
            self.widgets["botao"].config(
                state=("disabled" if estado in (INICIALIZANDO, ENCERRANDO) else "normal"))
        except Exception:   # noqa: BLE001
            pass
        # Dashboard SEMPRE montado; só habilita/desabilita (não esconde — 9.5.3).
        try:
            self.widgets["botao_dash"].config(
                state=("normal" if self.mostrar_dashboard(estado) else "disabled"))
        except Exception:   # noqa: BLE001
            pass

        if estado == ERRO:
            self.widgets["diag"].config(text=self.manager.ultimo_erro or "Erro.",
                                        fg=_COR_SAUDE["vermelho"])
        elif estado == INICIALIZANDO:
            self.widgets["diag"].config(text="Subindo Runtime e Dashboard…", fg=_UI_MUTED)
        elif estado == ENCERRANDO:
            self.widgets["diag"].config(text="Encerrando os serviços…", fg=_UI_MUTED)
        elif estado == ONLINE:
            self.widgets["diag"].config(text="Jarvis online. Dashboard em " + url_dashboard(),
                                        fg=_COR_SAUDE["verde"])
        else:
            self.widgets["diag"].config(text="Pronto para iniciar.", fg=_UI_MUTED)

        # NUNCA faz HTTP aqui (thread principal): usa o snapshot buscado em background.
        if saude is None:
            saude = self._saude_cache
        if not saude and estado != ONLINE:
            saude = {k: {"estado": "vermelho"} for k in _SERVICOS_HEALTH}   # offline → tudo apagado
        if saude:
            for k, cor_s, _est in self.linhas_health(saude):
                dot, _nome = self.widgets["health"][k]
                dot.config(fg=cor_s if estado == ONLINE else "#888888")

    # -- ações (não bloqueiam o mainloop) --------------------------------
    def _acao_principal(self) -> None:
        if self._ocupado:
            return
        estado = self.manager.estado
        if estado in (OFFLINE, ERRO):
            self._rodar_em_background(self.manager.iniciar)
        elif estado == ONLINE:
            self._rodar_em_background(self.manager.encerrar)

    def _rodar_em_background(self, fn) -> None:
        self._ocupado = True

        def alvo():
            try:
                fn()                              # iniciar()/encerrar() — trabalho pesado, fora da UI
            except RuntimeManagerError:
                pass                              # o manager já pôs estado=ERRO + ultimo_erro
            except Exception as e:                # noqa: BLE001 — mostra na área de diagnóstico
                self.manager.ultimo_erro = f"Falha inesperada: {e}"
                self.manager.estado = ERRO
            finally:
                self._ocupado = False
            # Ao concluir: se ficou ONLINE, busca o health AQUI (background, sem HTTP na
            # thread principal) e AGENDA a atualização visual na thread principal.
            if self.manager.estado == ONLINE:
                try:
                    self._saude_cache = self.manager.health()
                except Exception:   # noqa: BLE001
                    self._saude_cache = None
            else:
                self._saude_cache = None
            self._agendar_ui()                    # root.after(0, refletir) → transição imediata
        self.runner(alvo)
        self._refletir_seguro()                   # reflete já o estado intermediário

    def _agendar_ui(self) -> None:
        """Agenda a atualização visual NA THREAD PRINCIPAL (thread-safe: só `after`)."""
        if self.root is not None and hasattr(self.root, "after"):
            try:
                self.root.after(0, self._refletir_seguro)
            except Exception:   # noqa: BLE001
                pass

    def _refletir_seguro(self) -> None:
        """refletir() protegido: uma exceção nunca pode parar o loop nem quebrar a UI."""
        try:
            self.refletir(self._saude_cache)
        except Exception as e:   # noqa: BLE001 — registra no diagnóstico e segue
            try:
                self.widgets["diag"].config(text=f"Erro na interface: {e}")
            except Exception:   # noqa: BLE001
                pass

    def _atualizar_saude_async(self) -> None:
        """Busca o health em BACKGROUND (sem HTTP na thread principal) e agenda o refresh."""
        if self._saude_em_curso:
            return
        self._saude_em_curso = True

        def alvo():
            try:
                s = self.manager.health()
            except Exception:   # noqa: BLE001
                s = None
            finally:
                self._saude_em_curso = False
            if s is not None:
                self._saude_cache = s
                self._agendar_ui()
        self.runner(alvo)

    def _ao_fechar(self) -> None:
        self._vivo = False                        # para o _tick de reagendar
        try:
            self.manager.encerrar()               # encerra SÓ os processos próprios (9.5)
        finally:
            if self.root is not None:
                try:
                    self.root.destroy()
                except Exception:   # noqa: BLE001
                    pass

    def _tick(self) -> None:
        """Refresh periódico na THREAD PRINCIPAL. É à prova de exceção e SEMPRE reagenda
        enquanto a janela existe — mesmo que um ciclo falhe (o problema da 9.5.1)."""
        try:
            self._refletir_seguro()
            if self.manager.estado == ONLINE:
                self._atualizar_saude_async()     # mantém o health fresco, sem bloquear a UI
        finally:
            if self._vivo and self.root is not None and hasattr(self.root, "after"):
                try:
                    self.root.after(700, self._tick)
                except Exception:   # noqa: BLE001
                    pass

    def _trazer_para_frente(self) -> None:
        try:
            self.root.update_idletasks()
            self.root.update()
            self.root.deiconify()
            self.root.lift()
            self.root.attributes("-topmost", True)
            self.root.after(400, lambda: self.root.attributes("-topmost", False))
        except Exception:   # noqa: BLE001
            pass

    def imprimir_arvore(self) -> list:   # pragma: no cover (GUI real)
        """Imprime (e devolve) a árvore de widgets com geometria/mapeamento reais —
        para o diagnóstico visual do `--ui-debug` no macOS."""
        linhas = []
        try:
            self.root.update_idletasks()
        except Exception:   # noqa: BLE001
            pass
        try:
            linhas.append(f"[ui-debug] janela {self.root.winfo_width()}x"
                          f"{self.root.winfo_height()} (geometry solicitada 460x420)")
        except Exception:   # noqa: BLE001
            pass

        def caminha(w, nivel):
            try:
                filhos = w.winfo_children()
            except Exception:   # noqa: BLE001
                return
            for c in filhos:
                try:
                    linha = (f"{'  ' * nivel}- {c.winfo_class()} manager={c.winfo_manager()} "
                             f"mapped={c.winfo_ismapped()} "
                             f"{c.winfo_width()}x{c.winfo_height()} @({c.winfo_x()},{c.winfo_y()})")
                except Exception as e:   # noqa: BLE001
                    linha = f"{'  ' * nivel}- <erro ao inspecionar: {e}>"
                linhas.append(linha)
                caminha(c, nivel + 1)
        caminha(self.root, 0)
        for ln in linhas:
            print(ln)
        return linhas

    def executar(self, debug: bool = False) -> int:   # pragma: no cover (GUI real)
        self.montar(debug=debug)
        self._trazer_para_frente()
        if debug:
            self.imprimir_arvore()
        self._tick()
        self.root.mainloop()
        return 0


def executar_ui(manager: RuntimeManager = None) -> int:   # pragma: no cover (GUI real)
    return LauncherUI(manager).executar()


def executar_ui_debug() -> int:   # pragma: no cover (GUI real)
    """`--ui-debug`: abre a janela REAL com bordas visíveis por frame e imprime a árvore
    de widgets (classe, manager, mapped, tamanho, posição). NÃO inicia Runtime/Dashboard."""
    print("[ui-debug] abrindo a janela do Runtime Manager em modo diagnóstico "
          "(Runtime/Dashboard NÃO serão iniciados).")
    return LauncherUI().executar(debug=True)


# ---------------------------------------------------------------------------
# CLI: `python3 -m core.runtime_manager` (janela) ou modo headless para scripts.
# ---------------------------------------------------------------------------
def main(argv: list) -> int:
    args = argv[1:]
    if args and args[0] == "--ui-debug":
        return executar_ui_debug()
    if args and args[0] == "--headless":
        acao = args[1] if len(args) > 1 else "status"
        mgr = RuntimeManager()
        if acao in ("start", "restart"):
            try:
                if acao == "start":
                    resultado, status = mgr.iniciar(), STARTED
                else:
                    resultado = mgr.reiniciar()
                    status = resultado["status"]
                print(json.dumps(resultado, ensure_ascii=False))
                return _SAIDA_CLI.get(status, 1)
            except RuntimeManagerError as e:
                if e.codigo == FOREIGN_INSTANCE:
                    print(json.dumps({"status": FOREIGN_INSTANCE, "mensagem": str(e)},
                                     ensure_ascii=False))
                    return _SAIDA_CLI[FOREIGN_INSTANCE]
                print(f"ERRO: {e}", file=sys.stderr)
                return 1
        if acao == "stop":
            relatorio = mgr.encerrar()
            print(json.dumps(relatorio, ensure_ascii=False))
            return _SAIDA_CLI.get(relatorio["status"], 1)
        saude = mgr.health()
        saude["lifecycle"] = mgr.situacao()
        print(json.dumps(saude, ensure_ascii=False))
        return 0
    return executar_ui()


if __name__ == "__main__":   # pragma: no cover
    raise SystemExit(main(sys.argv))
