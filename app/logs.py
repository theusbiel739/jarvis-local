"""Registro de eventos do Jarvis.app (Sprint 9.6).

Grava os eventos operacionais do launcher em `data/app_logs/` — abertura, fechamento,
tempo de startup, falhas e crash — em JSONL (uma linha por evento). Sem dependências
externas; diretório e relógio são injetáveis para os testes. Não registra nada sensível
(sem PIDs de processos externos, sem credenciais, sem conteúdo do usuário)."""
import json
import os
import time

_DIR_PADRAO = os.path.join("data", "app_logs")
_ARQ_PADRAO = "jarvis_app.log"

EVENTO_ABERTURA = "abertura"
EVENTO_FECHAMENTO = "fechamento"
EVENTO_STARTUP = "startup"
EVENTO_FALHA = "falha"
EVENTO_CRASH = "crash"


class AppLogger:
    """Logger append-only do app. `registrar()` grava uma linha JSON por evento."""

    def __init__(self, dir_logs: str = None, arquivo: str = None, agora=None) -> None:
        self.dir_logs = dir_logs or _DIR_PADRAO
        self.arquivo = arquivo or _ARQ_PADRAO
        self._agora = agora or time.time     # injetável (testes não dependem do relógio)

    def caminho(self) -> str:
        return os.path.join(self.dir_logs, self.arquivo)

    def _garantir_dir(self) -> None:
        os.makedirs(self.dir_logs, exist_ok=True)

    def registrar(self, evento: str, **campos) -> dict:
        self._garantir_dir()
        linha = {"evento": evento, "ts": self._agora()}
        linha.update(campos)
        with open(self.caminho(), "a", encoding="utf-8") as f:
            f.write(json.dumps(linha, ensure_ascii=False) + "\n")
        return linha

    # -- atalhos por tipo de evento --------------------------------------
    def abertura(self, **c) -> dict:
        return self.registrar(EVENTO_ABERTURA, **c)

    def fechamento(self, **c) -> dict:
        return self.registrar(EVENTO_FECHAMENTO, **c)

    def startup(self, segundos: float, **c) -> dict:
        return self.registrar(EVENTO_STARTUP, segundos=round(float(segundos), 3), **c)

    def falha(self, motivo: str, **c) -> dict:
        return self.registrar(EVENTO_FALHA, motivo=str(motivo), **c)

    def crash(self, erro: str, **c) -> dict:
        return self.registrar(EVENTO_CRASH, erro=str(erro), **c)

    def eventos(self) -> list:
        """Lê de volta os eventos gravados (status/diagnóstico e testes)."""
        try:
            with open(self.caminho(), "r", encoding="utf-8") as f:
                return [json.loads(ln) for ln in f if ln.strip()]
        except OSError:
            return []
