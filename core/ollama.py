"""Cliente local mínimo do Ollama (Sprints 2.5 e 5.2). Apenas Python stdlib.

Uma única chamada síncrona a /api/generate, com timeout. Qualquer falha
(Ollama desligado, timeout ou resposta inválida) vira `OllamaError`, para que
o especialista responda de forma estruturada em vez de quebrar.

Sprint 5.2 — desempenho: modelos de raciocínio (ex.: qwen3) geram longas
cadeias de "thinking" e estouram o tempo. Por isso o cliente DESATIVA o
thinking por padrão (`think: false` no payload) e usa um timeout mais folgado.
Se o modelo não suportar o parâmetro, refaz a chamada sem ele (fallback).

Robustez do modelo padrão: `OLLAMA_MODEL` (ou o argumento `modelo`) é o override
PRIORITÁRIO e explícito do usuário. Sem ele, usa-se `DEFAULT_MODEL`. Se o modelo
DEFAULT não existir na instalação (o Ollama responde 404 "model ... not found"),
o cliente consulta o contrato existente `/api/tags`, escolhe deterministicamente
um modelo instalado e refaz a chamada UMA vez — evitando que uma instalação
funcional do Ollama falhe silenciosamente por um default inexistente. Se o modelo
foi definido EXPLICITAMENTE (arg/env) e não existe, NÃO há troca silenciosa: um
erro claro e acionável é levantado (respeita a prioridade do override).

Config por variável de ambiente: OLLAMA_MODEL, OLLAMA_HOST, OLLAMA_TIMEOUT,
OLLAMA_THINK (1/true para manter o raciocínio ligado).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

# Modelo padrão quando o usuário NÃO define OLLAMA_MODEL nem passa `modelo`. Explícito e
# documentado; serve apenas de ponto de partida — se não existir, resolve-se por /api/tags.
DEFAULT_MODEL = "llama3"


class OllamaError(Exception):
    """Falha ao usar o Ollama: desligado, timeout, modelo ausente ou resposta inválida."""


def _think_padrao() -> bool:
    return os.environ.get("OLLAMA_THINK", "").strip().lower() in ("1", "true", "sim", "yes")


class OllamaClient:
    def __init__(self, modelo: str = None, host: str = None, timeout: float = 120.0,
                 think: bool = None, num_predict: int = None,
                 temperature: float = None) -> None:
        env_modelo = os.environ.get("OLLAMA_MODEL")
        # Prioridade: argumento explícito > OLLAMA_MODEL > DEFAULT_MODEL.
        self.modelo = modelo or env_modelo or DEFAULT_MODEL
        # Marca se o modelo veio de uma escolha EXPLÍCITA do usuário (não troca silenciosamente).
        self._modelo_explicito = bool(modelo or env_modelo)
        self.host = (host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")).rstrip("/")
        self.timeout = float(os.environ.get("OLLAMA_TIMEOUT", timeout))
        # Por padrão o thinking fica DESLIGADO (mais rápido em modelos de raciocínio).
        self.think = _think_padrao() if think is None else think
        # Limite de tokens de saída (perf). Env OLLAMA_NUM_PREDICT tem prioridade.
        env_np = os.environ.get("OLLAMA_NUM_PREDICT")
        self.num_predict = int(env_np) if env_np else num_predict
        # Opt-in (Product Slice 01: extração estruturada repetível). None = payload de sempre.
        self.temperature = temperature

    def generate(self, prompt: str, num_predict: int = None,
                 format_json: bool = False) -> str:
        payload = {"model": self.modelo, "prompt": prompt, "stream": False}
        if format_json:
            # Opt-in para consumidores de output estruturado. Os especialistas
            # existentes preservam exatamente o payload anterior por padrão.
            payload["format"] = "json"
        if not self.think:
            payload["think"] = False  # desativa o modo de raciocínio (qwen3 etc.)
        # Teto de tokens: override por-chamada (proporcional ao tipo de pergunta) tem
        # precedência sobre o padrão do cliente. Limita a latência da geração.
        np = num_predict if num_predict is not None else self.num_predict
        if np:
            payload["options"] = {"num_predict": int(np)}
        if self.temperature is not None:
            payload.setdefault("options", {})["temperature"] = float(self.temperature)

        try:
            bruto = self._post(payload)
        except urllib.error.HTTPError as e:
            detalhe = self._corpo_erro(e)
            low = detalhe.lower()
            # (1) Modelo não suporta o parâmetro 'think' -> refaz sem ele.
            if "think" in payload and "think" in low:
                payload.pop("think", None)
                try:
                    bruto = self._post(payload)
                except (urllib.error.URLError, OSError) as e2:
                    raise OllamaError(f"Ollama indisponível ou timeout ({e2})") from e2
            # (2) Modelo inexistente -> resolve por /api/tags (default) ou erro claro (explícito).
            elif self._e_modelo_ausente(e, low):
                bruto = self._resolver_modelo_ausente(payload, e)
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

    # -- modelo ausente: fail-closed p/ override explícito; robusto p/ default -----
    @staticmethod
    def _e_modelo_ausente(e: urllib.error.HTTPError, detalhe_low: str) -> bool:
        """True quando o Ollama sinaliza que o modelo pedido não existe."""
        return getattr(e, "code", None) == 404 and "model" in detalhe_low and "not found" in detalhe_low

    def _resolver_modelo_ausente(self, payload: dict, e: urllib.error.HTTPError) -> str:
        if self._modelo_explicito:
            raise OllamaError(
                f"modelo '{self.modelo}' (definido em OLLAMA_MODEL) não existe no Ollama; "
                f"instale-o (`ollama pull {self.modelo}`) ou ajuste OLLAMA_MODEL.") from e
        instalado = self._descobrir_modelo_instalado()
        if not instalado:
            raise OllamaError(
                f"modelo padrão '{self.modelo}' não existe e nenhum modelo está instalado no "
                f"Ollama; rode `ollama pull <modelo>` ou defina OLLAMA_MODEL.") from e
        # troca para um modelo realmente instalado e refaz a chamada UMA vez.
        self.modelo = instalado
        payload["model"] = instalado
        try:
            return self._post(payload)
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as e2:
            raise OllamaError(f"falha ao usar o modelo instalado '{instalado}' ({e2})") from e2

    def _descobrir_modelo_instalado(self):
        """Consulta /api/tags e devolve um modelo instalado (escolha DETERMINÍSTICA: menor
        nome ordenado). Nunca levanta: qualquer falha -> None (fail-closed)."""
        try:
            req = urllib.request.Request(f"{self.host}/api/tags", method="GET")
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                dados = json.loads(resp.read().decode("utf-8", errors="ignore"))
            nomes = [m.get("name") for m in dados.get("models", [])
                     if isinstance(m, dict) and isinstance(m.get("name"), str) and m.get("name")]
            return sorted(nomes)[0] if nomes else None
        except Exception:   # noqa: BLE001 — descoberta é best-effort; falha vira None
            return None

    @staticmethod
    def _corpo_erro(e: urllib.error.HTTPError) -> str:
        try:
            return e.read().decode("utf-8", errors="ignore")
        except Exception:   # noqa: BLE001
            return ""

    def _post(self, payload: dict) -> str:
        corpo = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.host}/api/generate", data=corpo,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return resp.read().decode("utf-8", errors="ignore")
