"""Raízes autorizadas da File Boundary (M1A.4, DEC-068/DEC-074).

Origem única para Runtime, Dashboard e RuntimeManager. Hoje a única raiz de leitura de
documentos do usuário é a pasta de uploads — `<data_root>/uploads/{curriculo,vaga,fonte}` —
de onde Documentos, Estudos, Carreira, Candidatura e a ingestão podem ler. Não há allowlist de
pastas arbitrárias do Mac.

Precedência (a mesma que o `/upload` já usava): `JARVIS_UPLOADS_DIR` > `JARVIS_UPLOAD_DIR`
(legado) > `<cwd>/data/uploads`. Layout real: no Jarvis.app o menu bar faz `chdir` para
`~/Library/Application Support/Jarvis` (ou `JARVIS_APP_DATA_DIR`), logo
`…/Jarvis/data/uploads`; no Terminal, `<repo>/data/uploads`. O RuntimeManager passa o caminho
ABSOLUTO aos dois serviços, que assim não dependem do cwd.

Anexos da Conversa (M1C, DEC-067): `<data_root>/attachments`, raiz PRÓPRIA do Runtime, que NÃO
entra em `raizes_documentos()` — caminho digitado nunca alcança um anexo; o conteúdo só sai pelo
`AttachmentStore`, com a conversa dona conferida. Precedência: `JARVIS_ATTACHMENTS_DIR` >
`<cwd>/data/attachments` (no Jarvis.app, `…/Jarvis/data/attachments`; no Terminal,
`<repo>/data/attachments`), absoluta e passada pelo RuntimeManager como a de uploads.

Vínculo banco × raiz de anexos (decisão humana na M1C.1): a reconciliação do start trata como
órfão todo `att-…` sem registro NO BANCO em uso, então a raiz precisa ser a deste banco. Banco
padrão + raiz padrão (o mesmo cwd) é permitido; banco customizado (`--db`, `JARVIS_DB_PATH` ou
store injetado) só com `JARVIS_ATTACHMENTS_DIR` explícita; banco customizado com a raiz padrão é
recusado antes do socket e de qualquer operação no disco. Sem fallback.
"""
from __future__ import annotations

import os
from typing import List, Mapping, Optional

from .file_boundary import normalizar_raiz

ENV_UPLOADS = "JARVIS_UPLOADS_DIR"
ENV_UPLOADS_LEGADO = "JARVIS_UPLOAD_DIR"
ENV_ANEXOS = "JARVIS_ATTACHMENTS_DIR"
ENV_BANCO = "JARVIS_DB_PATH"      # o mesmo que `core.persistence` lê (um teste fixa a igualdade)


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


def raiz_anexos(env: Optional[Mapping] = None) -> str:
    """Raiz dos anexos da Conversa, absoluta (sem resolver symlink: isso é da política). Não é
    raiz de leitura de documentos; o Runtime a valida antes do socket."""
    env = os.environ if env is None else env
    base = env.get(ENV_ANEXOS) or os.path.join(os.getcwd(), "data", "attachments")
    return os.path.abspath(base)


def banco_customizado(db_path=None, env: Optional[Mapping] = None) -> bool:
    """O banco em uso NÃO é o padrão (`<cwd>/data/jarvis_operational.db`): `--db`/`db_path` ou
    `JARVIS_DB_PATH`. Vazio conta como ausente, como em `core.persistence`."""
    env = os.environ if env is None else env
    return bool(db_path) or bool(env.get(ENV_BANCO))


def raiz_anexos_do_banco(customizado: bool, env: Optional[Mapping] = None) -> str:
    """Raiz de anexos VINCULADA ao banco em uso, já validada (`normalizar_raiz`). Banco
    customizado sem `JARVIS_ATTACHMENTS_DIR` explícita → ValueError: a raiz padrão pertence ao
    banco padrão, e quem chama falha fechado antes de tocar no disco."""
    env = os.environ if env is None else env
    if customizado and not env.get(ENV_ANEXOS):
        raise ValueError("banco customizado (--db ou JARVIS_DB_PATH) exige "
                         "JARVIS_ATTACHMENTS_DIR explícita; a raiz padrão de anexos pertence ao "
                         "banco padrão")
    return normalizar_raiz(raiz_anexos(env))
