#!/usr/bin/env bash
# Add more test data: run every seeded bot on the small, medium and large suites.
#
#   ./fillup.sh            # one evaluation over all three suites for each seeded bot
#   ./fillup.sh 3          # three rounds
#   PORT=9000 ./fillup.sh  # another port
#
# Run ./seed.sh first. Unlike the seed, every run adds new evaluations.
# One round takes a few minutes: the slow bots (bubble, insertion, hang) each use the
# full 60-second evaluation budget.
set -euo pipefail

cd "$(dirname "$0")"
PORT="${PORT:-8000}"
ROUNDS="${1:-1}"

if [ ! -x .venv/bin/python ]; then
  echo "No .venv found. Run ./start.sh first." >&2
  exit 1
fi

.venv/bin/python -m app.fillup --rounds "$ROUNDS" --url "http://127.0.0.1:${PORT}"
