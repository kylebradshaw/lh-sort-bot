"""Load the example bots into a running server.

Run from the MVP folder while the server is up:

    python -m app.seed              # create one bot per file in SEED_BOTS
    python -m app.seed --evaluate   # also run each bot on the small suite

Bots live in memory, so run it again after a server restart. Running it twice
without a restart creates the bots twice.
"""

import argparse
import json
import urllib.error
import urllib.request
from pathlib import Path

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"

# File names in examples/, in the order the bots are created. builtin is first, so it is bot 1.
SEED_BOTS = (
    "builtin",
    "merge",
    "quick",
    "heap",
    "counting",
    "bubble",
    "insertion",
    "broken",
    "in_place",
    "crash",
    "hang",
)


def post_json(url: str, body: dict) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request) as response:
        return json.load(response)


def seed(base_url: str, evaluate: bool) -> None:
    for name in SEED_BOTS:
        source = (EXAMPLES_DIR / f"{name}.py").read_text(encoding="utf-8")
        bot = post_json(f"{base_url}/bots", {"name": name, "source": source})
        line = f"bot {bot['id']:>3}  {name:<10} edit_token={bot['edit_token']}"
        if evaluate:
            evaluation = post_json(f"{base_url}/bots/{bot['id']}/evaluations", {"suites": ["small"]})
            summary = evaluation["summary"]
            statuses = ", ".join(f"{count} {status}" for status, count in summary["by_status"].items() if count)
            score = summary["score"] if summary["score"] is not None else "none"
            line += f"  small: {statuses}; score {score}"
        print(line, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load the example bots into a running server.")
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="where the server listens")
    parser.add_argument("--evaluate", action="store_true", help="also run each bot on the small suite")
    args = parser.parse_args()
    try:
        seed(args.url.rstrip("/"), args.evaluate)
    except urllib.error.URLError as exc:
        raise SystemExit(f"Could not seed {args.url}: {exc}. Is the server running?")
