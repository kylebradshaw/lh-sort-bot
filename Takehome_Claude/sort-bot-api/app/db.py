"""SQLite access: the schema and a tiny connection helper.

Three tables. `bots` is what users manage. A `run` is one evaluation of one bot
version, and owns one `case_results` row per test case. Test cases themselves
are not in the database: they are read-only files loaded at startup (cases.py).
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS bots (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    source      TEXT NOT NULL,               -- Python defining sort(arr)
    version     INTEGER NOT NULL DEFAULT 1,  -- +1 every time source changes
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    id          TEXT PRIMARY KEY,
    bot_id      TEXT NOT NULL REFERENCES bots(id) ON DELETE CASCADE,
    bot_version INTEGER NOT NULL,            -- the version that was evaluated
    profile     TEXT,                        -- quick | standard | full, NULL for hand-picked cases
    case_ids    TEXT NOT NULL,               -- JSON array, fixed when the run is created
    repeats     INTEGER NOT NULL,
    timeout_ms  INTEGER NOT NULL,
    status      TEXT NOT NULL,               -- queued | running | completed | failed | cancelled
    error       TEXT,                        -- only for status = failed (our fault, not the bot's)
    created_at  TEXT NOT NULL,
    started_at  TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS runs_by_bot ON runs(bot_id, created_at);

CREATE TABLE IF NOT EXISTS case_results (
    run_id   TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    case_id  TEXT NOT NULL,                  -- e.g. small-07
    status   TEXT NOT NULL,                  -- passed | wrong_output | timeout | crashed | memory_exceeded
    time_ms  REAL,                           -- median of times_ms, NULL unless passed
    times_ms TEXT NOT NULL DEFAULT '[]',     -- JSON array, one entry per timed repeat
    error    TEXT,                           -- why it did not pass
    PRIMARY KEY (run_id, case_id)
);
"""


class Database:
    """Opens a short-lived connection per unit of work.

    That keeps it safe to use from request threads and the evaluation worker
    without sharing a connection between threads.
    """

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")  # readers don't block the writer
            conn.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")  # off by default in SQLite
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()
