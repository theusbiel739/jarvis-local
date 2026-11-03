"""Persistência operacional local com SQLite (Sprint 6.3).

Camada ISOLADA de persistência: só ela conhece `sqlite3`. O JarvisCore, o
Runtime, o Approval Gate, a Working Memory, o Operational History e os
especialistas NÃO dependem de SQLite — falam apenas com a abstração
`PersistenceStore`.

Persiste o estado operacional necessário para sobreviver a um reinício do
Runtime: execuções (request/response), eventos do histórico e aprovações
pendentes/decididas. NÃO persiste documentos, PDFs, CandidateFacts completos,
prompts do Ollama, credenciais, segredos, tokens nem binários.

Somente biblioteca padrão (sqlite3 + json + os + datetime). Sem ORM, sem
dependências externas, sem migrações complexas.
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timezone

from . import apresentacao as _apresentacao
from .proveniencia import USER_INPUT as PROV_USER_INPUT
from .proveniencia import VOCABULARIO as VOCABULARIO_PROVENIENCIA
from .attachment_contract import (DELETED, ERROR, ERROS, ESTADOS, MEDIA_TYPES,
                                  PRIVACY_LOCAL_PROTECTED, PRIVACY_STANDARD, READY, UPLOADING)

SCHEMA_VERSION = 15  # v15: capturas_confirmadas (Product Slice 01 — captura iPhone → rotina, aditivo); v14: messages.formato_texto/cerebro_exibicao/modelo_solicitado/esforco_solicitado (M1D.5 — apresentação da resposta, aditivo, ALTER, server-written); v13: messages.proveniencia (DEC-081 — proveniência interna da mensagem, aditivo, ALTER); v12: conversations.attachment_derived (DEC-078 — conversa protegida, aditivo, ALTER); v11: attachments (M1C.1 — Chat Attachments v1, aditivo); v10: brain_cost_ledger (Sprint 1.3 — ledger de custo do Brain Gateway, aditivo); v9: conversations.mode (conversation modes — aditivo, ALTER); v8: orchestration_tasks/orchestration_leases (Sprint 9 — orquestração); v7: graph_entity/graph_relation/graph_evidence (Sprint 6.2); v6: ingested_source/source_chunk (Sprint 5); v5: memory_proposals (Sprint 4); v4: user_profile/projects/preferences (9.4); v3: study_plans (9.3); v2: conversations+messages (9.1)
CAMINHO_PADRAO = os.path.join("data", "jarvis_operational.db")
_ENV_DB = "JARVIS_DB_PATH"
_TIMEOUT_PADRAO = 5.0    # segundos de espera por lock (busy_timeout)


class PersistenceError(Exception):
    """Falha estruturada da camada de persistência (nunca vaza traceback ao cliente)."""


def caminho_padrao() -> str:
    """Caminho do banco: `JARVIS_DB_PATH` se definido, senão data/jarvis_operational.db."""
    return os.environ.get(_ENV_DB) or CAMINHO_PADRAO


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)


def _lista_sql(valores) -> str:
    return ", ".join("'%s'" % v for v in valores)


# v12 (DEC-078) — coluna interna de `conversations`: 1 = a conversa tem histórico derivado de
# attachments (conversa protegida). A mesma definição serve ao CREATE e ao ALTER das bases v11-.
_COL_ATTACHMENT_DERIVED = ("attachment_derived INTEGER NOT NULL DEFAULT 0 "
                           "CHECK (attachment_derived IN (0, 1))")
# v13 (DEC-081) — proveniência INTERNA da mensagem: vocabulário fechado, nullable e SEM default
# (`NULL` = desconhecida = inelegível para o histórico da cloud). Nunca sai em API nem na UI.
_COL_PROVENIENCIA = ("proveniencia TEXT CHECK (proveniencia IS NULL OR proveniencia IN ("
                     + ", ".join("'%s'" % v for v in VOCABULARIO_PROVENIENCIA) + "))")


def _col_fechada(nome, valores) -> str:
    return "%s TEXT CHECK (%s IS NULL OR %s IN (%s))" % (nome, nome, nome, _lista_sql(valores))


# v14 (M1D.5) — APRESENTAÇÃO da resposta do assistant: formato do texto, cérebro de exibição e
# modelo/esforço SOLICITADOS ao OpenAI. Vocabulário fechado, nullable, SEM default, gravado só pelo
# servidor no INSERT do turno; histórico antigo fica NULL. Não autoriza cloud, não roteia, não vai
# ao histórico da cloud, não é proveniência nem privacidade (`core/apresentacao.py`).
_COLS_APRESENTACAO = (
    _col_fechada("formato_texto", _apresentacao.FORMATOS),
    _col_fechada("cerebro_exibicao", _apresentacao.CEREBROS),
    _col_fechada("modelo_solicitado", _apresentacao.MODELOS),
    _col_fechada("esforco_solicitado", _apresentacao.ESFORCOS),
)
assert tuple(c.split()[0] for c in _COLS_APRESENTACAO) == _apresentacao.COLUNAS
# Campos PÚBLICOS da conversa que são colunas: a leitura nunca usa `SELECT *`. O objeto público
# sai sempre de `_conversa_publica` (DEC-079), que acrescenta `privacy_state`.
_CAMPOS_CONVERSA = ("conversation_id", "titulo", "origem", "status", "criado_em", "atualizado_em",
                    "mode")
_COLS_CONVERSA = ", ".join(_CAMPOS_CONVERSA) + ", attachment_derived"


def _conversa_publica(row) -> dict:
    """A ÚNICA projeção pública da conversa (DEC-079): os sete campos de sempre e
    `privacy_state`, derivado só de `attachment_derived` (0 → `standard`, 1 →
    `local_protected`). A coluna interna nunca entra no objeto. Todo método que devolve a
    conversa passa por aqui — listagem, detalhe e criação dizem exatamente o mesmo."""
    from .conversation_mode import normalizar
    conv = {campo: row[campo] for campo in _CAMPOS_CONVERSA}
    conv["mode"] = normalizar(conv.get("mode"))       # NULL (base antiga) → 'automatic'
    conv["privacy_state"] = (PRIVACY_LOCAL_PROTECTED if row["attachment_derived"]
                             else PRIVACY_STANDARD)
    return conv

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS schema_info (versao INTEGER NOT NULL)",
    """CREATE TABLE IF NOT EXISTS executions (
        request_id       TEXT PRIMARY KEY,
        solicitacao_id   TEXT,
        origem           TEXT,
        texto            TEXT,
        metadados_json   TEXT,
        status           TEXT,
        solicitacao_json TEXT,
        resposta_json    TEXT,
        criado_em        TEXT,
        atualizado_em    TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS operational_events (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        request_id     TEXT,
        solicitacao_id TEXT,
        modulo         TEXT,
        evento         TEXT,
        detalhe        TEXT,
        criado_em      TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS approvals (
        solicitacao_id   TEXT PRIMARY KEY,
        request_id       TEXT,
        status           TEXT,
        solicitacao_json TEXT,
        motivos_json     TEXT,
        decisao          TEXT,
        criado_em        TEXT,
        atualizado_em    TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS ix_events_request ON operational_events(request_id)",
    "CREATE INDEX IF NOT EXISTS ix_approvals_status ON approvals(status, atualizado_em)",
    # Sprint 9.1 — chat contínuo. Aditivo: nenhuma tabela existente é alterada.
    """CREATE TABLE IF NOT EXISTS conversations (
        conversation_id  TEXT PRIMARY KEY,
        titulo           TEXT,
        origem           TEXT,
        status           TEXT,
        criado_em        TEXT,
        atualizado_em    TEXT,
        mode             TEXT DEFAULT 'automatic',
        %s
    )""" % _COL_ATTACHMENT_DERIVED,
    # 9.1.1 (Bloqueadores 1 e 2): FK real p/ conversations e SEM blobs — a mensagem
    # guarda só o histórico textual; os detalhes são reconstruídos pela execution
    # (via request_id → GET /executions/{request_id}).
    """CREATE TABLE IF NOT EXISTS messages (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id  TEXT NOT NULL,
        role             TEXT,
        texto            TEXT,
        request_id       TEXT,
        status           TEXT,
        criado_em        TEXT,
        %s,
        %s,
        %s,
        %s,
        %s,
        FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id)
    )""" % ((_COL_PROVENIENCIA,) + _COLS_APRESENTACAO),
    "CREATE INDEX IF NOT EXISTS ix_messages_conv ON messages(conversation_id, id)",
    # Sprint 9.3 — planos de estudo por conversa. Aditivo: nenhuma tabela existente
    # é alterada. Um plano pertence a uma conversa; as etapas (com a flag `concluida`)
    # ficam em `etapas_json`. O acompanhamento sobrevive a reinício.
    """CREATE TABLE IF NOT EXISTS study_plans (
        plan_id          TEXT PRIMARY KEY,
        conversation_id  TEXT NOT NULL,
        tema             TEXT,
        cadencia         TEXT,
        origem           TEXT,
        status           TEXT,
        etapas_json      TEXT,
        criado_em        TEXT,
        atualizado_em    TEXT,
        FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id)
    )""",
    "CREATE INDEX IF NOT EXISTS ix_study_plans_conv ON study_plans(conversation_id, status)",
    # Sprint 9.4 — Memory Engine. Três tabelas DEDICADAS (aditivas), coordenadas pelo
    # MemoryEngine; nenhuma tabela existente é alterada.
    # Perfil do usuário local (linha única id='local').
    """CREATE TABLE IF NOT EXISTS user_profile (
        id                     TEXT PRIMARY KEY,
        objetivo_profissional  TEXT,
        stack_principal        TEXT,
        idioma                 TEXT,
        ultimo_tema            TEXT,
        ultima_pesquisa        TEXT,
        atualizado_em          TEXT
    )""",
    # Projetos acompanhados (Jarvis Local, TechBridge, AUTÓS, ...).
    """CREATE TABLE IF NOT EXISTS projects (
        nome              TEXT PRIMARY KEY,
        status            TEXT,
        tema              TEXT,
        ultima_atividade  TEXT,
        atualizado_em     TEXT
    )""",
    # Preferências explícitas (idioma, formato_resposta, markdown, nivel_detalhe, ...).
    """CREATE TABLE IF NOT EXISTS preferences (
        chave          TEXT PRIMARY KEY,
        valor          TEXT,
        atualizado_em  TEXT
    )""",
    # Sprint 4 — fila de PROPOSTAS de memória (aditivo; nenhuma tabela existente muda).
    # Proveniência COMPLETA: source/created_at/status/confidence/expires_at + correlation_id.
    # `mkb_ref` (JSON) referencia o fato oficial consultado; `conflito` sinaliza o confronto
    # com a MKB; `substitui` encadeia a versão corrigida ao original (histórico preservado).
    # NUNCA guarda fato oficial: a MKB permanece a fonte de verdade externa e read-only.
    """CREATE TABLE IF NOT EXISTS memory_proposals (
        id             TEXT PRIMARY KEY,
        correlation_id TEXT,
        source         TEXT,
        kind           TEXT,
        content        TEXT,
        mkb_ref        TEXT,
        conflito       TEXT,
        confidence     TEXT,
        status         TEXT,
        substitui      TEXT,
        created_at     TEXT,
        expires_at     TEXT,
        atualizado_em  TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS ix_proposals_status ON memory_proposals(status, created_at)",
    # Sprint 5 — INGESTÃO multimodal (aditivo). Catálogo de FONTES (evidência, não fato) e
    # seus CHUNKS com localização (proveniência). Os BYTES ficam no uploads_dir (fora do
    # SQLite); aqui vive o estado operacional/verdade da ingestão. `hash` = sha256 do
    # conteúdo (dedup). Excluir uma fonte = tombstone (status='deleted') + hard delete dos
    # chunks/índice; MKB, memória aprovada e auditoria NUNCA são tocadas.
    """CREATE TABLE IF NOT EXISTS ingested_source (
        id             TEXT PRIMARY KEY,
        hash           TEXT,
        display_name   TEXT,
        path           TEXT,
        media_type     TEXT,
        size           INTEGER,
        status         TEXT,
        parser         TEXT,
        parser_version TEXT,
        ocr            TEXT,
        correlation_id TEXT,
        acl            TEXT,
        error          TEXT,
        created_at     TEXT,
        ingested_at    TEXT,
        atualizado_em  TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS ix_source_hash ON ingested_source(hash, status)",
    "CREATE INDEX IF NOT EXISTS ix_source_status ON ingested_source(status, created_at)",
    # Um chunk pertence a uma fonte; `locator` (JSON) preserva a localização exata
    # (página/parágrafo/linha/sheet+row/timecode) para citação.
    """CREATE TABLE IF NOT EXISTS source_chunk (
        id          TEXT PRIMARY KEY,
        source_id   TEXT NOT NULL,
        ord         INTEGER,
        locator     TEXT,
        texto       TEXT,
        hash_chunk  TEXT,
        created_at  TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS ix_chunk_source ON source_chunk(source_id, ord)",
    # Sprint 6.2 — KNOWLEDGE GRAPH (aditivo v6→v7). Persiste os contratos da Sprint 6.1
    # (Entity/Relation/Evidence) SEM duplicar modelo: o GraphStore traduz os dataclasses.
    # `created_at` vem do contrato (proveniência/rebuild determinístico) e é write-once;
    # `atualizado_em` é interno (_agora). O grafo COMPLEMENTA a MKB — nunca escreve em 02_MKB.
    """CREATE TABLE IF NOT EXISTS graph_entity (
        id               TEXT PRIMARY KEY,
        type             TEXT NOT NULL,
        name             TEXT NOT NULL,
        ref              TEXT,
        ontology_version TEXT,
        created_at       TEXT,
        atualizado_em    TEXT
    )""",
    # src/dst têm FK RESTRICT p/ graph_entity (integridade do grafo). origin/status/confidence
    # refletem o contrato 6.1; validade temporal + supersedes + correlation_id preservados.
    """CREATE TABLE IF NOT EXISTS graph_relation (
        id               TEXT PRIMARY KEY,
        src              TEXT NOT NULL REFERENCES graph_entity(id) ON DELETE RESTRICT,
        relation_type    TEXT NOT NULL,
        dst              TEXT NOT NULL REFERENCES graph_entity(id) ON DELETE RESTRICT,
        origin           TEXT NOT NULL,
        status           TEXT NOT NULL,
        confidence       TEXT NOT NULL,
        valid_from       TEXT,
        valid_until      TEXT,
        supersedes       TEXT,
        correlation_id   TEXT,
        ontology_version TEXT,
        created_at       TEXT,
        atualizado_em    TEXT
    )""",
    # Evidência 1..N por relação. relation_id tem FK CASCADE (acompanha a relação se houver
    # hard delete futuro). source_id/chunk_id/mkb_ref/proposal_id/decision_id/edge_id são
    # referências LÓGICAS de propósito: a evidência histórica do grafo precisa sobreviver ao
    # tombstone da fonte + hard delete de chunks da Sprint 5 (NÃO criar FK física para elas).
    # locator = JSON (proveniência exata). PK (relation_id, id): mesma evidência pode sustentar
    # relações diferentes; regravar a mesma na mesma relação é idempotente.
    """CREATE TABLE IF NOT EXISTS graph_evidence (
        id            TEXT NOT NULL,
        relation_id   TEXT NOT NULL REFERENCES graph_relation(id) ON DELETE CASCADE,
        kind          TEXT NOT NULL,
        mkb_ref       TEXT,
        proposal_id   TEXT,
        source_id     TEXT,
        chunk_id      TEXT,
        locator       TEXT,
        decision_id   TEXT,
        edge_id       TEXT,
        created_at    TEXT,
        PRIMARY KEY (relation_id, id)
    )""",
    "CREATE INDEX IF NOT EXISTS ix_graph_rel_src ON graph_relation(src)",
    "CREATE INDEX IF NOT EXISTS ix_graph_rel_dst ON graph_relation(dst)",
    "CREATE INDEX IF NOT EXISTS ix_graph_ev_relation ON graph_evidence(relation_id)",
    # -- Sprint 9 (orquestração): estado operacional AUTORITATIVO de Tasks e Leases.
    # NÃO duplica executions/approvals/operational_events — estes seguem íntegros. A
    # trilha auditável continua em operational_events; aqui vive o estado consultável.
    """CREATE TABLE IF NOT EXISTS orchestration_tasks (
        task_id           TEXT PRIMARY KEY,
        dag_id            TEXT,
        capability        TEXT,
        state             TEXT NOT NULL,
        deps_json         TEXT,
        input_json        TEXT,
        output_json       TEXT,
        effect_class      TEXT,
        idempotency_key   TEXT,
        effect_committed  INTEGER NOT NULL DEFAULT 0,
        attempts          INTEGER NOT NULL DEFAULT 0,
        max_attempts      INTEGER NOT NULL DEFAULT 1,
        deadline_ts       REAL,
        budget_calls      INTEGER,
        approval_id       TEXT,
        correlation_id    TEXT,
        erro              TEXT,
        criado_em         TEXT,
        atualizado_em     TEXT
    )""",
    # Uma linha por resource_id (single-writer). `fencing_token` é a GERAÇÃO da posse:
    # monotônico por recurso, só cresce a cada acquire, persistido de forma autoritativa
    # (sobrevive a release/expire). Independente de operational_events.id.
    """CREATE TABLE IF NOT EXISTS orchestration_leases (
        resource_id       TEXT PRIMARY KEY,
        owner_task_id     TEXT,
        fencing_token     INTEGER NOT NULL DEFAULT 0,
        state             TEXT NOT NULL DEFAULT 'FREE',
        expires_at        REAL,
        criado_em         TEXT,
        atualizado_em     TEXT
    )""",
    "CREATE INDEX IF NOT EXISTS ix_orch_tasks_dag ON orchestration_tasks(dag_id)",
    "CREATE INDEX IF NOT EXISTS ix_orch_tasks_state ON orchestration_tasks(state)",
    # -- Sprint 1.3 (Brain Gateway): ledger de custo. SÓ metadados financeiros — nunca prompt,
    # resposta, contexto, conteúdo pessoal, segredo ou chave. Valores em micro-USD (INTEGER,
    # exato). `task_id` guarda a chave de tarefa efetiva (task_id ou request_id).
    """CREATE TABLE IF NOT EXISTS brain_cost_ledger (
        reservation_id    TEXT PRIMARY KEY,
        request_id        TEXT,
        task_id           TEXT,
        provider          TEXT NOT NULL,
        model             TEXT NOT NULL,
        day               TEXT NOT NULL,
        month             TEXT NOT NULL,
        estimated_micros  INTEGER NOT NULL CHECK (estimated_micros >= 0),
        actual_micros     INTEGER CHECK (actual_micros IS NULL OR actual_micros >= 0),
        input_tokens      INTEGER,
        output_tokens     INTEGER,
        state             TEXT NOT NULL
                          CHECK (state IN ('reserved', 'completed', 'released', 'failed')),
        reason            TEXT,
        criado_em         TEXT NOT NULL,
        atualizado_em     TEXT NOT NULL
    )""",
    "CREATE INDEX IF NOT EXISTS ix_brain_ledger_month ON brain_cost_ledger(month, provider)",
    "CREATE INDEX IF NOT EXISTS ix_brain_ledger_day ON brain_cost_ledger(day)",
    "CREATE INDEX IF NOT EXISTS ix_brain_ledger_task ON brain_cost_ledger(task_id)",
    # M1C.1 (DEC-067) — Chat Attachments v1. Aditivo: nenhuma tabela existente é alterada.
    # Um attachment pertence a UMA conversa: FK real (não nasce sem conversa, e a conversa não
    # some por baixo dele — inclusive numa versão anterior do Jarvis, que falha fechado) e dono
    # imutável (trigger: não se move nem se reaproveita em outra conversa). Só metadados: o
    # arquivo fica na raiz de anexos, nomeado pelo `attachment_id`; `storage_ref` é o próprio id
    # + extensão, um componente relativo, nunca caminho. Sem conteúdo nem texto extraído.
    """CREATE TABLE IF NOT EXISTS attachments (
        attachment_id     TEXT PRIMARY KEY,
        conversation_id   TEXT NOT NULL,
        filename          TEXT NOT NULL,
        media_type        TEXT NOT NULL CHECK (media_type IN (%s)),
        size              INTEGER CHECK (size IS NULL OR size >= 0),
        storage_ref       TEXT NOT NULL UNIQUE
                          CHECK (instr(storage_ref, '/') = 0 AND instr(storage_ref, '\\') = 0
                                 AND substr(storage_ref, 1, length(attachment_id) + 1)
                                     = attachment_id || '.'),
        sha256            TEXT,
        created_at        TEXT NOT NULL,
        processing_state  TEXT NOT NULL CHECK (processing_state IN (%s)),
        error_code        TEXT,
        CHECK (processing_state <> 'ready'
               OR (size > 0 AND sha256 IS NOT NULL AND error_code IS NULL)),
        CHECK (processing_state <> 'error' OR error_code IS NOT NULL),
        FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id)
    )""" % (_lista_sql(MEDIA_TYPES.values()), _lista_sql(ESTADOS)),
    "CREATE INDEX IF NOT EXISTS ix_attachments_conv ON attachments(conversation_id, created_at)",
    """CREATE TRIGGER IF NOT EXISTS tr_attachments_dono_imutavel
        BEFORE UPDATE OF conversation_id ON attachments
        WHEN NEW.conversation_id IS NOT OLD.conversation_id
        BEGIN SELECT RAISE(ABORT, 'attachment_conversation_id_imutavel'); END""",
    # Product Slice 01 — captura iPhone → rotina. Aditivo. Uma linha por lembrete CONFIRMADO: a
    # chave é o id do lembrete na origem (impede duplicata e evita reinterpretar); guarda só a
    # proposta confirmada (itens finais), nunca o texto bruto da anotação.
    """CREATE TABLE IF NOT EXISTS capturas_confirmadas (
        ref_lembrete   TEXT PRIMARY KEY,
        itens_json     TEXT NOT NULL,
        confirmado_em  TEXT NOT NULL
    )""",
)
# Uso que CONSOME orçamento: reserva aberta (pior caso) + concluída (real; sem real conhecido,
# o estimado). released/failed devolvem o saldo.
_BRAIN_USO = ("COALESCE(SUM(CASE state WHEN 'reserved' THEN estimated_micros "
              "WHEN 'completed' THEN COALESCE(actual_micros, estimated_micros) ELSE 0 END), 0)")
_TITULO_MAX = 60   # limite do título auto-gerado a partir da 1ª mensagem
_PROFILE_ID = "local"   # perfil único do usuário local
_PROFILE_CAMPOS = ("objetivo_profissional", "stack_principal", "idioma",
                   "ultimo_tema", "ultima_pesquisa")
_COLS_MESSAGES = ("id", "conversation_id", "role", "texto", "request_id", "status", "criado_em")


def _precisa_migrar_messages(conn) -> bool:
    """True se a tabela `messages` existe mas está no formato antigo (sem FK ou com
    a coluna `resultado_json`, que guardava blobs) — Bloqueadores 1 e 2 da 9.1.1."""
    cols = [r[1] for r in conn.execute("PRAGMA table_info(messages)").fetchall()]
    if not cols:
        return False
    tem_fk = len(conn.execute("PRAGMA foreign_key_list(messages)").fetchall()) > 0
    return (not tem_fk) or ("resultado_json" in cols)


def _migrar_messages(conn) -> None:
    """Reconstrói `messages` no formato novo (FK + sem blobs), preservando as
    linhas existentes. Migração automática e idempotente."""
    conn.execute("""CREATE TABLE messages_new (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id  TEXT NOT NULL,
        role             TEXT,
        texto            TEXT,
        request_id       TEXT,
        status           TEXT,
        criado_em        TEXT,
        FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id)
    )""")
    conn.execute(
        "INSERT INTO messages_new (id, conversation_id, role, texto, request_id, status, criado_em) "
        "SELECT id, conversation_id, role, texto, request_id, status, criado_em FROM messages")
    conn.execute("DROP TABLE messages")
    conn.execute("ALTER TABLE messages_new RENAME TO messages")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_messages_conv ON messages(conversation_id, id)")


class PersistenceStore:
    """Abstração de persistência operacional. Conexões curtas por operação
    (thread-safe para o Runtime multithread); transações e `foreign_keys` ON.

    O status de aprovação é 'pendente' | 'aprovada' | 'recusada'."""

    def __init__(self, caminho: str = None, timeout: float = _TIMEOUT_PADRAO) -> None:
        self.caminho = caminho or caminho_padrao()
        self._timeout = timeout
        self._fechado = False
        self.fts_ok = False   # FTS5 disponível? (definido no inicializar; senão busca por LIKE)

    # -- infraestrutura ---------------------------------------------------
    def _conectar(self) -> sqlite3.Connection:
        if self._fechado:
            raise PersistenceError("store fechado")
        conn = sqlite3.connect(self.caminho, timeout=self._timeout)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def inicializar(self) -> "PersistenceStore":
        """Cria diretório, arquivo e tabelas (idempotente)."""
        try:
            pasta = os.path.dirname(os.path.abspath(self.caminho))
            if pasta:
                os.makedirs(pasta, exist_ok=True)
            conn = self._conectar()
            try:
                with conn:
                    for ddl in _SCHEMA:
                        conn.execute(ddl)
                    # Registra/atualiza a versão do esquema. Como todas as tabelas usam
                    # CREATE TABLE IF NOT EXISTS, uma base v2 recebe `study_plans` (9.3)
                    # e tem a versão elevada para v3 de forma aditiva (nada destrutivo).
                    if conn.execute("SELECT COUNT(*) FROM schema_info").fetchone()[0] == 0:
                        conn.execute("INSERT INTO schema_info(versao) VALUES (?)", (SCHEMA_VERSION,))
                    else:
                        conn.execute("UPDATE schema_info SET versao = ?", (SCHEMA_VERSION,))
                # Migração automática de `messages` (9.1.1): FK + remoção de blobs.
                # Feita fora da transação acima, com foreign_keys OFF (exigência do
                # SQLite para o rebuild via rename).
                if _precisa_migrar_messages(conn):
                    conn.execute("PRAGMA foreign_keys = OFF")
                    with conn:
                        _migrar_messages(conn)
                    conn.execute("PRAGMA foreign_keys = ON")
                    conn.execute("UPDATE schema_info SET versao = ?", (SCHEMA_VERSION,))
                # v9 — conversation modes: coluna `mode` ADITIVA. Bases antigas (v8-)
                # recebem a coluna via ALTER; linhas existentes ficam com NULL e são
                # lidas como 'automatic'. Idempotente e não destrutivo.
                cols_conv = [r[1] for r in conn.execute("PRAGMA table_info(conversations)")]
                if "mode" not in cols_conv:
                    with conn:
                        conn.execute("ALTER TABLE conversations ADD COLUMN mode TEXT "
                                     "DEFAULT 'automatic'")
                # v12 (DEC-078) — marca INTERNA da conversa protegida. Bases v11- recebem a
                # coluna via ALTER; toda conversa existente fica com 0. Idempotente e aditivo.
                if "attachment_derived" not in cols_conv:
                    with conn:
                        conn.execute("ALTER TABLE conversations ADD COLUMN "
                                     + _COL_ATTACHMENT_DERIVED)
                # v13 (DEC-081) — proveniência da mensagem. Bases v12- recebem a coluna via ALTER,
                # depois de qualquer reconstrução antiga de `messages`; toda mensagem existente
                # fica NULL (nunca reclassificada). Idempotente: um rollback do app reescreve
                # `schema_info`, mas a coluna já existente não é recriada.
                cols_msg = [r[1] for r in conn.execute("PRAGMA table_info(messages)")]
                if "proveniencia" not in cols_msg:
                    with conn:
                        conn.execute("ALTER TABLE messages ADD COLUMN " + _COL_PROVENIENCIA)
                # v14 (M1D.5) — apresentação da resposta. Bases v13- recebem as quatro colunas via
                # ALTER (só metadado da tabela no SQLite); toda mensagem existente fica NULL.
                # Idempotente: cada coluna só é criada se ainda não existir.
                for coluna in _COLS_APRESENTACAO:
                    if coluna.split()[0] not in cols_msg:
                        with conn:
                            conn.execute("ALTER TABLE messages ADD COLUMN " + coluna)
                # Sprint 5 — índice FTS5 do conteúdo ingerido. É OPCIONAL: se a build do
                # SQLite não tiver FTS5, degradamos para busca LIKE (o app NUNCA deixa de
                # iniciar por isso). Feito FORA da transação de schema para isolar a falha.
                try:
                    with conn:
                        conn.execute(
                            "CREATE VIRTUAL TABLE IF NOT EXISTS source_fts USING fts5("
                            "texto, chunk_id UNINDEXED, source_id UNINDEXED)")
                    self.fts_ok = True
                except sqlite3.Error:
                    self.fts_ok = False
            finally:
                conn.close()
        except sqlite3.Error as e:
            raise PersistenceError(f"falha ao inicializar o banco: {e}") from e
        return self

    def health(self) -> dict:
        try:
            conn = self._conectar()
            try:
                v = conn.execute("SELECT versao FROM schema_info LIMIT 1").fetchone()
                n = conn.execute("SELECT COUNT(*) FROM executions").fetchone()[0]
            finally:
                conn.close()
            return {"ok": True, "schema_versao": v["versao"] if v else None,
                    "execucoes": n, "caminho": self.caminho}
        except sqlite3.Error as e:
            raise PersistenceError(f"falha no health do banco: {e}") from e

    def fechar(self) -> None:
        self._fechado = True

    # -- execuções --------------------------------------------------------
    @staticmethod
    def _upsert_execucao(conn, request_id, solicitacao_id, origem, texto,
                         metadados, status, solicitacao, resposta) -> None:
        agora = _agora()
        conn.execute(
            """INSERT INTO executions
                 (request_id, solicitacao_id, origem, texto, metadados_json, status,
                  solicitacao_json, resposta_json, criado_em, atualizado_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(request_id) DO UPDATE SET
                 solicitacao_id=excluded.solicitacao_id, origem=excluded.origem,
                 texto=excluded.texto, metadados_json=excluded.metadados_json,
                 status=excluded.status, solicitacao_json=excluded.solicitacao_json,
                 resposta_json=excluded.resposta_json, atualizado_em=excluded.atualizado_em""",
            (request_id, solicitacao_id, origem, texto, _dumps(metadados or {}), status,
             _dumps(solicitacao) if solicitacao is not None else None,
             _dumps(resposta) if resposta is not None else None, agora, agora),
        )

    def salvar_execucao(self, request_id, solicitacao_id=None, origem=None, texto=None,
                        metadados=None, status=None, solicitacao=None, resposta=None) -> None:
        self._transacao(lambda c: self._upsert_execucao(
            c, request_id, solicitacao_id, origem, texto, metadados, status, solicitacao, resposta))

    def buscar_execucao(self, request_id) -> dict:
        row = self._consultar_um(
            "SELECT * FROM executions WHERE request_id = ?", (request_id,))
        return _linha_execucao(row) if row else None

    def listar_execucoes(self, limite: int = 50) -> list:
        rows = self._consultar(
            "SELECT * FROM executions ORDER BY criado_em DESC, rowid DESC LIMIT ?",
            (int(limite),))
        return [_linha_execucao(r) for r in rows]

    # -- eventos ----------------------------------------------------------
    @staticmethod
    def _insert_evento(conn, request_id, solicitacao_id, modulo, evento, detalhe) -> None:
        conn.execute(
            """INSERT INTO operational_events
                 (request_id, solicitacao_id, modulo, evento, detalhe, criado_em)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (request_id, solicitacao_id, modulo, evento, detalhe, _agora()))

    def salvar_evento(self, request_id, solicitacao_id=None, modulo=None,
                      evento=None, detalhe=None) -> None:
        self._transacao(lambda c: self._insert_evento(
            c, request_id, solicitacao_id, modulo, evento, detalhe))

    def contar_eventos(self, evento: str, desde: str) -> int:
        """Quantos eventos `evento` desde o instante ISO `desde` (Sprint 1.5.3: cota diária
        de gerações Claude por assinatura)."""
        row = self._consultar_um(
            "SELECT COUNT(*) FROM operational_events WHERE evento = ? AND criado_em >= ?",
            (evento, desde))
        return int(row[0]) if row else 0

    def listar_eventos(self, request_id=None, limite: int = 200) -> list:
        if request_id is None:
            rows = self._consultar(
                "SELECT * FROM operational_events ORDER BY id DESC LIMIT ?", (int(limite),))
        else:
            rows = self._consultar(
                "SELECT * FROM operational_events WHERE request_id = ? ORDER BY id ASC LIMIT ?",
                (request_id, int(limite)))
        return [dict(r) for r in rows]

    def ultimo_evento(self, evento: str):
        """Último evento de um tipo, sem depender da janela genérica de histórico."""
        row = self._consultar_um(
            "SELECT * FROM operational_events WHERE evento = ? ORDER BY id DESC LIMIT 1",
            (evento,))
        return dict(row) if row else None

    # -- aprovações -------------------------------------------------------
    @staticmethod
    def _upsert_aprovacao_pendente(conn, solicitacao_id, request_id, solicitacao, motivos) -> None:
        agora = _agora()
        conn.execute(
            """INSERT INTO approvals
                 (solicitacao_id, request_id, status, solicitacao_json, motivos_json,
                  decisao, criado_em, atualizado_em)
               VALUES (?, ?, 'pendente', ?, ?, NULL, ?, ?)
               ON CONFLICT(solicitacao_id) DO UPDATE SET
                 request_id=excluded.request_id, status='pendente',
                 solicitacao_json=excluded.solicitacao_json,
                 motivos_json=excluded.motivos_json, atualizado_em=excluded.atualizado_em""",
            (solicitacao_id, request_id, _dumps(solicitacao), _dumps(list(motivos or [])),
             agora, agora))

    def salvar_aprovacao(self, solicitacao_id, request_id=None, solicitacao=None, motivos=None) -> None:
        self._transacao(lambda c: self._upsert_aprovacao_pendente(
            c, solicitacao_id, request_id, solicitacao, motivos))

    @staticmethod
    def _resolver(conn, solicitacao_id, decisao) -> int:
        status = "aprovada" if decisao == "sim" else "recusada"
        cur = conn.execute(
            """UPDATE approvals SET status = ?, decisao = ?, atualizado_em = ?
                 WHERE solicitacao_id = ? AND status = 'pendente'""",
            (status, decisao, _agora(), solicitacao_id))
        return cur.rowcount

    def resolver_aprovacao(self, solicitacao_id, decisao) -> bool:
        if decisao not in ("sim", "nao"):
            raise PersistenceError(f"decisao inválida: {decisao!r} (use 'sim' ou 'nao')")
        return bool(self._transacao(lambda c: self._resolver(c, solicitacao_id, decisao)))

    def aprovacao_get(self, solicitacao_id) -> dict:
        """Estado de UMA aprovação pelo id (para reuso pelo orquestrador; None se ausente)."""
        row = self._consultar_um(
            "SELECT * FROM approvals WHERE solicitacao_id = ?", (solicitacao_id,))
        return dict(row) if row else None

    def buscar_aprovacao_pendente(self) -> dict:
        """Aprovação pendente MAIS RECENTE (regra determinística). None se não houver."""
        row = self._consultar_um(
            "SELECT * FROM approvals WHERE status = 'pendente' "
            "ORDER BY atualizado_em DESC, rowid DESC LIMIT 1", ())
        return dict(row) if row else None

    def listar_aprovacoes_pendentes(self, limite: int = 200) -> list:
        """Todas as aprovações ainda 'pendente' (mais recentes primeiro)."""
        rows = self._consultar(
            "SELECT * FROM approvals WHERE status = 'pendente' "
            "ORDER BY atualizado_em DESC, rowid DESC LIMIT ?", (int(limite),))
        return [dict(r) for r in rows]

    def expirar_aprovacao(self, solicitacao_id, motivo: str = "expirada_reinicio") -> bool:
        """Encerra uma aprovação PENDENTE que não pode mais ser executada (ex.: vínculo em RAM
        perdido no reinício). Fica 'recusada' — nunca executada — com o motivo em `decisao`.
        Single-use: só afeta linhas ainda pendentes."""
        def _op(conn):
            cur = conn.execute(
                """UPDATE approvals SET status = 'recusada', decisao = ?, atualizado_em = ?
                     WHERE solicitacao_id = ? AND status = 'pendente'""",
                (str(motivo), _agora(), solicitacao_id))
            return cur.rowcount
        return bool(self._transacao(_op))

    def listar_aprovacoes(self, limite: int = 50) -> list:
        rows = self._consultar(
            "SELECT * FROM approvals ORDER BY atualizado_em DESC LIMIT ?", (int(limite),))
        return [dict(r) for r in rows]

    # -- gravação atômica de um processamento (execução + eventos + aprovação) --
    def registrar_processamento(self, request_id, solicitacao, resposta, origem, texto,
                                metadados, eventos, aprovacao=None, *, conversation_id=None,
                                protegido=None) -> bool:
        """Grava tudo de UM request em uma única transação (all-or-nothing).

        DEC-078 — com `conversation_id`, a transação é de ESCRITA (BEGIN IMMEDIATE) e a marca
        `attachment_derived` é relida DENTRO dela, imediatamente antes de gravar: se a conversa
        está marcada, o que vai para `executions` e `operational_events` é o registro reduzido
        `protegido` ({solicitacao, resposta, metadados, eventos}; sem origem nem texto), nunca
        o completo — mesmo que a marca tenha sido gravada por outra transação durante o turno.
        Devolve True se gravou o reduzido. Conversa marcada sem `protegido` falha fechado."""
        def _op(conn):
            sol, resp, org, txt, meta, evs = (solicitacao, resposta, origem, texto, metadados,
                                              eventos)
            reduzir = False
            if conversation_id is not None:
                row = conn.execute(
                    "SELECT attachment_derived FROM conversations WHERE conversation_id = ?",
                    (conversation_id,)).fetchone()
                reduzir = bool(row and row["attachment_derived"])
            if reduzir:
                if protegido is None:
                    raise PersistenceError("conversa protegida sem registro reduzido")
                sol, resp, org, txt = protegido["solicitacao"], protegido["resposta"], None, None
                meta, evs = protegido["metadados"], protegido["eventos"]
            self._upsert_execucao(conn, request_id, sol.get("id"), org, txt, meta,
                                  (resp or {}).get("status"), sol, resp)
            for ev in evs or []:
                self._insert_evento(conn, request_id, ev.get("solicitacao_id"),
                                    ev.get("modulo"), ev.get("evento"), ev.get("detalhe"))
            if aprovacao and aprovacao.get("acao") == "pendente":
                self._upsert_aprovacao_pendente(conn, aprovacao["solicitacao_id"],
                                                request_id, aprovacao["solicitacao"],
                                                aprovacao.get("motivos"))
            elif aprovacao and aprovacao.get("acao") == "resolver":
                self._resolver(conn, aprovacao["solicitacao_id"], aprovacao["decisao"])
            return reduzir
        if conversation_id is not None:
            return self._transacao_imediata(_op)
        return self._transacao(_op)

    # -- conversas (Sprint 9.1) -------------------------------------------
    def criar_conversa(self, conversation_id, titulo="", origem="dashboard",
                       status="ativa", mode="automatic") -> dict:
        """Cria uma conversa vazia e devolve seus dados. Idempotente por id.
        `mode` é o conversation mode inicial (default 'automatic')."""
        agora = _agora()

        def _op(conn):
            conn.execute(
                """INSERT INTO conversations
                     (conversation_id, titulo, origem, status, criado_em, atualizado_em, mode)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(conversation_id) DO NOTHING""",
                (conversation_id, titulo or "", origem or "dashboard",
                 status or "ativa", agora, agora, mode or "automatic"))
        self._transacao(_op)
        return self.buscar_conversa(conversation_id, com_mensagens=False)

    def conversa_definir_modo(self, conversation_id, mode) -> bool:
        """Persiste o conversation mode. Devolve True se a conversa existe. O valor deve
        vir já validado pelo chamador (runtime) — aqui é só gravação."""
        existe = self._consultar_um(
            "SELECT 1 FROM conversations WHERE conversation_id = ?", (conversation_id,))
        if not existe:
            return False
        agora = _agora()

        def _op(conn):
            conn.execute(
                "UPDATE conversations SET mode = ?, atualizado_em = ? WHERE conversation_id = ?",
                (mode, agora, conversation_id))
        self._transacao(_op)
        return True

    # -- conversa protegida (DEC-078) --------------------------------------
    # `attachment_derived` é INTERNO: só estes dois métodos e a gravação da execução o leem ou
    # escrevem; nunca sai nos objetos públicos da conversa. Não há desmarcação na v1 — a marca
    # só some com a própria conversa.
    def conversa_derivada(self, conversation_id) -> bool:
        """A conversa tem histórico derivado de attachments? Inexistente = False."""
        row = self._consultar_um(
            "SELECT attachment_derived FROM conversations WHERE conversation_id = ?",
            (conversation_id,))
        return bool(row and row["attachment_derived"])

    def conversa_marcar_derivada(self, conversation_id) -> bool:
        """Grava `attachment_derived = 1` (idempotente). True só se a conversa existe e a marca
        está gravada; quem chama trata False e exceção como falha (fail-closed)."""
        def _op(conn):
            cur = conn.execute(
                "UPDATE conversations SET attachment_derived = 1 WHERE conversation_id = ?",
                (conversation_id,))
            return cur.rowcount == 1
        return self._transacao_imediata(_op)

    def conversa_modo(self, conversation_id) -> str:
        """Modo persistido da conversa, normalizado ('automatic' se ausente/NULL/inválido)."""
        from .conversation_mode import normalizar
        row = self._consultar_um(
            "SELECT mode FROM conversations WHERE conversation_id = ?", (conversation_id,))
        return normalizar(row["mode"] if row else None)

    def excluir_conversa(self, conversation_id) -> bool:
        """Exclui uma conversa e SUAS mensagens (numa transação). NÃO toca em `executions`
        (histórico operacional é independente — reconstruível pela Biblioteca via request_id).
        Devolve True se a conversa existia."""
        existe = self._consultar_um(
            "SELECT 1 FROM conversations WHERE conversation_id = ?", (conversation_id,))
        if not existe:
            return False

        def _op(conn):
            conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            conn.execute("DELETE FROM conversations WHERE conversation_id = ?", (conversation_id,))
        self._transacao(_op)
        return True

    def listar_conversas(self, limite: int = 100) -> list:
        rows = self._consultar(
            "SELECT %s FROM conversations ORDER BY atualizado_em DESC, rowid DESC LIMIT ?"
            % _COLS_CONVERSA, (int(limite),))
        return [_conversa_publica(r) for r in rows]

    def buscar_conversa(self, conversation_id, com_mensagens: bool = True,
                        apresentacao: bool = False) -> dict:
        """A conversa pública e, com `com_mensagens`, as mensagens. M1D.5: só com `apresentacao`
        (a rota HTTP do detalhe, para a página) cada mensagem traz o objeto `apresentacao`;
        memória, contexto e roteamento leem a projeção de sempre, sem esses campos."""
        row = self._consultar_um(
            "SELECT %s FROM conversations WHERE conversation_id = ?" % _COLS_CONVERSA,
            (conversation_id,))
        if not row:
            return None
        conv = _conversa_publica(row)
        if com_mensagens:
            msgs = self._consultar(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY id ASC",
                (conversation_id,))
            conv["mensagens"] = [_linha_mensagem(m, apresentacao) for m in msgs]
        return conv

    @staticmethod
    def _insert_mensagem(conn, conversation_id, role, texto, request_id, status,
                         proveniencia=None, apresentacao=None) -> None:
        agora = _agora()
        # v14 (M1D.5): só o vocabulário fechado chega ao INSERT (o resto vira NULL).
        extra = _apresentacao.valida(apresentacao)
        # Bloqueador 2 (9.1.1): a mensagem guarda SÓ o histórico textual — role,
        # texto exibido, request_id (link p/ a execution), status e timestamp.
        # Nada de candidatura/currículo/match/fontes/blobs.
        # DEC-081: `proveniencia` chega DECIDIDA e vai no próprio INSERT (o CHECK recusa valor
        # fora do vocabulário). `request_id` segue só para observabilidade.
        conn.execute(
            """INSERT INTO messages
                 (conversation_id, role, texto, request_id, status, criado_em, proveniencia,
                  formato_texto, cerebro_exibicao, modelo_solicitado, esforco_solicitado)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (conversation_id, role, texto, request_id, status, agora, proveniencia)
            + tuple(extra[c] for c in _apresentacao.COLUNAS))
        # título automático: a 1ª mensagem do usuário nomeia a conversa (se ainda sem título)
        if role == "user" and (texto or "").strip():
            conn.execute(
                """UPDATE conversations
                     SET atualizado_em = ?,
                         titulo = CASE WHEN titulo IS NULL OR titulo = ''
                                       THEN ? ELSE titulo END
                   WHERE conversation_id = ?""",
                (agora, (texto or "").strip()[:_TITULO_MAX], conversation_id))
        else:
            conn.execute(
                "UPDATE conversations SET atualizado_em = ? WHERE conversation_id = ?",
                (agora, conversation_id))

    def adicionar_mensagem(self, conversation_id, role, texto="", request_id=None,
                           status=None, proveniencia=None) -> None:
        self._transacao(lambda c: self._insert_mensagem(
            c, conversation_id, role, texto, request_id, status, proveniencia))

    def registrar_turno_conversa(self, conversation_id, texto_usuario, texto_resposta,
                                 proveniencia_resposta, *, request_id=None, status=None,
                                 origem="dashboard", apresentacao=None) -> None:
        """DEC-081 — o turno conversacional numa ÚNICA transação: a conversa (idempotente), a
        mensagem do usuário (`user_input`) e a do assistant, com a proveniência já decidida
        pelo chamador. Falha em qualquer INSERT desfaz as duas — não existe mensagem órfã.
        `request_id` é gravado só para observabilidade; não decide nada. M1D.5: `apresentacao`
        (formato, cérebro de exibição, modelo/esforço solicitados) vai só na mensagem do
        assistant, no mesmo INSERT; a do usuário fica NULL."""
        if proveniencia_resposta is not None and (
                proveniencia_resposta not in VOCABULARIO_PROVENIENCIA
                or proveniencia_resposta == PROV_USER_INPUT):
            raise PersistenceError("proveniência de resposta inválida")
        agora = _agora()

        def _op(conn):
            conn.execute(
                """INSERT INTO conversations
                     (conversation_id, titulo, origem, status, criado_em, atualizado_em, mode)
                   VALUES (?, '', ?, 'ativa', ?, ?, 'automatic')
                   ON CONFLICT(conversation_id) DO NOTHING""",
                (conversation_id, origem or "dashboard", agora, agora))
            self._insert_mensagem(conn, conversation_id, "user", texto_usuario, request_id,
                                  None, PROV_USER_INPUT)
            self._insert_mensagem(conn, conversation_id, "jarvis", texto_resposta, request_id,
                                  status, proveniencia_resposta, apresentacao)
        self._transacao(_op)

    def mensagens_para_historico(self, conversation_id) -> list:
        """Uso INTERNO (montagem do histórico da cloud, DEC-081): papel, texto e proveniência da
        conversa, na ordem gravada. Nunca exposto em API."""
        rows = self._consultar(
            "SELECT role, texto, proveniencia FROM messages WHERE conversation_id = ? "
            "ORDER BY id ASC", (conversation_id,))
        return [{"role": r["role"], "texto": r["texto"], "proveniencia": r["proveniencia"]}
                for r in rows]

    # -- attachments (M1C.1, DEC-067) --------------------------------------
    # Só o registro. O arquivo e a ordem banco × disco são de `core.attachments`. Toda leitura
    # pedida em nome de uma conversa traz o `conversation_id` no próprio WHERE: o registro de
    # outra conversa é indistinguível de inexistente.
    def anexo_criar(self, attachment_id, conversation_id, filename, media_type,
                    storage_ref) -> bool:
        """Registra o attachment em `uploading` SOMENTE se a conversa existe — checagem e escrita
        no mesmo INSERT…SELECT (a FK é a segunda barreira). False = conversa inexistente."""
        def _op(conn):
            cur = conn.execute(
                """INSERT INTO attachments
                     (attachment_id, conversation_id, filename, media_type, storage_ref,
                      created_at, processing_state)
                   SELECT ?, conversation_id, ?, ?, ?, ?, ?
                     FROM conversations WHERE conversation_id = ?""",
                (attachment_id, filename, media_type, storage_ref, _agora(), UPLOADING,
                 conversation_id))
            return cur.rowcount == 1
        return self._transacao(_op)

    @staticmethod
    def _uso_anexos(conn, conversation_id):
        """(quantidade, bytes) da conversa pela DEC-076: a quantidade conta tudo que não é
        `deleted`; os bytes contam `ready` (gravado) e `uploading` (declarado, reservado)."""
        row = conn.execute(
            """SELECT COUNT(*) AS n,
                      COALESCE(SUM(CASE WHEN processing_state IN (?, ?) THEN COALESCE(size, 0)
                                        ELSE 0 END), 0) AS b
                 FROM attachments WHERE conversation_id = ? AND processing_state <> ?""",
            (READY, UPLOADING, conversation_id, DELETED)).fetchone()
        return row["n"], row["b"]

    def anexo_reservar(self, attachment_id, conversation_id, filename, media_type, storage_ref,
                       tamanho, max_quantidade, max_total) -> str:
        """DEC-076 — verificar as cotas da conversa, reservar o `tamanho` declarado e criar o
        registro `uploading` numa transação só, aberta com BEGIN IMMEDIATE (o lock de escrita vem
        antes das leituras): uploads simultâneos nunca passam juntos dos limites. Devolve "" se
        reservou; senão `conversa_nao_encontrada`, `limite_quantidade` ou `limite_total`, e
        nada é gravado."""
        def _op(conn):
            if not conn.execute("SELECT 1 FROM conversations WHERE conversation_id = ?",
                                (conversation_id,)).fetchone():
                return "conversa_nao_encontrada"
            quantidade, total = self._uso_anexos(conn, conversation_id)
            if quantidade >= max_quantidade:
                return "limite_quantidade"
            if total + tamanho > max_total:
                return "limite_total"
            conn.execute(
                """INSERT INTO attachments
                     (attachment_id, conversation_id, filename, media_type, size, storage_ref,
                      created_at, processing_state)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (attachment_id, conversation_id, filename, media_type, tamanho, storage_ref,
                 _agora(), UPLOADING))
            return ""
        return self._transacao_imediata(_op)

    def anexo_uso(self, conversation_id) -> tuple:
        """(quantidade, bytes) atuais da conversa, pelas mesmas regras da reserva."""
        try:
            conn = self._conectar()
            try:
                return self._uso_anexos(conn, conversation_id)
            finally:
                conn.close()
        except sqlite3.Error as e:
            raise PersistenceError(f"falha na consulta: {e}") from e

    def anexo_concluir(self, attachment_id, size, sha256) -> bool:
        """`uploading` → `ready`, com tamanho e hash do que foi gravado. False se o registro já
        não está em `uploading` (removido ou conversa excluída durante a gravação)."""
        def _op(conn):
            return conn.execute(
                """UPDATE attachments SET processing_state = ?, size = ?, sha256 = ?,
                          error_code = NULL
                    WHERE attachment_id = ? AND processing_state = ?""",
                (READY, size, sha256, attachment_id, UPLOADING)).rowcount == 1
        return self._transacao(_op)

    def anexo_falhar(self, attachment_id, error_code) -> bool:
        """`uploading`/`ready` → `error` com código do conjunto fechado do contrato."""
        if error_code not in ERROS:
            raise ValueError("error_code fora do conjunto fechado")

        def _op(conn):
            return conn.execute(
                """UPDATE attachments SET processing_state = ?, error_code = ?
                    WHERE attachment_id = ? AND processing_state IN (?, ?)""",
                (ERROR, error_code, attachment_id, UPLOADING, READY)).rowcount == 1
        return self._transacao(_op)

    def anexo_obter(self, conversation_id, attachment_id) -> dict:
        """O attachment DESTA conversa (ownership no WHERE); `deleted` não volta."""
        row = self._consultar_um(
            "SELECT * FROM attachments WHERE attachment_id = ? AND conversation_id = ? "
            "AND processing_state <> ?", (attachment_id, conversation_id, DELETED))
        return dict(row) if row else None

    def anexos_listar(self, conversation_id) -> list:
        rows = self._consultar(
            "SELECT * FROM attachments WHERE conversation_id = ? AND processing_state <> ? "
            "ORDER BY created_at ASC, attachment_id ASC", (conversation_id, DELETED))
        return [dict(r) for r in rows]

    def anexo_marcar_removido(self, conversation_id, attachment_id):
        """Fase 1 da remoção: o attachment DESTA conversa vira `deleted` (inutilizável já) e
        devolve seu `storage_ref`; None se inexistente, de outra conversa ou já removido."""
        def _op(conn):
            row = conn.execute(
                "SELECT storage_ref FROM attachments WHERE attachment_id = ? "
                "AND conversation_id = ? AND processing_state <> ?",
                (attachment_id, conversation_id, DELETED)).fetchone()
            if not row:
                return None
            conn.execute("UPDATE attachments SET processing_state = ? WHERE attachment_id = ?",
                         (DELETED, attachment_id))
            return row["storage_ref"]
        return self._transacao_imediata(_op)

    def anexo_apagar(self, attachment_id) -> bool:
        """Fase 2 da remoção: apaga o registro `deleted` depois que o arquivo saiu do disco."""
        def _op(conn):
            return conn.execute(
                "DELETE FROM attachments WHERE attachment_id = ? AND processing_state = ?",
                (attachment_id, DELETED)).rowcount == 1
        return self._transacao(_op)

    def excluir_conversa_com_anexos(self, conversation_id):
        """Exclui conversa, mensagens e registros de attachments numa transação só — tudo ou
        nada: se outra FK impedir, nenhum attachment é tocado. Devolve os `storage_ref` dos
        attachments excluídos (quem chama apaga os arquivos DEPOIS do commit) ou None se a
        conversa não existia. Como `excluir_conversa`, não toca em `executions`."""
        def _op(conn):
            if not conn.execute("SELECT 1 FROM conversations WHERE conversation_id = ?",
                                (conversation_id,)).fetchone():
                return None
            refs = [r["storage_ref"] for r in conn.execute(
                "SELECT storage_ref FROM attachments WHERE conversation_id = ?",
                (conversation_id,))]
            conn.execute("DELETE FROM attachments WHERE conversation_id = ?", (conversation_id,))
            conn.execute("DELETE FROM messages WHERE conversation_id = ?", (conversation_id,))
            conn.execute("DELETE FROM conversations WHERE conversation_id = ?", (conversation_id,))
            return refs
        return self._transacao_imediata(_op)

    def anexos_para_reconciliar(self) -> list:
        """Todos os registros, sem dono: só para a reconciliação do start do Runtime."""
        rows = self._consultar(
            "SELECT attachment_id, storage_ref, processing_state, size FROM attachments "
            "ORDER BY rowid ASC", ())
        return [dict(r) for r in rows]

    # -- planos de estudo (Sprint 9.3) -----------------------------------
    def criar_plano_estudo(self, plan_id, conversation_id, tema="", etapas=None,
                           cadencia="", origem="dashboard", status="ativo") -> dict:
        """Cria um plano de estudo ligado a uma conversa. Só um plano ATIVO por
        conversa: os ativos anteriores da mesma conversa viram 'arquivado'.
        Idempotente por `plan_id`."""
        agora = _agora()
        etapas_norm = _normalizar_etapas(etapas)

        def _op(conn):
            conn.execute(
                "UPDATE study_plans SET status='arquivado', atualizado_em=? "
                "WHERE conversation_id=? AND status='ativo'", (agora, conversation_id))
            conn.execute(
                """INSERT INTO study_plans
                     (plan_id, conversation_id, tema, cadencia, origem, status,
                      etapas_json, criado_em, atualizado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(plan_id) DO NOTHING""",
                (plan_id, conversation_id, tema or "", cadencia or "",
                 origem or "dashboard", status or "ativo",
                 _dumps(etapas_norm), agora, agora))
        self._transacao(_op)
        return self.buscar_plano(plan_id)

    def buscar_plano(self, plan_id) -> dict:
        row = self._consultar_um("SELECT * FROM study_plans WHERE plan_id = ?", (plan_id,))
        return _linha_plano(row) if row else None

    def buscar_plano_ativo(self, conversation_id) -> dict:
        """Plano ATIVO mais recente da conversa (regra determinística). None se não houver."""
        row = self._consultar_um(
            "SELECT * FROM study_plans WHERE conversation_id = ? AND status = 'ativo' "
            "ORDER BY atualizado_em DESC, rowid DESC LIMIT 1", (conversation_id,))
        return _linha_plano(row) if row else None

    def listar_planos(self, conversation_id=None, limite: int = 50) -> list:
        if conversation_id is None:
            rows = self._consultar(
                "SELECT * FROM study_plans ORDER BY atualizado_em DESC, rowid DESC LIMIT ?",
                (int(limite),))
        else:
            rows = self._consultar(
                "SELECT * FROM study_plans WHERE conversation_id = ? "
                "ORDER BY atualizado_em DESC, rowid DESC LIMIT ?",
                (conversation_id, int(limite)))
        return [_linha_plano(r) for r in rows]

    def atualizar_progresso_plano(self, plan_id, etapa_numero, concluida: bool = True) -> dict:
        """Marca uma etapa como concluída (ou reabre). Recalcula o status:
        todas concluídas → 'concluido'; reabrir uma etapa de um plano concluído →
        volta a 'ativo'. Devolve o plano atualizado (None se o plano não existe)."""
        agora = _agora()

        def _op(conn):
            row = conn.execute(
                "SELECT etapas_json, status FROM study_plans WHERE plan_id = ?",
                (plan_id,)).fetchone()
            if not row:
                return
            etapas = _json_ou(row["etapas_json"]) or []
            achou = False
            for e in etapas:
                if int(e.get("etapa", 0)) == int(etapa_numero):
                    e["concluida"] = bool(concluida)
                    achou = True
            if not achou:
                return
            novo_status = row["status"]
            if etapas and all(e.get("concluida") for e in etapas):
                novo_status = "concluido"
            elif row["status"] == "concluido":
                novo_status = "ativo"   # reabriu uma etapa
            conn.execute(
                "UPDATE study_plans SET etapas_json = ?, status = ?, atualizado_em = ? "
                "WHERE plan_id = ?", (_dumps(etapas), novo_status, agora, plan_id))
        self._transacao(_op)
        return self.buscar_plano(plan_id)

    def atualizar_status_plano(self, plan_id, status) -> dict:
        agora = _agora()
        self._transacao(lambda c: c.execute(
            "UPDATE study_plans SET status = ?, atualizado_em = ? WHERE plan_id = ?",
            (status, agora, plan_id)))
        return self.buscar_plano(plan_id)

    # -- Memory Engine (Sprint 9.4): perfil / projetos / preferências -----
    def perfil_obter(self) -> dict:
        """Perfil do usuário local (sempre um dict; campos ausentes vêm como None)."""
        row = self._consultar_um("SELECT * FROM user_profile WHERE id = ?", (_PROFILE_ID,))
        base = {c: None for c in _PROFILE_CAMPOS}
        if row:
            d = dict(row)
            base.update({c: d.get(c) for c in _PROFILE_CAMPOS})
            base["atualizado_em"] = d.get("atualizado_em")
        return base

    def perfil_definir(self, **campos) -> dict:
        """Atualiza SOMENTE os campos informados do perfil (upsert). Ignora chaves
        desconhecidas. Grava apenas quando o usuário/‌sistema realmente informa algo."""
        validos = {k: v for k, v in campos.items() if k in _PROFILE_CAMPOS and v is not None}
        if not validos:
            return self.perfil_obter()
        agora = _agora()

        def _op(conn):
            conn.execute("INSERT INTO user_profile(id, atualizado_em) VALUES(?, ?) "
                         "ON CONFLICT(id) DO NOTHING", (_PROFILE_ID, agora))
            sets = ", ".join(f"{k} = ?" for k in validos) + ", atualizado_em = ?"
            conn.execute(f"UPDATE user_profile SET {sets} WHERE id = ?",
                         (*validos.values(), agora, _PROFILE_ID))
        self._transacao(_op)
        return self.perfil_obter()

    def projeto_upsert(self, nome, status=None, tema=None, ultima_atividade=None) -> dict:
        """Cria/atualiza um projeto (só os campos informados). Idempotente por nome."""
        if not (nome or "").strip():
            return None
        nome = nome.strip()
        agora = _agora()

        def _op(conn):
            conn.execute("INSERT INTO projects(nome, atualizado_em) VALUES(?, ?) "
                         "ON CONFLICT(nome) DO NOTHING", (nome, agora))
            campos = {"status": status, "tema": tema, "ultima_atividade": ultima_atividade}
            validos = {k: v for k, v in campos.items() if v is not None}
            if validos:
                sets = ", ".join(f"{k} = ?" for k in validos) + ", atualizado_em = ?"
                conn.execute(f"UPDATE projects SET {sets} WHERE nome = ?",
                             (*validos.values(), agora, nome))
        self._transacao(_op)
        return self.projeto_obter(nome)

    def projeto_obter(self, nome) -> dict:
        row = self._consultar_um("SELECT * FROM projects WHERE nome = ?", ((nome or "").strip(),))
        return dict(row) if row else None

    def projetos_listar(self, limite: int = 100) -> list:
        rows = self._consultar(
            "SELECT * FROM projects ORDER BY atualizado_em DESC, rowid DESC LIMIT ?",
            (int(limite),))
        return [dict(r) for r in rows]

    def preferencia_definir(self, chave, valor) -> dict:
        """Registra uma preferência explícita. Só grava quando o usuário informa."""
        if not (chave or "").strip():
            return None
        chave = chave.strip()
        agora = _agora()
        self._transacao(lambda c: c.execute(
            "INSERT INTO preferences(chave, valor, atualizado_em) VALUES(?, ?, ?) "
            "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor, "
            "atualizado_em = excluded.atualizado_em",
            (chave, valor, agora)))
        return {"chave": chave, "valor": valor}

    def preferencia_obter(self, chave, padrao=None):
        row = self._consultar_um("SELECT valor FROM preferences WHERE chave = ?",
                                 ((chave or "").strip(),))
        return row["valor"] if row else padrao

    def preferencias_listar(self) -> dict:
        rows = self._consultar("SELECT chave, valor FROM preferences ORDER BY chave", ())
        return {r["chave"]: r["valor"] for r in rows}

    # -- capturas confirmadas (Product Slice 01) ---------------------------
    def captura_confirmar(self, ref_lembrete, itens_json, confirmado_em) -> bool:
        """Grava a proposta confirmada do lembrete. True se gravou; False se o lembrete já estava
        confirmado (a primeira confirmação vale, nada é sobrescrito nem duplicado)."""
        return self._transacao(lambda c: c.execute(
            "INSERT OR IGNORE INTO capturas_confirmadas(ref_lembrete, itens_json, confirmado_em) "
            "VALUES(?, ?, ?)", (ref_lembrete, itens_json, confirmado_em)).rowcount == 1)

    def capturas_ja_confirmadas(self, refs) -> set:
        """Quais destes lembretes já foram confirmados."""
        refs = [r for r in dict.fromkeys(refs or ()) if isinstance(r, str)]
        if not refs:
            return set()
        rows = self._consultar("SELECT ref_lembrete FROM capturas_confirmadas WHERE ref_lembrete "
                               "IN (%s)" % ",".join("?" * len(refs)), tuple(refs))
        return {r["ref_lembrete"] for r in rows}

    def listar_capturas_confirmadas(self, limite=200) -> list:
        """As confirmações mais recentes (até `limite`), da mais antiga para a mais nova."""
        rows = self._consultar(
            "SELECT ref_lembrete, itens_json, confirmado_em FROM (SELECT * FROM "
            "capturas_confirmadas ORDER BY confirmado_em DESC LIMIT ?) ORDER BY confirmado_em",
            (int(limite),))
        return [dict(r) for r in rows]

    # -- helpers de acesso ------------------------------------------------
    # -- propostas de memória (Sprint 4) ---------------------------------
    def proposta_inserir(self, id, correlation_id=None, source=None, kind=None,
                         content=None, mkb_ref=None, conflito=None, confidence=None,
                         status=None, substitui=None, created_at=None,
                         expires_at=None) -> dict:
        agora = _agora()
        def op(c):
            c.execute(
                """INSERT INTO memory_proposals
                     (id, correlation_id, source, kind, content, mkb_ref, conflito,
                      confidence, status, substitui, created_at, expires_at, atualizado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (id, correlation_id, source, kind, content, _dumps(mkb_ref) if mkb_ref else None,
                 conflito, confidence, status, substitui, created_at or agora, expires_at, agora))
            return self._buscar_proposta(c, id)
        return self._transacao(op)

    def proposta_obter(self, id) -> dict:
        row = self._consultar_um("SELECT * FROM memory_proposals WHERE id = ?", (id,))
        return _linha_proposta(row) if row else None

    def proposta_atualizar(self, id, status=None, content=None, conflito=None) -> dict:
        def op(c):
            atual = self._buscar_proposta(c, id)
            if atual is None:
                return None
            novo_status = status if status is not None else atual["status"]
            novo_content = content if content is not None else atual["content"]
            novo_conflito = conflito if conflito is not None else atual["conflito"]
            c.execute(
                "UPDATE memory_proposals SET status=?, content=?, conflito=?, atualizado_em=? "
                "WHERE id=?", (novo_status, novo_content, novo_conflito, _agora(), id))
            return self._buscar_proposta(c, id)
        return self._transacao(op)

    def propostas_listar(self, status=None, source=None, texto=None,
                         desde=None, ate=None, limite: int = 200) -> list:
        clausulas, params = [], []
        if status is not None:
            clausulas.append("status = ?"); params.append(status)
        if source is not None:
            clausulas.append("source = ?"); params.append(source)
        if texto:
            clausulas.append("LOWER(content) LIKE ?"); params.append(f"%{texto.lower()}%")
        if desde is not None:
            clausulas.append("created_at >= ?"); params.append(desde)
        if ate is not None:
            clausulas.append("created_at <= ?"); params.append(ate)
        onde = (" WHERE " + " AND ".join(clausulas)) if clausulas else ""
        rows = self._consultar(
            "SELECT * FROM memory_proposals" + onde +
            " ORDER BY created_at DESC, rowid DESC LIMIT ?", (*params, int(limite)))
        return [_linha_proposta(r) for r in rows]

    @staticmethod
    def _buscar_proposta(conn, id):
        row = conn.execute("SELECT * FROM memory_proposals WHERE id = ?", (id,)).fetchone()
        return _linha_proposta(row) if row else None

    # -- ingestão: fontes e chunks (Sprint 5) ----------------------------
    def fonte_inserir(self, id, hash=None, display_name=None, path=None, media_type=None,
                      size=None, status=None, parser=None, parser_version=None, ocr=None,
                      correlation_id=None, acl=None, error=None, ingested_at=None) -> dict:
        agora = _agora()
        def op(c):
            c.execute(
                """INSERT INTO ingested_source
                     (id, hash, display_name, path, media_type, size, status, parser,
                      parser_version, ocr, correlation_id, acl, error, created_at,
                      ingested_at, atualizado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (id, hash, display_name, path, media_type, size, status, parser,
                 parser_version, ocr, correlation_id, acl, error, agora, ingested_at, agora))
            return self._buscar_fonte(c, id)
        return self._transacao(op)

    def fonte_obter(self, id) -> dict:
        row = self._consultar_um("SELECT * FROM ingested_source WHERE id = ?", (id,))
        return dict(row) if row else None

    def fonte_por_hash(self, hash) -> dict:
        """Fonte ATIVA (não tombstone) com este hash — base da deduplicação por conteúdo."""
        row = self._consultar_um(
            "SELECT * FROM ingested_source WHERE hash = ? AND status != 'deleted' "
            "ORDER BY created_at LIMIT 1", (hash,))
        return dict(row) if row else None

    def fonte_atualizar(self, id, **campos) -> dict:
        permit = ("status", "error", "parser", "parser_version", "ocr", "ingested_at",
                  "media_type", "size")
        sets = {k: v for k, v in campos.items() if k in permit}
        def op(c):
            if self._buscar_fonte(c, id) is None:
                return None
            if sets:
                cols = ", ".join(f"{k}=?" for k in sets)
                c.execute(f"UPDATE ingested_source SET {cols}, atualizado_em=? WHERE id=?",
                          (*sets.values(), _agora(), id))
            return self._buscar_fonte(c, id)
        return self._transacao(op)

    def fontes_listar(self, status=None, media_type=None, limite: int = 500) -> list:
        cl, params = [], []
        if status is not None:
            cl.append("status = ?"); params.append(status)
        if media_type is not None:
            cl.append("media_type = ?"); params.append(media_type)
        onde = (" WHERE " + " AND ".join(cl)) if cl else ""
        rows = self._consultar(
            "SELECT * FROM ingested_source" + onde +
            " ORDER BY created_at DESC, rowid DESC LIMIT ?", (*params, int(limite)))
        return [dict(r) for r in rows]

    def chunk_inserir(self, id, source_id, ord=0, locator=None, texto=None,
                      hash_chunk=None) -> dict:
        def op(c):
            c.execute(
                """INSERT INTO source_chunk (id, source_id, ord, locator, texto, hash_chunk,
                       created_at) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (id, source_id, ord, _dumps(locator) if locator is not None else None,
                 texto, hash_chunk, _agora()))
            if self.fts_ok:
                c.execute("INSERT INTO source_fts (texto, chunk_id, source_id) VALUES (?, ?, ?)",
                          (texto or "", id, source_id))
            return id
        return self._transacao(op)

    def chunks_de(self, source_id) -> list:
        rows = self._consultar(
            "SELECT * FROM source_chunk WHERE source_id = ? ORDER BY ord", (source_id,))
        return [_linha_chunk(r) for r in rows]

    def buscar_conteudo(self, q, media_type=None, source_id=None, limite: int = 20) -> list:
        """Busca no conteúdo ingerido com CITAÇÃO (source + locator). Usa FTS5 se disponível;
        senão, LIKE. Devolve [{source_id, display_name, media_type, ord, locator, trecho}]."""
        if not q or not str(q).strip():
            return []
        if self.fts_ok:
            base = ("SELECT f.chunk_id AS cid, f.source_id AS sid FROM source_fts f "
                    "WHERE source_fts MATCH ?")
            params = [str(q)]
            rows = self._consultar(base + " LIMIT ?", (*params, int(limite) * 4))
            cids = [(r["cid"], r["sid"]) for r in rows]
            chunks = []
            for cid, sid in cids:
                cr = self._consultar_um("SELECT * FROM source_chunk WHERE id = ?", (cid,))
                if cr:
                    chunks.append(_linha_chunk(cr))
        else:
            like = f"%{str(q).lower()}%"
            rows = self._consultar(
                "SELECT * FROM source_chunk WHERE LOWER(texto) LIKE ? ORDER BY ord LIMIT ?",
                (like, int(limite) * 4))
            chunks = [_linha_chunk(r) for r in rows]
        # anexa a fonte p/ citação; aplica filtros; ignora fontes tombstone
        saida = []
        for ch in chunks:
            fonte = self.fonte_obter(ch["source_id"])
            if not fonte or fonte.get("status") == "deleted":
                continue
            if media_type and fonte.get("media_type") != media_type:
                continue
            if source_id and fonte.get("id") != source_id:
                continue
            saida.append({
                "source_id": fonte["id"], "display_name": fonte.get("display_name"),
                "media_type": fonte.get("media_type"), "ord": ch.get("ord"),
                "locator": ch.get("locator"), "trecho": (ch.get("texto") or "")[:240]})
            if len(saida) >= int(limite):
                break
        return saida

    def apagar_derivados(self, source_id) -> int:
        """Hard delete dos derivados (chunks + índice) de uma fonte. NÃO toca a fonte
        (tombstone à parte), MKB, memória aprovada nem auditoria."""
        def op(c):
            n = c.execute("SELECT COUNT(*) FROM source_chunk WHERE source_id = ?",
                          (source_id,)).fetchone()[0]
            c.execute("DELETE FROM source_chunk WHERE source_id = ?", (source_id,))
            if self.fts_ok:
                c.execute("DELETE FROM source_fts WHERE source_id = ?", (source_id,))
            return n
        return self._transacao(op)

    @staticmethod
    def _buscar_fonte(conn, id):
        row = conn.execute("SELECT * FROM ingested_source WHERE id = ?", (id,)).fetchone()
        return dict(row) if row else None

    # -- Sprint 6.2: Knowledge Graph (persistência de baixo nível) --------
    # Opera em PRIMITIVOS/dicts; o GraphStore (core/graph_store.py) traduz os dataclasses da
    # 6.1 — sem duplicar modelo. `created_at` de entidade/relação é WRITE-ONCE (vem do
    # contrato, p/ proveniência e rebuild determinístico); só `atualizado_em` usa _agora().
    def graph_entity_upsert(self, id, type, name, ref=None, ontology_version=None,
                            created_at=None) -> dict:
        def op(c):
            c.execute(
                """INSERT INTO graph_entity
                     (id, type, name, ref, ontology_version, created_at, atualizado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                     name=excluded.name,
                     ref=COALESCE(excluded.ref, graph_entity.ref),
                     ontology_version=excluded.ontology_version,
                     atualizado_em=excluded.atualizado_em""",
                (id, type, name, ref, ontology_version, created_at, _agora()))
            return self._graph_entity_row(c, id)          # created_at NUNCA no DO UPDATE → write-once
        return self._transacao(op)

    def graph_entity_obter(self, id) -> dict:
        row = self._consultar_um("SELECT * FROM graph_entity WHERE id = ?", (id,))
        return dict(row) if row else None

    def graph_relation_obter(self, id) -> dict:
        row = self._consultar_um("SELECT * FROM graph_relation WHERE id = ?", (id,))
        return dict(row) if row else None

    def graph_evidencias_de(self, relation_id) -> list:
        rows = self._consultar(
            "SELECT * FROM graph_evidence WHERE relation_id = ? ORDER BY id", (relation_id,))
        return [_linha_evidencia(r) for r in rows]

    def graph_relacoes(self, src=None, dst=None, relation_type=None, limite: int = 1000) -> list:
        cl, params = [], []
        if src is not None:
            cl.append("src = ?"); params.append(src)
        if dst is not None:
            cl.append("dst = ?"); params.append(dst)
        if relation_type is not None:
            cl.append("relation_type = ?"); params.append(relation_type)
        onde = (" WHERE " + " AND ".join(cl)) if cl else ""
        rows = self._consultar(
            "SELECT * FROM graph_relation" + onde +
            " ORDER BY created_at, rowid LIMIT ?", (*params, int(limite)))
        return [dict(r) for r in rows]

    def graph_relation_inserir(self, rel: dict, evidencias=()) -> dict:
        """INSERT de relação NOVA + evidências (atômico). Falha se o id já existe (PK) ou se
        src/dst não existem (FK RESTRICT) — o GraphStore trata."""
        def op(c):
            self._graph_insert_relation_row(c, rel)
            for ev in evidencias:
                self._graph_insert_evidence_row(c, rel["id"], ev)
            return self._graph_relation_row(c, rel["id"])
        return self._transacao(op)

    def graph_relation_aplicar(self, id, sets: dict, evidencias_novas=()) -> dict:
        """Atualiza campos PERMITIDOS de relação existente (NUNCA created_at) + adiciona
        evidências (INSERT OR IGNORE, aditivo). Atômico. None se a relação não existe."""
        permit = ("origin", "status", "confidence", "valid_from", "valid_until",
                  "supersedes", "correlation_id", "ontology_version")
        campos = {k: v for k, v in (sets or {}).items() if k in permit}
        def op(c):
            if self._graph_relation_row(c, id) is None:
                return None
            if campos:
                cols = ", ".join(f"{k}=?" for k in campos)
                c.execute(f"UPDATE graph_relation SET {cols}, atualizado_em=? WHERE id=?",
                          (*campos.values(), _agora(), id))
            for ev in evidencias_novas:
                self._graph_insert_evidence_row(c, id, ev)
            return self._graph_relation_row(c, id)
        return self._transacao(op)

    def graph_supersede(self, old_id, novo: dict, evidencias=()) -> dict:
        """ATÔMICO (transação única): valida a antiga; insere a nova (supersedes=old_id) +
        evidências; marca a antiga 'superseded'. Qualquer falha → rollback integral: nunca
        existe estado onde a antiga virou superseded sem a nova gravada."""
        def op(c):
            if self._graph_relation_row(c, old_id) is None:
                raise PersistenceError(f"relação a superseder inexistente: {old_id}")
            novo2 = dict(novo); novo2["supersedes"] = old_id
            self._graph_insert_relation_row(c, novo2)          # falha se id novo já existe
            for ev in evidencias:
                self._graph_insert_evidence_row(c, novo2["id"], ev)
            c.execute("UPDATE graph_relation SET status='superseded', atualizado_em=? WHERE id=?",
                      (_agora(), old_id))
            return {"antiga": self._graph_relation_row(c, old_id),
                    "nova": self._graph_relation_row(c, novo2["id"])}
        return self._transacao(op)

    def graph_relation_apagar(self, id) -> int:
        """Primitivo de baixo nível (Sprint 6.5): apaga UMA relação e, por CASCADE
        (graph_evidence.relation_id ON DELETE CASCADE), suas evidências. NÃO toca graph_entity
        nem source_chunk. A GUARDA de ownership é responsabilidade do GraphStore — este método
        é cru. Devolve quantas relações foram removidas (0 se inexistente)."""
        def op(c):
            n = c.execute("SELECT COUNT(*) FROM graph_relation WHERE id = ?",
                          (id,)).fetchone()[0]
            c.execute("DELETE FROM graph_relation WHERE id = ?", (id,))
            return n
        return self._transacao(op)

    @staticmethod
    def _graph_entity_row(conn, id):
        row = conn.execute("SELECT * FROM graph_entity WHERE id = ?", (id,)).fetchone()
        return dict(row) if row else None

    @staticmethod
    def _graph_relation_row(conn, id):
        row = conn.execute("SELECT * FROM graph_relation WHERE id = ?", (id,)).fetchone()
        return dict(row) if row else None

    @staticmethod
    def _graph_insert_relation_row(conn, rel: dict):
        conn.execute(
            """INSERT INTO graph_relation
                 (id, src, relation_type, dst, origin, status, confidence, valid_from,
                  valid_until, supersedes, correlation_id, ontology_version, created_at,
                  atualizado_em)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (rel["id"], rel["src"], rel["relation_type"], rel["dst"], rel["origin"],
             rel["status"], rel["confidence"], rel.get("valid_from"), rel.get("valid_until"),
             rel.get("supersedes"), rel.get("correlation_id"), rel.get("ontology_version"),
             rel.get("created_at"), _agora()))          # created_at verbatim (contrato)

    @staticmethod
    def _graph_insert_evidence_row(conn, relation_id, ev: dict):
        loc = ev.get("locator")
        conn.execute(
            """INSERT OR IGNORE INTO graph_evidence
                 (id, relation_id, kind, mkb_ref, proposal_id, source_id, chunk_id, locator,
                  decision_id, edge_id, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (ev["id"], relation_id, ev["kind"], ev.get("mkb_ref"), ev.get("proposal_id"),
             ev.get("source_id"), ev.get("chunk_id"),
             _dumps(loc) if loc is not None else None,
             ev.get("decision_id"), ev.get("edge_id"), ev.get("created_at") or _agora()))

    # -- Sprint 9: Tasks (estado autoritativo) ---------------------------
    def task_upsert(self, task: dict) -> dict:
        """Cria/atualiza uma Task pelo `task_id` (upsert). Estado autoritativo em coluna."""
        agora = _agora()
        campos = ("task_id", "dag_id", "capability", "state", "deps_json", "input_json",
                  "output_json", "effect_class", "idempotency_key", "effect_committed",
                  "attempts", "max_attempts", "deadline_ts", "budget_calls", "approval_id",
                  "correlation_id", "erro")
        vals = {k: task.get(k) for k in campos}
        # Coalesce das colunas NOT NULL (robusto a dicts mínimos).
        vals["state"] = vals.get("state") or "PENDING"
        vals["effect_committed"] = int(vals.get("effect_committed") or 0)
        vals["attempts"] = int(vals.get("attempts") or 0)
        vals["max_attempts"] = int(vals.get("max_attempts") or 1)

        def _op(conn):
            conn.execute(
                """INSERT INTO orchestration_tasks
                     (task_id, dag_id, capability, state, deps_json, input_json, output_json,
                      effect_class, idempotency_key, effect_committed, attempts, max_attempts,
                      deadline_ts, budget_calls, approval_id, correlation_id, erro,
                      criado_em, atualizado_em)
                   VALUES (:task_id,:dag_id,:capability,:state,:deps_json,:input_json,:output_json,
                      :effect_class,:idempotency_key,:effect_committed,:attempts,:max_attempts,
                      :deadline_ts,:budget_calls,:approval_id,:correlation_id,:erro,:ag,:ag)
                   ON CONFLICT(task_id) DO UPDATE SET
                      dag_id=excluded.dag_id, capability=excluded.capability, state=excluded.state,
                      deps_json=excluded.deps_json, input_json=excluded.input_json,
                      output_json=excluded.output_json, effect_class=excluded.effect_class,
                      idempotency_key=excluded.idempotency_key,
                      effect_committed=excluded.effect_committed, attempts=excluded.attempts,
                      max_attempts=excluded.max_attempts, deadline_ts=excluded.deadline_ts,
                      budget_calls=excluded.budget_calls, approval_id=excluded.approval_id,
                      correlation_id=excluded.correlation_id, erro=excluded.erro,
                      atualizado_em=excluded.atualizado_em""",
                dict(vals, ag=agora))
        self._transacao(_op)
        return self.task_get(vals["task_id"])

    def task_get(self, task_id) -> dict:
        row = self._consultar_um(
            "SELECT * FROM orchestration_tasks WHERE task_id = ?", (task_id,))
        return dict(row) if row else None

    def tasks_list(self, dag_id=None, state=None, limite: int = 500) -> list:
        sql = "SELECT * FROM orchestration_tasks"
        cond, params = [], []
        if dag_id is not None:
            cond.append("dag_id = ?"); params.append(dag_id)
        if state is not None:
            cond.append("state = ?"); params.append(state)
        if cond:
            sql += " WHERE " + " AND ".join(cond)
        sql += " ORDER BY criado_em ASC, rowid ASC LIMIT ?"; params.append(int(limite))
        return [dict(r) for r in self._consultar(sql, tuple(params))]

    # -- Sprint 9: Leases (single-writer por recurso + fencing atômico) --
    def lease_get(self, resource_id) -> dict:
        row = self._consultar_um(
            "SELECT * FROM orchestration_leases WHERE resource_id = ?", (resource_id,))
        return dict(row) if row else None

    def lease_acquire(self, resource_id, owner_task_id, expires_at, agora_ts) -> dict:
        """ACQUIRE atômico e single-writer. Concede o lease só se o recurso estiver livre,
        liberado ou EXPIRADO (expires_at <= agora). Emite uma NOVA geração (fencing_token =
        último + 1), monotônica e persistida. Devolve o lease concedido, ou None se o recurso
        estiver validamente possuído por outro owner."""
        def _op(conn):
            agora = _agora()
            row = conn.execute(
                "SELECT * FROM orchestration_leases WHERE resource_id = ?",
                (resource_id,)).fetchone()
            if row is not None:
                d = dict(row)
                ativo = d["state"] == "HELD" and d["expires_at"] is not None and d["expires_at"] > agora_ts
                if ativo and d["owner_task_id"] != owner_task_id:
                    return None                         # posse válida de outro → nega
                novo_token = int(d["fencing_token"]) + 1
                conn.execute(
                    """UPDATE orchestration_leases SET owner_task_id=?, fencing_token=?,
                         state='HELD', expires_at=?, atualizado_em=? WHERE resource_id=?""",
                    (owner_task_id, novo_token, expires_at, agora, resource_id))
            else:
                novo_token = 1
                conn.execute(
                    """INSERT INTO orchestration_leases
                         (resource_id, owner_task_id, fencing_token, state, expires_at,
                          criado_em, atualizado_em)
                       VALUES (?, ?, ?, 'HELD', ?, ?, ?)""",
                    (resource_id, owner_task_id, novo_token, expires_at, agora, agora))
            return {"resource_id": resource_id, "owner_task_id": owner_task_id,
                    "fencing_token": novo_token, "state": "HELD", "expires_at": expires_at}
        return self._transacao(_op)

    def lease_renew(self, resource_id, owner_task_id, fencing_token, expires_at, agora_ts) -> bool:
        """Renova a posse SE o solicitante ainda é o holder válido (owner + token + não expirado)."""
        def _op(conn):
            agora = _agora()
            row = conn.execute("SELECT * FROM orchestration_leases WHERE resource_id=?",
                               (resource_id,)).fetchone()
            if row is None:
                return False
            d = dict(row)
            if not (d["state"] == "HELD" and d["owner_task_id"] == owner_task_id
                    and int(d["fencing_token"]) == int(fencing_token)
                    and d["expires_at"] is not None and d["expires_at"] > agora_ts):
                return False
            conn.execute("UPDATE orchestration_leases SET expires_at=?, atualizado_em=? "
                         "WHERE resource_id=?", (expires_at, agora, resource_id))
            return True
        return bool(self._transacao(_op))

    def lease_release(self, resource_id, owner_task_id, fencing_token) -> bool:
        """Release AUDITADO: só o holder (owner+token) libera; token preservado (monotonicidade)."""
        def _op(conn):
            agora = _agora()
            row = conn.execute("SELECT * FROM orchestration_leases WHERE resource_id=?",
                               (resource_id,)).fetchone()
            if row is None:
                return False
            d = dict(row)
            if not (d["state"] == "HELD" and d["owner_task_id"] == owner_task_id
                    and int(d["fencing_token"]) == int(fencing_token)):
                return False
            conn.execute("UPDATE orchestration_leases SET state='RELEASED', owner_task_id=NULL, "
                         "atualizado_em=? WHERE resource_id=?", (agora, resource_id))
            return True
        return bool(self._transacao(_op))

    def lease_write_valido(self, resource_id, fencing_token, agora_ts) -> bool:
        """Write-fencing: a escrita só é aceita do holder ATUAL (HELD, não expirado, token
        igual ao vigente). Um holder cujo lease expirou ou foi superado (token menor) é
        REJEITADO — não consegue mais gravar."""
        row = self.lease_get(resource_id)
        if not row:
            return False
        return (row["state"] == "HELD" and row["expires_at"] is not None
                and row["expires_at"] > agora_ts and int(row["fencing_token"]) == int(fencing_token))

    def leases_expirar(self, agora_ts) -> list:
        """Marca como EXPIRED os leases HELD cujo TTL venceu (recuperação de holder órfão).
        Preserva o fencing_token (monotonicidade). Devolve os resource_ids expirados."""
        def _op(conn):
            agora = _agora()
            rows = conn.execute(
                "SELECT resource_id FROM orchestration_leases "
                "WHERE state='HELD' AND (expires_at IS NULL OR expires_at <= ?)",
                (agora_ts,)).fetchall()
            ids = [r["resource_id"] for r in rows]
            if ids:
                conn.execute(
                    "UPDATE orchestration_leases SET state='EXPIRED', owner_task_id=NULL, "
                    "atualizado_em=? WHERE state='HELD' AND (expires_at IS NULL OR expires_at <= ?)",
                    (agora, agora_ts))
            return ids
        return self._transacao(_op)

    # -- Sprint 1.3: ledger de custo do Brain Gateway --------------------
    def brain_ledger_reserve(self, entry: dict, decide):
        """Reserva ATÔMICA. Sob BEGIN IMMEDIATE (lock de escrita desde o início), lê o uso
        vigente e grava a reserva na MESMA transação: duas reservas concorrentes nunca veem o
        mesmo saldo. `decide(uso) -> motivo | None` é a Budget Policy (pura). Devolve o motivo
        da negação, ou None se a reserva foi gravada."""
        def _op(conn):
            def _uso(where, params):
                return int(conn.execute("SELECT %s FROM brain_cost_ledger WHERE %s"
                                        % (_BRAIN_USO, where), params).fetchone()[0])
            uso = {"task": _uso("task_id = ?", (entry["task_id"],)),
                   "day": _uso("day = ?", (entry["day"],)),
                   "month": _uso("month = ?", (entry["month"],)),
                   "provider_month": _uso("month = ? AND provider = ?",
                                          (entry["month"], entry["provider"]))}
            motivo = decide(uso)
            if motivo:
                return motivo
            agora = _agora()
            conn.execute(
                """INSERT INTO brain_cost_ledger
                     (reservation_id, request_id, task_id, provider, model, day, month,
                      estimated_micros, state, reason, criado_em, atualizado_em)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'reserved', 'reserved', ?, ?)""",
                (entry["reservation_id"], entry.get("request_id"), entry["task_id"],
                 entry["provider"], entry["model"], entry["day"], entry["month"],
                 int(entry["estimated_micros"]), agora, agora))
            return None
        return self._transacao_imediata(_op)

    def brain_ledger_settle(self, reservation_id, state, *, actual_micros=None,
                            input_tokens=None, output_tokens=None, reason=None) -> bool:
        """Fecha uma reserva ABERTA (reserved → completed | released | failed). Idempotente:
        uma reserva já fechada não muda (nunca conta duas vezes)."""
        def _op(conn):
            cur = conn.execute(
                """UPDATE brain_cost_ledger SET state=?, actual_micros=?, input_tokens=?,
                     output_tokens=?, reason=?, atualizado_em=?
                   WHERE reservation_id=? AND state='reserved'""",
                (state, actual_micros, input_tokens, output_tokens, reason or state, _agora(),
                 reservation_id))
            return cur.rowcount == 1
        return bool(self._transacao(_op))

    def brain_ledger_get(self, reservation_id) -> dict:
        row = self._consultar_um("SELECT * FROM brain_cost_ledger WHERE reservation_id = ?",
                                 (reservation_id,))
        return dict(row) if row else None

    def brain_ledger_resumo(self, day: str, month: str) -> dict:
        """Agregados do dia/mês (só números): uso, gasto concluído, reservado, contagens por
        estado e uso por provider no mês."""
        def _um(sql, params):
            return int(self._consultar_um(sql, params)[0])
        gasto = ("COALESCE(SUM(CASE state WHEN 'completed' THEN "
                 "COALESCE(actual_micros, estimated_micros) ELSE 0 END), 0)")
        reservado = "COALESCE(SUM(CASE state WHEN 'reserved' THEN estimated_micros ELSE 0 END), 0)"
        estados = {r["state"]: int(r["n"]) for r in self._consultar(
            "SELECT state, COUNT(*) AS n FROM brain_cost_ledger WHERE month = ? GROUP BY state",
            (month,))}
        por_provider = {r["provider"]: int(r["uso"]) for r in self._consultar(
            "SELECT provider, %s AS uso FROM brain_cost_ledger WHERE month = ? "
            "GROUP BY provider" % _BRAIN_USO, (month,))}
        return {
            "day_used": _um("SELECT %s FROM brain_cost_ledger WHERE day = ?" % _BRAIN_USO, (day,)),
            "day_spent": _um("SELECT %s FROM brain_cost_ledger WHERE day = ?" % gasto, (day,)),
            "month_used": _um("SELECT %s FROM brain_cost_ledger WHERE month = ?" % _BRAIN_USO,
                              (month,)),
            "month_spent": _um("SELECT %s FROM brain_cost_ledger WHERE month = ?" % gasto,
                               (month,)),
            "month_reserved": _um("SELECT %s FROM brain_cost_ledger WHERE month = ?" % reservado,
                                  (month,)),
            "states": estados, "by_provider": por_provider}

    def _transacao_imediata(self, op):
        """Como `_transacao`, mas abre com BEGIN IMMEDIATE: o lock de escrita é tomado ANTES
        das leituras (check-then-write atômico entre conexões/threads/processos)."""
        try:
            conn = self._conectar()
            try:
                conn.execute("BEGIN IMMEDIATE")
                try:
                    resultado = op(conn)
                except BaseException:
                    conn.rollback()
                    raise
                conn.commit()
                return resultado
            finally:
                conn.close()
        except sqlite3.Error as e:
            raise PersistenceError(f"falha de persistência: {e}") from e

    def _transacao(self, op):
        try:
            conn = self._conectar()
            try:
                with conn:                       # commit no sucesso / rollback na exceção
                    return op(conn)
            finally:
                conn.close()
        except sqlite3.Error as e:
            raise PersistenceError(f"falha de persistência: {e}") from e

    def _consultar(self, sql, params):
        try:
            conn = self._conectar()
            try:
                return conn.execute(sql, params).fetchall()
            finally:
                conn.close()
        except sqlite3.Error as e:
            raise PersistenceError(f"falha na consulta: {e}") from e

    def _consultar_um(self, sql, params):
        try:
            conn = self._conectar()
            try:
                return conn.execute(sql, params).fetchone()
            finally:
                conn.close()
        except sqlite3.Error as e:
            raise PersistenceError(f"falha na consulta: {e}") from e


def _json_ou(v):
    if v is None:
        return None
    try:
        return json.loads(v)
    except (ValueError, TypeError):
        return None


def _linha_execucao(row) -> dict:
    d = dict(row)
    d["metadados"] = _json_ou(d.pop("metadados_json", None)) or {}
    d["solicitacao"] = _json_ou(d.pop("solicitacao_json", None))
    d["resposta"] = _json_ou(d.pop("resposta_json", None))
    return d


def _linha_proposta(row) -> dict:
    d = dict(row)
    d["mkb_ref"] = _json_ou(d.get("mkb_ref"))
    return d


def _linha_chunk(row) -> dict:
    d = dict(row)
    d["locator"] = _json_ou(d.get("locator"))
    return d


def _linha_evidencia(row) -> dict:
    d = dict(row)
    d["locator"] = _json_ou(d.get("locator"))
    return d


def _linha_mensagem(row, apresentacao: bool = False) -> dict:
    # Sem blobs (9.1.1): a mensagem é só histórico textual. DEC-081: a proveniência é interna e
    # nunca entra na projeção pública da mensagem. M1D.5: as colunas de apresentação nunca saem
    # soltas; só com `apresentacao` elas viram o objeto público `apresentacao` (ou None).
    linha = dict(row)
    linha.pop("proveniencia", None)
    for coluna in _apresentacao.COLUNAS:
        linha.pop(coluna, None)
    if apresentacao:
        linha["apresentacao"] = _apresentacao.publica(row)
    return linha


def _normalizar_etapas(etapas) -> list:
    """Normaliza a lista de etapas de um plano: numera, garante os campos e a
    flag booleana `concluida`. Aceita as etapas geradas pelo StudySpecialist."""
    norm = []
    for i, e in enumerate(etapas or [], start=1):
        if not isinstance(e, dict):
            continue
        norm.append({
            "etapa": int(e.get("etapa", i) or i),
            "titulo": str(e.get("titulo", "") or ""),
            "foco": str(e.get("foco", "") or ""),
            "concluida": bool(e.get("concluida", False)),
        })
    return norm


def _linha_plano(row) -> dict:
    d = dict(row)
    d["etapas"] = _json_ou(d.pop("etapas_json", None)) or []
    d["total_etapas"] = len(d["etapas"])
    d["etapas_concluidas"] = sum(1 for e in d["etapas"] if e.get("concluida"))
    return d
