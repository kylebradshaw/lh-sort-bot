#!/usr/bin/env bash
# Add the suite "uniq" to the running server with POST /suites.
#
#   ./add_suite.sh            # the server on http://127.0.0.1:8000
#   PORT=9000 ./add_suite.sh  # another port
#
# The response holds the edit token. It is shown once, and you need it to delete the suite.
# Suites live in memory, so run it again after a server restart. Start the server first with ./start.sh.
set -euo pipefail

PORT="${PORT:-8000}"

curl -s -X POST "http://127.0.0.1:${PORT}/suites" \
  -H 'Content-Type: application/json' \
  -d '{"name": "uniq", "lines": ["1,3,4,5,6,7", "4,1,2,4,6,7,7", "12,523,6434,3123"]}'
echo
