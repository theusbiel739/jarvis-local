#!/usr/bin/env python3
"""Verifica a migração v6→v7 do banco do Jarvis SOBRE UMA CÓPIA — nunca o original (Sprint 6.2).

A migração é ADITIVA: abrir o banco com o `PersistenceStore` atual cria as tabelas do
Knowledge Graph (`graph_entity`, `graph_relation`, `graph_evidence`) + índices via
CREATE TABLE/INDEX IF NOT EXISTS e eleva o schema para 7, SEM apagar/renomear/reescrever
nada. As tabelas das Sprints 4/5, o FTS5 e a MKB (externa ao SQLite) permanecem intactos.

Uso (no Mac; faça o backup ANTES e rode sobre a CÓPIA):

    DB="$HOME/Library/Application Support/Jarvis/jarvis_operational.db"
    cp "$DB" "$DB.v6.bak"                 # backup seguro do original
    cp "$DB" /tmp/jarvis_copia.db          # cópia de trabalho
    .venv-build39/bin/python scripts/migracao_v7_check.py /tmp/jarvis_copia.db

Prova: (1) o banco v6 abre; (2) `graph_entity/graph_relation/graph_evidence` criadas;
(3) schema vira 7; (4) tabelas antigas (conversas/perfil/projetos/preferências/planos/
`memory_proposals`) preservadas; (5) tabelas da Sprint 5 (`ingested_source`/`source_chunk`)
intactas; (6) nenhuma tabela de MKB no SQLite; (7) FTS5 (`source_fts`) reportado;
(8) reinicialização idempotente. NUNCA toca no original nem na MKB (02_MKB)."""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.persistence import PersistenceStore, SCHEMA_VERSION   # noqa: E402


def _tabelas(conn):
    return {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}


def _contagens(conn, tabelas):
    out = {}
    for t in tabelas:
        try:
            out[t] = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        except sqlite3.Error:
            pass
    return out


def main(caminho: str) -> int:
    if not caminho or not os.path.exists(caminho):
        print(f"ERRO: cópia inexistente: {caminho!r} — faça o backup e passe a CÓPIA.")
        return 2

    conn = sqlite3.connect(caminho)
    antes_tabs = _tabelas(conn)
    antes = _contagens(conn, antes_tabs)
    row = conn.execute("SELECT versao FROM schema_info").fetchone() \
        if "schema_info" in antes_tabs else None
    conn.close()
    print(f"versão antes: {row[0] if row else '(sem schema_info)'}")
    print(f"tabelas antes: {sorted(antes_tabs)}")

    # (1)(2)(3) abrir com o store atual aplica a migração aditiva
    store = PersistenceStore(caminho).inicializar()
    h = store.health()
    fts_ok = getattr(store, "fts_ok", None)
    store.inicializar()   # (8) idempotente

    conn = sqlite3.connect(caminho)
    depois_tabs = _tabelas(conn)
    depois = _contagens(conn, depois_tabs)
    versao_depois = conn.execute("SELECT versao FROM schema_info").fetchone()[0]
    conn.close()

    ok = True

    def check(nome, cond):
        nonlocal ok
        ok = ok and bool(cond)
        print(("OK   " if cond else "FALHA ") + nome)

    check(f"(1) banco abre e reporta schema ({h.get('schema_versao')})",
          h.get("schema_versao") is not None)
    for t in ("graph_entity", "graph_relation", "graph_evidence"):
        check(f"(2) {t} criada", t in depois_tabs)
    check(f"(3) schema == 7 (SCHEMA_VERSION={SCHEMA_VERSION})",
          h.get("schema_versao") == SCHEMA_VERSION == 7)
    for t in ("conversations", "messages", "user_profile", "projects",
              "preferences", "study_plans", "memory_proposals"):
        if t in antes:
            check(f"(4) {t} preservada ({antes[t]}→{depois.get(t)})",
                  depois.get(t, -1) >= antes[t])
    for t in ("ingested_source", "source_chunk"):
        if t in antes:
            check(f"(5) {t} (Sprint 5) intacta ({antes[t]}→{depois.get(t)})",
                  depois.get(t, -1) >= antes[t])
    check("(6) nenhuma tabela de MKB no SQLite",
          not any("mkb" in t.lower() for t in depois_tabs))
    # (7) FTS5 é reportado, NÃO é gate: o bundle real pode cair no fallback LIKE.
    print(f"(7) FTS5 no SQLite deste ambiente: "
          f"{'disponível' if fts_ok else 'AUSENTE → fallback LIKE'} "
          f"(source_fts {'presente' if 'source_fts' in depois_tabs else 'ausente'})")
    check(f"(8) reinicialização idempotente (versao estável em {versao_depois})",
          versao_depois == SCHEMA_VERSION)

    print("RESULTADO:", "OK" if ok else "FALHOU")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
