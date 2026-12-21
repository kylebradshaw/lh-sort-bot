#!/usr/bin/env bash
# Add your own data as a suite on the running server: POST /suites.
#
#   ./add_suite.sh                        # the suite "uniq" from the lines below
#   ./add_suite.sh mine ~/my_inputs.txt   # another name, with the lines of a file
#   PORT=9000 ./add_suite.sh              # another port
#
# Each line is one case: integers with commas between them, no spaces.
# After this, "uniq" works like small, medium and large:
#   an evaluation body  {"suites": ["uniq"]}
#   the page            http://127.0.0.1:8000/evaluations?suites=uniq
#
# Suites live in memory, so run it again after a server restart. Safe to run again:
# a suite that exists is left as it is. Needs curl and jq. Start the server first with ./start.sh.
set -euo pipefail

NAME="${1:-uniq}"
FILE="${2:-}"
PORT="${PORT:-8000}"
URL="http://127.0.0.1:${PORT}"

# The data of the suite "uniq", as the lines of the request body.
UNIQ_LINES='["1,3,4,5,6,7", "4,1,2,4,6,7,7", "12,523,6434,3123"]'

# jq builds the JSON body: from the lines above, or from a file with one line for each case.
if [ -z "$FILE" ]; then
  SOURCE="the lines in add_suite.sh"
  build_body() { jq -n --arg name "$NAME" --argjson lines "$UNIQ_LINES" '{name: $name, lines: $lines}'; }
else
  if [ ! -f "$FILE" ]; then
    echo "File not found: $FILE" >&2
    exit 1
  fi
  SOURCE="$FILE"
  build_body() { jq -Rn --arg name "$NAME" '{name: $name, lines: [inputs | select(length > 0)]}' "$FILE"; }
fi

# The body goes to curl through a pipe, because a large file does not fit on a command line.
# curl prints the response body, then the status code on a last line of its own.
if ! ANSWER=$(
  build_body |
    curl -s -w '\n%{http_code}' -X POST "$URL/suites" -H 'Content-Type: application/json' --data-binary @-
); then
  echo "No answer from $URL. Start the server first with ./start.sh." >&2
  exit 1
fi
STATUS="${ANSWER##*$'\n'}"
BODY="${ANSWER%$'\n'*}"

if [ "$STATUS" = "201" ]; then
  echo "Created the suite \"$NAME\" with $(echo "$BODY" | jq .cases) cases from $SOURCE"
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
