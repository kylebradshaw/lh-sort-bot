"""Load the example bots into a running server. Safe to run again.

Run from the MVP folder while the server is up (./seed.sh does the same with --evaluate):

    python -m app.seed              # create each bot in SEED_BOTS that is missing
    python -m app.seed --evaluate   # also run the small suite on each seed bot that has no evaluation

A bot counts as present when a bot with the same name exists, so a second run
changes nothing. Bots live in memory, so run it again after a server restart.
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


def get_json(url: str):
    with urllib.request.urlopen(url) as response:
        return json.load(response)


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
    ids_by_name = {bot["name"]: bot["id"] for bot in get_json(f"{base_url}/bots")}
    for name in SEED_BOTS:
        if name in ids_by_name:
            bot_id = ids_by_name[name]
            line = f"bot {bot_id:>3}  {name:<10} exists"
        else:
            source = (EXAMPLES_DIR / f"{name}.py").read_text(encoding="utf-8")
            bot = post_json(f"{base_url}/bots", {"name": name, "source": source})
            bot_id = bot["id"]
            line = f"bot {bot_id:>3}  {name:<10} created edit_token={bot['edit_token']}"
        if evaluate:
            if get_json(f"{base_url}/bots/{bot_id}/evaluations"):
                line += "  evaluation exists"
            else:
                evaluation = post_json(f"{base_url}/bots/{bot_id}/evaluations", {"suites": ["small"]})
                summary = evaluation["summary"]
                statuses = ", ".join(f"{count} {status}" for status, count in summary["by_status"].items() if count)
                score = summary["score"] if summary["score"] is not None else "none"
                line += f"  small: {statuses}; score {score}"
        print(line, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load the example bots into a running server.")
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="where the server listens")
    parser.add_argument("--evaluate", action="store_true", help="also run the small suite on each seed bot that has no evaluation")
    args = parser.parse_args()
    try:
        seed(args.url.rstrip("/"), args.evaluate)
    except urllib.error.URLError as exc:
        raise SystemExit(f"Could not seed {args.url}: {exc}. Is the server running?")
