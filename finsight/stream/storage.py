"""SQLite persistence for ticks and anomalies (batched writes)."""

import sqlite3
from pathlib import Path

from finsight import config
from finsight.stream.anomaly import Anomaly
from finsight.stream.producer import Tick

SCHEMA = """
CREATE TABLE IF NOT EXISTS ticks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    ts REAL NOT NULL,
    price REAL NOT NULL,
    volume INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ticks_symbol_ts ON ticks(symbol, ts);
CREATE TABLE IF NOT EXISTS anomalies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    ts REAL NOT NULL,
    kind TEXT NOT NULL,
    value REAL NOT NULL,
    zscore REAL NOT NULL,
    price REAL NOT NULL,
    severity TEXT DEFAULT 'medium',
    explanation TEXT DEFAULT ''
);
"""


class TickStore:
    def __init__(self, db_path: Path | str = config.DB_PATH):
        # check_same_thread=False: the FastAPI server reads from worker
        # threads while the engine writes from the event loop. Writes happen
        # from a single task, so this is safe for our access pattern.
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        # WAL + NORMAL sync: standard settings for high-throughput streaming
        # writes — batches commit without a full fsync per transaction.
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)
        # migration for databases created before the severity column existed
        cols = {r[1] for r in self.conn.execute("PRAGMA table_info(anomalies)")}
        if "severity" not in cols:
            self.conn.execute("ALTER TABLE anomalies ADD COLUMN severity TEXT DEFAULT 'medium'")
            self.conn.commit()
        self._tick_buffer: list[Tick] = []

    def add_tick(self, tick: Tick, flush_every: int = 200):
        self._tick_buffer.append(tick)
        if len(self._tick_buffer) >= flush_every:
            self.flush()

    def flush(self):
        if not self._tick_buffer:
            return
        self.conn.executemany(
            "INSERT INTO ticks (symbol, ts, price, volume) VALUES (?, ?, ?, ?)",
            [(t.symbol, t.ts, t.price, t.volume) for t in self._tick_buffer],
        )
        self.conn.commit()
        self._tick_buffer.clear()

    def add_anomaly(self, a: Anomaly) -> int:
        cur = self.conn.execute(
            "INSERT INTO anomalies (symbol, ts, kind, value, zscore, price, severity, explanation)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (a.symbol, a.ts, a.kind, a.value, a.zscore, a.price, a.severity, a.explanation),
        )
        self.conn.commit()
        a.id = cur.lastrowid
        return a.id

    def set_explanation(self, anomaly_id: int, explanation: str):
        self.conn.execute(
            "UPDATE anomalies SET explanation = ? WHERE id = ?", (explanation, anomaly_id)
        )
        self.conn.commit()

    def recent_ticks(self, symbol: str, limit: int = 300) -> list[dict]:
        rows = self.conn.execute(
            "SELECT symbol, ts, price, volume FROM ticks WHERE symbol = ?"
            " ORDER BY ts DESC LIMIT ?",
            (symbol, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def recent_anomalies(self, limit: int = 50) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM anomalies ORDER BY ts DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]

    def anomaly(self, anomaly_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM anomalies WHERE id = ?", (anomaly_id,)
        ).fetchone()
        return dict(row) if row else None

    def close(self):
        self.flush()
        self.conn.close()
