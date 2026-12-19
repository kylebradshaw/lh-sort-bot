"""Read models built on top of raw results: leaderboard, bot profile, trace."""

from __future__ import annotations

import math
import tempfile
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Query

from .. import store
from ..cases import SUITES, to_bytes
from ..deps import Svc
from ..errors import not_found
from ..sandbox.runner import run_bot
from ..schemas import BotProfile, Leaderboard, SuiteName, Trace
from ..transforms import sample

router = APIRouter(tags=["insights"])


def with_ratios(case_ids: list[str], latest: dict[str, dict[str, dict]]) -> dict[str, dict[str, dict]]:
    """Attach `ratio` (time / fastest bot's time on that case) to every cell."""
    best = {}
    for case_id in case_ids:
        times = [r[case_id]["best_ns"] for r in latest.values() if case_id in r and r[case_id]["status"] == "passed"]
        best[case_id] = min(times) if times else None
    out: dict[str, dict[str, dict]] = {}
    for bot_id, results in latest.items():
        for case_id in case_ids:
            cell = results.get(case_id)
            if cell is None:
                continue
            ratio = None
            if cell["status"] == "passed" and best[case_id]:
                ratio = round(max(cell["best_ns"], 1) / max(best[case_id], 1), 3)
            out.setdefault(bot_id, {})[case_id] = {**cell, "ratio": ratio}
    return out


@router.get("/leaderboard", response_model=Leaderboard, summary="Rank bots on one suite")
def leaderboard(svc: Svc, suite: SuiteName = "small"):
    case_ids = [c["id"] for c in svc.cases.list(suite)]
    cells = with_ratios(case_ids, store.latest_results(svc.db))
    bots = {b["id"]: b for b in store.list_bots(svc.db, author=None, limit=10_000, offset=0)}
    entries = []
    for bot_id, row in cells.items():
        passed = [c for c in row.values() if c["status"] == "passed"]
        ratios = [c["ratio"] for c in passed if c["ratio"]]
        entries.append(
            {
                "bot_id": bot_id,
                "name": bots[bot_id]["name"],
                "author": bots[bot_id]["author"],
                "revision": bots[bot_id]["revision"],
                "passed": len(passed),
                "attempted": len(row),
                "total_best_ns": sum(c["best_ns"] for c in passed),
                "score": round(math.exp(sum(math.log(r) for r in ratios) / len(ratios)), 3) if ratios else None,
                "cells": row,
            }
        )
    # Correctness first, then speed: a fast wrong answer is worth nothing.
    entries.sort(key=lambda e: (-e["passed"], e["score"] if e["score"] is not None else math.inf, e["name"]))
    for rank, entry in enumerate(entries, start=1):
        entry["rank"] = rank
    return {"suite": suite, "case_ids": case_ids, "entries": entries}


@router.get("/bots/{bot_id}/profile", response_model=BotProfile, summary="How a bot scales and what it is good at")
def bot_profile(bot_id: str, svc: Svc):
    bot = store.get_bot(svc.db, bot_id)
    if bot is None:
        raise not_found("bot", bot_id)
    everyone = store.latest_results(svc.db)
    provided = [c for c in svc.cases.list() if c["origin"] == "provided"]
    cells = with_ratios([c["id"] for c in provided], everyone).get(bot_id, {})
    families: dict[int, dict] = {}
    for case in provided:
        fam = families.setdefault(
            case["index"],
            {"index": case["index"], "family": case["family"], "health": case["vitals"]["health"], "points": {}, "_fit": []},
        )
        cell = cells.get(case["id"])
        fam["points"][case["suite"]] = cell
        if cell and cell["status"] == "passed" and cell["best_ns"]:
            fam["_fit"].append((math.log(case["n"]), math.log(cell["best_ns"])))
    for fam in families.values():
        fam["exponent"] = _slope(fam.pop("_fit"))

    def time_on(index: int, suite: str):
        cell = families.get(index, {}).get("points", {}).get(suite)
        return cell["best_ns"] if cell and cell["status"] == "passed" else None

    adaptivity = None
    for suite in reversed(SUITES):  # prefer the largest size both passed on
        sorted_ns, random_ns = time_on(0, suite), time_on(3, suite)
        if sorted_ns and random_ns:
            adaptivity = round(random_ns / sorted_ns, 2)
            break
    ranked = sorted(
        (sum(rs) / len(rs), fam["family"])
        for fam in families.values()
        if (rs := [p["ratio"] for p in fam["points"].values() if p and p["ratio"]])
    )
    return {
        "bot_id": bot_id,
        "revision": bot["revision"],
        "families": [families[i] for i in sorted(families)],
        "adaptivity": adaptivity,
        "strongest": ranked[0][1] if ranked else None,
        "weakest": ranked[-1][1] if ranked else None,
    }


def _slope(points: list[tuple[float, float]]) -> float | None:
    """Least-squares slope of log(time) against log(n): the empirical exponent."""
    if len(points) < 2:
        return None
    mx = sum(x for x, _ in points) / len(points)
    my = sum(y for _, y in points) / len(points)
    denom = sum((x - mx) ** 2 for x, _ in points)
    return round(sum((x - mx) * (y - my) for x, y in points) / denom, 2) if denom else None


_trace_cache: dict[tuple, dict] = {}


@router.get(
    "/bots/{bot_id}/trace",
    response_model=Trace,
    summary="Replay a bot on a miniature of a case",
    description="Runs the bot on an instrumented list holding `n` evenly spaced elements of the case, and returns "
    "exact operation counts plus an event log. Counts are deterministic: the same on any machine. "
    "Bots that build new lists instead of sorting in place show comparisons but few reads/writes.",
)
def trace(bot_id: str, svc: Svc, case_id: str = "small-03", n: Annotated[int, Query(ge=2, le=1000)] = 64):
    bot = store.get_bot(svc.db, bot_id)
    if bot is None:
        raise not_found("bot", bot_id)
    case = svc.cases.get(case_id)
    if case is None:
        raise not_found("case", case_id)
    key = (bot["source_sha256"], case["sha256"], n)
    if key not in _trace_cache:
        values = sample(svc.cases.values(case_id), n)
        with tempfile.TemporaryDirectory(prefix="sortbot-trace-") as tmp:
            src, expected = Path(tmp) / "in.bin", Path(tmp) / "expected.bin"
            src.write_bytes(to_bytes(values))
            expected.write_bytes(to_bytes(sorted(values)))
            outcome = run_bot(
                bot["source"], src, expected,
                timeout_s=svc.settings.case_timeout_s, memory_mb=svc.settings.memory_limit_mb, mode="trace",
            )  # fmt: skip
        report = outcome.report
        if len(_trace_cache) > 256:
            _trace_cache.clear()
        _trace_cache[key] = {
            "n": len(values),
            "values": values,
            "status": outcome.status,
            "detail": outcome.detail,
            **{k: report.get(k) for k in ("comparisons", "reads", "writes", "in_place", "truncated")},
            "events": report.get("events") or [],
        }
    return {"bot_id": bot_id, "revision": bot["revision"], "case_id": case_id, **_trace_cache[key]}
