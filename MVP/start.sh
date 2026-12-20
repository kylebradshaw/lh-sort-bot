#!/usr/bin/env bash
# Start the development server.
#
#   ./start.sh            # http://127.0.0.1:8000
#   PORT=9000 ./start.sh  # another port
#
# Press x (or Ctrl+C) to stop.
#
# The first run creates .venv and installs the dependencies. The server restarts when a file
# in app/ changes. Bots and evaluations live in memory, so a restart clears them.
set -euo pipefail

cd "$(dirname "$0")"
PORT="${PORT:-8000}"

if [ ! -x .venv/bin/python ]; then
  echo "Creating .venv"
  python3 -m venv .venv
fi

# Install when requirements.txt is newer than the last install.
if [ ! -f .venv/.installed ] || [ requirements.txt -nt .venv/.installed ]; then
  echo "Installing dependencies"
  .venv/bin/pip install --quiet -r requirements.txt
  touch .venv/.installed
fi

echo "API:        http://127.0.0.1:${PORT}"
echo "Scalar:     http://127.0.0.1:${PORT}/scalar"
echo "Swagger UI: http://127.0.0.1:${PORT}/docs"
echo "Compare:    http://127.0.0.1:${PORT}/evaluations (open in a browser, after ./seed.sh)"
echo "Press x (or Ctrl+C) to stop"

.venv/bin/uvicorn app.main:create_app --factory --host 127.0.0.1 --port "$PORT" --reload --reload-dir app &
SERVER_PID=$!

stop_server() {
  kill "$SERVER_PID" 2>/dev/null || true
  wait "$SERVER_PID" 2>/dev/null || true
}
trap stop_server EXIT
trap 'exit 0' INT TERM

if [ -t 0 ]; then
  # A terminal is attached: read one key at a time until x, or until the server exits.
  while kill -0 "$SERVER_PID" 2>/dev/null; do
    if read -r -s -n 1 -t 1 key && { [ "$key" = "x" ] || [ "$key" = "X" ]; }; then
      echo "Stopping"
      break
    fi
  done
else
  # No terminal (for example, started by another program): run until the server exits.
  wait "$SERVER_PID"
fi
