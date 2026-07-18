"""SQLite persistence for documents and chunks."""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from finsight import config
from finsight.rag.chunking import Chunk

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    path TEXT,
    symbol TEXT,
    added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    text TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);
"""


class DocumentStore:
    def __init__(self, db_path: Path | str = config.DB_PATH):
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    def add_document(self, name: str, chunks: list[Chunk], path: str = "", symbol: str = "") -> int:
        cur = self.conn.cursor()
        existing = cur.execute("SELECT id FROM documents WHERE name = ?", (name,)).fetchone()
        if existing:
            doc_id = existing["id"]
            cur.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            cur.execute(
                "UPDATE documents SET path = ?, symbol = ?, added_at = ? WHERE id = ?",
                (path, symbol, datetime.now(timezone.utc).isoformat(), doc_id),
            )
        else:
            cur.execute(
                "INSERT INTO documents (name, path, symbol, added_at) VALUES (?, ?, ?, ?)",
                (name, path, symbol, datetime.now(timezone.utc).isoformat()),
            )
            doc_id = cur.lastrowid
        cur.executemany(
            "INSERT INTO chunks (doc_id, seq, text) VALUES (?, ?, ?)",
            [(doc_id, c.seq, c.text) for c in chunks],
        )
        self.conn.commit()
        return doc_id

    def all_chunks(self) -> list[dict]:
        rows = self.conn.execute(
            """SELECT chunks.id, chunks.doc_id, chunks.seq, chunks.text,
                      documents.name AS doc_name, documents.symbol AS symbol
               FROM chunks JOIN documents ON documents.id = chunks.doc_id
               ORDER BY chunks.doc_id, chunks.seq"""
        ).fetchall()
        return [dict(r) for r in rows]

    def documents(self) -> list[dict]:
        rows = self.conn.execute(
            """SELECT d.id, d.name, d.symbol, d.added_at, COUNT(c.id) AS chunk_count
               FROM documents d LEFT JOIN chunks c ON c.doc_id = d.id
               GROUP BY d.id ORDER BY d.id"""
        ).fetchall()
        return [dict(r) for r in rows]

    def chunks_for_document(self, name: str) -> list[dict]:
        rows = self.conn.execute(
            """SELECT chunks.id, chunks.doc_id, chunks.seq, chunks.text,
                      documents.name AS doc_name, documents.symbol AS symbol
               FROM chunks JOIN documents ON documents.id = chunks.doc_id
               WHERE documents.name = ? ORDER BY chunks.seq""",
            (name,),
        ).fetchall()
        return [dict(r) for r in rows]

    def close(self):
        self.conn.close()
