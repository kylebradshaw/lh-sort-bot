# Sort Bot Evaluation API

**Implemented contract · v1 · local take-home**

A developer submits a JavaScript sorting function, runs it against all 57 supplied arrays and gets a report showing which cases passed and how long the bot took. The quickest way to review the design is to [walk through a submission](#submit-and-evaluate-a-bot).

See the [README](README.md) for the one-command demo and a multi-line [custom bot](examples/frequency-sort.txt). The example responses here use illustrative IDs and timings.

## Scope and decisions

| Requirement | Design decision |
| --- | --- |
| Submit user-written sorting code | Accept a name and a synchronous JavaScript function body as JSON. A reviewer can try a new algorithm without changing the server. |
| CRUD | Bots support create, list, read, update and delete. Each evaluation is a historical measurement, so clients can create and read it but cannot edit its score. |
| Evaluate the provided inputs | One request runs one bot revision against every line in all three files. The server owns the inputs and the expected answers. |
| Measure time to solve | Record elapsed milliseconds per case. Publish a comparable total only when all 57 answers are correct. |
| Document and extend the solution | Keep HTTP handling, bot execution, scoring and storage separate. Include a reproducible walkthrough and acceptance checks in the repository. |

## Execution boundary

A caller can submit ordinary synchronous JavaScript. The service cannot infer the intent of an arbitrary program. It limits the resources that program can use and checks the answer against a reference it never shares with the bot.

| Layer | Control |
| --- | --- |
| HTTP | Listen on `127.0.0.1`. The server requires a bearer token configured as 64 hex characters. Generate 32 random bytes as shown below. Keep it out of source control. There is one operator with access to every bot. |
| Admission | Limit request bodies to 64 KiB and function bodies to 16 KiB. Parse syntax with Acorn. The API never evaluates bot source in Node. Allow only one evaluation at a time. |
| Host process | The API forks a fixed entry point for each case, with an empty environment, ignored standard streams and a private IPC channel. Node permissions restrict reads to the worker file, package manifest and dependencies. No write, subprocess or worker permissions are granted. Host string code generation is disabled. |
| Guest runtime | [QuickJS compiled to WebAssembly](https://github.com/justjake/quickjs-emscripten) compiles the function body inside the guest. It has no configured module loader or host bindings. Standard JavaScript built-ins remain available. The guest receives a copy of one row. |
| Limits | QuickJS has a 128 MiB allocation budget, 512 KiB stack budget and interrupt handler. The child has a 128 MiB V8 old-space limit. The parent enforces a 5-second case and 30-second run deadline. These allocation limits do not cap total operating-system memory. |
| Results | The host times the call. A guest-side helper captures built-ins before execution and copies only own integer data elements into a fresh array. Oversized arrays, holes and accessors are rejected. Only bounded numeric JSON or a failure signal crosses out of the guest. The API checks every value. Guest error messages are never returned. |

This replaces the earlier design that executed submissions directly in a Node worker thread. The [Node permission model](https://nodejs.org/api/permissions.html) is an additional restriction on the runner. Isolating guest execution in a separate JavaScript engine is the primary control. Neither a syntax check nor a thread timeout can provide that boundary alone.

## HTTP contract

Base URL is `http://127.0.0.1:3000/api/v1`. Send `Authorization: Bearer <token>` on every request and `Content-Type: application/json` for JSON bodies. IDs are opaque server-generated strings. Timestamps use UTC.

| Method | Path | Request | Success |
| --- | --- | --- | --- |
| POST | `/bots` | `name`, `source` | `201` with bot and `Location: /api/v1/bots/{id}` |
| GET | `/bots` | None | `200` with `{"items":[...]}` containing active bots without source |
| GET | `/bots/{id}` | None | `200` with the current bot, including source |
| PATCH | `/bots/{id}` | `name`, `source` or both | `200` with the updated bot |
| DELETE | `/bots/{id}` | None | `204` with no body |
| POST | `/bots/{id}/evaluations` | None | `201` with the finished evaluation and `Location: /api/v1/evaluations/{id}` |
| GET | `/evaluations?botId={id}` | Optional bot filter | `200` with `{"items":[...]}` containing evaluations without case details, newest first |
| GET | `/evaluations/{id}` | None | `200` with the evaluation and all 57 case results |

### Bot contract

- `name` is a trimmed string of 1–80 characters. Names may repeat. IDs identify bots.
- `source` is a nonblank JavaScript function body of at most 16 KiB in UTF-8. It receives one argument, `values`, a fresh array of integers. It must return a dense array of safe integers in ascending numeric order with every duplicate preserved. It may mutate its copy. A promise or an omitted return value fails validation.
- On create or update, check syntax without invoking the function. Reject unknown fields, an empty patch and invalid values. Apply a patch atomically. A material change increments the revision once. An identical patch leaves it unchanged.
- Each evaluation snapshots the current revision, name and source at start. Later edits or deletion cannot change the report. Deleted bots disappear from the collection and return `404` on direct access. Their evaluations remain readable until eviction or restart.

## Submit and evaluate a bot

The API uses Node.js 24, TypeScript and Fastify. The repository includes a lockfile, `npm start` and `npm test`. The walkthrough uses Bash or zsh, curl and jq. Run from the repository root with the three supplied text files present.

### 1. Start the local server

Use one terminal so the background server and client share the same token.

```sh
npm ci
export SORT_BOT_TOKEN="$(node -p "require('node:crypto').randomBytes(32).toString('hex')")"
npm start &
base='http://127.0.0.1:3000/api/v1'
api() {
  curl --silent --show-error --fail-with-body \
    -H "Authorization: Bearer $SORT_BOT_TOKEN" "$@"
}
```

Wait for the server to report that all 57 cases loaded. The first request should return `{"items":[]}` on a fresh process.

```sh
api "$base/bots"
```

### 2. Register a numeric sort

```sh
bot=$(api "$base/bots" -H 'Content-Type: application/json' -d '{
  "name": "Numeric sort",
  "source": "return values.sort((a, b) => a - b);"
}')
bot_id=$(printf '%s' "$bot" | jq -er '.id')
printf '%s\n' "$bot" | jq .
```

Example response, `201 Created`

```json
{
  "id": "bot_01",
  "name": "Numeric sort",
  "source": "return values.sort((a, b) => a - b);",
  "revision": 1,
  "createdAt": "2026-12-16T02:00:00Z",
  "updatedAt": "2026-12-16T02:00:00Z"
}
```

### 3. Run all 57 cases and inspect the largest one

```sh
run=$(api -X POST "$base/bots/$bot_id/evaluations")
run_id=$(printf '%s' "$run" | jq -er '.id')
printf '%s' "$run" | jq '{
  id, botId, botRevision, botName, suite, startedAt, finishedAt, summary,
  largest: (.cases | max_by(.length))
}'
```

Example projection of the `201 Created` response. The times below illustrate the format. The full response contains a `cases` array, and jq selects the largest entry.

```json
{
  "id": "eval_01",
  "botId": "bot_01",
  "botRevision": 1,
  "botName": "Numeric sort",
  "suite": "provided-v1",
  "startedAt": "2026-12-16T02:00:05Z",
  "finishedAt": "2026-12-16T02:00:08Z",
  "summary": {
    "total": 57,
    "passed": 57,
    "failed": 0,
    "skipped": 0,
    "totalSolveMs": 386.412
  },
  "largest": {
    "file": "inputs_large.txt",
    "line": 7,
    "length": 500000,
    "outcome": "passed",
    "solveMs": 127.384
  }
}
```

### 4. Change the algorithm and compare revisions

JavaScript's default sort compares string representations. This deliberately flawed revision puts 10 before 2 on line 5.

```sh
api "$base/bots/$bot_id" | jq .
api -X PATCH "$base/bots/$bot_id" -H 'Content-Type: application/json' -d '{
  "source": "return values.sort();"
}' | jq '.revision'
api -X POST "$base/bots/$bot_id/evaluations" | jq '.summary'
api "$base/evaluations?botId=$bot_id" | jq '.items[] | {botRevision, summary}'
```

Expected revision 2 summary if every case finishes within the deadline

```json
{"total":57,"passed":13,"failed":44,"skipped":0,"totalSolveMs":null}
```

### 5. Delete the bot and retrieve its original report

```sh
api -X DELETE "$base/bots/$bot_id" -w '%{http_code}\n'
api "$base/evaluations/$run_id" | jq '{botRevision, summary}'
```

The delete returns `204`. The original report still shows revision 1 and its result. A subsequent `GET /bots/{id}` returns `404`.

## Evaluation rules

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant E as Evaluator
    participant W as QuickJS child
    C->>A: POST /bots/{id}/evaluations
    A->>E: Snapshot bot and reserve run
    loop Each supplied case
        E->>W: Send source and fresh input
        alt Function returns
            W-->>E: Output and duration
            E->>E: Compare with reference
        else Deadline reached
            E->>W: Kill child process
            E->>E: Record timeout
        end
    end
    E-->>A: Summary and case results
    A->>A: Save immutable report
    A-->>C: 201 Created with report
```

### Load the suite once

Read the files in the order below. Each line is a comma-separated array of base-10 integers. Preserve the file and one-based line number, even when two rows are identical. The cases range from 100 to 500,000 elements.

| Source | Cases | Integers | Largest array |
| --- | ---: | ---: | ---: |
| [inputs_small.txt](inputs_small.txt) | 19 | 22,100 | 5,000 |
| [inputs_medium.txt](inputs_medium.txt) | 19 | 221,000 | 50,000 |
| [inputs_large.txt](inputs_large.txt) | 19 | 2,210,000 | 500,000 |

At startup, allow a final newline and CRLF. Reject missing files, unexpected row counts, blank rows, empty tokens, fractions and unsafe integers. Report the file, line and offending column when available. Fail startup if the suite is incomplete. Precompute a trusted numeric sort of each row and retain the untouched inputs. Bump the suite version when fixtures change.

### Execute one case at a time

1. Accept one evaluation at a time. Snapshot the bot before starting. Leave CRUD and historical reads available.
2. Start a fresh sandbox process for each case. Send only the function body and a copy of the input. Keep the expected output in the parent. Prepare the function before starting the clock.
3. In the child host, read [`process.hrtime.bigint()`](https://nodejs.org/api/process.html#processhrtimebigint) immediately before and after the synchronous call. Convert elapsed nanoseconds to milliseconds. Exclude file I/O, reference sorting, process startup, message transfer and answer checking.
4. In the parent, compare the returned array with the reference. Check type, length, every index and every value. For example, `[1,1,2]` is ordered and has the same length and distinct values as `[2,1,2]`, but the counts are wrong.
5. Record the outcome and dispose of the process. Enforce a 5-second wall-clock deadline per case and a 30-second budget for the whole run. These limits include overhead. On expiry, kill the child, mark the active case `timeout` and continue if time remains. Mark unstarted cases `skipped` when the run deadline expires.
6. Store the report and release the evaluation slot, including on error. Return the report with `201` even when the bot failed cases. A server failure that prevented measurement is a separate HTTP error.

### Interpret the report

| Case outcome | Meaning | `solveMs` |
| --- | --- | --- |
| `passed` | Exact match with the trusted answer | Measured |
| `wrong_answer` | Integer array with missing items, wrong order or wrong counts | Measured |
| `invalid_output` | Missing return, wrong type, excessive length, holes, accessors or invalid elements | Measured |
| `runtime_error` | Exception, guest resource failure or unexpected child exit | `null` |
| `timeout` | Active case exceeded a deadline | `null` |
| `skipped` | Run deadline prevented this case from starting | `null` |

`passed + failed + skipped = total = 57`. Failed includes wrong answers, invalid outputs, exceptions and timeouts. Sum the unrounded call durations for a perfect run, then round to three decimal places for display. Otherwise return `totalSolveMs: null`. A shorter run caused by failure must never appear faster than a complete solution.

This is a single-pass benchmark. Compare results on the same suite, machine and runtime. A fresh process reduces cross-case state but introduces cold-start variability. Compare QuickJS timings with other QuickJS timings on the same machine. The interval between `startedAt` and `finishedAt` includes setup and verification, so it will exceed the measured solve time.

## Errors and data model

Use the same JSON envelope for request errors. For example, an invalid patch returns `422` and leaves the previous revision intact.

```json
{"error":{"code":"invalid_source","field":"source","message":"Expected a valid JavaScript function body."}}
```

| HTTP status | When to return it |
| --- | --- |
| `400` / `415` | Malformed JSON or unsupported request media type |
| `401` | Missing or invalid bearer token |
| `404` | Unknown bot or evaluation ID on a resource route |
| `409` | Another evaluation is running, or the 100-bot limit was reached. |
| `413` / `422` | Request exceeds the 64 KiB body limit, or parsed fields violate the contract |
| `500` | Internal failure, such as inability to start a child process. Return a generic message and log diagnostic details locally. |

Use in-memory maps for bots and evaluations. The repository needs no database setup. The API permits 100 active bots and retains the latest 100 reports, evicting the oldest report when necessary. Restarting clears both maps. A bot owns its current source and revision. An evaluation stores an immutable snapshot of the bot, suite version, timestamps, summary and ordered case results. Keep the source snapshot internal. Return neither input arrays nor sorted outputs in reports.

## Implementation and acceptance checks

Keep four responsibilities separate. Fastify routes validate requests and map errors to HTTP responses. Two maps in the Fastify app store bots and reports. An evaluator loads the suite, checks answers and aggregates results. A disposable child runs one submission against one array in QuickJS. This separation lets a reviewer change scoring without touching HTTP handlers.

| Check | Expected evidence |
| --- | --- |
| Create, list, retrieve, patch and delete | The first revision is 1. An invalid patch leaves it unchanged. A valid change increments it. Deletion preserves history. |
| Numeric sort, default string sort, unchanged input | Respectively **57, 13 and 9** correct answers out of 57. The full integration test checks these counts through the API. |
| Missing duplicate, missing return, exception and infinite loop | Distinct outcomes. The server stays responsive and a later evaluation can run. |
| Sandbox regressions | Check for unavailable host APIs, cross-case state, invalid or excessive output, recursion, memory exhaustion and recovery. |
| Two simultaneous evaluation requests | One starts. The other receives `409`. The accepted run uses its original bot revision throughout. |
| Input integrity | Run the in-place numeric sort, then the unchanged-input bot. The second still passes only 9 cases. |
| Timing and totals | With a fake clock, verify unit conversion, exclusion of setup, null totals on failure and explicit skipped cases after timeout. |

**Trade-offs.** Synchronous requests keep the walkthrough short. Longer suites would justify a queued job with `202 Accepted` and polling. Persistent history would justify SQLite. Starting a process per case costs time, but keeps state and cleanup local to one invocation.

## Before public deployment

The local API assumes a single operator. This design has no tenant separation, per-user quotas, hardened OS isolation or independent security review. A runtime vulnerability or repeated requests could still compromise availability. For public use, move execution off the API host to disposable low-privilege environments with network egress denied, strict OS CPU and memory quotas and no application secrets. Add per-user authorization, throttling, monitoring, patch management and security testing. Verify timing fairness separately if scores decide a competition.
