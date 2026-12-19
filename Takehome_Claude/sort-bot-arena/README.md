# Sort Bot Arena

A small backend where people submit sorting bots and find out how good they
really are. Built for the *Sort Bot Evaluation API* take-home
([brief](docs/brief.pdf)).

The brief asks for CRUD plus a timing benchmark. This does that, and adds one
idea on top:

> **Every array is a patient.** Disorder is the illness, sorting is the
> treatment, and a good bot does no more work than the patient needs.

The 57 provided arrays are not just "inputs". They are 19 distinct *conditions*
at three sizes. So each array gets **vital signs** (how disordered is it, and in
what way?), a **diagnosis**, and the **treatment** that exploits it. That turns
"bot A took 4 ms" into "bot A did quadratic work on a patient that needed one
pass", which is the thing an evaluator actually wants to know.

![The ward: every provided case with its shape, health and diagnosis](docs/img/ward.png)

## Run it

Requires Python 3.11+ (developed on 3.13). No database server, no Docker.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app            # first start indexes the inputs (about 5 s)
```

Open http://127.0.0.1:8000/, go to the **Leaderboard** tab and click
**Evaluate all bots on this suite**. The 11 reference bots are loaded
automatically on first start; the button runs each one against the 19 small
arrays (about a minute) and fills the table as results arrive.

Or do the same from a second terminal, which also adds three deliberately broken
bots (a cheater, a lossy one and one that never finishes):

```bash
python scripts/demo.py --suites small   # about 1 min
python scripts/demo.py                  # all three suites, about 7 min
```

| URL | What |
|---|---|
| http://127.0.0.1:8000/ | Dashboard: the ward, leaderboard, bot profiles, replay, data lab, submit form |
| http://127.0.0.1:8000/docs | Interactive OpenAPI docs, generated from the code |

Tests: `pip install -r requirements-dev.txt && pytest` (24 tests, about 5 s; they
use tiny fixture inputs, not the real files).

## The model in one paragraph

A **bot** is Python source defining `sort(arr)`. Editing the source creates a
new **revision**; nothing is overwritten. A **case** is one array plus its
vitals; the 57 provided cases are read-only, and you can add **custom** cases by
uploading values or by applying a recipe (damage or repair) to an existing case.
A **run** evaluates one bot revision against a list of cases and stores one
**result** per case. Leaderboards and profiles are read models computed from
results.

```
bot 1──* bot_revision 1──* run 1──* result *──1 case
```

## Writing a bot

```python
def sort(arr):          # arr is a list of ints
    return sorted(arr)  # return a list, or sort in place and return None
```

Standard library only. One process per case, with a wall-clock timeout, a memory
cap and an empty environment. Your output is compared with an answer key, so
returning the input, dropping duplicates or returning the wrong type is caught
and explained.

## API

All bodies are JSON. Errors are `application/problem+json` (RFC 9457) with an
`errors` array naming the offending field. Ids are prefixed (`bot_`, `run_`,
`case_`). Full schemas are at `/docs`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/algorithms` | Reference implementations you can create a bot from |
| POST | `/bots` | Submit a bot (`source` or `algorithm`) |
| GET | `/bots`, `/bots/{id}` | List (filter `author`, page `limit`/`offset`), read |
| PATCH | `/bots/{id}` | Update; new `source` makes a new revision |
| DELETE | `/bots/{id}` | Delete with its runs (409 while a run is active) |
| POST | `/runs` | Evaluate a bot: `202 Accepted`, `Location` header; `?wait=N` to block |
| GET | `/runs`, `/runs/{id}` | List (filter `bot_id`, `status`), read with per-case results |
| POST | `/runs/{id}/cancel` | Cancel a queued or running run |
| DELETE | `/runs/{id}` | Delete a finished run |
| GET | `/cases`, `/cases/{id}` | Catalog with vitals, diagnosis and a drawable preview |
| GET | `/cases/{id}/values` | The array, paged as JSON or whole as binary |
| POST | `/cases` | Create a custom case from `values` or a `derive` recipe |
| POST | `/cases/preview` | Dry-run a recipe: vitals only, nothing saved |
| GET | `/cases/ops` | Recipe operations (damage, repair, shape) |
| GET | `/cases/audit` | Is the *benchmark* healthy? Duplicates, size mismatches, gaps |
| DELETE | `/cases/{id}` | Delete a custom case (provided cases: 403) |
| GET | `/leaderboard?suite=` | Rank bots; one cell per bot per case |
| GET | `/bots/{id}/profile` | Scaling exponent per condition, adaptivity, best and worst |
| GET | `/bots/{id}/trace` | Replay on a miniature: exact comparison/read/write counts |
| GET | `/health` | Liveness |

### Submit a bot

```bash
curl -X POST localhost:8000/bots -H 'content-type: application/json' \
  -d '{"name":"readme-bot","author":"kb","source":"def sort(arr):\n    return sorted(arr)\n"}'
```
```json
{"id":"bot_cjtgmjte","name":"readme-bot","author":"kb","description":"","algorithm":null,
 "revision":1,"source_sha256":"400d96e0...","created_at":"2026-12-16T02:35:38.180Z",
 "updated_at":"2026-12-16T02:35:38.180Z","source":"def sort(arr):\n    return sorted(arr)\n"}
```

Or start from the library: `{"name":"my-merge","algorithm":"merge_sort"}`.

Bad code is rejected before anything runs:

```json
{"type":"about:blank","title":"Unprocessable Content","status":422,
 "detail":"The bot source was rejected.",
 "errors":[{"field":"source","message":"syntax error on line 1, column 13: expected ':'"}]}
```

### Evaluate it

```bash
curl -i -X POST 'localhost:8000/runs?wait=30' -H 'content-type: application/json' \
  -d '{"bot_id":"bot_cjtgmjte","case_ids":["small-00","small-03"]}'
```
```
HTTP/1.1 202 Accepted
location: /runs/run_udvzpdg5
```
```json
{"id":"run_udvzpdg5","bot_id":"bot_cjtgmjte","bot_revision":1,"status":"completed",
 "case_ids":["small-00","small-03"],"timeout_s":10.0,"repetitions":3,"error":null,
 "created_at":"...","started_at":"...","finished_at":"...",
 "summary":{"total":2,"done":2,"passed":2,"failed":0,"total_best_ns":118977},
 "results":[
  {"case_id":"small-00","status":"passed","best_ns":8429,"median_ns":8903,"repetitions":3,
   "wall_ms":41,"peak_kb":13488,"detail":null},
  {"case_id":"small-03","status":"passed","best_ns":110548,"median_ns":113890,"repetitions":3,
   "wall_ms":36,"peak_kb":13512,"detail":null}]}
```

Choose cases with `suites` (`["small","medium","large","custom"]`, default
`["small"]`) or explicit `case_ids`. Without `?wait`, the run comes back
`queued`; poll the `Location`.

A result's `status` is one of:

| Status | Meaning | Example `detail` |
|---|---|---|
| `passed` | Output equals the answer key | |
| `wrong_output` | It ran, but the answer is wrong | `not sorted: output[0]=1000 > output[1]=999` |
| `timeout` | Exceeded `timeout_s` | `exceeded the 5s limit` |
| `error` | The bot raised | `RecursionError: maximum recursion depth exceeded` |
| `crashed` | The process died without reporting | `bot process died (exit code 7)` |

### Read a case's health

```bash
curl localhost:8000/cases/small-18
```
```json
{"id":"small-18","suite":"small","index":18,"family":"sorted-with-outliers","n":1000,
 "vitals":{"n":1000,"min":0,"max":999,"distinct":994,"inversions":4558,"inversion_ratio":0.009125,
           "runs":7,"monotone_runs":7,"rem":6,"health":99.1},
 "diagnosis":[{"code":"outliers",
   "finding":"Sorted apart from 6 displaced element(s) (0.6% of the array).",
   "treatment":"Pull the displaced elements out and re-insert them by binary search.",
   "ideal_cost":"O(n + k log n)"}, {"code":"fractured", "...": "..."}],
 "preview":[[0,5],[6,11],"..."]}
```

`preview` is `[min, max]` for up to 160 buckets: enough to draw the shape of a
500,000-element array from a 2 KB payload. To get the data itself, page it
(`/cases/large-06/values?offset=0&limit=1000`) or send
`Accept: application/octet-stream` for raw little-endian int64 with HTTP range
support.

### Change the data, change the outcome

```bash
curl -X POST localhost:8000/cases -H 'content-type: application/json' -d '{
  "name": "sorted-with-5-swaps",
  "derive": {"from": "medium-00", "steps": [{"op": "swap_pairs", "count": 5, "seed": 1}]}}'
```

Recipes are reproducible (random steps take a seed). Operations:

| Op | Kind | Effect | Params |
|---|---|---|---|
| `shuffle` | damage | Destroys all order | `seed` |
| `reverse` | damage | Reverses the array | |
| `rotate` | damage | Moves the first `by` elements to the end | `by` |
| `swap_pairs` | damage | Swaps `count` random pairs | `count`, `seed` |
| `quantize` | shape | Collapses values into `levels` buckets | `levels` |
| `sample` | shape | Keeps `n` evenly spaced elements | `n` |
| `head` | shape | Keeps the first `n` elements | `n` |
| `flip_descending_runs` | repair | Reverses every descending run | |
| `sort` | repair | Full cure | |

## How evaluation works

1. **Isolation.** Each (bot, case) pair runs in its own `python -I -S` process,
   in an empty temp directory with an empty environment, under rlimits (CPU,
   address space, file size, open files) and a wall-clock timeout that kills the
   process group.
2. **Timing.** Inside that process the harness copies the input, forces a GC,
   and times only the `sort()` call with `perf_counter_ns`. It repeats up to
   `repetitions` times while a soft budget lasts, and reports the **best**
   (least noisy estimate of the code's own cost) and the median. Slow bots get
   one repetition; fast ones get several.
3. **Verification.** The parent compares the output bytes with a pre-sorted
   answer key. On a mismatch it says *why*: wrong length, not sorted at index i,
   or sorted but not a permutation.
4. **One at a time.** A single worker runs one bot process at a time. Parallel
   benchmarks corrupt each other's timings, so throughput comes from more
   machines, not more threads.
5. **Machine-independent counts.** `GET /bots/{id}/trace` runs the bot on an
   instrumented list and returns exact comparisons, reads and writes. These are
   identical on any hardware, which wall time never is.

### Ranking

Per case, `ratio` = a bot's best time divided by the fastest bot's best time.
Bots are ranked by **cases passed** first (a fast wrong answer is worth nothing),
then by the **geometric mean of ratios**. Summing raw times would let the single
500,000-element case decide everything. Only results from a bot's *current*
revision count.

## What the data showed

All numbers are from one run on the development container.

| Finding | Evidence |
|---|---|
| Health is not one number | `small-18` is 99.1% healthy with 6 misplaced values. Insertion sort handles it 28× off the pace; bubble sort is **1,137×** off, because each outlier crawls one step per pass. |
| Five swaps can cost 4,000× | In sorted `medium-00`, swapping 5 random pairs takes bubble sort from 0.77 ms to 1,842 ms. Timsort goes from 0.064 ms to 0.073 ms. |
| Curing the data can kill a bot | Textbook quicksort sorts random `medium-03` in 11 ms. Sort that array first and the same bot dies with `RecursionError`. |
| A "careful" quicksort still has a nemesis | Median-of-three with 3-way partitioning passes 56 of 57, then times out on `large-13` (pipe organ): rise-then-fall data defeats that pivot rule. |
| Scaling shows up as a number | Insertion sort's fitted exponent is 1.00 on sorted input and 2.03 on reversed. |
| The suite has duplicates | Cases 00 and 11 are byte-identical in every file, and each file's case 07 is the next smaller file's case 03. `/cases/audit` reports both. |

![Leaderboard heat map](docs/img/board.png)

## Project layout

```
app/
  main.py            app factory, lifespan, wiring
  schemas.py         Pydantic request/response models (the API contract)
  routers/           bots, runs, cases, insights (leaderboard, profile, trace)
  store.py, db.py    SQL queries; SQLite schema
  evaluator.py       the single background worker
  sandbox/runner.py  parent side: launch, limit, verify
  sandbox/harness.py child side: time or trace one bot on one array
  cases.py           catalog and binary cache of arrays
  vitals.py          presortedness measures and diagnosis rules
  transforms.py      damage/repair operations for recipes
  algorithms/        11 reference sorts, one file each
  static/index.html  the dashboard (no build step, no dependencies)
data/                the three provided input files
examples/            deliberately broken bots
scripts/demo.py      seeds and evaluates everything through the public API
tests/               pytest suite on tiny fixture inputs
docs/DESIGN.md       decisions, trade-offs, what I would do next
docs/OPTIONS.md      the wider design space: contracts, sandboxes, puzzles, robots
docs/DATA.md         what is in the input files
```

## Design decisions, briefly

Full reasoning is in [docs/DESIGN.md](docs/DESIGN.md).

| Decision | Why | Cost |
|---|---|---|
| Runs are asynchronous (`202` + poll) | A large-suite run takes minutes | Clients must poll; `?wait=N` softens it |
| Bots have immutable revisions | A result must point at the code that produced it | One more table |
| Subprocess + rlimits, not containers | Zero setup for a reviewer; same files-in/files-out interface a container would use | Not a security boundary: no network or filesystem isolation |
| Time measured inside the child | Excludes interpreter start and input loading | A hostile bot could tamper; parent `wall_ms` is the untamperable upper bound |
| One serial worker | Timing fidelity | Low throughput on one box |
| SQLite, standard-library `sqlite3` | One file, nothing to install, easy to read | Single writer; no migrations tool |
| Arrays cached as binary files, not in the DB | Never re-parse 11 MB of text; never ship it by accident | A cache directory to manage |
| Diagnosis by explicit thresholds | Explainable and easy to change | Thresholds are judgment calls |

## AI tools

This version was built with Claude (Anthropic), working as a coding agent from
the brief and the input files: design, code, tests and documentation. Data
findings and benchmark numbers come from actually running the code, and are
reproducible with `scripts/demo.py`.
