# Sort Bot Evaluation API: MVP Plan

Status: Built in `MVP/`, and updated on 2026-12-19 to match the code. The expert feedback changed decisions 2, 3, 6, 15, 16, 17 and 18 and added 19 to 22. Reviews after the build changed 16, 17 and 18 and added 23 to 28; they also updated the layout, tests, status codes, evaluation flow and threat model below. README section 6 is the reviewer-facing copy of the decision table.

## Goals

Each goal comes from the brief. The right-hand column names the part of the MVP that meets it.

| # | Goal from the brief | How the MVP meets it |
| --- | --- | --- |
| G1 | Users submit their own sorting code | `POST /bots` with Python source that defines `sort(arr)` |
| G2 | CRUD for bots | `POST`, `GET`, `GET` list, `PUT`, `DELETE` on `/bots` |
| G3 | Run bots against the provided inputs and record time to solve | `POST /bots/{id}/evaluations` runs each input line in a subprocess and stores per-case time and status |
| G4 | Basic validation and error handling | Pydantic models, a submit-time syntax check, 401, 403, 404 and 422 responses, timeouts, crash capture, correctness check, logged 500s |
| G5 | Docs: run steps, API with examples, evaluation approach, design trade-offs, AI tools used | README built from this plan |
| G6 | Git repository | One repo, small layout |

Not in scope: user accounts and login (a per-bot edit token covers ownership), a real sandbox (the MVP limits the subprocess and documents the gap), a database, async jobs, a UI, leaderboards, multiple languages, metrics and tracing.

## Expert feedback and how the plan answers it

Source: `.claude/docs/EXPERT-FEEDBACK.md`. Each concern maps to a decision, so nothing is answered only in conversation.

| Concern | From | Answer in this plan |
| --- | --- | --- |
| Reviewers care about design decisions more than Python | JC | The decision table stays the centre of the README; every choice lists what was rejected |
| Thread safety | JC | Decision 20: handlers run in a threadpool, so the `Store` guards its state with one lock and the evaluator works on a snapshot |
| Arbitrary code execution | JC, JR | Decision 21 limits the subprocess; the threat model section says plainly what is and is not defended |
| Error handling | JC | Decisions 10, 14 and 15, plus a syntax check at submit (decision 3 details) and a logged, generic `500` (decision 22) |
| Who is the submitter? Anyone can overwrite a bot with slow code | JR | Decision 19: an edit token returned once at creation is required for `PUT` and `DELETE`; decision 12 already ties each evaluation to a `bot_version` |
| Logging | JR | Decision 22: one log line per request and per evaluation, with a request id |
| Observability | JR | Decision 22: `X-Request-ID`, `GET /health`; metrics and tracing are named next steps |
| Security is a red flag in real life; say so | JR | README section 5 opens with a warning; the threat model lists what production needs |
| UTF-8 "byte sandwich" for source | JR | Decision 3 details: decode at the edge, hold `str`, encode to UTF-8 bytes on write, bytes on every pipe and file |
| Subprocess is right: sorting is CPU-bound, async does not help, threads share the GIL | JR | The stated reason in decisions 2 and 6 |

Estimated extra build time: about 45 minutes (tokens 15, logging and health 15, subprocess limits and encoding 15). If time runs short, keep 20, 22 and the decision 3 details, and cut 19 first; then document ownership as a known gap.

## Decisions

| # | Topic | Choice | Why | Rejected |
| --- | --- | --- | --- | --- |
| 1 | Scope | The smallest thing that meets the brief | 2 to 3 hour target; the code must be easy to change in a live session | Reusing earlier attempts |
| 2 | What a bot is | An executable program that the server runs, one subprocess per input line | Sorting is CPU-bound: async gives nothing and threads share one GIL, so each run gets its own interpreter; timeouts and crash isolation come free from `subprocess` | Bot owns its own runs; external program or URL; running bot code in the API process or a thread |
| 3 | Submission | JSON `{name?, source}`, Python only; `source` is UTF-8 text that must parse | Smallest way to meet "users submit their own code"; a syntax error is caught at submit, not at evaluation | `language` field (later), file upload, raw command |
| 4 | Framework | FastAPI with Pydantic | Validation, 422 errors and OpenAPI docs with no extra code | Flask, standard library `http.server` |
| 5 | Results | A separate `Evaluation` resource with one `CaseResult` per input line | Keeps history; a real second resource for data modeling | Embedded on the bot; not stored |
| 6 | Execution | Synchronous; `POST` returns `201` with the full evaluation; every handler is a plain `def` | One evaluation at a time gives accurate timing; a `def` handler runs in the threadpool, so the event loop stays free and CRUD and `/health` answer during an evaluation | `async def` handlers (would block the loop); `BackgroundTasks` with `202` (documented next step); job queue |
| 7 | Inputs | Optional `suites` list, default all three | Shows how time grows with size; fast iteration on `small` | Always all 57; one required suite |
| 8 | Timing | A fixed `harness.py` subprocess imports the bot and times only the `sort(arr)` call with `perf_counter_ns` | Removes Python startup (about 20 ms) and I/O from the measured time | Wall clock only; baseline subtraction; bot reports its own time |
| 9 | Timeouts | 5 s per case, 60 s budget per evaluation, leftover cases marked `skipped` | Bounds a synchronous request; 6x headroom for a pure Python n log n sort on 500k | Per-case timeout only; client-set timeout (later) |
| 10 | Correctness | Server compares the harness output to an expected value computed once at startup | Catches lost or added elements; the check runs where bot code cannot reach it | Check inside the bot process; non-decreasing check only |
| 11 | Storage | In-memory `Store` class; source written to a temporary directory only during an evaluation | Smallest option; one file to change for SQLite later | SQLite (later); JSON files |
| 12 | Bot lifecycle | `PUT` with `source` required and `name` optional (omitted keeps the name); `version` goes up when `source` changes; evaluations record `bot_version`; delete cascades; names are not unique | Old evaluations stay correct; no orphan records | `PATCH`; source snapshot on each evaluation; `409` on delete |
| 12a | Bot names | Optional; when omitted, the server picks a random health-themed name such as `Triage Pivot-17` | Cosmetic, for a UI only; never used for identity or logic | Required unique names |
| 13 | Summary | Status counts, a per-suite breakdown, `total_time_ms`, and a `score`; each time and the score are `null` unless every case they cover passed | A fast wrong answer must never rank above a slow correct one; per-suite numbers show how time grows with size | Counts and total only |
| 13b | Score | Geometric mean over cases of `bot_ns / builtin_ns`; 1.0 matches `sorted()`, lower is better; each case also stores its `ratio` | Depends on the machine less than raw time does; one bad case cannot dominate; per-case ratios show where each algorithm is strong or weak | Geometric mean of raw time; arithmetic mean of ratios |
| 14 | Errors and ids | FastAPI default errors (`{"detail": ...}` for 401, 403 and 404, list of field errors for 422); integer ids from a per-type counter | Idiomatic and already in the OpenAPI schema with no extra code; readable curl examples; `int` path parameters validate for free | Custom envelope; RFC 9457 problem details; UUID4; prefixed ids |
| 15 | Concurrency | One non-blocking evaluation lock; a busy evaluator returns `503` with `Retry-After: 5`; CRUD never waits for the evaluation lock and takes only the short `Store` lock (decision 20); a bot deleted mid-run returns `404` and the result is discarded | Keeps timing accurate; the response time has a known limit; the client learns why it was refused | Blocking lock; no lock |
| 16 | Layout | Flat `app/` package with one module per concern; `data/` committed; four example bots; `requirements.txt`; environment variables override config; `start.sh` for development; the exported OpenAPI document in `docs/` | Each file answers one question; most live-coding changes touch one or two files; it runs right after cloning | Two files; layered routers, services and repositories |
| 17 | Tests | 42 pytest tests, mostly through `TestClient` with the real harness subprocess, tiny fixture inputs and short limits; pure functions are tested directly, and `monkeypatch` is used only to force a `500`; app factory `create_app(settings)` with a frozen `Settings` dataclass whose defaults come from the environment | A fast safety net for the live session; proves every behavior the README claims | No tests; broad per-module coverage |
| 18 | README | One `README.md`, about 450 lines, with eight sections; example responses captured from real runs; one Mermaid sequence diagram | Easiest for a reviewer; covers every item the brief asks for; real numbers match what a reviewer sees | Separate `DESIGN.md`; relying on `/docs` alone |
| 19 | Ownership | `POST /bots` returns an `edit_token` once; `PUT` and `DELETE` need `Authorization: Bearer <token>`; reads and evaluations stay open | Answers "who is the submitter" without accounts: nobody else can overwrite or delete a bot, in about 20 lines | Accounts and login (later); a client-set `X-User` header (anyone can fake it); no ownership |
| 20 | Thread safety | One `threading.Lock` inside `Store` around every read and write; the evaluator copies the bot's source and version under that lock, then runs without it; one server process | Handlers run on threadpool threads, so the id counters and dicts are shared state; a snapshot means a `PUT` during a run cannot change what is being measured | No lock ("the GIL will do"); a lock per bot; `asyncio.Lock` (wrong tool for threads) |
| 21 | Subprocess limits | Isolated interpreter (`-I`), scrubbed environment, temporary working directory, own process group killed on timeout, CPU, memory and file-size limits set by the harness, output to size-capped files | Cheap damage control for accidents and lazy abuse; this is not a sandbox and the README says so | No limits; a container or microVM per run (the production answer, outside a 3 hour budget); `preexec_fn` (unsafe with threads) |
| 22 | Logging and health | Standard `logging`, one `key=value` line per request and per evaluation, a request id on each line and in `X-Request-ID`; `GET /health`; unhandled errors logged with a traceback and returned as a generic `500` | You cannot operate a service that runs strangers' code without a record of who ran what and how it ended; no new dependency | `print`; structured JSON logs, Prometheus metrics, OpenTelemetry (next steps) |
| 23 | Unknown body fields | `BotIn` and `EvaluationIn` refuse unknown fields with `422` (`extra="forbid"`) | A typo such as `suite` for `suites` would otherwise run all three suites; no client comes to rely on a field that does nothing | Ignoring unknown fields, the Pydantic default |
| 24 | Lists | `GET /bots` and `GET /bots/{id}/evaluations` return every item, oldest first, as a plain array; a test pins the order | The store is in memory, local and cleared on restart, so lists stay small; `limit` and `offset` can be added later as optional parameters without breaking a client | `limit` and `offset` now (tried and dropped: more than this scale needs, and an empty `?limit=` from a docs page gave `422`) |
| 25 | Created resources | Both `201` responses carry a `Location` header: `/bots/{id}` and `/evaluations/{id}` | Points to the new resource; the later move to `202` with `Location` becomes an addition and not a breaking change | Body only, as this plan first said |
| 26 | Path parameters in the docs | Every `bot_id` and `evaluation_id` has the OpenAPI example `1` | Scalar fills it in, so a test request from the docs page never goes out with an empty path | No example |
| 27 | Retries | No idempotency key; the README says which routes are safe to send again | A key that the server accepts but does not fully honor is worse than none | An `Idempotency-Key` header stored with the result |
| 28 | Startup | No module-level `app`; uvicorn calls the factory with `uvicorn app.main:create_app --factory` | Importing `app.main` no longer builds the app and loads the 57 cases, so the tests and the OpenAPI export start in 0.2 s instead of 1.2 s | `app = create_app()` at module level |

### Decision 3 details

Encoding follows the "byte sandwich": decode bytes at the edge, work with `str` inside, encode back to bytes on the way out.

- In: the JSON body is UTF-8 by definition, and FastAPI decodes it to `str`.
- Validate, in this order, each failure a `422`: `source` is not empty; `source.encode("utf-8")` succeeds (a lone surrogate from an escape such as `\ud800` fails here); the encoded length is at most `max_source_bytes`, counted in bytes and not characters; there is no NUL character; `ast.parse(source)` succeeds. `ast.parse` only parses and never runs the code. Catch `SyntaxError`, `ValueError` and `RecursionError`, and put the line number in the message.
- The check does not require a top-level `def sort`, because `sort = sorted` is a valid bot. A missing or non-callable `sort` shows up at evaluation as `error` with a clear `detail`.
- Out: write the bot with `Path.write_bytes(source.encode("utf-8"))`. Never use the locale default encoding. Python reads source files as UTF-8, so the bytes on disk are what the interpreter parses.
- Pipes and files to the subprocess are bytes. Input files are read in binary mode and each raw line goes to stdin unchanged. The harness writes its result as bytes through a private handle on the original stdout. The stderr tail is decoded with `errors="replace"` so a bot cannot crash the server with invalid bytes.

### Decision 10 details

- `sort` must return a list. A return of `None` is `wrong_output` with the detail "sort() returned None; return the sorted list".
- Each `CaseResult` has a `detail` field. It is empty for `ok`, holds the last 500 characters of stderr for `error`, and gives a short reason for `wrong_output`.
- The harness sends the bot's own `print()` output to stderr, so it cannot break the harness output.
- A return that is not a list is `wrong_output` with the detail "sort() returned <type>; return a list". The type name is cut to 40 characters, because the bot can write the harness header itself.

### Decision 13b details

- Baseline: at startup, time `sorted(values)` for every case in the API process with `perf_counter_ns`, best of 5. This takes about 1.5 s and needs no subprocess. It is a little less like-for-like than running `sorted()` through the harness; the README says so.
- Guard: use `max(ns, 1)` so a zero reading cannot divide by zero.
- A score is only strictly comparable between evaluations over the same `suites`, so the summary repeats `suites`.

### Decision 19 details

- The token is `secrets.token_urlsafe(32)`. The store keeps only its SHA-256 hash and compares with `hmac.compare_digest`.
- The token appears in the `POST /bots` response and nowhere else: not in `GET`, not in lists, not in logs. A lost token cannot be recovered; the bot stays readable but can no longer be changed.
- No `Authorization` header, or one that is not `Bearer`, gives `401` with `WWW-Authenticate: Bearer`. A wrong token gives `403`. A missing bot gives `404` before the token is checked, because bot ids are public anyway.
- A `require_owner` FastAPI dependency does the check, so the two protected routes each gain one parameter.
- Evaluations stay open on purpose. A run cannot change a bot, and each result records the `bot_version` it measured, so a stranger cannot make a bot look slow. A stranger can keep the single evaluator busy; the answer to that is rate limiting, which is a next step.
- The token proves ownership of one bot. It does not identify a person. Real accounts would replace the token with a user id on the bot and the same dependency.

### Decision 20 details

- The `Store` lock is held only for dict and counter operations, never across a subprocess call.
- `Store` methods return copies (Pydantic `model_copy`), so a handler never serializes an object that another thread is changing.
- The evaluation lock stays a separate `threading.Lock` taken with `acquire(blocking=False)` and released in `finally`.
- Both locks and the store live in one process. The README says to run one worker (`uvicorn app.main:create_app --factory`, no `--workers`), and names a database plus a queue as the way to scale past that.

### Decision 21 details

- Command: `sys.executable -I harness.py <bot path>`. `-I` ignores `PYTHON*` environment variables and the user site directory, and keeps the working directory off `sys.path`. The harness loads the bot by path with `importlib`.
- `env` holds only what the interpreter needs, so server secrets in the environment do not reach bot code. `cwd` is the per-evaluation temporary directory.
- `start_new_session=True` puts the run in its own process group. On timeout the server kills the group, so children the bot started die too.
- The harness calls `resource.setrlimit` before it imports the bot: CPU seconds (`case_timeout_s` plus 1), address space (`memory_limit_mb`), file size (`max_output_bytes`), and a process count of 0 so the bot cannot fork. A non-root process cannot raise a hard limit again. Limits are set in the harness and not through `preexec_fn`, which is unsafe in a threaded server. Any limit the platform refuses is skipped and logged once. macOS refuses the address-space limit, so the server logs `limit_not_enforced limit=RLIMIT_AS` there.
- stdout and stderr go to files in the temporary directory, not pipes. The file-size limit caps them, the server reads the result and only the stderr tail, and there is no pipe deadlock.
- A case that hits a limit is an `error` or a `timeout` for that case. It is never a server failure.

### Decision 22 details

- A small middleware creates a request id, stores it in a `ContextVar`, and adds it to the response as `X-Request-ID`. It logs `method`, `path`, `status` and `duration_ms` once per request.
- The evaluator logs the start, each case that is not `ok` (suite, line, status), and the end (bot id, version, status counts, score, duration). Bot create, update and delete log the bot id and version.
- The service never logs bot source, edit tokens or the `Authorization` header.
- An unhandled exception is logged with its traceback and request id. The client gets `500` with `{"detail": "Internal Server Error", "request_id": ...}` and no stack trace.
- `GET /health` returns `status`, counts of bots and evaluations, the number of cases loaded, and `evaluator_busy`. It takes no evaluation lock, so it answers while a run is in progress.
- Log level comes from `SORTBOT_LOG_LEVEL`.

## Threat model

Running code that strangers submit is the largest risk in this system. In a real product it would be a red flag that shapes the architecture. The MVP is safe to run on a developer laptop bound to `127.0.0.1`, and not safe to put on the internet. The README says this before it says anything else about design.

| Threat | MVP | Production answer |
| --- | --- | --- |
| Infinite loop or slow bot | Per-case timeout, CPU limit, evaluation budget | Same, enforced by the sandbox |
| Memory or disk exhaustion | Address-space and file-size limits; macOS refuses the memory limit, and the server logs that | cgroup limits |
| Bot crashes | Process isolation; recorded as `error` | Same |
| Bot starts other processes or a fork bomb | Process limit of 0 set by the harness; process group killed after every case | PID namespace; the whole sandbox is destroyed after the run |
| A web page in the developer's browser calls the local API (DNS rebinding, cross-site request) | `Host` allow-list and an exact same-origin check on `Origin` | Authentication on every route |
| Another site frames `/scalar`, which shares the API's origin, and tricks a click on **Send** | `X-Frame-Options: DENY` and `frame-ancestors 'none'` on every response; `Cache-Control: no-store` keeps the edit token out of caches | Same, plus a full Content Security Policy |
| Bot reads server secrets from the environment | Scrubbed `env` | Separate worker hosts that hold no secrets |
| Bot reads or writes files the server user can reach | Not defended | Read-only root file system, unprivileged user, empty scratch directory |
| Bot uses the network | Not defended | No network interface in the sandbox |
| Bot forges its own time: it shares a process with the harness, so it can patch the clock or print a fake result and exit | Not defended; `wall_ms`, measured by the server, is the cross-check a human can read | Time from outside the bot's process and reject results where `time_ms` and `wall_ms` disagree |
| Bot forges the rest of the harness header to flood the log or the stored result | Only the four limit names the harness sets reach the log; a type name is cut to 40 characters | Read results from outside the bot's process |
| Someone overwrites or deletes another person's bot | Edit token (decision 19) | Accounts, sessions, audit log |
| Someone floods the single evaluator | `503` with `Retry-After`; no rate limit | Queue, per-user quotas, rate limits |
| Oversized or malformed submissions | 100 KB limit in bytes, UTF-8 and syntax checks | Same, plus a request body limit at the proxy |
| Bots and evaluations fill server memory | Not defended: every bot and evaluation stays in memory until a restart, with no cap on the count, and any local caller can create more | A database with retention limits and per-user quotas |

The production shape: the API only stores bots and queues jobs. Workers on separate hosts run each bot in a throwaway container or microVM (gVisor, Firecracker) with no network, a read-only file system, an unprivileged user and cgroup limits.

## Layout

```text
MVP/
  app/
    main.py           routes only; handlers call store or evaluator
    models.py         Pydantic models: BotIn, Bot, BotCreated, EvaluationIn, Evaluation, CaseResult, Summary
    store.py          in-memory Store with its lock, id counters, random name generator
    auth.py           edit token: create, hash, verify; the require_owner dependency; the local-only guard; the security headers
    suite.py          load input files, expected output, sorted() baselines
    evaluator.py      evaluation lock, run loop, harness call, status mapping, ratio and score
    harness.py        the only code that runs in the subprocess; sets resource limits
    observability.py  logging setup, request-id and request-log middleware (which also builds the 500 response), 422 handler
    docs.py           OpenAPI metadata, documented error responses, the Scalar page at /scalar, the robot favicon
    export_openapi.py writes docs/openapi.json, the committed OpenAPI document
    config.py         constants and data directory, overridable by environment variable
  data/               inputs_small.txt, inputs_medium.txt, inputs_large.txt
  examples/           builtin.py, merge.py, bubble.py, broken.py
  docs/               openapi.json, api.excalidraw and api.svg, ai-skills.md, scalar.png
  runs/               an evaluation saved from a real run
  tests/
  start.sh            starts the development server and restarts it when app/ changes
  README.md
  requirements.txt
```

Example bots: `builtin.py` returns `sorted(arr)` and should score about 1.0; `merge.py` is a reference merge sort; `bubble.py` shows `timeout` and `skipped`; `broken.py` drops an element to show `wrong_output`.

`config.py` holds a frozen `Settings` dataclass (see Settings below). `main.py` exposes `create_app(settings=None)` and no module-level `app`; uvicorn calls the factory (decision 28).

`requirements.txt`: `fastapi`, `uvicorn`, `pytest`, `httpx2`, each pinned to the tested version. `httpx2` replaces `httpx` because the current Starlette test client imports it first and warns that plain `httpx` is deprecated. Tokens, logging, resource limits and syntax checks all use the standard library.

## Tests

The fixture writes three short lines per suite to a temporary directory and sets `case_timeout_s=0.5` and `budget_s=2`. The suite should run in about 6 s.

| Area | Tests |
| --- | --- |
| Bot CRUD | Create, get, list; `PUT` raises `version` on a source change but not on a rename; delete cascades to evaluations; a random name when none is given |
| Ownership | `PUT` and `DELETE` give `401` with no token and `403` with a wrong one; the right token works; `edit_token` appears only in the create response |
| Errors | `404` for a missing bot or evaluation; `422` for empty source, a syntax error, an unknown suite, an unknown body field, a non-integer id |
| Encoding | A bot whose source holds non-ASCII text (a comment and a string) comes back byte-for-byte equal and evaluates `ok`; the size limit counts bytes |
| Evaluation statuses | `builtin` gives all `ok` and a non-null score; `broken` gives `wrong_output`; a `raise` gives `error` with stderr in `detail`; `while True` gives `timeout`; budget exhaustion gives `skipped`; a bot that floods stderr gives a bounded `detail` |
| Concurrency | `503` while the test holds the evaluation lock; 50 creates from a thread pool give 50 distinct ids; a `PUT` during a run leaves the evaluation on the old `bot_version` |
| Observability | Every response has `X-Request-ID`; `GET /health` reports `evaluator_busy`; an evaluation writes a log line with the bot id and no source |
| Pure functions | Geometric-mean score, including `null` when a case fails; name generator with a fixed seed; token hash and verify |
| API contract | Both `201` responses carry `Location`; lists come back oldest first; the suite and status names match the API types; the committed OpenAPI document is current and every path parameter has an example; the docs pages and the favicon load |
| Security | Other hosts and lookalike origins are refused; every response, including `400`, `403`, `404` and `500`, carries the security headers; a bot cannot start another process; a bot that forges the harness header cannot add log lines or store a long `detail` |

## Data model

```text
Bot
  id, name, source, version, created_at, updated_at
  token_hash      stored only; never returned

BotCreated        Bot plus edit_token; the POST /bots response only

Evaluation
  id, bot_id, bot_version, suites, created_at, summary, results[]

CaseResult
  suite      small | medium | large
  line       1..19
  size       number of elements
  status     ok | wrong_output | error | timeout | skipped
  time_ms    sort() call only, from the harness
  wall_ms    whole subprocess, from the server
  ratio      time_ms / sorted() baseline for this case; null unless ok
  detail     empty when ok

Summary
  suites, cases, passed, by_status {status: count}
  total_time_ms   null unless every case passed
  score           geometric mean of ratio; null unless every case passed
  by_suite        {suite: {cases, passed, time_ms, score}}; time_ms and score null unless the suite fully passed
```

Ids are integers from a per-type counter, starting at 1.

## Endpoints

| Method | Path | Body | Token | Success |
| --- | --- | --- | --- | --- |
| `POST` | `/bots` | `{name?, source}` | no | `201`, with `edit_token` |
| `GET` | `/bots` | none | no | `200` |
| `GET` | `/bots/{id}` | none | no | `200` |
| `PUT` | `/bots/{id}` | `{name?, source}` | yes | `200` |
| `DELETE` | `/bots/{id}` | none | yes | `204` |
| `POST` | `/bots/{id}/evaluations` | `{suites?}` | no | `201` |
| `GET` | `/bots/{id}/evaluations` | none | no | `200` |
| `GET` | `/evaluations/{id}` | none | no | `200` |
| `GET` | `/health` | none | no | `200` |

### Status codes

| Situation | Response |
| --- | --- |
| `POST /bots` | `201` with the bot, its `edit_token` and a `Location` header |
| `POST /bots/{id}/evaluations` | `201` with the evaluation and a `Location` header |
| Missing bot on any `/bots/{id}` route, including its evaluations list | `404` |
| Missing evaluation | `404` |
| `PUT` or `DELETE` with no bearer token | `401` with `WWW-Authenticate: Bearer` |
| `PUT` or `DELETE` with the wrong token | `403` |
| Bad body, unknown body field, unknown suite, non-integer id | `422` |
| `source` over 100 KB, not valid UTF-8, holding NUL, or not valid Python syntax | `422` with the reason |
| `DELETE /bots/{id}` | `204`, no body |
| Bot crashes, times out, hits a resource limit or returns a wrong answer | Still `201`; recorded in the case `status` |
| Another evaluation is running | `503` with `Retry-After: 5` |
| Bot deleted while its evaluation runs | `404`; the result is discarded |
| Unhandled server error | `500` with `request_id`; traceback in the log only |
| `Host` header not in the allow-list | `400` with a plain-text body from Starlette's `TrustedHostMiddleware` |
| `Origin` that is not this server's own origin | `403` |

Every response carries `X-Request-ID` and the security headers: `X-Frame-Options: DENY`, `Content-Security-Policy: frame-ancestors 'none'`, `X-Content-Type-Options: nosniff` and `Cache-Control: no-store`. The list routes return every item, oldest first.

## Evaluation flow

1. At startup, read the three input files in binary mode. For each line, keep the raw bytes, compute the expected sorted output, and time `sorted()` on it (best of 5) as the baseline.
2. On `POST /bots/{id}/evaluations`, try the evaluation lock without waiting; if it is held, return `503`. Otherwise copy the bot's source and `version` under the `Store` lock, log the start, and write the source as UTF-8 bytes to a temporary directory.
3. For each selected case, if the 60 s budget is spent, record `skipped`. Otherwise run `sys.executable -I harness.py <bot path>` in its own process group, with a scrubbed environment, the temporary directory as `cwd`, the raw line on stdin, stdout and stderr sent to files, and a 5 s timeout. On timeout, kill the process group.
4. The harness sets its resource limits, parses stdin, imports the bot, times `sort(arr)`, and writes the elapsed nanoseconds and the result in a fixed format.
5. The server records `wall_ms` and compares the output to the expected value. It then sets the status: `timeout` if the subprocess was killed, `error` on a non-zero exit, `wrong_output` on a mismatch, and `ok` otherwise. It logs each case that is not `ok`. The bot can write the harness header itself, so only known limit names from it reach the log, and a type name is cut to 40 characters.
6. The server computes each case's `ratio`, builds the summary and score, releases the evaluation lock in `finally`, and logs the end. If the bot was deleted during the run, it returns `404`. Otherwise it stores the evaluation and returns `201`.

## Settings

Fields of the `Settings` dataclass in `config.py`.

| Field | Default | Environment variable |
| --- | --- | --- |
| `data_dir` | `./data` | `SORTBOT_DATA_DIR` |
| `case_timeout_s` | 5 | `SORTBOT_CASE_TIMEOUT_S` |
| `budget_s` | 60 | `SORTBOT_BUDGET_S` |
| `log_level` | `INFO` | `SORTBOT_LOG_LEVEL` |
| `allowed_hosts` | `localhost`, `127.0.0.1` | `SORTBOT_ALLOWED_HOSTS` |
| `max_source_bytes` | 100,000 | none |
| `memory_limit_mb` | 1,024 | none |
| `max_output_bytes` | 16,000,000 | none |
| `stderr_tail_chars` | 500 | none |
| `baseline_repeats` | 5 | none |
| `retry_after_s` | 5 | none |

Checked on 2026-12-19: the merge sort example peaks at about 82 MB resident on the 500k case, well under the 1,024 MB default. Measured on macOS, which refuses the limit itself.

## Measured numbers

Measured on the development machine with Python 3.

| What | Time |
| --- | --- |
| Python startup | 20 ms |
| Parse the 500k-element line | 43 ms |
| `sorted()` on 500k | 67 ms |
| Pure Python merge sort on 500k | 764 ms |
| Insertion sort on 1k | 7 ms (about 0.7 s at 10k, about 70 s at 100k) |

## README outline

1. Run it: `./start.sh`, or by hand: venv, `pip install -r requirements.txt`, `uvicorn app.main:create_app --factory` (one worker, bound to `127.0.0.1`), `pytest -q`, the four environment variables, a note that startup takes about 2 s, and a sample log line.
2. Quickstart: curl and jq commands that create `examples/builtin.py`, keep the `edit_token`, evaluate the bot on `small`, and show the summary.
3. API reference: the endpoint table, the status code table, which routes are safe to retry, one request and response for each route, and links to `/scalar`, `/docs`, `/redoc` and the committed `docs/openapi.json`.
4. How evaluation works: the harness, what `time_ms` and `wall_ms` measure, the correctness check, the five statuses, the score formula, and a Mermaid sequence diagram of client, API, lock and harness subprocess.
5. Security and threat model: a warning that this service runs untrusted code and must not be exposed; the threat table; the production shape.
6. Design decisions and trade-offs: the decision table from this plan, cut down to choice, reason and alternative. It includes why a subprocess and not threads or async, thread safety, ownership, and UTF-8 handling.
7. What I'd do next: the list below.
8. AI tools used: which tools and what each was used for; the project-scoped skills and what each changed are in `docs/ai-skills.md`.

For the interview, practice drawing the evaluation flow and the production shape in Excalidraw. It is not part of the submission.

## Next steps after the MVP

These are also likely live-coding prompts.

- A real sandbox: a container or microVM per run with no network, a read-only file system, an unprivileged user and cgroup limits, on worker hosts apart from the API.
- Async evaluation with `BackgroundTasks` or a queue in place of the lock, a `status` field and `202` with a `Location` header.
- User accounts in place of edit tokens, with an audit log of who changed what.
- Rate limits and quotas per submitter.
- Metrics (evaluation duration, status counts, queue depth, `503` rate) and tracing; JSON logs.
- Timing from outside the bot's process, so a bot cannot forge `time_ms`.
- A `language` field with an interpreter map.
- A client-set timeout with a server cap.
- SQLite persistence behind the same `Store` methods, which also lifts the one-worker limit, with `limit` and `offset` on the list routes once stored data outlives a restart.
- Several runs per case and the median, to reduce noise on small inputs.
- A leaderboard ranked by `score`, filtered by `suites`.
- `PATCH` for partial updates.
