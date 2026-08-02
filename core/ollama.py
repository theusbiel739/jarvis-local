"""Cliente local mínimo do Ollama (Sprints 2.5 e 5.2). Apenas Python stdlib.

Uma única chamada síncrona a /api/generate, com timeout. Qualquer falha
(Ollama desligado, timeout ou resposta inválida) vira `OllamaError`, para que
o especialista responda de forma estruturada em vez de quebrar.

Sprint 5.2 — desempenho: modelos de raciocínio (ex.: qwen3) geram longas
cadeias de "thinking" e estouram o tempo. Por isso o cliente DESATIVA o
thinking por padrão (`think: false` no payload) e usa um timeout mais folgado.
Se o modelo não suportar o parâmetro, refaz a chamada sem ele (fallback).

Config por variável de ambiente: OLLAMA_MODEL, OLLAMA_HOST, OLLAMA_TIMEOUT,
OLLAMA_THINK (1/true para manter o raciocínio ligado).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class OllamaError(Exception):
    """Falha ao usar o Ollama: desligado, timeout ou resposta inválida."""


def _think_padrao() -> bool:
    return os.environ.get("OLLAMA_THINK", "").strip().lower() in ("1", "true", "sim", "yes")


class OllamaClient:
    def __init__(self, modelo: str = None, host: str = None, timeout: float = 120.0,
                 think: bool = None, num_predict: int = None) -> None:
        self.modelo = modelo or os.environ.get("OLLAMA_MODEL", "llama3")
        self.host = (host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")
        self.timeout = float(os.environ.get("OLLAMA_TIMEOUT", timeout))
        # Por padrão o thinking fica DESLIGADO (mais rápido em modelos de raciocínio).
        self.think = _think_padrao() if think is None else think
        # Limite de tokens de saída (perf). Env OLLAMA_NUM_PREDICT tem prioridade.
        env_np = os.environ.get("OLLAMA_NUM_PREDICT")
        self.num_predict = int(env_np) if env_np else num_predict

    def generate(self, prompt: str) -> str:
        payload = {"model": self.modelo, "prompt": prompt, "stream": False}
        if not self.think:
            payload["think"] = False  # desativa o modo de raciocínio (qwen3 etc.)
        if self.num_predict:
            payload["options"] = {"num_predict": int(self.num_predict)}

        try:
            bruto = self._post(payload)
        except urllib.error.HTTPError as e:
            detalhe = ""
            try:
                detalhe = e.read().decode("utf-8", errors="ignore")
            except Exception:
                pass
            # Modelo não suporta o parâmetro 'think' -> refaz sem ele.
            if "think" in payload and "think" in detalhe.lower():
                payload.pop("think", None)
                try:
                    bruto = self._post(payload)
                except (urllib.error.URLError, OSError) as e2:
                    raise OllamaError(f"Ollama indisponível ou timeout ({e2})") from e2
            else:
                raise OllamaError(f"Ollama indisponível ({e})") from e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise OllamaError(f"Ollama indisponível ou timeout ({e})") from e

        try:
            dados = json.loads(bruto)
        except (ValueError, json.JSONDecodeError) as e:
            raise OllamaError("resposta inválida do Ollama (JSON malformado)") from e

        texto = dados.get("response") if isinstance(dados, dict) else None
        if not isinstance(texto, str) or not texto.strip():
            raise OllamaError("resposta inválida do Ollama (campo 'response' ausente)")
        return texto.strip()

    def _post(self, payload: dict) -> str:
        corpo = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.host}/api/generate", data=corpo,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return resp.read().decode("utf-8", errors="ignore")
