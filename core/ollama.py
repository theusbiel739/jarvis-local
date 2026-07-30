"""Cliente local mínimo do Ollama (Sprint 2.5). Apenas Python stdlib.

Uma única chamada síncrona a /api/generate, com timeout. Sem streaming,
múltiplos modelos ou configuração complexa. Qualquer falha (Ollama desligado,
timeout ou resposta inválida) vira `OllamaError`, para que o especialista
responda de forma estruturada em vez de quebrar.

Config opcional por variável de ambiente: OLLAMA_MODEL, OLLAMA_HOST, OLLAMA_TIMEOUT.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request


class OllamaError(Exception):
    """Falha ao usar o Ollama: desligado, timeout ou resposta inválida."""


class OllamaClient:
    def __init__(self, modelo: str = None, host: str = None, timeout: float = 30.0) -> None:
        self.modelo = modelo or os.environ.get("OLLAMA_MODEL", "llama3")
        self.host = (host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")
        self.timeout = float(os.environ.get("OLLAMA_TIMEOUT", timeout))

    def generate(self, prompt: str) -> str:
        url = f"{self.host}/api/generate"
        corpo = json.dumps(
            {"model": self.modelo, "prompt": prompt, "stream": False}
        ).encode("utf-8")
        req = urllib.request.Request(
            url, data=corpo, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                bruto = resp.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            # Cobre Ollama desligado (conexão recusada) e timeout.
            raise OllamaError(f"Ollama indisponível ou timeout ({e})") from e

        try:
            dados = json.loads(bruto)
        except (ValueError, json.JSONDecodeError) as e:
            raise OllamaError("resposta inválida do Ollama (JSON malformado)") from e

        texto = dados.get("response") if isinstance(dados, dict) else None
        if not isinstance(texto, str) or not texto.strip():
            raise OllamaError("resposta inválida do Ollama (campo 'response' ausente)")
        return texto.strip()
