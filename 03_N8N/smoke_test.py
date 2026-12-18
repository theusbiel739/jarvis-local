#!/usr/bin/env python3
"""Smoke test ponta a ponta do cliente n8n → Jarvis Runtime (Sprint 6.2).

Não depende do n8n instalado: reproduz EXATAMENTE a requisição declarada pelo
workflow exportado (`jarvis_process.workflow.json`) — mesma URL, método e
contrato ({texto, origem}) do nó HTTP Request — contra o Runtime HTTP real.
Valida uma resposta de sucesso, uma de erro e a preservação do Approval Gate.

Uso:
    python3 03_N8N/smoke_test.py
Sai com código 0 se tudo passar, 1 caso contrário.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from urllib.parse import urlparse

_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _RAIZ)

from core.runtime import criar_servidor  # noqa: E402

_WORKFLOW = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "jarvis_process.workflow.json")


def _carregar_workflow(caminho: str) -> dict:
    with open(caminho, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _no(workflow: dict, tipo: str) -> dict:
    for n in workflow["nodes"]:
        if n["type"] == tipo:
            return n
    raise AssertionError(f"nó ausente no workflow: {tipo}")


def _contrato_do_set(workflow: dict) -> dict:
    assigns = _no(workflow, "n8n-nodes-base.set")["parameters"]["assignments"]["assignments"]
    return {a["name"]: a["value"] for a in assigns}


def _post(url: str, payload: dict):
    dados = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=dados, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:   # n8n (onError=continue) também captura o corpo
        return e.code, json.loads(e.read().decode("utf-8"))


def main() -> int:
    wf = _carregar_workflow(_WORKFLOW)
    http_node = _no(wf, "n8n-nodes-base.httpRequest")
    url = http_node["parameters"]["url"]
    metodo = http_node["parameters"]["method"]
    contrato = _contrato_do_set(wf)   # {"texto": ..., "origem": "n8n"}

    assert metodo == "POST", metodo
    assert urlparse(url).path == "/process", url
    assert set(contrato) >= {"texto", "origem"}, contrato

    parsed = urlparse(url)
    # Banco temporário para o smoke ser determinístico (não toca o banco real).
    _tmp = tempfile.TemporaryDirectory()
    _db = os.path.join(_tmp.name, "smoke.db")
    # Banco customizado exige raiz de anexos própria (M1C.1): também temporária.
    os.environ["JARVIS_ATTACHMENTS_DIR"] = os.path.join(_tmp.name, "attachments")
    os.mkdir(os.environ["JARVIS_ATTACHMENTS_DIR"], 0o700)
    servidor = criar_servidor(parsed.hostname, parsed.port or 80, db_path=_db)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    print(f"[smoke] runtime local em {url} | contrato do workflow: {contrato}")

    ok = True
    try:
        # 1) Sucesso — exatamente o que o workflow envia.
        code, env = _post(url, {"texto": contrato["texto"], "origem": contrato["origem"]})
        print(f"\n[1] SUCESSO  http={code} status={env['status']} "
              f"origem={env['runtime'].get('origem')} rid={env['request_id']}")
        print(f"    solicitacao.modulo={env['solicitacao']['modulo']} "
              f"| runtime.versao={env['runtime']['versao']}")
        ok &= (code == 200 and env["status"] in ("sucesso", "parcial")
               and env["runtime"]["origem"] == "n8n")

        # 2) Erro de contrato — mesmo cliente, texto ausente.
        code, env = _post(url, {"origem": "n8n"})
        print(f"\n[2] ERRO     http={code} status={env['status']} "
              f"erro={env['resposta'].get('erro')}")
        ok &= (code == 400 and env["status"] == "erro"
               and env["resposta"]["erro"] == "texto_ausente")

        # 3) Approval Gate preservado — pedido sensível.
        code, env = _post(url, {"texto": "pode enviar minha candidatura para essa vaga?",
                                "origem": "n8n"})
        print(f"\n[3] APPROVAL http={code} status={env['status']} "
              f"acao={env['resposta']['proxima_acao_sugerida'].get('acao')}")
        ok &= (code == 200 and env["status"] == "pendente_aprovacao")
    finally:
        servidor.shutdown()
        servidor.server_close()
        servidor.jarvis_store.fechar()
        _tmp.cleanup()

    print("\n[smoke] RESULTADO:", "OK" if ok else "FALHOU")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
