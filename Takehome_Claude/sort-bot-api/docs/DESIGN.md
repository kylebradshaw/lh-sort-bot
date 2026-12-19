# Design notes

This document explains why the Sort Bot Evaluation API is built the way it is: what was
decided, what else was considered, and what each choice costs.

Contents:
1. [Scope](#1-scope)
2. [Data model](#2-data-model)
3. [API design](#3-api-design)
4. [Evaluation](#4-evaluation)
5. [Running user code safely](#5-running-user-code-safely)
6. [What the test data looks like](#6-what-the-test-data-looks-like)
7. [Alternatives considered](#7-alternatives-considered)
8. [Where it would go next](#8-where-it-would-go-next)

---

## 1. Scope

The brief asks for a minimal backend that lets users submit sort bots, runs them against the
provided inputs, measures time to solve, exposes CRUD, and is documented. It also says the API
will be extended in a live-coding session.

That last point shaped the build as much as the requirements did. The goals were:

- **Small enough to hold in your head.** About 1,150 lines of application code in 16 modules, each
  with one job.
- **Obvious seams.** A new metric, endpoint, filter or language should be a local change.
- **Honest measurements.** A benchmark is only useful if the numbers can be trusted, so
  correctness is checked and timing is isolated from everything that is not the sort.
- **Failure is normal.** Slow, wrong and hostile bots are expected inputs with defined outcomes.

Deliberately left out: authentication, a UI, uploading custom test data, and languages other
than Python. Section 8 says where each would fit.

---

## 2. Data model

```mermaid
erDiagram
    BOT ||--o{ RUN : "is evaluated by"
    RUN ||--o{ CASE_RESULT : "has one per case"
    CASE ||--o{ CASE_RESULT : "is measured in"

    BOT {
        text id PK
        text name UK
        text description
        text source
        int version
        text created_at
        text updated_at
    }
    RUN {
        text id PK
        text bot_id FK
        int bot_version
        text profile
        json case_ids
        int repeats
        int timeout_ms
        text status
        text error
        text created_at
        text started_at
        text finished_at
    }
    CASE_RESULT {
        text run_id PK
        text case_id PK
        text status
        real time_ms
        json times_ms
        text error
    }
    CASE {
        text id PK
        text size
        int line
        text name
        text family
        int n
    }
```

`BOT`, `RUN` and `CASE_RESULT` are SQLite tables (`app/db.py`). `CASE` is not a table: the 57
cases are read-only files loaded into memory at start-up (`app/cases.py`).

**Why these entities**

- **A run is its own resource, not a field on the bot.** A bot is evaluated many times, with
  different options, and each evaluation has a lifecycle (`queued`, `running`, `completed`,
  `failed`, `cancelled`). Modelling that as a resource gives polling, history, cancellation and
  the leaderboard a natural home.
- **One result row per case.** The interesting output of a sort benchmark is the *shape* of the
  results: fast on sorted input, slow on random, crashes on duplicates. One row per case keeps
  that detail queryable and makes progress visible while a run is still going.
- **Two status vocabularies.** A run's status says what happened to the *evaluation*. A result's
  status (`passed`, `wrong_output`, `timeout`, `crashed`, `memory_exceeded`) says what the *bot*
  did. Keeping them apart is what lets a run be `completed` while the bot failed every case.
- **The summary is computed, not stored.** `passed`, `timeout`, `total_time_ms` and the rest are
  a `GROUP BY` over the results (`repo._RUN_WITH_SUMMARY`). Nothing can drift out of sync, and a
  new summary field is one line of SQL.
- **`version` on the bot, `bot_version` on the run.** Editing a bot's source raises its version.
  Each run records the version it evaluated, so old results stay truthful and the leaderboard
  can ignore results from code that no longer exists.
- **`case_ids` is fixed when the run is created.** A run stores exactly which cases it covers,
  so `progress.total` is known up front and a profile's meaning can change later without
  rewriting history.
- **Cases live outside the database.** They are fixed reference data that ships with the code.
  Keeping them in files means the suite is versioned with the repository and cannot be edited by
  accident. The cost is that results refer to cases by id without a foreign key.

**Deleting a bot deletes its runs and results** (`ON DELETE CASCADE`). The alternative, keeping
orphaned history, makes the leaderboard and run lists harder to reason about for little gain at
this size. Deleting is refused while the bot has a run in progress.

---

## 3. API design

- **Resources and verbs.** Bots are a plain CRUD collection. Runs are created under the bot they
  belong to (`POST /v1/bots/{bot}/runs`) and read at the top level (`GET /v1/runs/{id}`), because
  a run id is enough to find a run.
- **`202 Accepted` for runs.** A full evaluation takes from a few seconds to several minutes.
  Holding an HTTP request open that long is fragile, so the API returns at once with a
  `Location` header and the client polls. Results appear case by case while it runs.
- **A synchronous "sort now" next to the asynchronous runs.** `POST /v1/bots/{bot}/sort?case=`
  runs one bot on one case and answers in the same response, with a preview of the input and of
  what the bot returned. One case is bounded by its timeout (10 seconds at most, plus process start-up), so
  waiting is safe, and it turns "does my bot work?" into a single request. It stores nothing:
  the leaderboard is built from runs only, so a result always belongs to a known set of cases.
  It is a `POST` because it executes code and its answer (the timing) differs every time, so it
  must not be cached or retried blindly. Everything is a path or query parameter and there is
  no body, which is what lets an API reference offer every input as a form field.
- **Cancel is an action, not a `DELETE`.** `POST /v1/runs/{id}/cancel` stops a run but keeps the
  results it already produced. `DELETE` would suggest the run disappears.
- **`PATCH` for updates.** Clients send only the fields they want to change. A request that
  changes nothing is rejected, so a typo in a field name does not silently succeed.
- **One error shape.** Every error is `{"error": {"code", "message", "details"}}`. Clients
  branch on the stable `code`; the `message` is for people. FastAPI's default validation errors
  and 404s are converted to the same shape (`app/errors.py`).
- **Bot failures are not HTTP errors.** A timeout or a wrong answer is recorded in a result with
  status `200`. HTTP status codes describe the request, and the request worked.
- **Profiles instead of a size parameter.** `quick`, `standard` and `full` name growing subsets
  of the suite. A quick check takes a few seconds; the large file is opt-in. `case_ids` covers
  the "run just this one" case.
- **Pagination with `limit` and `offset`.** Simple and enough here. Cursor pagination would be
  the choice if the lists were large or changed quickly.
- **OpenAPI is the contract, Scalar is the interface.** The OpenAPI 3.1 document is generated
  from the same typed models that validate requests, so it cannot drift from the code. `/docs`
  renders it with Scalar, which doubles as a client: every endpoint can be called from the page.
  Each operation has a summary, a description, a request example and its real error responses.
  FastAPI's default validation-error schema is removed from the document because this API never
  returns that shape (`main.openapi_with_our_errors`).
- **A bot can be addressed by id or by name.** Names are unique, so `/v1/bots/merge-sort/runs`
  is unambiguous and far easier to type into an API client than a UUID. If a name ever equals
  another bot's id, the id wins. The cost is one more rule to explain; ids remain the stable
  reference, since a name can be changed.
- **Dropdowns come from the OpenAPI document.** There is no separate front end; the reference
  page is the interface. A reference shows a dropdown when a parameter has an `enum`, so the
  document lists the current bot names on every `{bot}` parameter and the 57 case ids on every
  case parameter (`main.with_current_choices`). Bot names are read from the database each time
  the document is requested, so the page is current after a reload. The trade-off: the document
  is slightly stricter than the server, which also accepts a bot's id, and a client generated
  from the document would freeze today's bot names into a type. For a public API I would drop
  the bot `enum` and keep it only where a set is truly closed, as the case ids are.
- **Lists that people browse can be sorted.** `GET /v1/bots` takes `sort` and `order`. The
  allowed columns are a fixed list, so the value never reaches the SQL as free text.
- **Versioned under `/v1`.** Breaking changes can be introduced under `/v2` without disturbing
  existing clients.
- **No request-time side effects on `GET`.** All reads are safe to repeat and cache.

---

## 4. Evaluation

### Process model

Each case runs in its own short-lived Python process (`app/sandbox.py` starts it,
`app/harness.py` is what runs inside). The parent sends the array on stdin and reads a small
JSON report from a file in the child's temporary folder.

A process per *case*, instead of one per run, costs about 30 ms of start-up each. In exchange:

- a crash, timeout or memory blow-up on one case cannot affect the next,
- the timeout can be enforced by killing the process, which always works,
- nothing a bot does to its interpreter survives into the next measurement.

### One bot process at a time

Runs execute as FastAPI background tasks. Two locks in `app/evaluator.py` keep the measurements
honest. The first lets only one run execute at any moment, in the order they were queued. The
second is held around every single bot process, so that only one is ever being timed. A
sort-now request takes just the second lock: it slots in between two cases of a run in progress
and never runs beside one. Checked on a live server: three sort-now requests sent during an
insertion-sort run each waited between 0.6 and 2.8 seconds, and the run carried on.

Parallel benchmarks compete for CPU cores and caches and make each other's numbers meaningless.
More throughput would come from more worker machines, each still serial, not from concurrency
on one box.

### What is measured

- **Only the `sort()` call** is timed, with `time.perf_counter_ns`, inside the child process.
  Interpreter start-up, reading stdin and parsing 500,000 integers are not on the clock.
- **Median of up to `repeats` calls.** The median resists the occasional slow outlier better
  than the mean. Every individual timing is stored in `times_ms`, so variance is visible.
- **Fresh input, fresh bot.** Each repeat gets a new copy of the array, since many sorts work in
  place. The bot's code is also loaded afresh for each repeat, so it cannot remember the answer
  from the previous one.
- **Garbage collection is paused** during each timed call, the same choice the standard
  library's `timeit` makes, so a collection pause does not land inside one measurement.
- **Repeats stop early** once half the time budget is used. A slow but correct bot gets one or
  two honest timings instead of a timeout caused by the harness repeating it.

### Correctness

The parent holds the answer key (`sorted(input)`, computed once per case) and compares the bot's
output to it. The child's own claims are only trusted for timings. When the output is wrong the
result says why (`sandbox.explain_mismatch`): wrong length, not sorted at a given index, or
sorted with changed values. Checking only that the output is in order would miss a bot that
drops duplicates, and a third of the test cases are built around duplicates.

### Ranking

The leaderboard ranks by cases passed, then by total time of the passed cases. It is the
simplest fair rule: correctness first, speed second. Its weakness is that the total is dominated
by the largest cases. Section 8 describes the better metric.

---

## 5. Running user code safely

The brief says users submit their own sorting code. The requirement set for this build was
stricter: **allow sorting algorithms, and prevent other kinds of code.**

### Layer 1: a code policy, checked before anything runs

`app/policy.py` parses the source into a syntax tree and checks every node against four
allowlists:

| Allowlist | Examples | Why |
|---|---|---|
| Syntax | functions, loops, comparisons, lists, comprehensions | No classes, `try`, `with`, `global`, generators, decorators or f-strings |
| Imports | `bisect`, `collections`, `heapq`, `itertools`, `math`, `random` | No `os`, `sys`, `subprocess`, `socket`, or anything else |
| Builtins | `len`, `range`, `min`, `max`, `sorted`, `enumerate` | No `open`, `eval`, `exec`, `getattr`, `__import__`, `type` |
| Attributes | `.append`, `.pop`, `.heappush`, `.randint` | No other attribute, and no name beginning with `_` |

Because these are **allowlists**, anything new or unanticipated is rejected by default. A
denylist ("block `os`, block `eval`...") fails the other way: it allows whatever its author did
not think of.

The attribute allowlist is what closes Python's well-known escape routes. Reaching the
interpreter's internals needs names like `__class__`, `__subclasses__`, `__globals__`,
`gi_frame` or `f_back`, and none of those are on the list. `tests/test_policy.py` contains 28
such attempts and asserts that each is rejected with a reason.

Two further rules protect the measurement itself: a bot cannot assign to attributes
(`random.seed = ...`), so it cannot plant state on shared objects, and its code is reloaded for
every timed repeat, so it cannot cache an answer.

### Layer 2: the same check again, plus restricted builtins, inside the sandbox

The harness re-runs the policy on the source immediately before executing it, and executes it
with a builtins table that contains only the allowed functions and an import hook limited to the
allowed modules. If forbidden code reached the sandbox by some other route (a bug in the API, a
row edited directly in the database), it would still never run.

### Layer 3: process isolation and limits

- A separate process, in its own process group, in an empty temporary directory, with an empty
  environment, in Python's isolated mode with no site-packages.
- A wall-clock timeout enforced by the parent, which kills the whole process group.
- A CPU time limit, a memory cap and a file-size cap set by the child on itself before the bot
  is loaded.

This layer is about allowed-but-badly-behaved code: infinite loops, enormous allocations,
runaway recursion.

### What this does not claim

Restricting Python from inside Python has a long history of ingenious bypasses, so the policy is
treated as a strong filter and not as the only wall. A production deployment would add an
operating-system boundary around layer 3: the bot process in a container or microVM (gVisor,
Firecracker, nsjail) with no network, a read-only filesystem and an unprivileged user. The
interface to the sandbox (array in on stdin, report file out) was chosen so that this is a
deployment change and not a redesign. The memory cap is also only enforced on Linux.

---

## 6. What the test data looks like

The three input files were profiled before any code was written. Each has 19 lines, and line *k*
has the same shape in every file, so the cases were given names and grouped into five families
(`app/cases.py`). The files themselves carry no labels.

| Family | Lines | What it tests |
|---|---|---|
| `presorted` | 1, 2, 3, 12, 15 | Already sorted, reversed, nearly sorted, sorted with plateaus. Rewards adaptive sorts, breaks naive quicksort |
| `random` | 4, 7, 8 | The average case, at 1×, 5× and 0.1× the file's base size |
| `few_unique` | 5, 6, 9, 17, 18 | Many duplicates. Rewards three-way partitioning and counting sort, exposes bots that drop duplicates |
| `structured` | 10, 11, 14, 16 | Reversed blocks, shuffled blocks, organ pipe, sine wave. Classic patterns for defeating pivot choices |
| `distribution` | 13, 19 | A bell curve with huge outliers, and sorted data with a few slots overwritten |

Findings that affected the design:

- **The files are clean.** Only digits, commas and newlines; no negative numbers, blanks or
  stray characters. The loader still validates every line and refuses to start on a malformed
  file, because a benchmark that silently skips bad input is worse than one that stops.
- **Array length varies within a file.** Line 7 is 5× the base size and line 8 is one tenth of
  it, so sizes range from 100 to 500,000 elements. Each case therefore reports its real `n`.
- **Line 12 is identical to line 1** in every file, and **line 8 of each file is the same array
  as line 4 of the next smaller file**. The cases are kept as provided and named honestly
  (`sorted_asc_again`). This is one reason the bot is reloaded for every measurement: a bot that
  cached answers by content would otherwise get free wins.
- **The large file decides whether an algorithm is practical.** Quadratic sorts in pure Python
  need minutes to hours on 100,000 random elements. Timeouts are an expected outcome, which is
  why they are a result status and why the default profile is the small file.
- **The suite has gaps.** No empty array, no single element, no negative numbers. A natural
  extension is a second, generated suite covering those.

---

## 7. Alternatives considered

| Decision | Chosen | Alternatives | Why not the alternatives |
|---|---|---|---|
| Framework | FastAPI | Flask, Django REST Framework | FastAPI derives validation and OpenAPI docs from one set of typed models, with very little code |
| API reference | OpenAPI document rendered by Scalar | Swagger UI, ReDoc (both built into FastAPI) | Scalar is a cleaner reference with a better built-in request client. The cost is one small dependency and a script loaded from a CDN |
| Storage | SQLite, standard-library `sqlite3`, plain SQL | PostgreSQL; an ORM (SQLAlchemy, SQLModel); in-memory dicts | Postgres adds a service to run. An ORM hides the schema and the queries, which are the interesting part at this size. Dicts lose everything on restart |
| Running bots | Allowlisted Python subset in a limited subprocess | Built-in algorithms only; `exec` in the API process; a container per run; a hosted judge such as Judge0; WebAssembly | Built-ins only would not meet "users submit their own code". In-process `exec` lets one bot take the API down. Containers and Judge0 are the right production answer but too heavy for a reviewer to run locally |
| Restricting code | Allowlist on the syntax tree | Denylist of dangerous names; RestrictedPython; no restriction | A denylist allows whatever it forgot. RestrictedPython is a good library but a dependency whose rules would need explaining; 110 lines of our own are easier to reason about and extend |
| Run execution | Background task with a lock | A synchronous request for the whole run; a job queue (Celery, RQ) with Redis | Synchronous requests time out on the large file. A job queue is the scaling answer but adds two services; the run lifecycle is already modelled so the swap would not change the API |
| Progress | Polling | Server-Sent Events, WebSockets, webhooks | Polling needs nothing special from the client. The per-case result rows mean SSE could be added later with no model changes |
| Timing | In-process `perf_counter_ns` around `sort()` | Time the whole subprocess; CPU time; count comparisons | Whole-process time is mostly start-up and parsing on small cases. Comparison counts are machine-independent and a good addition, but the brief asks for time |
| Ranking | Cases passed, then total time | Mean time; geometric mean of speed-up over the built-in sort | Total time is the simplest thing that is correct. The geometric mean is fairer and is the first planned improvement |
| Bot edits | Mutable bot with a version counter | Immutable bots; a table of revisions | A counter keeps results honest with one column. A revisions table would add the ability to re-run old code, which nothing needs yet |
| Test cases | Read-only files with a hand-written catalog | Rows in the database; user uploads | The suite is fixed reference data. Uploads are a clear extension but bring validation and size limits with them |
| IDs | UUIDs | Auto-increment integers | UUIDs do not leak how many bots exist and can be generated anywhere |

---

## 8. Where it would go next

Each of these is a contained change, listed with where it would land.

| Extension | Where it fits |
|---|---|
| **Speed-up over the built-in sort** as the headline metric | Time `sorted()` in the harness next to the bot, store `baseline_ms` on the result, rank by the geometric mean of `baseline_ms / time_ms`. Makes scores comparable across machines |
| **Peak memory per case** | The harness reports it, `case_results` gets a column, `CaseResult` gets a field |
| **Comparison and swap counts** | Wrap the integers in a counting subclass inside the harness. Machine-independent, and the raw material for a visualisation |
| **Sort your own array** | Let `POST /v1/bots/{bot}/sort` take a body `{"array": [...]}` instead of `?case=`: build a one-off `Case` from it, with a length cap. The sandbox already takes any list of integers |
| **Sort a whole file in one request** | Not as a synchronous call (19 cases can take minutes). Instead `?wait=true` on run creation for the `quick` profile, or Server-Sent Events |
| **Compare two bots** | `GET /v1/compare?bots=a,b&profile=quick`: join each bot's latest run on `case_id` |
| **Per-family summary** | Group the results by the case's family in the run summary |
| **Smoke test on submit** | Run a new bot on the 100-element case before accepting it, and reject it if it fails |
| **Live progress** | `GET /v1/runs/{id}/events` as Server-Sent Events, fed by the result rows |
| **Custom or generated test suites** | `POST /v1/cases` with validation and a size cap; add a `suite` field to cases. Covers the gaps: empty, single element, negatives |
| **Authentication and ownership** | A FastAPI dependency on the routers and an `owner_id` on bots |
| **Other languages** | A harness per language behind the same contract: array on stdin, report file out |
| **Scale-out** | Replace the background task with a job queue; each worker stays serial |
| **A real security boundary** | Run the harness command inside a container or microVM with no network |
