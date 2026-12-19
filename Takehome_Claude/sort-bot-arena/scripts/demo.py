#!/usr/bin/env python3
"""Populate a running server with demo bots and evaluate them.

    python scripts/demo.py [--base http://127.0.0.1:8000] [--suites small medium large]

Uses only the public API and the standard library, so it doubles as a client example.
"""

from __future__ import annotations

import argparse
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def call(base: str, method: str, path: str, body: dict | None = None):
    request = urllib.request.Request(
        base + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--suites", nargs="+", default=["small", "medium", "large"])
    parser.add_argument("--timeout", type=float, default=5.0, help="per-case limit in seconds")
    args = parser.parse_args()

    existing = {bot["name"]: bot for bot in call(args.base, "GET", "/bots?limit=200")[1]}
    bots = []
    _, library = call(args.base, "GET", "/algorithms")
    for algo in library:
        name = algo["name"].replace("_", "-")
        bots.append(existing.get(name) or call(args.base, "POST", "/bots", {"name": name, "author": "reference", "algorithm": algo["name"], "description": algo["summary"]})[1])
    for path in sorted(EXAMPLES.glob("*.py")):
        bots.append(existing.get(path.stem) or call(args.base, "POST", "/bots", {"name": path.stem, "author": "demo", "source": path.read_text(), "description": "Deliberately broken bot."})[1])
    print(f"{len(bots)} bots ready")

    run_ids = []
    for bot in bots:
        suites = ["small"] if bot["author"] == "demo" else args.suites
        status, run = call(args.base, "POST", "/runs", {"bot_id": bot["id"], "suites": suites, "timeout_s": args.timeout})
        assert status == 202, run
        run_ids.append((bot["name"], run["id"]))

    for name, run_id in run_ids:
        while True:
            _, run = call(args.base, "GET", f"/runs/{run_id}")
            if run["status"] not in ("queued", "running"):
                break
            time.sleep(0.5)
        s = run["summary"]
        print(f"{name:18s} {run['status']:10s} passed {s['passed']:2d}/{s['total']:2d}   {s['total_best_ns'] / 1e6:10.1f} ms")
    print(f"\nOpen {args.base}/ for the dashboard, or {args.base}/docs for the API.")


if __name__ == "__main__":
    main()
