"""Ícone do Jarvis.app (Sprint 9.6) — placeholder TROCÁVEL.

Ícone provisório: círculo azul com "J" (`app/resources/jarvis.svg`, e o `.icns`
gerado a partir dele). A infraestrutura aceita trocar depois sem mexer no código:
um `override` explícito ou a env `JARVIS_APP_ICON` têm prioridade sobre o placeholder.
Para o py2app, o ícone precisa ser `.icns`."""
import os

_AQUI = os.path.dirname(os.path.abspath(__file__))
_RES = os.path.join(_AQUI, "resources")
_SVG_PADRAO = os.path.join(_RES, "jarvis.svg")
_PNG_PADRAO = os.path.join(_RES, "jarvis.png")
_ICNS_PADRAO = os.path.join(_RES, "jarvis.icns")


def caminho_icone(override: str = None, env: dict = None) -> str:
    """Resolve o ícone a usar. Prioridade: override > JARVIS_APP_ICON > .icns > .png > .svg.
    Assim dá pra trocar o ícone só apontando a env, sem tocar no código."""
    env = env if env is not None else os.environ
    if override:
        return override
    do_env = env.get("JARVIS_APP_ICON")
    if do_env:
        return do_env
    for candidato in (_ICNS_PADRAO, _PNG_PADRAO, _SVG_PADRAO):
        if os.path.exists(candidato):
            return candidato
    return _SVG_PADRAO


def icone_para_py2app(env: dict = None) -> str:
    """Caminho do `.icns` para o py2app (ou '' se ainda não foi gerado — o py2app
    usa o ícone padrão nesse caso; veja app/resources/README de geração)."""
    alvo = caminho_icone(env=env)
    return alvo if alvo.endswith(".icns") and os.path.exists(alvo) else ""
