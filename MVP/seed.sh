#!/usr/bin/env bash
# Load the example bots into the running server and evaluate each one on the small suite.
#
#   ./seed.sh            # the server on http://127.0.0.1:8000
#   PORT=9000 ./seed.sh  # another port
#
# Safe to run again: a bot that exists (same name) is not created again, and a seed bot that
# has an evaluation is not evaluated again. Start the server first with ./start.sh.
# The first run takes about 70 seconds, because the hang bot uses the full evaluation budget.
set -euo pipefail

cd "$(dirname "$0")"
PORT="${PORT:-8000}"

if [ ! -x .venv/bin/python ]; then
  echo "No .venv found. Run ./start.sh first." >&2
  exit 1
fi

.venv/bin/python -m app.seed --evaluate --url "http://127.0.0.1:${PORT}"
