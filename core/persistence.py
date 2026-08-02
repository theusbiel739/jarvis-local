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

SCHEMA_VERSION = 1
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
)


class PersistenceStore:
    """Abstração de persistência operacional. Conexões curtas por operação
    (thread-safe para o Runtime multithread); transações e `foreign_keys` ON.

    O status de aprovação é 'pendente' | 'aprovada' | 'recusada'."""

    def __init__(self, caminho: str = None, timeout: float = _TIMEOUT_PADRAO) -> None:
        self.caminho = caminho or caminho_padrao()
        self._timeout = timeout
        self._fechado = False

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
                    if conn.execute("SELECT COUNT(*) FROM schema_info").fetchone()[0] == 0:
                        conn.execute("INSERT INTO schema_info(versao) VALUES (?)", (SCHEMA_VERSION,))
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

    def listar_eventos(self, request_id=None, limite: int = 200) -> list:
        if request_id is None:
            rows = self._consultar(
                "SELECT * FROM operational_events ORDER BY id DESC LIMIT ?", (int(limite),))
        else:
            rows = self._consultar(
                "SELECT * FROM operational_events WHERE request_id = ? ORDER BY id ASC LIMIT ?",
                (request_id, int(limite)))
        return [dict(r) for r in rows]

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

    def buscar_aprovacao_pendente(self) -> dict:
        """Aprovação pendente MAIS RECENTE (regra determinística). None se não houver."""
        row = self._consultar_um(
            "SELECT * FROM approvals WHERE status = 'pendente' "
            "ORDER BY atualizado_em DESC, rowid DESC LIMIT 1", ())
        return dict(row) if row else None

    def listar_aprovacoes(self, limite: int = 50) -> list:
        rows = self._consultar(
            "SELECT * FROM approvals ORDER BY atualizado_em DESC LIMIT ?", (int(limite),))
        return [dict(r) for r in rows]

    # -- gravação atômica de um processamento (execução + eventos + aprovação) --
    def registrar_processamento(self, request_id, solicitacao, resposta, origem, texto,
                                metadados, eventos, aprovacao=None) -> None:
        """Grava tudo de UM request em uma única transação (all-or-nothing)."""
        def _op(conn):
            self._upsert_execucao(conn, request_id, solicitacao.get("id"), origem, texto,
                                  metadados, (resposta or {}).get("status"), solicitacao, resposta)
            for ev in eventos or []:
                self._insert_evento(conn, request_id, ev.get("solicitacao_id"),
                                    ev.get("modulo"), ev.get("evento"), ev.get("detalhe"))
            if aprovacao and aprovacao.get("acao") == "pendente":
                self._upsert_aprovacao_pendente(conn, aprovacao["solicitacao_id"],
                                                request_id, aprovacao["solicitacao"],
                                                aprovacao.get("motivos"))
            elif aprovacao and aprovacao.get("acao") == "resolver":
                self._resolver(conn, aprovacao["solicitacao_id"], aprovacao["decisao"])
        self._transacao(_op)

    # -- helpers de acesso ------------------------------------------------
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
