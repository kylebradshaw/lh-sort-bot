"""Queries. Routers and the evaluator talk to SQLite only through this module."""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from datetime import datetime, timezone

from .db import Database
from .errors import ApiError

ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no look-alikes


def new_id(prefix: str) -> str:
    return f"{prefix}_" + "".join(secrets.choice(ALPHABET) for _ in range(8))


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sha(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


BOT_SELECT = """
SELECT b.*, r.source, r.sha256 AS source_sha256
FROM bots b JOIN bot_revisions r ON r.bot_id = b.id AND r.revision = b.revision
"""


# ---- bots -----------------------------------------------------------------
def create_bot(db: Database, *, name: str, author: str, description: str, source: str, algorithm: str | None) -> dict:
    bot_id, ts = new_id("bot"), now()
    try:
        with db.transaction():
            db.execute(
                "INSERT INTO bots (id, name, author, description, algorithm, revision, created_at, updated_at) VALUES (?,?,?,?,?,1,?,?)",
                (bot_id, name, author, description, algorithm, ts, ts),
            )
            db.execute("INSERT INTO bot_revisions VALUES (?,?,?,?,?)", (bot_id, 1, source, sha(source), ts))
    except sqlite3.IntegrityError:
        raise ApiError(409, f"A bot named {name!r} already exists.") from None
    return get_bot(db, bot_id)


def get_bot(db: Database, bot_id: str) -> dict | None:
    return db.one(BOT_SELECT + " WHERE b.id = ?", (bot_id,))


def list_bots(db: Database, *, author: str | None, limit: int, offset: int) -> list[dict]:
    where, params = ("WHERE b.author = ?", [author]) if author else ("", [])
    return db.query(BOT_SELECT + f" {where} ORDER BY b.created_at, b.id LIMIT ? OFFSET ?", (*params, limit, offset))


def update_bot(db: Database, bot: dict, changes: dict) -> dict:
    ts = now()
    source = changes.pop("source", None)
    try:
        with db.transaction():
            if source is not None and sha(source) != bot["source_sha256"]:
                revision = bot["revision"] + 1
                db.execute("INSERT INTO bot_revisions VALUES (?,?,?,?,?)", (bot["id"], revision, source, sha(source), ts))
                # Hand-edited code is no longer the reference implementation.
                changes.update(revision=revision, algorithm=None)
            if changes:
                sets = ", ".join(f"{column} = ?" for column in changes)
                db.execute(f"UPDATE bots SET {sets}, updated_at = ? WHERE id = ?", (*changes.values(), ts, bot["id"]))
    except sqlite3.IntegrityError:
        raise ApiError(409, f"A bot named {changes.get('name')!r} already exists.") from None
    return get_bot(db, bot["id"])


def delete_bot(db: Database, bot_id: str) -> None:
    db.execute("DELETE FROM bots WHERE id = ?", (bot_id,))


def revision_source(db: Database, bot_id: str, revision: int) -> str:
    return db.one("SELECT source FROM bot_revisions WHERE bot_id = ? AND revision = ?", (bot_id, revision))["source"]


# ---- runs -----------------------------------------------------------------
def create_run(db: Database, *, bot: dict, case_ids: list[str], options: dict) -> dict:
    run_id = new_id("run")
    db.execute(
        "INSERT INTO runs (id, bot_id, bot_revision, status, case_ids, options, created_at) VALUES (?,?,?,?,?,?,?)",
        (run_id, bot["id"], bot["revision"], "queued", json.dumps(case_ids), json.dumps(options), now()),
    )
    return get_run(db, run_id)


def _shape_run(db: Database, row: dict, with_results: bool) -> dict:
    case_ids = json.loads(row.pop("case_ids"))
    options = json.loads(row.pop("options"))
    results = db.query("SELECT * FROM results WHERE run_id = ?", (row["id"],))
    order = {cid: i for i, cid in enumerate(case_ids)}
    results.sort(key=lambda r: order.get(r["case_id"], 0))
    passed = [r for r in results if r["status"] == "passed"]
    row.update(
        case_ids=case_ids,
        timeout_s=options["timeout_s"],
        repetitions=options["repetitions"],
        summary={
            "total": len(case_ids),
            "done": len(results),
            "passed": len(passed),
            "failed": len(results) - len(passed),
            "total_best_ns": sum(r["best_ns"] or 0 for r in passed),
        },
    )
    if with_results:
        row["results"] = results
    return row


def get_run(db: Database, run_id: str, with_results: bool = True) -> dict | None:
    row = db.one("SELECT * FROM runs WHERE id = ?", (run_id,))
    return _shape_run(db, row, with_results) if row else None


def list_runs(db: Database, *, bot_id: str | None, status: str | None, limit: int, offset: int) -> list[dict]:
    clauses, params = [], []
    if bot_id:
        clauses.append("bot_id = ?")
        params.append(bot_id)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = db.query(f"SELECT * FROM runs {where} ORDER BY created_at DESC, id LIMIT ? OFFSET ?", (*params, limit, offset))
    return [_shape_run(db, row, with_results=False) for row in rows]


def set_run_status(db: Database, run_id: str, status: str, *, only_if: tuple[str, ...] | None = None, error: str | None = None) -> bool:
    stamp = {"running": "started_at"}.get(status, "finished_at")
    guard = f" AND status IN ({','.join('?' * len(only_if))})" if only_if else ""
    changed = db.execute(
        f"UPDATE runs SET status = ?, error = ?, {stamp} = ? WHERE id = ?{guard}",
        (status, error, now(), run_id, *(only_if or ())),
    )
    return changed > 0


def add_result(db: Database, run_id: str, case_id: str, result: dict) -> None:
    db.execute(
        "INSERT OR REPLACE INTO results (run_id, case_id, status, best_ns, median_ns, repetitions, wall_ms, peak_kb, detail) VALUES (?,?,?,?,?,?,?,?,?)",
        (run_id, case_id, result["status"], result.get("best_ns"), result.get("median_ns"), result.get("repetitions", 0),
         result.get("wall_ms"), result.get("peak_kb"), result.get("detail")),
    )  # fmt: skip


def delete_run(db: Database, run_id: str) -> None:
    db.execute("DELETE FROM runs WHERE id = ?", (run_id,))


def has_active_runs(db: Database, bot_id: str) -> bool:
    return db.one("SELECT 1 AS x FROM runs WHERE bot_id = ? AND status IN ('queued','running') LIMIT 1", (bot_id,)) is not None


def latest_results(db: Database, bot_id: str | None = None) -> dict[str, dict[str, dict]]:
    """{bot_id: {case_id: result}}: the newest result per case for each bot's
    *current* revision. Results from older revisions never reach a leaderboard."""
    clause, params = ("AND b.id = ?", [bot_id]) if bot_id else ("", [])
    rows = db.query(
        f"""SELECT b.id AS bot_id, res.case_id, res.status, res.best_ns
            FROM results res
            JOIN runs ON runs.id = res.run_id
            JOIN bots b ON b.id = runs.bot_id AND b.revision = runs.bot_revision
            WHERE 1 = 1 {clause}
            ORDER BY runs.created_at, runs.id""",
        params,
    )
    out: dict[str, dict[str, dict]] = {}
    for row in rows:
        out.setdefault(row["bot_id"], {})[row["case_id"]] = {"status": row["status"], "best_ns": row["best_ns"]}
    return out


# ---- custom cases ---------------------------------------------------------
def save_custom_case(db: Database, meta: dict) -> None:
    db.execute("INSERT OR REPLACE INTO custom_cases VALUES (?, ?)", (meta["id"], json.dumps(meta)))


def custom_cases(db: Database) -> list[dict]:
    return [json.loads(row["meta"]) for row in db.query("SELECT meta FROM custom_cases")]


def delete_custom_case(db: Database, case_id: str) -> None:
    db.execute("DELETE FROM custom_cases WHERE id = ?", (case_id,))
