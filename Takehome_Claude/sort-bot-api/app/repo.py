"""All SQL lives here. Functions take a Database and return plain dicts."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone

from .db import Database

ACTIVE = ("queued", "running")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class NameTaken(Exception):
    pass


# ---- bots -----------------------------------------------------------------
def create_bot(db: Database, name: str, description: str, source: str) -> dict:
    bot_id, stamp = str(uuid.uuid4()), now()
    try:
        with db.connect() as conn:
            conn.execute(
                "INSERT INTO bots (id, name, description, source, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (bot_id, name, description, source, stamp, stamp),
            )
    except sqlite3.IntegrityError:
        raise NameTaken(name) from None
    return get_bot(db, bot_id)


def get_bot(db: Database, ref: str) -> dict | None:
    """Find a bot by id or, failing that, by its (unique) name."""
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM bots WHERE id = ? OR name = ? ORDER BY id = ? DESC", (ref, ref, ref)).fetchone()
    return dict(row) if row else None


BOT_SORT_COLUMNS = {"name": "name COLLATE NOCASE", "created_at": "created_at", "updated_at": "updated_at", "version": "version"}


def list_bots(db: Database, limit: int, offset: int, sort: str = "created_at", order: str = "asc") -> tuple[list[dict], int]:
    # Column and direction come from fixed lookups, never from the request text, so this is not injectable.
    order_by = f"{BOT_SORT_COLUMNS[sort]} {'DESC' if order == 'desc' else 'ASC'}, name"
    with db.connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM bots").fetchone()[0]
        rows = conn.execute(f"SELECT * FROM bots ORDER BY {order_by} LIMIT ? OFFSET ?", (limit, offset))
        return [dict(row) for row in rows], total


def update_bot(db: Database, bot_id: str, changes: dict) -> dict | None:
    """Apply a partial update. The version goes up only when the source really changes."""
    current = get_bot(db, bot_id)
    if current is None:
        return None
    merged = {**current, **changes}
    version = current["version"] + (merged["source"] != current["source"])
    try:
        with db.connect() as conn:
            conn.execute(
                "UPDATE bots SET name = ?, description = ?, source = ?, version = ?, updated_at = ? WHERE id = ?",
                (merged["name"], merged["description"], merged["source"], version, now(), bot_id),
            )
    except sqlite3.IntegrityError:
        raise NameTaken(merged["name"]) from None
    return get_bot(db, bot_id)


def delete_bot(db: Database, bot_id: str) -> bool:
    """Deletes the bot and, through ON DELETE CASCADE, its runs and their results."""
    with db.connect() as conn:
        return conn.execute("DELETE FROM bots WHERE id = ?", (bot_id,)).rowcount == 1


def has_active_run(db: Database, bot_id: str) -> bool:
    with db.connect() as conn:
        row = conn.execute("SELECT 1 FROM runs WHERE bot_id = ? AND status IN (?, ?)", (bot_id, *ACTIVE)).fetchone()
    return row is not None


# ---- runs -----------------------------------------------------------------
_RUN_WITH_SUMMARY = """
SELECT runs.*,
       COUNT(r.case_id)                                         AS done,
       COALESCE(SUM(r.status = 'passed'), 0)                    AS passed,
       COALESCE(SUM(r.status = 'wrong_output'), 0)              AS wrong_output,
       COALESCE(SUM(r.status = 'timeout'), 0)                   AS timeout,
       COALESCE(SUM(r.status = 'crashed'), 0)                   AS crashed,
       COALESCE(SUM(r.status = 'memory_exceeded'), 0)           AS memory_exceeded,
       COALESCE(SUM(r.time_ms), 0)                              AS total_time_ms
FROM runs LEFT JOIN case_results r ON r.run_id = runs.id
"""


def _run(row: sqlite3.Row) -> dict:
    """Shape a joined row into the API's Run. The summary is computed, never stored."""
    run = dict(row)
    run["case_ids"] = json.loads(run["case_ids"])
    run["progress"] = {"done": run.pop("done"), "total": len(run["case_ids"])}
    keys = ("passed", "wrong_output", "timeout", "crashed", "memory_exceeded", "total_time_ms")
    run["summary"] = {key: run.pop(key) for key in keys}
    run["summary"]["total_time_ms"] = round(run["summary"]["total_time_ms"], 4)
    return run


def create_run(db: Database, bot: dict, profile: str | None, case_ids: list[str], repeats: int, timeout_ms: int) -> dict:
    run_id = str(uuid.uuid4())
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO runs (id, bot_id, bot_version, profile, case_ids, repeats, timeout_ms, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?)",
            (run_id, bot["id"], bot["version"], profile, json.dumps(case_ids), repeats, timeout_ms, now()),
        )
    return get_run(db, run_id)


def get_run(db: Database, run_id: str) -> dict | None:
    with db.connect() as conn:
        row = conn.execute(_RUN_WITH_SUMMARY + "WHERE runs.id = ? GROUP BY runs.id", (run_id,)).fetchone()
    return _run(row) if row else None


def list_runs(db: Database, bot_id: str | None, status: str | None, limit: int, offset: int) -> tuple[list[dict], int]:
    where = "WHERE (:bot_id IS NULL OR runs.bot_id = :bot_id) AND (:status IS NULL OR runs.status = :status) "
    params = {"bot_id": bot_id, "status": status, "limit": limit, "offset": offset}
    with db.connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM runs " + where, params).fetchone()[0]
        rows = conn.execute(
            _RUN_WITH_SUMMARY + where + "GROUP BY runs.id ORDER BY runs.created_at DESC LIMIT :limit OFFSET :offset",
            params,
        ).fetchall()
    return [_run(row) for row in rows], total


def set_run_status(db: Database, run_id: str, status: str, *, only_if: tuple[str, ...], error: str | None = None) -> bool:
    """Move a run to `status`, but only from one of the `only_if` states.

    The guard makes transitions atomic: if a cancel and the worker race, exactly
    one UPDATE matches. Returns whether this call made the change.
    """
    column = {"running": "started_at"}.get(status, "finished_at")
    marks = ", ".join("?" * len(only_if))
    with db.connect() as conn:
        cursor = conn.execute(
            f"UPDATE runs SET status = ?, error = ?, {column} = ? WHERE id = ? AND status IN ({marks})",
            (status, error, now(), run_id, *only_if),
        )
        return cursor.rowcount == 1


def fail_interrupted_runs(db: Database) -> int:
    """On startup: runs that were in flight when the server stopped can never finish."""
    with db.connect() as conn:
        cursor = conn.execute(
            "UPDATE runs SET status = 'failed', error = 'server restarted before the run finished', finished_at = ?"
            " WHERE status IN (?, ?)",
            (now(), *ACTIVE),
        )
        return cursor.rowcount


# ---- case results ---------------------------------------------------------
def add_result(db: Database, run_id: str, case_id: str, status: str, time_ms: float | None, times_ms: list[float], error: str | None) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO case_results (run_id, case_id, status, time_ms, times_ms, error) VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, case_id, status, time_ms, json.dumps(times_ms), error),
        )


def list_results(db: Database, run_id: str, status: str | None = None) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT case_id, status, time_ms, times_ms, error FROM case_results"
            " WHERE run_id = ? AND (? IS NULL OR status = ?) ORDER BY rowid",
            (run_id, status, status),
        ).fetchall()
    return [{**dict(row), "times_ms": json.loads(row["times_ms"])} for row in rows]


# ---- leaderboard ----------------------------------------------------------
def leaderboard(db: Database, profile: str) -> list[dict]:
    """Each bot's most recent completed run of `profile` for its *current* version.

    Ranked by cases passed, then by total time. Runs of an older version of the
    bot are ignored, so editing a bot takes it off the board until it is re-run.
    """
    with db.connect() as conn:
        rows = conn.execute(
            """
            SELECT bots.id AS bot_id, bots.name AS bot_name, bots.version AS bot_version, runs.id AS run_id,
                   COALESCE(SUM(r.status = 'passed'), 0) AS passed,
                   COUNT(r.case_id)                      AS total,
                   ROUND(COALESCE(SUM(r.time_ms), 0), 4) AS total_time_ms
            FROM bots
            JOIN runs ON runs.id = (
                SELECT id FROM runs
                WHERE bot_id = bots.id AND bot_version = bots.version AND profile = ? AND status = 'completed'
                ORDER BY finished_at DESC LIMIT 1
            )
            LEFT JOIN case_results r ON r.run_id = runs.id
            GROUP BY bots.id
            ORDER BY passed DESC, total_time_ms ASC, bots.name
            """,
            (profile,),
        ).fetchall()
    return [{"rank": rank, **dict(row)} for rank, row in enumerate(rows, start=1)]
