"""SQLite persistence. One file, standard library only.

Design notes
- A single connection guarded by a lock. Writes are tiny and rare compared with
  the seconds a benchmark takes, so contention is a non-issue at this scale.
- `bot_revisions` is append-only. A run points at (bot_id, revision), so a
  result can always be traced to the exact code that produced it.
"""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS bots (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    author      TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    algorithm   TEXT,                      -- set when created from the reference library
    revision    INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bot_revisions (
    bot_id      TEXT NOT NULL REFERENCES bots(id) ON DELETE CASCADE,
    revision    INTEGER NOT NULL,
    source      TEXT NOT NULL,
    sha256      TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    PRIMARY KEY (bot_id, revision)
);
CREATE TABLE IF NOT EXISTS runs (
    id           TEXT PRIMARY KEY,
    bot_id       TEXT NOT NULL REFERENCES bots(id) ON DELETE CASCADE,
    bot_revision INTEGER NOT NULL,
    status       TEXT NOT NULL,            -- queued | running | completed | cancelled | failed
    case_ids     TEXT NOT NULL,            -- JSON array, in execution order
    options      TEXT NOT NULL,            -- JSON: timeout_s, repetitions
    error        TEXT,
    created_at   TEXT NOT NULL,
    started_at   TEXT,
    finished_at  TEXT
);
CREATE INDEX IF NOT EXISTS runs_by_bot ON runs(bot_id, created_at);
CREATE TABLE IF NOT EXISTS results (
    run_id      TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    case_id     TEXT NOT NULL,
    status      TEXT NOT NULL,             -- passed | wrong_output | timeout | error | crashed
    best_ns     INTEGER,
    median_ns   INTEGER,
    repetitions INTEGER NOT NULL DEFAULT 0,
    wall_ms     INTEGER,
    peak_kb     INTEGER,
    detail      TEXT,
    PRIMARY KEY (run_id, case_id)
);
CREATE INDEX IF NOT EXISTS results_by_case ON results(case_id);
CREATE TABLE IF NOT EXISTS custom_cases (
    id   TEXT PRIMARY KEY,
    meta TEXT NOT NULL                     -- JSON metadata; the array itself is a file
);
"""


class Database:
    def __init__(self, path: Path | str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.executescript(SCHEMA)

    def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self._lock:
            return self._conn.execute(sql, tuple(params)).rowcount

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        with self._lock:
            return [dict(row) for row in self._conn.execute(sql, tuple(params)).fetchall()]

    def one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def transaction(self):
        return _Transaction(self)

    def close(self) -> None:
        with self._lock:
            self._conn.close()


class _Transaction:
    def __init__(self, db: Database):
        self.db = db

    def __enter__(self) -> Database:
        self.db._lock.acquire()
        self.db._conn.execute("BEGIN IMMEDIATE")
        return self.db

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            self.db._conn.execute("ROLLBACK" if exc_type else "COMMIT")
        finally:
            self.db._lock.release()
