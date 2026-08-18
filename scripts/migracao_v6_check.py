#!/usr/bin/env python3
"""Verifica a migração v5→v6 do banco do Jarvis SOBRE UMA CÓPIA — nunca o original (Sprint 5).

A migração é ADITIVA: abrir o banco com o `PersistenceStore` atual cria as tabelas de
ingestão (`ingested_source`, `source_chunk`) via CREATE TABLE IF NOT EXISTS, a virtual
table FTS5 `source_fts` (CREATE VIRTUAL TABLE IF NOT EXISTS, com fallback se o SQLite do
bundle não tiver FTS5) e eleva o schema para 6, SEM apagar nada.

Uso (no Mac; faça o backup ANTES e rode sobre a CÓPIA):

    DB="$HOME/Library/Application Support/Jarvis/jarvis_operational.db"
    cp "$DB" "$DB.v5.bak"                 # backup seguro do original
    cp "$DB" /tmp/jarvis_copia.db          # cópia de trabalho
    .venv-build39/bin/python scripts/migracao_v6_check.py /tmp/jarvis_copia.db

Prova: (1) o banco abre; (2) `ingested_source`/`source_chunk` são criadas; (3) schema
vira 6; (4) conversas/mensagens/perfil/projetos/preferências/planos/memory_proposals
permanecem; (5) reinicializar é idempotente; (6) nenhuma tabela de MKB entra no SQLite;
(7) o estado do FTS5 (disponível ou fallback LIKE) é reportado — NÃO falha se ausente.
NUNCA toca no original nem na MKB (02_MKB)."""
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
    store.inicializar()   # (5) idempotente

    conn = sqlite3.connect(caminho)
    depois_tabs = _tabelas(conn)
    depois = _contagens(conn, depois_tabs)
    conn.close()

    ok = True

    def check(nome, cond):
        nonlocal ok
        ok = ok and bool(cond)
        print(("OK   " if cond else "FALHA ") + nome)

    check(f"(1) banco abre e reporta schema ({h.get('schema_versao')})",
          h.get("schema_versao") is not None)
    check("(2) ingested_source criada", "ingested_source" in depois_tabs)
    check("(2) source_chunk criada", "source_chunk" in depois_tabs)
    check(f"(3) schema == 6 (SCHEMA_VERSION={SCHEMA_VERSION})",
          h.get("schema_versao") == SCHEMA_VERSION == 6)
    for t in ("conversations", "messages", "user_profile", "projects",
              "preferences", "study_plans", "memory_proposals"):
        if t in antes:
            check(f"(4) {t} preservada ({antes[t]}→{depois.get(t)})",
                  depois.get(t, -1) >= antes[t])
    check("(6) nenhuma tabela de MKB no SQLite",
          not any("mkb" in t.lower() for t in depois_tabs))
    # (7) FTS5 é reportado, NÃO é gate: o bundle real pode cair no fallback LIKE.
    print(f"(7) FTS5 no SQLite deste ambiente: "
          f"{'disponível' if fts_ok else 'AUSENTE → fallback LIKE'} "
          f"(source_fts {'presente' if 'source_fts' in depois_tabs else 'ausente'})")

    print("RESULTADO:", "OK" if ok else "FALHOU")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
