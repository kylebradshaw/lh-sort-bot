#!/usr/bin/env bash
# Add your own data as a suite on the running server: POST /suites.
#
#   ./add_suite.sh                        # the suite "uniq" from ./client_data/inputs_uniq.txt
#   ./add_suite.sh mine ./client_data/my_inputs.txt   # another name and file
#   PORT=9000 ./add_suite.sh              # another port
#
# The file has one case on each line: integers with commas between them, no spaces.
# After this, "uniq" works like small, medium and large:
#   an evaluation body  {"suites": ["uniq"]}
#   the page            http://127.0.0.1:8000/evaluations?suites=uniq
#
# Suites live in memory, so run it again after a server restart. Safe to run again:
# a suite that exists is left as it is. Needs curl and jq. Start the server first with ./start.sh.
set -euo pipefail

NAME="${1:-uniq}"
FILE="${2:-./client_data/inputs_uniq.txt}"
PORT="${PORT:-8000}"
URL="http://127.0.0.1:${PORT}"

if [ ! -f "$FILE" ]; then
  echo "File not found: $FILE" >&2
  exit 1
fi

# jq reads the file as text, one string for each line that is not empty, and builds the JSON body.
# The body goes to curl through a pipe, because a large file does not fit on a command line.
# curl prints the response body, then the status code on a last line of its own.
if ! ANSWER=$(
  jq -Rn --arg name "$NAME" '{name: $name, lines: [inputs | select(length > 0)]}' "$FILE" |
    curl -s -w '\n%{http_code}' -X POST "$URL/suites" -H 'Content-Type: application/json' --data-binary @-
); then
  echo "No answer from $URL. Start the server first with ./start.sh." >&2
  exit 1
fi
STATUS="${ANSWER##*$'\n'}"
BODY="${ANSWER%$'\n'*}"

if [ "$STATUS" = "201" ]; then
  echo "Created the suite \"$NAME\" with $(echo "$BODY" | jq .cases) cases from $FILE"
  echo "Edit token, shown once and needed to delete the suite:"
  echo "  $(echo "$BODY" | jq -r .edit_token)"
  echo "Use it: POST /bots/{id}/evaluations with {\"suites\": [\"$NAME\"]}, then open $URL/evaluations?suites=$NAME"
elif [ "$STATUS" = "409" ]; then
  echo "The suite \"$NAME\" exists; nothing was changed."
else
  echo "The server refused the suite \"$NAME\" with status $STATUS:" >&2
  echo "$BODY" >&2
  exit 1
fi
