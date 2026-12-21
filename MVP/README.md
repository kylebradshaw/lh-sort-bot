# Sort Bot Evaluation API

A small backend where users submit Python sort bots and the server times them against the provided inputs. A bot is Python source that defines `sort(arr)` and returns the sorted list.

**This service runs code that users submit. Run it on your own machine only, bound to `127.0.0.1`. Do not put it on the internet.** Section 5 explains what is and is not defended.

## 1. Run it

You need Python 3.11 or later on macOS or Linux. I developed and tested it on Python 3.14 and 3.15 on macOS.

The quick way is the start script. On the first run it creates `.venv` and installs the dependencies. Then it starts the server and restarts it when a file in `app/` changes. Press `x` or `Ctrl+C` to stop it. A restart clears all bots and evaluations, because they live in memory.

```bash
./start.sh            # http://127.0.0.1:8000
PORT=9000 ./start.sh  # another port
```

To fill the running server with example bots and one evaluation for each, run the seed script in a second terminal. It is safe to run again; section 2 has the details.

```bash
./seed.sh            # the server on http://127.0.0.1:8000
PORT=9000 ./seed.sh  # another port
```

Or do the same steps by hand, without auto-restart:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:create_app --factory
```

`--factory` tells uvicorn to call `create_app()` to build the app. `app.main` has no module-level `app`, so importing it (as the tests and the OpenAPI export do) does not load the input files. The server listens on `http://127.0.0.1:8000`. Startup takes about 2 seconds, because the server loads the 57 input cases and times `sorted()` on each one. Interactive API documentation is at `http://127.0.0.1:8000/scalar` (Scalar) and `http://127.0.0.1:8000/docs` (Swagger UI). The page that compares bots is at `http://127.0.0.1:8000/evaluations`; open it in a browser after you seed the data.

Run one worker only (the default). The bot store and the evaluation lock live in the memory of one process.

Run the tests (64 tests, about 10 seconds):

```bash
.venv/bin/pytest -q
```

Environment variables:

| Variable | Default | Meaning |
| --- | --- | --- |
| `SORTBOT_DATA_DIR` | `./data` | Folder that holds `inputs_small.txt`, `inputs_medium.txt`, `inputs_large.txt` |
| `SORTBOT_CASE_TIMEOUT_S` | `5` | Time limit for one input case |
| `SORTBOT_BUDGET_S` | `60` | Time budget for one evaluation; cases after that are `skipped` |
| `SORTBOT_LOG_LEVEL` | `INFO` | Log level |
| `SORTBOT_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Host names the server answers to |

The server writes one `key=value` log line per request and per evaluation. Each line carries the request id that the client also gets in the `X-Request-ID` header:

```text
2026-12-19 15:21:47,385 INFO bot_created bot_id=1 bot_version=1 request_id=46abade02eb1
2026-12-19 15:21:47,400 INFO evaluation_start bot_id=1 bot_version=1 suites=small request_id=458d754fd161
2026-12-19 15:21:48,177 INFO evaluation_end bot_id=1 bot_version=1 cases=19 passed=19 score=1.559 wrong_output=0 error=0 timeout=0 skipped=0 duration_ms=776.9 request_id=458d754fd161
2026-12-19 15:21:48,178 INFO request method=POST path=/bots/1/evaluations status=201 duration_ms=779.1 request_id=458d754fd161
```

The server never logs bot source, edit tokens or the `Authorization` header.

## 2. Quickstart

Submit the example bot, keep its edit token, evaluate it on the small suite and read the summary. The commands need `curl` and `jq`.

```bash
jq -n --rawfile source examples/builtin.py '{name: "builtin", source: $source}' \
  | curl -s -X POST localhost:8000/bots -H 'Content-Type: application/json' -d @- > bot.json
TOKEN=$(jq -r .edit_token bot.json)

curl -s -X POST localhost:8000/bots/1/evaluations \
  -H 'Content-Type: application/json' -d '{"suites": ["small"]}' | jq .summary
```

```json
{
  "suites": ["small"],
  "cases": 19,
  "passed": 19,
  "by_status": {"ok": 19, "wrong_output": 0, "error": 0, "timeout": 0, "skipped": 0},
  "total_time_ms": 0.874,
  "score": 1.518,
  "by_suite": {
    "small": {"cases": 19, "passed": 19, "time_ms": 0.874, "score": 1.518}
  }
}
```

Four of the example bots on all 57 cases, measured on the development machine (Python 3.14, macOS):

| Bot | Result | Score | Sum of `time_ms` | Request time |
| --- | --- | --- | --- | --- |
| `examples/builtin.py` | 57 `ok` | 1.17 | 117 ms | 2.3 s |
| `examples/merge.py` | 57 `ok` | 57.5 | 2,450 ms | 5.2 s |
| `examples/bubble.py` | 39 `ok`, 7 `timeout`, 11 `skipped` | `null` | `null` | 61.7 s |
| `examples/broken.py` | 57 `wrong_output` | `null` | `null` | 2.4 s |

### Seed the example bots

To start with bots and evaluations already in the store, run the seed script while the server is up:

```bash
./seed.sh            # the server on http://127.0.0.1:8000
PORT=9000 ./seed.sh  # another port
```

It loads every file in `examples/` as a bot and runs each one on the small suite. You can run it again at any time. A bot that exists (same name) is not created again, and a seed bot that has an evaluation is not evaluated again, so a second run changes nothing. If only some records are missing, it adds those.

The script calls `app/seed.py`, which uses the public API only. To create the bots without the evaluations, run `.venv/bin/python -m app.seed`. A new bot's line shows its edit token; the token is shown at creation only, as with any new bot. On a fresh server `builtin` is bot 1. Bots live in memory, so run the script again after a restart.

The first run on a fresh server, on the development machine:

```text
bot   1  builtin    created edit_token=<token>  small: 19 ok; score 1.385
bot   2  merge      created edit_token=<token>  small: 19 ok; score 54.53
bot   3  quick      created edit_token=<token>  small: 19 ok; score 29.012
bot   4  heap       created edit_token=<token>  small: 19 ok; score 11.037
bot   5  counting   created edit_token=<token>  small: 19 ok; score 10.782
bot   6  bubble     created edit_token=<token>  small: 19 ok; score 339.228
bot   7  insertion  created edit_token=<token>  small: 19 ok; score 139.121
bot   8  broken     created edit_token=<token>  small: 19 wrong_output; score none
bot   9  in_place   created edit_token=<token>  small: 19 wrong_output; score none
bot  10  crash      created edit_token=<token>  small: 19 error; score none
bot  11  hang       created edit_token=<token>  small: 12 timeout, 7 skipped; score none
```

A second run:

```text
bot   1  builtin    exists  evaluation exists
bot   2  merge      exists  evaluation exists
...
bot  11  hang       exists  evaluation exists
```

The first run takes about 70 seconds. Almost all of that is `hang`, which uses the full 60-second evaluation budget.

| Bot | What it shows |
| --- | --- |
| `builtin`, `merge`, `quick`, `heap`, `counting` | Correct sorts with different speeds |
| `bubble`, `insertion` | Correct but quadratic: `ok` on the small suite, `timeout` on the larger inputs |
| `broken` | Drops one element: `wrong_output` |
| `in_place` | Sorts in place and returns `None`: `wrong_output` |
| `crash` | Raises an exception: `error` |
| `hang` | Never returns: `timeout`, then `skipped` when the budget runs out |

### Fill up with more evaluations

The seed runs the small suite only. For more data to compare, run the fill-up script after the seed. It goes through every seeded bot and runs one evaluation over the small, medium and large suites, the same as `POST /bots/{id}/evaluations` with `{"suites": ["small", "medium", "large"]}`.

```bash
./fillup.sh            # one evaluation for each seeded bot
./fillup.sh 3          # three rounds
PORT=9000 ./fillup.sh  # another port
```

Unlike the seed, every run adds new evaluations. One round takes about 3.5 minutes, because `bubble`, `insertion` and `hang` each use the full 60-second budget. If another evaluation is running, the script waits and tries again. It stops with a message when no seeded bot exists.

One round on the development machine:

```text
round 1  bot   1  builtin    evaluation  12  57 ok; score 1.223
round 1  bot   2  merge      evaluation  13  57 ok; score 59.561
round 1  bot   3  quick      evaluation  14  57 ok; score 27.834
round 1  bot   4  heap       evaluation  15  57 ok; score 12.496
round 1  bot   5  counting   evaluation  16  57 ok; score 9.577
round 1  bot   6  bubble     evaluation  17  39 ok, 7 timeout, 11 skipped; score none
round 1  bot   7  insertion  evaluation  18  41 ok, 10 timeout, 6 skipped; score none
round 1  bot   8  broken     evaluation  19  57 wrong_output; score none
round 1  bot   9  in_place   evaluation  20  57 wrong_output; score none
round 1  bot  10  crash      evaluation  21  57 error; score none
round 1  bot  11  hang       evaluation  22  12 timeout, 45 skipped; score none
```

Then open `http://127.0.0.1:8000/evaluations?v=2` in a browser to see each bot's score for each suite.

### The same steps in the browser with Scalar

Scalar is an interactive API reference. It reads the service's OpenAPI document and lets you send requests from the page, so you need no `curl` or `jq`.

1. Start the server and open `http://127.0.0.1:8000/scalar`.
2. In the sidebar, open **bots** and select **Submit a bot**. The page shows the request fields, an example body and the possible responses.
3. Select **Test Request**. A request editor opens with the example body already filled in. Select **Send**. The response is `201`; copy the `edit_token` from it.
4. To update or delete the bot, set the token first: in the **Authentication** panel, select **Select Auth Type**, choose **HTTPBearer**, and paste the token. Scalar then adds `Authorization: Bearer <token>` to requests that need it. Without it, **Replace a bot's source** answers `401`.
5. Open **evaluations** and select **Run a bot and wait for the result**. Select **Test Request**. `bot_id` is already `1` and the body is already `{"suites": ["small"]}`; select **Send**. The evaluation comes back in about a second.

Every `bot_id` and `evaluation_id` in the request editor starts at `1`, so a test request never goes out with an empty path parameter. Change the value to reach another bot or evaluation.

Other things the page gives you: search with `Cmd+K` or `Ctrl+K`, a ready-made code sample for each request in several languages (Shell, Python, Node.js and others), the **Models** section with every request and response shape, and **Download OpenAPI Document**.

The page sends its test requests to the address you opened it on. Section 3 says what the page loads and which Scalar features are turned off.

## 3. API reference

| Method | Path | Body | Edit token | Success |
| --- | --- | --- | --- | --- |
| `POST` | `/bots` | `{name?, source}` | no | `201`, with `edit_token` and `Location` |
| `GET` | `/bots` | none | no | `200` |
| `GET` | `/bots/{id}` | none | no | `200` |
| `PUT` | `/bots/{id}` | `{name?, source}` | yes | `200` |
| `DELETE` | `/bots/{id}` | none | yes | `204` |
| `POST` | `/suites` | `{name, lines}` or `{name, filename}` | no | `201`, with `edit_token` and `Location` |
| `GET` | `/suites` | none | no | `200` |
| `GET` | `/suites/{name}` | none | no | `200` |
| `DELETE` | `/suites/{name}` | none | yes | `204` |
| `POST` | `/bots/{id}/evaluations` | `{suites?}` | no | `201`, with `Location` |
| `GET` | `/bots/{id}/evaluations` | none | no | `200` |
| `GET` | `/evaluations` | none; query `v`, `suites`, `bot_id` | no | `200`, JSON or a page |
| `GET` | `/evaluations/{id}` | none | no | `200` |
| `GET` | `/health` | none | no | `200` |

Every response carries `X-Request-ID` and four security headers: `X-Frame-Options: DENY`, `Content-Security-Policy: frame-ancestors 'none'`, `X-Content-Type-Options: nosniff` and `Cache-Control: no-store`. Every `201` response carries a `Location` header with the path of the new resource. The list routes return every item, oldest first. A request body with a field the API does not know is refused with `422`, so a typo such as `suite` for `suites` fails at once and does not run all three built-in suites.

### OpenAPI document and interactive documentation

The API describes itself with an OpenAPI 3.1 document. Every route has a tag, a summary, its error responses and examples, and `PUT` and `DELETE` declare the bearer token.

| Where | What |
| --- | --- |
| `/scalar` | Scalar API reference: browse the API and send test requests |
| `/docs` | Swagger UI, the FastAPI default |
| `/redoc` | ReDoc, read-only |
| `/openapi.json` | The OpenAPI document, served live |
| `/evaluations` | Not API documentation, but the other page for a browser: it compares the bots' evaluations. See [Compare evaluations](#compare-evaluations) |
| [`docs/openapi.json`](docs/openapi.json) | The same document, committed, so it can be read or imported into a client without a running server |
| [`docs/client-data.md`](docs/client-data.md) | How a client loads a data file as a suite with `add_suite.sh`, and what to do when it does not work |
| [`docs/data-model.md`](docs/data-model.md) | The data model: entities, relations and rules, with diagrams. Not generated from the OpenAPI document |
| [`docs/api.svg`](docs/api.svg) | The API on one page: routes by tag, status codes, the edit token and the models. It is a snapshot drawn from the committed document; the editable source is [`docs/api.excalidraw`](docs/api.excalidraw) |

![The Scalar API reference for this service](docs/scalar.png)

After a change to a route or a model, write the committed document again. A test fails when it is out of date.

```bash
python -m app.export_openapi
```

The Scalar page loads one script from the jsDelivr CDN, so it needs internet access. The script is pinned to one version and carries an integrity hash that the browser checks. Scalar's hosted extras (developer toolbar, AI chat, external client, event capture) are turned off, and no proxy is set, so test requests go from your browser to this server only.

### Status codes

| Situation | Response |
| --- | --- |
| Missing bot, suite or evaluation | `404` |
| `PUT` or `DELETE` with no bearer token | `401` with `WWW-Authenticate: Bearer` |
| `PUT` or `DELETE` with the wrong token | `403` |
| Bad body, unknown body field, unknown suite, non-integer id, `v` other than 1 or 2 | `422` |
| `source` over 100 KB, not valid UTF-8, holding NUL, or not valid Python syntax | `422` with the reason |
| Bot crashes, times out, hits a resource limit or returns a wrong answer | Still `201`; recorded in the case `status` |
| Another evaluation is running | `503` with `Retry-After: 5` |
| Bot deleted while its evaluation runs | `404`; the result is discarded |
| Suite deleted while an evaluation runs it | `404`; the result is discarded |
| Suite data, from `lines` or from the file, that is not integers with commas between them, more than 100 lines, or more than 3,000,000 integers | `422` with the reason |
| Suite body with both `lines` and `filename`, or with neither | `422` |
| Suite `filename` that is not a plain `.txt` file name, or names no file in the data folder | `422` |
| Suite `name` that is not lowercase letters, digits, `_` and `-`, or is longer than 40 characters | `422` |
| Suite `name` that exists, built-in names included | `409` |
| `DELETE` of `small`, `medium` or `large`, with or without a token | `403` |
| `Host` header not in the allow-list | `400` with the plain-text body `Invalid host header`; this is the only error that is not JSON, because Starlette's `TrustedHostMiddleware` writes it |
| `Origin` header that is not this server's own origin (scheme, host and port) | `403` |
| Unhandled server error | `500` with `request_id`; the traceback goes to the log only |

### Retries

No route takes an idempotency key. `GET`, `PUT` and `DELETE` are safe to send again: a repeated `PUT` with the same source leaves `version` as it is, and a repeated `DELETE` gives `404`. The two `POST` routes are not safe to send again blindly:

- A second `POST /bots` creates a second bot with its own token. If the first response never arrived, its token is lost; the orphan bot stays until a restart.
- The server finishes an evaluation even when the client stops waiting, and stores it. After a client timeout, look for the result with `GET /bots/{id}/evaluations` before you send the `POST` again. While the first run is still going, a new `POST` gets `503`.

### Create a bot

`POST /bots`. `name` is optional; without one the server picks a name such as `Triage Pivot-17`. Names are labels and are not unique. The `edit_token` is shown in this response only. The server stores its hash, so a lost token cannot be recovered.

```bash
curl -s -X POST localhost:8000/bots -H 'Content-Type: application/json' \
  -d '{"name": "builtin", "source": "def sort(arr):\n    return sorted(arr)\n"}'
```

```json
{
  "id": 1,
  "name": "builtin",
  "source": "def sort(arr):\n    return sorted(arr)\n",
  "version": 1,
  "created_at": "2026-12-19T20:11:26.546531Z",
  "updated_at": "2026-12-19T20:11:26.546531Z",
  "edit_token": "02BJLUhrRyNP5GHK8krlRQgqpYroIo6-InLrTUszfSo"
}
```

The response headers point to the new bot:

```text
HTTP/1.1 201 Created
location: /bots/1
x-request-id: f3d068c6cc6f
```

A source that does not parse is refused at submit time. The server parses the code for this check and never runs it:

```json
{"detail": [{"type": "value_error", "loc": ["body", "source"], "msg": "source is not valid Python: expected ':' (line 1)"}]}
```

### Read bots

`GET /bots` returns a list of bots, oldest first, and `GET /bots/1` returns one. Neither includes the token.

```json
{"id": 1, "name": "builtin", "source": "def sort(arr):\n    return sorted(arr)\n", "version": 1, "created_at": "2026-12-19T20:11:26.546531Z", "updated_at": "2026-12-19T20:11:26.546531Z"}
```

```bash
curl -s localhost:8000/bots/99
```

```json
{"detail": "Bot not found"}
```

### Update a bot

`PUT /bots/{id}` replaces the source. `source` is required; an omitted `name` keeps the current name. `version` goes up only when the source changes.

```bash
jq -n --rawfile source examples/merge.py '{source: $source}' \
  | curl -s -X PUT localhost:8000/bots/1 -H 'Content-Type: application/json' \
      -H "Authorization: Bearer $TOKEN" -d @-
```

```json
{"id": 1, "name": "builtin", "source": "...", "version": 2, "created_at": "2026-12-19T20:11:26.546531Z", "updated_at": "2026-12-19T20:11:27.371998Z"}
```

Without the token the answer is `401` `{"detail": "Edit token required"}`. With a wrong token it is `403` `{"detail": "Wrong edit token for this bot"}`.

### Suites

A suite is a named list of input cases. `small`, `medium` and `large` are built in and come from the files in `data/`. You can add your own. A suite of your own lives in memory, as the bots do, so it is gone after a restart.

`POST /suites` creates one. `name` is the name that you later pass in `suites`: lowercase letters, digits, `_` and `-`, at most 40 characters, and not the name of a suite that exists. The data comes from one of two places, and the body must have exactly one of them:

- `lines`: the data itself, a list of one or more strings.
- `filename`: the name of a text file in the server's data folder, such as `inputs_small.txt`.

In both forms each line is one case: integers with commas between them and no spaces. A suite holds at most 100 lines and 3,000,000 integers, and each integer has at most 18 digits. The server keeps the cases in its store in both forms, so the two give the same suite.

With `lines`: The response has `location: /suites/mine` in the headers and an `edit_token`. As with a bot, the token is shown once, and you need it to delete the suite:

```bash
curl -s -X POST localhost:8000/suites \
  -H 'Content-Type: application/json' -d '{"name": "mine", "lines": ["3,1,2", "10,-4,7,0,7"]}'
```

```json
{"name": "mine", "filename": null, "builtin": false, "cases": 2, "created_at": "2026-12-21T18:45:51.984115Z", "lines": ["3,1,2", "10,-4,7,0,7"], "edit_token": "<shown once>"}
```

With `filename`. The file must be directly in the data folder (`data/`, or the folder that `SORTBOT_DATA_DIR` names). The name is a plain file name that ends in `.txt`: letters, digits, `_`, `-` and `.`, with no folder in it. Blank lines in the file are skipped. The server reads the file once, at this request; a later change to the file does not change the suite.

```bash
curl -s -X POST localhost:8000/suites \
  -H 'Content-Type: application/json' -d '{"name": "small-again", "filename": "inputs_small.txt"}' | jq -c 'del(.lines)'
```

```json
{"name":"small-again","filename":"inputs_small.txt","builtin":false,"cases":19,"created_at":"2026-12-21T18:45:50.736278Z","edit_token":"<shown once>"}
```

`./add_suite.sh` loads a client's data file as a suite. The file goes in `client_data/`, with one case on each line, and the script sends its lines as `lines`. With no arguments it loads the suite `uniq` from `client_data/inputs_uniq.txt`; give a name and a file to load another one. Run it in the `MVP` folder. It prints the edit token. A suite that exists is left as it is, so you can run the script again, and you must run it again after a server restart. [docs/client-data.md](docs/client-data.md) has the steps, the rules for the file and what to do when it does not work.

```bash
./add_suite.sh                                               # the suite "uniq" from client_data/inputs_uniq.txt
./add_suite.sh client_a client_data/inputs_client_a.txt      # another name and file
```

```text
Created the suite "uniq" with 11 cases from ./client_data/inputs_uniq.txt
Edit token, shown once and needed to delete the suite:
  <the token>
Use it: POST /bots/{id}/evaluations with {"suites": ["uniq"]}, then open http://127.0.0.1:8000/evaluations?suites=uniq
```

The script sends a file that has one case on each line. It lets `jq` build the body, as this command does:

```bash
jq -Rn --arg name mine '{name: $name, lines: [inputs | select(length > 0)]}' my_inputs.txt \
  | curl -s -X POST localhost:8000/suites -H 'Content-Type: application/json' -d @-
```

`GET /suites` lists every suite without its lines: the built-in suites first, then your own, oldest first. `GET /suites/{name}` returns one suite with its lines. The built-in `large` suite is about 12 MB.

```bash
curl -s localhost:8000/suites | jq -c '.[]'
```

```json
{"name":"small","filename":"inputs_small.txt","builtin":true,"cases":19,"created_at":"2026-12-21T18:45:46.221265Z"}
{"name":"medium","filename":"inputs_medium.txt","builtin":true,"cases":19,"created_at":"2026-12-21T18:45:46.221881Z"}
{"name":"large","filename":"inputs_large.txt","builtin":true,"cases":19,"created_at":"2026-12-21T18:45:46.221889Z"}
{"name":"small-again","filename":"inputs_small.txt","builtin":false,"cases":19,"created_at":"2026-12-21T18:45:50.736278Z"}
{"name":"mine","filename":null,"builtin":false,"cases":2,"created_at":"2026-12-21T18:45:51.984115Z"}
```

`DELETE /suites/{name}` deletes a suite of your own and every evaluation that ran it, and returns `204`. Send the suite's edit token as a bearer token, as for a bot: `401` without a token, `403` with a wrong one. A built-in suite cannot be deleted.

```bash
curl -s -X DELETE localhost:8000/suites/mine -H "Authorization: Bearer $SUITE_TOKEN"
```

To use the suite, name it in the body of an evaluation, alone or with other suites. To see only its results, open `http://127.0.0.1:8000/evaluations?suites=mine` or select **mine** in the **Suites** links of the page.

```bash
curl -s -X POST localhost:8000/bots/1/evaluations \
  -H 'Content-Type: application/json' -d '{"suites": ["mine"]}' | jq -c '.summary.by_suite'
curl -s 'localhost:8000/evaluations?suites=mine' | jq -c '.[] | [.id, .suites, .summary.score]'
```

```json
{"mine":{"cases":2,"passed":2,"time_ms":0.002,"score":9.166}}
[1,["mine"],9.166]
```

The score is high because these two inputs sort in less than a microsecond; see the known limits of the measurement in section 4.

A name that exists, a line that is not integers with commas, a bad name, both `lines` and `filename`, a file that is not in the data folder and a delete of a built-in suite give these answers:

```json
{"detail": "A suite named 'mine' exists"}
{"detail": [{"type": "value_error", "loc": ["body", "lines"], "msg": "line 1 is not integers separated by commas, such as 3,1,2"}]}
{"detail": [{"type": "string_pattern_mismatch", "loc": ["body", "name"], "msg": "String should match pattern '^[a-z0-9][a-z0-9_-]*$'"}]}
{"detail": [{"type": "value_error", "loc": ["body", "filename"], "msg": "send lines or filename, not both"}]}
{"detail": [{"type": "value_error", "loc": ["body", "filename"], "msg": "no file named 'inputs_nope.txt' in the data folder"}]}
{"detail": "A built-in suite cannot be deleted"}
```

### Evaluate a bot

`POST /bots/{id}/evaluations`. The body is optional. `suites` is a list of suite names: `small`, `medium`, `large` or a suite of your own. The default is the three built-in suites. The suites always run in the order of `GET /suites`, whatever order you send. The request waits until the run ends and returns the full evaluation, with `location: /evaluations/1` in the headers. `results` has one entry per input line (two shown here):

```bash
curl -s -X POST localhost:8000/bots/1/evaluations \
  -H 'Content-Type: application/json' -d '{"suites": ["small"]}'
```

```json
{
  "id": 1,
  "bot_id": 1,
  "bot_version": 1,
  "suites": ["small"],
  "created_at": "2026-12-19T20:11:27.335873Z",
  "summary": {"suites": ["small"], "cases": 19, "passed": 19, "...": "as in the quickstart"},
  "results": [
    {"suite": "small", "line": 1, "size": 1000, "status": "ok", "time_ms": 0.004, "wall_ms": 43.475, "ratio": 1.247, "detail": ""},
    {"suite": "small", "line": 7, "size": 5000, "status": "ok", "time_ms": 0.423625, "wall_ms": 25.389, "ratio": 1.284, "detail": ""}
  ]
}
```

A case that fails says why. These come from `examples/bubble.py` and `examples/broken.py`:

```json
{"suite": "medium", "line": 7, "size": 50000, "status": "timeout", "time_ms": null, "wall_ms": 5008.865, "ratio": null, "detail": "no result after 5.0 s"}
{"suite": "small", "line": 1, "size": 1000, "status": "wrong_output", "time_ms": 0.007334, "wall_ms": 41.673, "ratio": null, "detail": "expected 1000 elements, got 999"}
```

An unknown suite is a `422`, a misspelled field is a `422`, and a second evaluation while one runs is a `503`:

```json
{"detail": [{"type": "value_error", "loc": ["body", "suites"], "msg": "unknown suite 'huge'; use small, medium or large"}]}
```

```json
{"detail": [{"type": "extra_forbidden", "loc": ["body", "suite"], "msg": "Extra inputs are not permitted"}]}
```

```text
HTTP/1.1 503 Service Unavailable
retry-after: 5

{"detail":"Another evaluation is running; try again shortly"}
```

### Read evaluations

`GET /bots/{id}/evaluations` lists every evaluation of one bot, oldest first. `GET /evaluations/{id}` returns one. Both use the shape shown above.

### Compare evaluations

`GET /evaluations` lists every evaluation of every bot, oldest first. Each row is an evaluation without its per-case results, plus the bot's name and the `source` that the evaluation ran. The server keeps that source with the evaluation, so a later `PUT` does not change what an old row shows. Use it to see which source is fastest on the same inputs.

| Query parameter | Meaning |
| --- | --- |
| `suites` | Keep the evaluations that ran exactly these suites: `suites=small`, `suites=small,medium`, `suites=small,medium,large` or a suite of your own such as `suites=mine`. The order does not matter. A score is only comparable over the same inputs, so an evaluation over all three suites is not in `suites=small`. |
| `bot_id` | Keep one bot's evaluations, to see its runs side by side. A bot with no evaluations, or an unknown id, gives an empty list. |
| `v` | Which page a browser gets: `1` (the default) or `2`. It does not change the JSON. |

The same path has two forms. An API client (`curl`, Scalar, your own code) gets JSON. A browser asks for `text/html`, so it gets a page. Open `http://127.0.0.1:8000/evaluations` after `./seed.sh`:

- `v=1`, the ranking: one table for each set of suites, best score first, evaluations without a score last.
- `v=2`, bot by suite: one row for each bot and one column for each suite. Each cell is the bot's best score on that suite, taken from any evaluation that covered it.

On both pages, hover over a bot link to see the source that the evaluation ran; on the `v=2` page each evaluation link has the same tooltip, and the bot link shows the bot's newest evaluation. The tooltip is an element in the page shown by a CSS `:hover` rule.

Both pages are plain HTML built on the server, with links for the filters and no script. To add another page, write `evaluations_v3` in `app/pages.py`, pick it in the route, and raise the limit on `v`.

```bash
curl -s 'localhost:8000/evaluations?suites=small' | jq '.[0]'
```

```json
{
  "id": 1,
  "bot_id": 1,
  "bot_name": "builtin",
  "bot_version": 1,
  "source": "def sort(arr):\n    return sorted(arr)\n",
  "suites": ["small"],
  "created_at": "2026-12-20T00:39:48.907628Z",
  "summary": {
    "suites": ["small"],
    "cases": 19,
    "passed": 19,
    "by_status": {"ok": 19, "wrong_output": 0, "error": 0, "timeout": 0, "skipped": 0},
    "total_time_ms": 0.804,
    "score": 1.362,
    "by_suite": {"small": {"cases": 19, "passed": 19, "time_ms": 0.804, "score": 1.362}}
  }
}
```

One bot's runs, and a wrong suite name:

```bash
curl -s 'localhost:8000/evaluations?bot_id=1' | jq -c '.[] | [.id, .suites, .summary.score]'
```

```text
[1,["small"],1.362]
[8,["small","medium","large"],1.117]
[11,["small"],1.361]
```

```json
{"detail":[{"type":"value_error","loc":["query","suites"],"msg":"unknown suite 'huge'; use small, medium or large"}]}
```

### Delete a bot

`DELETE /bots/{id}` removes the bot and all of its evaluations.

```bash
curl -s -i -X DELETE localhost:8000/bots/1 -H "Authorization: Bearer $TOKEN"
```

```text
HTTP/1.1 204 No Content
x-request-id: 8ac756081051
```

### Health

```bash
curl -s localhost:8000/health
```

```json
{"status": "ok", "bots": 1, "evaluations": 1, "cases_loaded": 57, "evaluator_busy": false}
```

`/health` does not wait for the evaluation lock, so it answers while a run is in progress.

## 4. How evaluation works

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant L as Evaluation lock
    participant H as Harness subprocess
    C->>A: POST /bots/1/evaluations
    A->>A: copy the bot source and version
    A->>L: try to take the lock (no waiting)
    alt lock is held
        A-->>C: 503 with Retry-After
    else lock is free
        loop each input case, until the budget is spent
            A->>H: start python -I harness.py, input line on stdin
            H->>H: set limits, import bot, time sort(arr)
            H-->>A: elapsed ns and the result
            A->>A: compare with the expected output, set the status
        end
        A->>L: release
        A-->>C: 201 with the evaluation
    end
```

**One subprocess per case.** For each input line the server starts `python -I harness.py <bot file>` and sends the raw line on stdin. Sorting is CPU-bound, so async code gives nothing and threads would share one interpreter lock. A subprocess has its own interpreter, and a crash or an endless loop in a bot cannot hurt the server.

**What the times mean.** `time_ms` is the `sort(arr)` call only, measured inside the harness with `perf_counter_ns`. It leaves out Python startup (about 25 to 45 ms here), parsing the input and writing the output. `wall_ms` is the whole subprocess as the server sees it.

**Correctness.** At startup the server computes the expected output for every case. After a run it compares the harness output with that value, in the server process where bot code cannot reach. A fast wrong answer is `wrong_output` and never gets a ratio or a score.

**Statuses.** Each case ends in one of five states:

| Status | Meaning |
| --- | --- |
| `ok` | Correct output |
| `wrong_output` | `sort` returned something other than the sorted list; `detail` says what differs |
| `error` | The bot raised (this includes `RecursionError`), exited, hit a resource limit or defines no `sort`; `detail` holds the last 500 characters of stderr |
| `timeout` | No result within the case time limit; the process group was killed |
| `skipped` | The evaluation time budget was spent before this case started |

**Recursion.** The harness does not change Python's recursion limit, so a bot runs with the default of 1,000 frames. A recursive bot that goes deeper raises `RecursionError`. That case ends as `error`, `detail` holds the end of the traceback, the other cases still run and the evaluation still returns `201`. The server is not affected, because the bot runs in its own process. The inputs make this easy to hit: a quicksort that takes the first element as its pivot goes one frame deeper for each element on sorted input. In a run on 2026-12-20 (Python 3.14) such a bot failed 4 of the 19 small cases and 12 of the 19 medium cases, so it got no score. A merge sort is safe, because its depth is about log2 of the size: 19 frames for 500,000 elements. `examples/quick.py` uses a random pivot for this reason. A bot may call `sys.setrecursionlimit` itself. The same quicksort with a raised limit passed all 19 small cases. The service does not stop that call, and the case timeout and the memory limit still apply.

**Score.** For each case, `ratio` is the bot's time divided by the time of Python's built-in `sorted()` on the same input. The `score` is the geometric mean of the ratios, so 1.0 matches `sorted()` and lower is better. A ratio depends on the machine less than raw time does, and one slow case cannot dominate a geometric mean. `score` and `total_time_ms` are `null` unless every case they cover passed; the same rule applies to each suite in `by_suite`. Compare scores only between evaluations over the same `suites`.

**Known limits of the measurement.** The baseline is the best of 5 `sorted()` runs in the warm server process, and a bot gets one run in a fresh process. On inputs that sort in a few microseconds this shows: `sorted()` itself scores about 1.5 on the small suite and about 1.0 on the large one. One evaluation runs at a time so that two runs do not compete for the CPU.

### Compare versions of one bot

A bot has a `version` that goes up each time a `PUT` changes its source. Each evaluation records the `bot_version` it measured and keeps the source it ran. So the evaluations of one bot are a history of its versions, and `GET /evaluations?bot_id=` puts them side by side. Add `suites=` so that every row covers the same inputs.

This run made a bot from `examples/insertion.py`, evaluated it, replaced the source with `examples/merge.py` and evaluated it again:

```bash
curl -s 'localhost:8000/evaluations?bot_id=1&suites=small' | jq -c '.[] | [.id, .bot_version, .summary.score, .summary.total_time_ms]'
```

```text
[1,1,137.533,275.232]
[2,2,53.479,15.975]
```

Version 2 is faster: the score went from 137.5 to 53.5. Each row also has the `source` of its version, so the code that made a number is always next to the number. In a browser, `http://127.0.0.1:8000/evaluations?bot_id=1` shows the same rows as a ranking, with the source in a tooltip.

A bot keeps only its newest source. An old version cannot be listed without an evaluation, and cannot be run again.

### Memory

The service limits the memory of a bot. It does not measure it, and no response has a memory number. Each case runs with an address-space limit of 1,024 MB. Linux enforces it, and a bot that goes over ends the case as `error`. macOS refuses the limit, and the server logs `limit_not_enforced`.

Peak memory is the next metric to add after time. The change is small: the harness reads `ru_maxrss` after the `sort(arr)` call and adds it to its header line, the evaluator passes it on, and `CaseResult` gets a `peak_memory_kb` field. [docs/data-model.md](docs/data-model.md#memory) has the four steps.

### Data sets

A data set is a suite. A built-in suite is one file, `data/inputs_<name>.txt`, with one case on each line. A user adds a suite at run time with `POST /suites`; see [Suites](#suites).

**Compare across data sets.** Each evaluation has a score for each suite in `summary.by_suite`, and the `v=2` page of `GET /evaluations` shows each bot's best score on each suite in one table. The JSON API does not rank across data sets yet. The `suites` filter keeps evaluations that ran exactly those suites, so an evaluation over all three suites is not in `suites=small`, although it holds a small-suite score. The total `score` of two evaluations over different suites cannot be compared. The fix is a filter such as `covers=small` that keeps every evaluation with a score for that suite and sorts by it. The page code already has this logic. Each case result also has `size` and `time_ms`, so a curve of time against input size needs no new data.

**Add a built-in data set.** Add the file, then add the name in two places:

1. `data/inputs_huge.txt`: one case on each line, integers with commas between them.
2. `SUITE_NAMES` in `app/config.py`.
3. `SUITES` in `app/fillup.py`.

Then run `python -m app.export_openapi` and update the tests that count suites or cases. The loader puts every suite in the store at startup. The evaluator, the scores, the `suites` filter and both pages read the names from the store and need no change. A test fails when the two places do not agree.

[docs/data-model.md](docs/data-model.md#data-sets) has the details and a diagram.

## 5. Security and threat model

Running code that strangers submit is the largest risk in this system. In a real product it would shape the architecture. This MVP limits the damage from accidents and lazy abuse. It is not a sandbox.

| Threat | This MVP | Production answer |
| --- | --- | --- |
| Endless loop or slow bot | Case timeout, CPU limit, evaluation budget | Same, enforced by the sandbox |
| Memory or disk exhaustion | Address-space and file-size limits; macOS does not enforce the memory limit, and the server logs that | cgroup limits |
| Bot crashes | Process isolation; recorded as `error` | Same |
| Bot starts other processes or a fork bomb | The harness sets the process limit to 0, so `fork` and `subprocess` fail (on Linux this also stops new threads); the process group is killed after every case as a second line | PID namespace; destroy the sandbox after the run |
| A web page open in the developer's browser calls the local API (DNS rebinding or a cross-site request) and submits code | `Host` allow-list and an exact same-origin check on `Origin` | Authentication on every route |
| Another site frames `/scalar`, which shares the API's origin, and tricks a click on **Send** | `X-Frame-Options: DENY` and `frame-ancestors 'none'` on every response; `Cache-Control: no-store` keeps the edit token out of caches | Same, plus a full Content Security Policy |
| Bot reads server secrets from the environment | The subprocess gets an empty environment apart from `PATH` | Worker hosts that hold no secrets |
| Bot reads or writes files the server user can reach | Not defended | Read-only root file system, unprivileged user |
| Bot keeps a file from one case to the next, so its cases are not independent | Not defended: the cases of one evaluation share a working directory, and a file that the bot writes there (16 MB at most) stays for its later cases. The server deletes the directory after the evaluation, so nothing reaches another bot or another evaluation | A new directory, or a new sandbox, for each case |
| Bot uses the network | Not defended | No network interface in the sandbox |
| Bot forges its own time (it shares a process with the harness) | Not defended; `wall_ms` is the cross-check | Time the bot from outside its process |
| Bot forges the rest of the harness header to flood the log or the stored result | Only the four limit names the harness sets reach the log; a type name is cut to 40 characters | Read results from outside the bot's process |
| Someone overwrites or deletes another person's bot | Edit token | Accounts, sessions, audit log |
| Someone floods the single evaluator | `503` with `Retry-After`; no rate limit | Queue, quotas, rate limits |
| Oversized or malformed submissions | 100 KB limit counted in bytes, UTF-8 and syntax checks | Same, plus a body limit at the proxy |
| Bots and evaluations fill server memory | Not defended: every bot and evaluation stays in memory until a restart, with no cap on the count, and any local caller can create more; a restart clears them | A database with retention limits and per-user quotas |

In production the API would only store bots and queue jobs. Workers on separate hosts would run each bot in a throwaway container or microVM (gVisor, Firecracker) with no network, a read-only file system, an unprivileged user and cgroup limits.

## 6. Design decisions and trade-offs

[docs/data-model.md](docs/data-model.md) describes the data model: the entities, how they relate, the rules that protect them and why the model has this shape, with two diagrams.

![The data model](docs/data-model.svg)

| Topic | Choice | Why | Alternative considered |
| --- | --- | --- | --- |
| What a bot is | Python source with `sort(arr)`, run by the server | Smallest way to meet "users submit their own code" | A `language` field, file upload, a URL the server calls |
| Isolation | One subprocess per input case | CPU-bound work: async does not help and threads share the GIL; timeouts and crash isolation come with it | Running bot code in the API process or a thread |
| Results | `Evaluation` is its own resource with one `CaseResult` per input line | Keeps history and shows where each algorithm is strong or weak | Results embedded on the bot |
| Execution | Synchronous `POST` that returns the finished evaluation | Smallest option; one run at a time gives clean timing | `202` plus a job queue (the next step) |
| Timing | The harness times only `sort(arr)` | Removes interpreter startup and I/O from the number | Wall clock only |
| Score | Geometric mean of the ratio to `sorted()` | Less machine-dependent than raw time | Raw total time |
| Correctness | Compared in the server against precomputed output | A fast wrong answer must never rank above a slow correct one | Checking only that the output is non-decreasing |
| Bounded requests | 5 s per case and 60 s per evaluation, the rest `skipped` | A synchronous request needs a known upper limit | Per-case timeout only |
| Concurrency | Non-blocking evaluation lock; `503` when busy | Accurate timing and a clear answer to the client | A blocking lock that queues requests invisibly |
| Thread safety | Handlers are plain `def` and run in a threadpool; the store guards its state with one lock and returns copies; the evaluator works on a snapshot | CRUD and `/health` stay responsive during a run; a `PUT` during a run cannot change what is measured | `async def` handlers, which would block the event loop |
| Ownership | An edit token returned once; `PUT` and `DELETE` need it | Nobody can overwrite another person's bot, with no account system | Accounts (later); a client-set user header, which anyone can fake |
| Versions | `version` goes up when the source changes; an evaluation records `bot_version` and keeps the source it ran | Old results stay tied to the code that produced them, and one bot's versions can be compared | Each version as its own resource, `/bots/{id}/versions` |
| Encoding | Decode at the edge, `str` inside, UTF-8 bytes on disk and on every pipe | The interpreter parses the same bytes the user sent; no locale surprises | Text-mode files with the default encoding |
| Storage | In memory, behind a `Store` class | Smallest option; one file to change for SQLite | SQLite, JSON files |
| Errors | FastAPI's default shapes; validation errors do not echo the input | Already in the OpenAPI schema; a 100 KB source is not sent back | A custom error envelope |
| Unknown body fields | Refused with `422` | A typo such as `suite` would otherwise run all three suites, and a client would come to depend on fields being ignored | Ignore them, the Pydantic default |
| Lists | Every item, oldest first, as a plain JSON array | The store is in memory, local and cleared on restart, so lists stay small; `limit` and `offset` can be added later as optional parameters without breaking a client | `limit` and `offset` now; a `{data, pagination}` envelope |
| Path parameters in the docs | Each `bot_id` and `evaluation_id` has the example `1` | Scalar fills it in, so a test request never goes out with an empty path parameter; a test fails if a path parameter has no example; the query filters of `GET /evaluations` have none, so no filter is sent by default | Leave the field empty |
| Created resources | `201` with a `Location` header | Points to the new resource; the move to `202` with `Location` stays an addition | Body only |
| Retries | No idempotency key; the README says which routes are safe to send again | A key that the server accepts but does not fully honor is worse than none | An `Idempotency-Key` header stored with the result |
| Startup | uvicorn calls the `create_app` factory (`--factory`); there is no module-level `app` | Importing `app.main` does not build the app and load the 57 cases, so the tests and the OpenAPI export start in 0.2 s instead of 1.2 s | `app = create_app()` at module level |
| Observability | Standard `logging`, request ids, `/health` | A service that runs strangers' code needs a record of who ran what | Metrics and tracing (later) |

Two edge cases changed the code. A JSON body with a lone surrogate (`"\ud800"`) made FastAPI's default validation handler fail with a `500`, so the service has its own handler and a test for it. Limits are set inside the harness and not with `preexec_fn`, which Python documents as unsafe in a threaded program. A local-only server is still reachable from the browser on the same machine, so the service checks `Host` and `Origin`.

### Code layout

```text
app/
  main.py           routes only; handlers call the store or the evaluator
  models.py         Pydantic models, the source check and the check on suite lines
  store.py          in-memory Store with its lock: bots, suites with their cases, evaluations, id counters, name generator
  auth.py           edit token: create, hash, verify; the require_owner dependency; the local-only guard; the security headers
  suite.py          builds the cases of a suite (expected output, sorted() baselines); reads the built-in input files
  evaluator.py      evaluation lock, run loop, harness call, status mapping, score
  harness.py        the only code that runs in the bot's process
  observability.py  logging, request-id middleware, 422 and 500 handlers
  pages.py          the two pages a browser gets from GET /evaluations
  docs.py           OpenAPI title, description and tags; documented error responses; the Scalar page; the robot favicon
  export_openapi.py writes docs/openapi.json
  seed.py           loads the example bots into a running server
  fillup.py         runs every seeded bot on all three suites, for more test data
  config.py         Settings dataclass; the environment sets the defaults
data/               the three input files of the built-in suites
examples/           eleven example bots; section 2 lists them
start.sh            starts the development server; x or Ctrl+C stops it
seed.sh             loads the example bots and their evaluations; safe to run again
fillup.sh           adds an evaluation over all three suites for each seeded bot
add_suite.sh        loads a client's data file as a suite; "uniq" from client_data/inputs_uniq.txt by default
client_data/        the clients' data files for add_suite.sh, one case on each line
docs/               openapi.json (exported OpenAPI document), scalar.png, client-data.md (load a client's data file as a suite), data-model.md (the data model, with data-model and data-sets as .excalidraw and .svg), api.excalidraw and api.svg, first-run-flow.excalidraw and bot-and-evaluation-flow.excalidraw (open at excalidraw.com), ai-skills.md (the AI skills used)
tests/              64 tests through the HTTP API, with real subprocesses and no mocks
runs/               an evaluation saved from a real run
```

`create_app(settings)` builds an app from a `Settings` object. uvicorn calls it with no argument (`--factory`), so the settings come from the environment. The tests call it with tiny inputs and short limits.

## 7. What I'd do next

- A real sandbox: a container or microVM per run with no network, on worker hosts apart from the API.
- Asynchronous evaluation: `202` with a `Location` header, a `status` field and a job queue in place of the lock.
- User accounts in place of edit tokens, with an audit log.
- Rate limits and quotas per submitter.
- Metrics (evaluation duration, status counts, queue depth, `503` rate), tracing and JSON logs.
- Timing from outside the bot's process, so a bot cannot forge `time_ms`.
- Several runs per case and the median, to reduce noise on small inputs.
- SQLite behind the same `Store` methods, which also lifts the one-worker limit, with `limit` and `offset` on the list routes once stored data outlives a restart.
- A leaderboard ranked by `score`, filtered by `suites`, and a `covers=` filter to rank one suite across every evaluation that ran it.
- Peak memory for each case, next to `time_ms`.
- Data sets as a resource, so that a user can upload one.
- A `language` field with an interpreter map, a client-set timeout with a server cap, and `PATCH` for partial updates.

## 8. AI tools used

I used Claude Code (Anthropic) through the whole task: to challenge and refine the design plan, to work review feedback from two colleagues into that plan, and to write the code, the tests and this README from the plan. I leveraged Gemini Neon to consult with for skills auditing of the codebase. I made the design decisions, and I ran the service and the tests. The example responses and timings in this README come from real runs. [docs/ai-skills.md](docs/ai-skills.md) lists the project-scoped skills and what each one changed.
