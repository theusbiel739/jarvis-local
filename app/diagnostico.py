"""Diagnóstico local exportável SEM PII (Sprint 2).

Consolida um snapshot acionável para depuração local — versões do ambiente, resultado do
`validate` do app instalado e os últimos eventos do log do app — REDIGINDO informação
pessoal (o caminho do home `/Users/<nome>` expõe o nome de usuário). Não coleta conteúdo do
usuário (mensagens, banco). Determinístico e injetável para teste."""
import json
import os
import re

# `/Users/<nome>/...` e `/home/<nome>/...` expõem o nome de usuário → redigir o componente.
_HOME_RE = re.compile(r"(/Users/|/home/)[^/\s\"':]+")
_REDACTED = r"\1<user>"


def redigir_pii(texto: str) -> str:
    """Substitui o nome de usuário em caminhos de home por `<user>`. Idempotente."""
    if not texto:
        return texto
    return _HOME_RE.sub(_REDACTED, str(texto))


def _redigir_rec(valor):
    """Redige PII recursivamente em str/list/dict (valores string)."""
    if isinstance(valor, str):
        return redigir_pii(valor)
    if isinstance(valor, list):
        return [_redigir_rec(v) for v in valor]
    if isinstance(valor, dict):
        return {k: _redigir_rec(v) for k, v in valor.items()}
    return valor


def montar_diagnostico(*, ambiente=None, validate=None, eventos=None, extra=None) -> dict:
    """Monta o dict de diagnóstico já REDIGIDO. `ambiente` (python/versões), `validate`
    (checagens do bundle), `eventos` (últimos eventos do app log — evento/ts/motivo, sem
    conteúdo do usuário). Nada aqui deve conter mensagens/banco do usuário."""
    diag = {
        "schema": "jarvis-diagnostico-1",
        "ambiente": ambiente or {},
        "validate": validate or {},
        "eventos": eventos or [],
    }
    if extra:
        diag["extra"] = extra
    return _redigir_rec(diag)


def exportar_diagnostico(destino: str, **kwargs) -> str:
    """Escreve o diagnóstico redigido (JSON) em `destino`. Devolve o caminho escrito."""
    diag = montar_diagnostico(**kwargs)
    os.makedirs(os.path.dirname(os.path.abspath(destino)), exist_ok=True)
    with open(destino, "w", encoding="utf-8") as f:
        json.dump(diag, f, ensure_ascii=False, indent=2, sort_keys=True)
    return destino
