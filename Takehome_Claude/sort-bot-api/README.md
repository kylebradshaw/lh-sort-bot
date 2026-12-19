# Sort Bot Evaluation API

A small backend where people submit **bots that sort arrays**, run them against a fixed suite of
57 test arrays, and compare the results.

- **Submit** a bot: a piece of Python that defines `sort(arr)`.
- **Run** it: every test case executes in its own sandboxed process, is timed, and is checked for correctness.
- **Compare**: per-case results show where an algorithm shines or falls over, and a leaderboard ranks the bots.

Built with FastAPI and SQLite. No other services are needed.

| | |
|---|---|
| Design decisions, trade-offs and alternatives | [docs/DESIGN.md](docs/DESIGN.md) |
| Interactive API reference, rendered by Scalar (when the server is running) | http://localhost:8000/docs |
| OpenAPI 3.1 document | http://localhost:8000/openapi.json |

---

## Run it

Requires Python 3.10 or newer. Developed on Linux and tested with Python 3.11, 3.13 and 3.14.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt

uvicorn app.main:create_app --factory --reload     # start the server
pytest -q                                          # 103 tests, about 25 seconds
```

The server starts on http://localhost:8000, which opens the interactive API reference. On first
start it creates `var/sortbot.sqlite3` and
adds seven reference bots (Python's built-in sort, merge, quick, heap, insertion, counting, and a
deliberately naive quicksort), so there is something to run straight away.

**The quickest way to see it work**, from the page at http://localhost:8000/docs:

1. Under **Sort now**, open `POST /v1/bots/{bot}/sort` and press **Test Request**.
2. Choose a bot from the `bot` dropdown and a test case from the `case` dropdown.
3. Press **Send**. The response says whether the bot passed, how long it took, and shows the
   first 20 numbers it was given and the first 20 it returned.

Settings are environment variables, all optional:

| Variable | Default | Meaning |
|---|---|---|
| `SORTBOT_DATA_DIR` | `./data` | Folder holding `inputs_small.txt`, `inputs_medium.txt`, `inputs_large.txt` |
| `SORTBOT_DB_PATH` | `./var/sortbot.sqlite3` | SQLite file. Delete it to start fresh |
| `SORTBOT_MEMORY_LIMIT_MB` | `1024` | Memory cap for one bot process |

---

## The model in one minute

There are three things: **cases**, **bots** and **runs**.

- A **case** is one array from the provided input files. There are 3 files × 19 lines = 57 cases,
  with ids like `small-01` or `large-07`. Cases are read-only.
- A **bot** is named Python source that defines `sort(arr)`. Bots have full CRUD.
- A **run** evaluates one bot against a set of cases and owns one **result** per case.

```mermaid
flowchart LR
    client([Client]) -- "POST /v1/bots/{bot}/runs" --> api[FastAPI app]
    api -- "202 Accepted + Location" --> client
    api -- "insert run (queued)" --> db[(SQLite)]
    api -- "background task" --> worker[Evaluator<br/>one run at a time]
    worker -- "array on stdin" --> sandbox[[Sandbox process<br/>one per case]]
    sandbox -- "timings + output" --> worker
    worker -- "verify, then write result" --> db
    client -- "GET /v1/runs/{id}" --> api
```

Starting a run returns immediately with `202 Accepted`. The evaluation happens in the background
and the client polls the run until its status is `completed`.

---

## Writing a bot

A bot is Python source that defines a function `sort(arr)`. It receives a list of integers and
returns them in ascending order. Sorting the list in place and returning nothing also counts.

```python
def sort(arr):
    for i in range(1, len(arr)):
        value, j = arr[i], i - 1
        while j >= 0 and arr[j] > value:
            arr[j + 1] = arr[j]
            j -= 1
        arr[j + 1] = value
    return arr
```

**Bots are restricted to a sorting subset of Python.** The source is checked before it is ever
executed, and anything outside the subset is rejected with a `422` that names the line.
`GET /v1/rules` returns the full lists.

| Allowed | Not allowed |
|---|---|
| Functions, loops, conditions, arithmetic, comparisons, lists, slices, comprehensions, lambdas | Classes, `try`/`except`, `raise`, `with`, `global`, generators, decorators, f-strings, `async` |
| `import` of `bisect`, `collections`, `heapq`, `itertools`, `math`, `random` | Any other import (`os`, `sys`, `subprocess`, `socket`, ...) |
| Builtins such as `len`, `range`, `min`, `max`, `sorted`, `enumerate`, `zip` | `open`, `eval`, `exec`, `getattr`, `__import__`, `type`, `globals`, ... |
| Methods such as `.append`, `.pop`, `.sort`, `.heappush`, `.randint` | Any other attribute, and every name that starts with `_` |

Calling the built-in `sorted()` is allowed. It is the baseline every other bot is measured against.

---

## API reference

All routes are under `/v1` and speak JSON.

The API is described by an **OpenAPI 3.1 document** that FastAPI generates from the code at
`/openapi.json`. `/docs` renders that document with [Scalar](https://github.com/scalar/scalar), an
interactive API reference: browse the endpoints, read the schemas, and send real requests with
**Test Request**. Swagger UI and ReDoc are switched off. The page loads Scalar's script from a
CDN, so it needs internet access; the API itself does not.

Wherever a path contains `{bot}`, the bot's **id or its name** works, for example
`/v1/bots/merge-sort/runs`. The OpenAPI document lists the current bot names and the 57 case ids
as allowed values, so the reference page shows them as **dropdowns**. The list of bots is read
when the page loads: reload the page after creating or renaming a bot.

| Method | Path | Purpose | Success |
|---|---|---|---|
| `POST` | `/v1/bots/{bot}/sort` | Sort one test case now and return the result (`?case=&repeats=&timeout_ms=&include_output=`) | `200` |
| `POST` | `/v1/bots` | Create a bot | `201` + `Location` |
| `GET` | `/v1/bots` | List bots (`?sort=name\|created_at\|updated_at\|version&order=asc\|desc&limit=&offset=`) | `200` |
| `GET` | `/v1/bots/{bot}` | Read one bot, including its source | `200` |
| `PATCH` | `/v1/bots/{bot}` | Change name, description or source | `200` |
| `DELETE` | `/v1/bots/{bot}` | Delete a bot and its runs | `204` |
| `GET` | `/v1/rules` | What bot code may contain | `200` |
| `POST` | `/v1/bots/{bot}/runs` | Start an evaluation | `202` + `Location` |
| `GET` | `/v1/runs` | List runs, newest first (`?bot=&status=&limit=&offset=`) | `200` |
| `GET` | `/v1/runs/{run_id}` | Run status, progress and summary | `200` |
| `GET` | `/v1/runs/{run_id}/results` | Per-case results (`?status=`) | `200` |
| `POST` | `/v1/runs/{run_id}/cancel` | Stop a queued or running run | `200` |
| `GET` | `/v1/leaderboard` | Rank bots (`?profile=quick\|standard\|full`) | `200` |
| `GET` | `/v1/cases` | List test cases (`?size=&family=`) | `200` |
| `GET` | `/v1/cases/{case_id}` | One case with a preview (`?include_values=true` for the array) | `200` |
| `GET` | `/health` | Liveness check | `200` |

### Sort now

One bot, one test case, and the answer in the same response. This is the quick way to see a bot
work, and it is what the dropdowns on the reference page are for.

```bash
curl -s -X POST 'localhost:8000/v1/bots/merge-sort/sort?case=small-04'
```

```json
{
  "bot_id": "249c2cbe-e023-40cb-af43-6a7831b3c0fa",
  "bot_name": "merge-sort",
  "bot_version": 1,
  "case_id": "small-04",
  "name": "random",
  "family": "random",
  "description": "Distinct random integers.",
  "n": 1000,
  "status": "passed",
  "time_ms": 0.9339,
  "times_ms": [0.9507, 0.9292, 0.9339],
  "error": null,
  "input_preview": [1824, 409, 4506, 4012, 3657, 2286, 1679, 8935, 1424, 9674, 6912, 520, 488, 1535, 3582, 3811, 8279, 9863, 434, 9195],
  "output_preview": [6, 9, 18, 27, 35, 42, 43, 53, 58, 90, 96, 106, 117, 128, 152, 158, 166, 188, 200, 207],
  "output": null
}
```

| Parameter | Default | Allowed | Meaning |
|---|---|---|---|
| `case` | required | a case id, `small-01` to `large-19` | The test case to sort |
| `repeats` | `3` | 1 to 10 | Timed `sort()` calls. The median is reported |
| `timeout_ms` | `5000` | 100 to 10000 | Time limit for one `sort()` call |
| `include_output` | `false` | `true`, `false` | Also return everything the bot returned in `output` (up to 500,000 numbers) |

A bot that fails is still a `200`, with the reason in `status` and `error`. The naive quicksort on
already-sorted input, for example:

```bash
curl -s -X POST 'localhost:8000/v1/bots/quick-sort-naive/sort?case=medium-01' | jq '{status, error, output_preview}'
```

```json
{
  "status": "crashed",
  "error": "RecursionError: maximum recursion depth exceeded",
  "output_preview": null
}
```

The bot runs in the same sandbox as in a run, with the same checks. The differences are that the
request waits for the answer, and that **nothing is stored**: trying a bot never changes the
leaderboard. To evaluate a bot on a whole file and keep the results, start a run, as below.

### Walkthrough

The responses below are real output from this server.

**1. Create a bot**

```bash
cat > my_bot.py <<'EOF'
def sort(arr):
    # Bubble sort with an early exit when a pass makes no swaps.
    n = len(arr)
    while n > 1:
        swapped = False
        for i in range(n - 1):
            if arr[i] > arr[i + 1]:
                arr[i], arr[i + 1] = arr[i + 1], arr[i]
                swapped = True
        if not swapped:
            break
        n -= 1
    return arr
EOF

jq -n --rawfile source my_bot.py '{name: "bubble", description: "Bubble sort with early exit", source: $source}' \
  | curl -s -i -X POST localhost:8000/v1/bots -H 'Content-Type: application/json' -d @-
```

```http
HTTP/1.1 201 Created
location: /v1/bots/e1713a26-a33c-411d-b052-01cb5cab246a

{
  "id": "e1713a26-a33c-411d-b052-01cb5cab246a",
  "name": "bubble",
  "description": "Bubble sort with early exit",
  "version": 1,
  "created_at": "2026-12-16T13:21:24.235Z",
  "updated_at": "2026-12-16T13:21:24.235Z",
  "source": "def sort(arr):\n    # Bubble sort with an early exit ...\n    return arr\n"
}
```

**2. Start a run**

The body is optional. With no body the run uses the `quick` profile, 3 repeats and a 5 second limit per case.

```bash
curl -s -i -X POST localhost:8000/v1/bots/bubble/runs \
  -H 'Content-Type: application/json' -d '{"profile": "quick", "timeout_ms": 2000}'
```

```http
HTTP/1.1 202 Accepted
location: /v1/runs/c9d06fe3-7006-4715-abc2-4285bf2674b8

{
  "id": "c9d06fe3-7006-4715-abc2-4285bf2674b8",
  "bot_id": "e1713a26-a33c-411d-b052-01cb5cab246a",
  "bot_version": 1,
  "profile": "quick",
  "repeats": 3,
  "timeout_ms": 2000,
  "status": "queued",
  "error": null,
  "progress": {"done": 0, "total": 19},
  "summary": {"passed": 0, "wrong_output": 0, "timeout": 0, "crashed": 0, "memory_exceeded": 0, "total_time_ms": 0.0},
  "created_at": "2026-12-16T13:21:24.257Z",
  "started_at": null,
  "finished_at": null
}
```

| Field | Default | Allowed | Meaning |
|---|---|---|---|
| `profile` | `quick` | `quick`, `standard`, `full` | `quick` is the small file (19 cases), `standard` adds medium (38), `full` is all 57 |
| `case_ids` | none | 1 to 57 case ids | Run exactly these cases. Cannot be combined with `profile` |
| `repeats` | `3` | 1 to 10 | Timed `sort()` calls per case. The median is reported |
| `timeout_ms` | `5000` | 100 to 30000 | Time limit per case |

**3. Poll the run**

```bash
curl -s localhost:8000/v1/runs/c9d06fe3-7006-4715-abc2-4285bf2674b8
```

```json
{
  "id": "c9d06fe3-7006-4715-abc2-4285bf2674b8",
  "bot_id": "e1713a26-a33c-411d-b052-01cb5cab246a",
  "bot_version": 1,
  "profile": "quick",
  "repeats": 3,
  "timeout_ms": 2000,
  "status": "completed",
  "error": null,
  "progress": {"done": 19, "total": 19},
  "summary": {"passed": 19, "wrong_output": 0, "timeout": 0, "crashed": 0, "memory_exceeded": 0, "total_time_ms": 995.1532},
  "created_at": "2026-12-16T13:21:24.257Z",
  "started_at": "2026-12-16T13:21:24.260Z",
  "finished_at": "2026-12-16T13:21:27.487Z"
}
```

Run status moves `queued` → `running` → `completed`. It can also end as `cancelled`, or as `failed`
if the server itself had a problem. A bot being slow or wrong never makes a run `failed`.

**4. Read the per-case results**

```bash
curl -s localhost:8000/v1/runs/c9d06fe3-7006-4715-abc2-4285bf2674b8/results | jq '.[0], .[6]'
```

```json
{
  "case_id": "small-01",
  "name": "sorted_asc",
  "family": "presorted",
  "n": 1000,
  "status": "passed",
  "time_ms": 0.036,
  "times_ms": [0.038, 0.036, 0.035],
  "error": null
}
{
  "case_id": "small-07",
  "name": "random_5x",
  "family": "random",
  "n": 5000,
  "status": "passed",
  "time_ms": 721.5137,
  "times_ms": [743.9535, 699.074],
  "error": null
}
```

Bubble sort takes 0.04 ms on the sorted case and 720 ms on the 5,000-element random case. The
second result has two timings instead of three: repeats stop once half the time budget is spent.

Each result has one of five statuses:

| Status | Meaning | Example `error` |
|---|---|---|
| `passed` | Output is correct. `time_ms` is set | |
| `wrong_output` | The bot returned, but the answer is wrong | `expected 1000 elements, got 10` |
| `timeout` | One `sort()` call exceeded `timeout_ms` | `exceeded 2000 ms` |
| `crashed` | The bot raised an exception or its process died | `RecursionError: maximum recursion depth exceeded` |
| `memory_exceeded` | The bot ran past the memory cap | `bot needed more than 1024 MB` |

**5. Compare bots**

```bash
curl -s 'localhost:8000/v1/leaderboard?profile=quick'
```

```json
[
  {
    "rank": 1,
    "bot_id": "e1713a26-a33c-411d-b052-01cb5cab246a",
    "bot_name": "bubble",
    "bot_version": 1,
    "run_id": "c9d06fe3-7006-4715-abc2-4285bf2674b8",
    "passed": 19,
    "total": 19,
    "total_time_ms": 995.1532
  }
]
```

The leaderboard uses each bot's most recent completed run of that profile, for the bot's current
version. Bots are ranked by cases passed, then by total time.

**6. Update and delete**

```bash
curl -s -X PATCH localhost:8000/v1/bots/bubble -H 'Content-Type: application/json' -d '{"description": "now with early exit"}'
curl -s -X DELETE localhost:8000/v1/bots/bubble -o /dev/null -w '%{http_code}\n'      # 204
```

`PATCH` changes only the fields you send. Changing `source` raises the bot's `version` by one.
Changing the name or description does not.

### Errors

Every error has the same shape:

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "request is invalid",
    "details": [
      {
        "field": "source",
        "problem": "line 1: import of `os` is not allowed (allowed: bisect, collections, heapq, itertools, math, random); line 3: attribute `.system` is not allowed"
      }
    ]
  }
}
```

That response came from submitting a bot that starts with `import os` and calls `os.system(...)`.

| HTTP | `code` | When |
|---|---|---|
| 404 | `BOT_NOT_FOUND`, `RUN_NOT_FOUND`, `CASE_NOT_FOUND`, `NOT_FOUND` | Unknown id or route |
| 405 | `METHOD_NOT_ALLOWED` | Wrong HTTP method for a route |
| 409 | `BOT_NAME_TAKEN` | Another bot already has that name |
| 409 | `BOT_BUSY` | Starting a run, editing or deleting a bot while it has a run in progress |
| 409 | `RUN_NOT_ACTIVE` | Cancelling a run that already finished |
| 422 | `VALIDATION_ERROR` | A field is missing or invalid, or the bot source breaks the rules. `details` lists each field |
| 422 | `UNKNOWN_CASE` | A `case_ids` entry does not exist. `details` lists the unknown ids |

---

## How evaluation works

1. **Queue.** `POST /v1/bots/{bot}/runs` stores the run as `queued` and returns `202`. The bot's
   source is captured at that moment, so the run evaluates exactly what was submitted.
2. **One run at a time.** A background task picks the run up. A lock makes evaluations strictly
   serial, because two benchmarks running side by side would compete for CPU and distort each
   other's timings.
3. **One process per case.** For each case the server starts a fresh Python process in an empty
   temporary folder and sends it the array on stdin. The bot never runs inside the API process.
4. **Check the code again.** Inside that process the source is checked against the same rules as
   at submit time, then loaded with only the allowed builtins available.
5. **Time only the sort.** The clock (`time.perf_counter_ns`) wraps the `sort()` call and nothing
   else. Process start-up and input parsing are not counted. The call is repeated up to `repeats`
   times on a fresh copy of the input and the **median** is reported. Garbage collection is paused
   during each timed call, as the standard library's `timeit` does.
6. **Verify.** The server compares the returned list with its own answer key. A wrong answer is
   explained: wrong length, not sorted (with the first offending index), or sorted but with
   changed values.
7. **Record.** One result row is written per case, so progress is visible while the run is going.

Limits on the bot process: a wall-clock timeout (`timeout_ms` plus 2 seconds for start-up), a CPU
time limit, a memory cap (1 GB by default) and a 64 MB file-size cap.

### What the built-in bots show

Results of the `full` profile (all 57 cases, 5 second limit, 3 repeats) on a 4-core Linux container
with Python 3.13:

| Rank | Bot | Passed | Total time of passed cases |
|---|---|---|---|
| 1 | `python-sorted` | 57 / 57 | 167 ms |
| 2 | `counting-sort` | 57 / 57 | 495 ms |
| 3 | `merge-sort` | 57 / 57 | 3,308 ms |
| 4 | `quick-sort` | 57 / 57 | 3,663 ms |
| 5 | `heap-sort` | 57 / 57 | 5,647 ms |
| 6 | `quick-sort-naive` | 26 / 57 | 1,436 ms |

The naive quicksort passes every random case and fails 31 others: on sorted input and on inputs
with many duplicates its recursion goes as deep as the array is long, so it ends in a
`RecursionError` or runs out of memory. That is the kind of weakness the test data was built to
expose. `insertion-sort` passes all 19 small cases (514 ms in total) and is far slower on the
larger random cases, so its full run was not included in the table.

---

## Design decisions in brief

The reasoning, the alternatives and the trade-offs are in [docs/DESIGN.md](docs/DESIGN.md).

| Decision | Choice | Main reason |
|---|---|---|
| Running user code | Checked against an allowlist, then run in a separate limited process | Sorting code is welcome, arbitrary code is rejected before it runs, and a crash cannot hurt the API |
| Run execution | Asynchronous: `202` then polling | A full run takes from seconds to minutes |
| Concurrency | One bot process at a time, even with sort-now requests during a run | Timings stay comparable |
| Trying a bot | A synchronous `sort` endpoint next to the asynchronous runs | One case is short enough to wait for, and it makes the reference page usable as the interface |
| Metric | Median wall time of the `sort()` call only | Excludes process start-up and parsing noise |
| Correctness | Checked against the server's own answer key | A fast wrong answer is worthless |
| Failures | Timeouts, crashes and wrong answers are results, not HTTP errors | The run succeeded even if the bot did not |
| Storage | SQLite, three tables, plain SQL | Zero setup, and the schema is visible in one file |
| Test data | Read-only, named, loaded at start-up | Results stay comparable between runs |
| Bot edits | A `version` number, recorded on every run | Old results stay truthful after an edit |

---

## Project layout

```
app/
  main.py          application factory: wires everything together, serves the Scalar reference
  config.py        settings from environment variables
  schemas.py       request and response models (the API contract)
  errors.py        the single error shape
  db.py            SQLite schema and connection helper
  repo.py          every SQL statement
  cases.py         loads and names the 57 test cases
  policy.py        what bot code may contain (the allowlists)
  sandbox.py       parent side: start the process, enforce the timeout, verify the output
  harness.py       child side: load the bot, time sort(), write a report
  evaluator.py     runs one evaluation from start to finish
  routers/         sort.py, bots.py, runs.py, cases.py: the HTTP endpoints
  builtin_bots/    seven reference bots, seeded into an empty database
data/              the three provided input files
tests/             103 tests: API, API reference, policy and sandbox
docs/DESIGN.md     design decisions, trade-offs, alternatives
```

---

## Limitations

- **The sandbox is not a complete security boundary.** The code policy rejects anything that is
  not sorting code, and the process limits stop runaway bots. Python-level restrictions have a
  history of clever bypasses, so a production deployment would also run the bot process in a
  container or microVM with no network and a read-only filesystem.
- **The memory cap is enforced on Linux only.** macOS ignores it and Windows has no equivalent.
  The timeout works everywhere.
- **Timings depend on the machine and its load.** Runs are serial and the median is used, which
  reduces noise but cannot remove it. Compare bots on the same machine.
- **Runs do not survive a restart.** A run that was queued or running when the server stopped is
  marked `failed` at the next start, with a reason.
- **Python bots only**, and no authentication. Anyone can edit or delete any bot.

---

## AI tools used

This project was built with Claude (Anthropic), through Claude Code. Claude profiled the input
files, proposed the design, and wrote the code, tests and documentation under my direction. I
reviewed the design decisions and the code, and I am prepared to explain and extend all of it.
