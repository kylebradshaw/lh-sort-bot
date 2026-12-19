# Sort Bot Evaluation API

Submit a JavaScript sorting routine, run it on 57 supplied integer arrays and see which answers are correct and how long they took. Bot edits create revisions, so you can compare two implementations without overwriting earlier results.

**Execution boundary.** Bots run in QuickJS compiled to WebAssembly in a disposable child process. They receive one array and standard JavaScript built-ins. The API exposes no host callbacks, Node modules, credentials, file access or network client to guest code. The API scores the answer independently. Keep this single-operator demo on loopback. See [security limits](API_DESIGN.md#execution-boundary) before considering a public deployment.

## Run the demonstration

From the project root, use Node.js 24 and npm. No external services or database are required.

```sh
npm ci
npm test
npm run demo
```

The [demo client](scripts/demo.mjs) starts a temporary loopback server, submits a bot over HTTP, evaluates it, updates the source and runs it again. It then deletes the bot, retrieves the first report and stops the server. It generates its own temporary token.

| Function body | Expected passes | Why |
| --- | ---: | --- |
| `return values.sort()` | 13/57 | Default JavaScript sorting places 10 before 2. |
| `return values.sort((a, b) => a - b)` | 57/57 | The comparator orders numbers and preserves duplicates. |
| `return values` | 9/57 | Three rows in each file are already ordered. This control runs in the tests. |

## Try your own bot

The server accepts a **synchronous JavaScript function body**. The argument `values` is a private copy of one integer array. Return a dense array of integers in ascending numeric order. You can modify `values` in place, but you must return the result. Omit the surrounding function declaration. Use plain JavaScript without imports, packages, timers or asynchronous APIs. A program may use loops, helper functions, Map and Array methods. The runtime restricts capabilities. The evaluator checks whether the result is a correct sort.

For example, [frequency-sort.txt](examples/frequency-sort.txt) counts each integer, sorts the distinct keys and emits each key as many times as it appeared. A map avoids allocating a slot for every integer up to the maximum value.

The following Bash or zsh walkthrough uses curl and jq. Keep the same terminal open so the token is available to both server and client.

```sh
export SORT_BOT_TOKEN="$(node -p "require('node:crypto').randomBytes(32).toString('hex')")"
npm start &
```

Wait for `Loaded 57 cases`. Then submit the example file. To test another implementation, change the file path in the jq command.

```sh
base=http://127.0.0.1:3000/api/v1
auth="Authorization: Bearer $SORT_BOT_TOKEN"
bot_id=$(jq -n --rawfile source examples/frequency-sort.txt \
  '{name:"Frequency sort", source:$source}' | \
  curl -fsS -H "$auth" -H 'Content-Type: application/json' \
    --data-binary @- "$base/bots" | jq -er '.id')
curl -fsS -H "$auth" -X POST "$base/bots/$bot_id/evaluations" | \
  jq '{id, botRevision, summary, failures: [.cases[] | select(.outcome != "passed")]}'
```

Expect 57 passes and an empty failure list. Record the report ID to look it up again with `GET /api/v1/evaluations/{id}`. Bring the server back to the foreground with `fg` and stop it with Ctrl+C. The server holds up to 100 active bots and the 100 newest reports in memory. Restarting clears both.

## What happens during evaluation?

1. At startup the server reads each file, parses each line and builds trusted answers once. Repeated lines keep their own case IDs.
2. Acorn parses a submission for syntax without running it. Running it requires a separate POST. The server snapshots that revision, reserves the single evaluation slot and runs cases in file order.
3. Each child process sets up a private QuickJS runtime. The timer runs around the guest call, outside the guest. It excludes process startup, input transfer, compilation, result extraction and answer verification. One case gets up to 5 seconds of wall time within a 30-second run budget.
4. The server checks the output against the reference, including length and duplicate counts. A bad answer is still a valid measurement. A failed run has no comparable total time. The report always accounts for every case, including those skipped after a deadline.

The [API guide](API_DESIGN.md) covers all eight routes, request and response examples, the error contract, a sequence diagram and design alternatives.

## Where to make changes

| Responsibility | Source | Test |
| --- | --- | --- |
| Routes, token check, in-memory state and run history | [api.ts](src/api.ts) | [api.test.ts](test/api.test.ts) |
| Submission validation and bot revisions | [bots.ts](src/bots.ts) | [api.test.ts](test/api.test.ts) |
| Load inputs and build expected answers | [suite.ts](src/suite.ts) | [suite.test.ts](test/suite.test.ts) |
| Scheduling, correctness and timing totals | [evaluation.ts](src/evaluation.ts) | [evaluation.test.ts](test/evaluation.test.ts) |
| Child process and sandbox | [runner.ts](src/runner.ts), [worker.ts](src/worker.ts) | [evaluation.test.ts](test/evaluation.test.ts) |

Run `npm run test:quick` while editing. It uses tiny fixtures with real sandbox processes and a controlled clock. Run `npm test` to also exercise the three revisions across all supplied files. Both commands compile TypeScript first.

## Scope and AI use

The API uses Fastify, TypeScript, QuickJS in WebAssembly, Node child processes and the Node test runner. It deliberately keeps one active benchmark, synchronous HTTP responses and process-local storage. These choices keep comparisons simple on one machine. Results are single observations and may vary between runs.

OpenAI Codex assisted with fixture analysis, API design, implementation, tests, documentation and local verification.
