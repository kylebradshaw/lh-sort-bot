# Design notes

Decisions, the alternatives considered, and what I would change with more time.
Written to be argued with.

## 1. What the brief asks, and how I read it

| Brief | Here |
|---|---|
| Evaluate bot performance with simple benchmarking | `POST /runs`, per-case `best_ns` / `median_ns` |
| Users submit a bot; "users can submit their own sorting code" | `POST /bots` with real Python source, or a reference algorithm |
| CRUD API | Bots (full CRUD), runs (create, read, cancel, delete), custom cases (create, read, delete) |
| Basic error handling and validation | Problem-details errors; static source checks; five result statuses |
| Thoughtful data modelling | Immutable revisions; results keyed by (run, case); arrays outside the DB |
| Creative approach | Data health: vitals, diagnosis, treatment; the data lab; replay |

"Focus on API design and data modelling over complex implementations" shaped the
priorities. The sorting algorithms are textbook. The effort went into the
resource model, the contract, and into making results *mean* something.

## 2. Resource model

```
bots(id, name UNIQUE, author, description, algorithm, revision, created_at, updated_at)
bot_revisions(bot_id, revision, source, sha256, created_at)          append-only
runs(id, bot_id, bot_revision, status, case_ids, options, error, created/started/finished_at)
results(run_id, case_id, status, best_ns, median_ns, repetitions, wall_ms, peak_kb, detail)
custom_cases(id, meta)                                               array itself is a file
```

**Why revisions.** If `PATCH /bots/{id}` overwrote the source, every old result
would silently describe code that no longer exists. A run records
`bot_revision`; the leaderboard only reads results whose revision equals the
bot's current one, so editing a bot clears its standing until it is re-run.
Alternative considered: make bots immutable and force a new bot per change.
Simpler, but it loses identity ("my bot, improved") and makes names awkward.

**Why a run is a resource, not an action on a bot.** `POST /bots/{id}/evaluate`
returning results inline is the obvious minimal design. It breaks the moment a
run takes longer than an HTTP timeout, and it leaves no history. A run with its
own id gives polling, cancellation, history and a natural place for options
(`timeout_s`, `repetitions`, which cases).

**Why cases are resources.** The brief treats inputs as files. Giving each array
an id, a name and metadata is what makes per-case results, filtering by
diagnosis, custom cases and the audit possible. Line numbers are a fragile
identity: reorder a file and every result changes meaning. Each case also has a
`sha256`, which is how the audit finds duplicates.

**Why `case_ids` is stored on the run.** The set of cases in a suite can change
(custom cases come and go). A run must remember exactly what it was asked to do.

## 3. API contract choices

- **`202 Accepted` + `Location`** for run creation, with `?wait=N` as a
  convenience. Considered: server-sent events for progress (nicer UI, more
  moving parts; a good live-coding extension), and webhooks (overkill here).
- **PATCH, not PUT**, for bots. Partial updates match how people edit; explicit
  `null` is rejected rather than guessed at.
- **Unknown fields are errors** (`extra="forbid"`). A typo like `"sauce"` should
  not be silently dropped.
- **One error shape** everywhere: RFC 9457 problem details plus a field-level
  `errors` list. Validation, 404, 409 and 413 all look the same to a client.
- **Status codes carry meaning**: 409 for "conflicts with current state"
  (duplicate name, deleting a bot with active runs, cancelling a finished run),
  403 for "read-only resource", 413 for an oversized array, 422 for bad input.
- **`cancel` is a POST sub-resource**, `DELETE` removes the record. Overloading
  DELETE to mean both is a common source of confusion.
- **Offset pagination.** Fine at this scale; cursor pagination is the change to
  make if lists grow or need stable ordering under writes.
- **Times in integer nanoseconds.** No float rounding, no unit ambiguity; the
  field name carries the unit.
- **Not done:** auth and ownership (anyone can edit any bot), rate limiting,
  idempotency keys on POST, ETag/If-Match on PATCH. Each is a clean add-on.

## 4. Running untrusted code

The brief says shortcuts are encouraged. The options, from least to most
isolated:

| Option | Isolation | Setup cost | Verdict |
|---|---|---|---|
| Pick from built-in algorithms only | Total (no user code) | None | Supported, but does not meet "submit their own code" |
| `exec()` in the API process | None: an infinite loop kills the server | None | Rejected |
| **Subprocess + rlimits + timeout** | Crashes, hangs, memory, CPU | None | **Chosen** |
| Subprocess in a container / nsjail / gVisor | Adds filesystem and network isolation | Docker or a jail binary | The production answer |
| microVM (Firecracker) | Strongest | Heavy | For hostile multi-tenant use |
| WebAssembly (Pyodide, or bots compiled to WASM) | Strong, portable, deterministic fuel metering | New toolchain; timings differ from native | Attractive long-term |
| Bots as remote services (webhook) | Total; bot runs on the author's machine | Network noise dominates timing | Good for a different game |

The chosen runner communicates only through files (input, output, report). That
is deliberate: swapping `subprocess.Popen([python, ...])` for
`docker run --network none ...` changes one function, not the design.

**What it stops:** infinite loops, runaway memory, recursion bombs, `os._exit`,
segfaults, huge output, a bot importing from the app's environment.
**What it does not stop:** network access, reading world-readable files, forking
(no `RLIMIT_NPROC`, which is per-user and would hit the server too). Stated
plainly so nobody mistakes it for a security boundary.

**Trust model for results.** Correctness is decided by the parent from an answer
key, so a bot cannot lie about being right. Timing is measured in the child, so
in principle a hostile bot could tamper with it. The parent also records
`wall_ms`, which the bot cannot fake and which bounds the truth from above.
Fully trustworthy timing needs the measurement outside the bot's address space
(time the whole process, subtract a calibrated baseline) at the cost of noise.

## 5. Measuring time honestly

- Time only `sort()`, on a fresh copy each repetition (in-place bots would
  otherwise sort already-sorted data the second time).
- Report the **minimum**: noise only ever adds time. The median is kept for
  people who prefer it.
- Adaptive repetitions under a soft budget, so a quadratic bot is not run three
  times on a large array.
- Serial execution. Known remaining noise: CPU frequency scaling, other tenants
  on the host, GC inside the timed call.
- Known unfairness: the GC is forced *before* the call, not disabled during it.
- Wall time is hardware-dependent, so the trace endpoint offers **operation
  counts** as a second, deterministic lens. A real ranking could use counts as
  the primary metric and time as a tie-breaker.

## 6. Data health

The measures in `vitals.py` are the standard *measures of presortedness* from
the adaptive-sorting literature (Mannila 1985; Estivill-Castro and Wood 1992),
renamed for a reader who has never met them:

| Vital | Literature name | Sorted | What exploits it |
|---|---|---|---|
| `inversions` | Inv | 0 | Insertion sort: O(n + Inv) |
| `runs` | Runs | 1 | Natural merge sort: O(n log Runs) |
| `monotone_runs` | (Timsort's run detection) | 1 | Timsort |
| `rem` | Rem = n − longest non-decreasing subsequence | 0 | O(n + Rem log n) |
| `distinct` | | any | Counting sort, 3-way quicksort: O(n + d) |

`health` is `100 × (1 − Inv / max Inv)`. It is a useful headline and a bad
predictor on its own, which is the point of having several vitals: `small-18` is
99.1% healthy and still costs bubble sort a thousand-fold slowdown, because its
six outliers must each travel the length of the array.

Diagnosis is a short list of threshold rules, returning every finding that
applies, primary first. Rules were chosen over a learned classifier because each
one can be read, defended and edited in a minute.

**Two levels of health.** `/cases/{id}` answers "is this array ordered?".
`/cases/audit` answers "is this benchmark sound?": duplicated arrays that
double-weight one shape, cases whose size does not match their suite, and edge
cases nobody tests (empty, single element, negatives, all equal). The provided
files are syntactically clean; the defects are at the suite level.

**Fixing.** The policy is *flag, never mutate*: provided cases are read-only,
because silently "cleaning" a benchmark changes what is measured. Repairs happen
by deriving a new case with a recorded recipe, so every experiment is
reproducible and the original is always there to compare against.

## 7. Known quirks

- A bot that returns its input instantly legitimately "wins" already-sorted
  cases, so it sets the baseline ratio for them. Ranking by cases passed first
  keeps it at the bottom, but it does make honest bots' ratios on those cases
  look worse. Fix: take baselines only from bots that pass the whole suite.
- Duplicate cases are reported by the audit but still counted twice in scores.
- The trace cache and cancellation flags live in process memory: fine for one
  process, wrong for several.
- First start spends about 5 s indexing; later starts read a cache in `var/`.
- Bots are Python only.

## 8. What I would do next

1. Containerised runner with no network (same interface).
2. Auth, ownership of bots, per-user quotas.
3. Progress over server-sent events; idempotency keys on `POST /runs`.
4. Score by family, de-duplicated by content hash.
5. A generated edge-case suite (empty, n=1, negatives, int64 extremes, a
   median-of-three killer), versioned separately from the provided data.
6. Postgres and a real queue once there is more than one worker machine.

## 9. Extension points for a live session

Places where a new requirement lands cleanly:

| Ask | Where it goes |
|---|---|
| New metric (stability, memory rank) | `harness.py` report, `results` column, `CaseResult` schema |
| New language | A second harness behind `run_bot`; `bots.language` column |
| New ranking rule | `routers/insights.py: leaderboard` (pure function over cells) |
| Tags, search, ownership on bots | `bots` table, `list_bots` filters |
| Compare two bots head to head | New read model next to `bot_profile` |
| Scheduled or batch runs | `Evaluator.submit` is the only entry point |
| New data operation | One decorated function in `transforms.py` |
| New diagnosis | One rule in `vitals.diagnose` |
