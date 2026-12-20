"""Add more evaluations: run every seeded bot on the small, medium and large suites.

Run from the MVP folder after the seed (./fillup.sh does the same):

    python -m app.fillup              # one evaluation over all three suites for each seeded bot
    python -m app.fillup --rounds 3   # three for each bot

Unlike the seed, every run adds new evaluations. A seeded bot is a bot whose name is in SEED_BOTS.
"""

import argparse
import time
import urllib.error

from .seed import SEED_BOTS, get_json, post_json

SUITES = ["small", "medium", "large"]


def evaluate(url: str) -> dict:
    """Run one evaluation. If another one is running (503), wait and try again."""
    while True:
        try:
            return post_json(url, {"suites": SUITES})
        except urllib.error.HTTPError as exc:
            if exc.code != 503:
                raise
            time.sleep(5)


def fillup(base_url: str, rounds: int) -> None:
    bots = [bot for bot in get_json(f"{base_url}/bots") if bot["name"] in SEED_BOTS]
    if not bots:
        raise SystemExit("No seeded bots found. Run ./seed.sh first.")
    for round_number in range(1, rounds + 1):
        for bot in bots:
            evaluation = evaluate(f"{base_url}/bots/{bot['id']}/evaluations")
            summary = evaluation["summary"]
            statuses = ", ".join(f"{count} {status}" for status, count in summary["by_status"].items() if count)
            score = summary["score"] if summary["score"] is not None else "none"
            print(
                f"round {round_number}  bot {bot['id']:>3}  {bot['name']:<10} evaluation {evaluation['id']:>3}  "
                f"{statuses}; score {score}",
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run every seeded bot on the small, medium and large suites.")
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="where the server listens")
    parser.add_argument("--rounds", type=int, default=1, help="how many evaluations to add for each bot")
    args = parser.parse_args()
    try:
        fillup(args.url.rstrip("/"), args.rounds)
    except urllib.error.URLError as exc:
        raise SystemExit(f"Could not fill up {args.url}: {exc}. Is the server running?")
