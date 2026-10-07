"""Raízes autorizadas da File Boundary (M1A.4, DEC-068/DEC-074).

Origem única para Runtime, Dashboard e RuntimeManager. Hoje a única raiz de leitura de
documentos do usuário é a pasta de uploads — `<data_root>/uploads/{curriculo,vaga,fonte}` —
de onde Documentos, Estudos, Carreira, Candidatura e a ingestão podem ler; os anexos da M1C
entram aqui depois. Não há allowlist de pastas arbitrárias do Mac.

Precedência (a mesma que o `/upload` já usava): `JARVIS_UPLOADS_DIR` > `JARVIS_UPLOAD_DIR`
(legado) > `<cwd>/data/uploads`. Layout real: no Jarvis.app o menu bar faz `chdir` para
`~/Library/Application Support/Jarvis` (ou `JARVIS_APP_DATA_DIR`), logo
`…/Jarvis/data/uploads`; no Terminal, `<repo>/data/uploads`. O RuntimeManager passa o caminho
ABSOLUTO aos dois serviços, que assim não dependem do cwd.
"""
from __future__ import annotations

import os
from typing import List, Mapping, Optional

from .file_boundary import normalizar_raiz

ENV_UPLOADS = "JARVIS_UPLOADS_DIR"
ENV_UPLOADS_LEGADO = "JARVIS_UPLOAD_DIR"


def raiz_uploads(env: Optional[Mapping] = None) -> str:
    """Pasta de uploads, absoluta (sem resolver symlink: isso é da política)."""
    env = os.environ if env is None else env
    base = (env.get(ENV_UPLOADS) or env.get(ENV_UPLOADS_LEGADO)
            or os.path.join(os.getcwd(), "data", "uploads"))
    return os.path.abspath(base)


def raizes_documentos(env: Optional[Mapping] = None) -> List[str]:
    """Raízes de LEITURA de documentos do usuário. Raiz inválida (`/`, relativa, NUL) levanta
    ValueError: quem chama falha fechado, nunca lê sem fronteira."""
    raiz = raiz_uploads(env)
    normalizar_raiz(raiz)
    return [raiz]
