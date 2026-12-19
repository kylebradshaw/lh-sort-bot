# Sort Bot API · live interview practice

This is a local rehearsal sheet. The submission bundle contains the implementation, tests, three input files, demo, example bot, README and API guide. It omits this sheet, the original assignment, prompts and exploratory notes.

## The two-minute walkthrough

1. Run `npm run demo`. Show the default JavaScript sort passing 13 cases. Explain line 5 with `[2, 10]`. The default order is `[10, 2]`. Patch the comparator and point to the new revision with 57 passes.
2. Open [api.ts](src/api.ts). Show the captured bot object, the single-run guard and the `finally` that releases it. A patch replaces the stored object. The captured object still describes the code that ran.
3. Sketch the flow in [Excalidraw](https://excalidraw.com/) using the [sequence diagram](API_DESIGN.md#evaluation-rules). Mark where code executes, where trusted answers stay and where the timer starts and stops.
4. Open [evaluation.ts](src/evaluation.ts). Explain why `[1,1,2]` is a bad answer for `[2,1,2]` even though it is ordered and contains the same set of values.
5. Run `npm run test:quick` before editing. Finish with `npm test` so the full fixture suite protects existing behavior.

## If asked how custom bots work

The API accepts a JavaScript function body. [The example](examples/frequency-sort.txt) counts occurrences in a map and sorts distinct keys. With n inputs and k distinct keys, the expected work is O(n + k log k) with O(k) auxiliary map space plus the returned array. On line 17 there are just six keys. On large line 7 all 500,000 are distinct. Predict the difference, then measure.

Acorn checks syntax. The server starts a disposable child for each case. Inside it, QuickJS runs the submitted JavaScript in WebAssembly without host callbacks or a module loader. The parent owns the deadline and expected answer. The child host times the guest call. No arbitrary JavaScript validator can prove that an algorithm only sorts. We limit what it can access and check its output instead. Production would require stronger OS isolation and separate tenants.

## Three changes to rehearse

### 1. Evaluate only one file

Clarify whether a missing filter means all files and what an unknown value should return. Start with tests for the default 57 and a filtered 19. Use an allowlist such as `small`, `medium`, `large`. Select from already loaded fixtures in the route before calling the evaluator. Store the selection in the report so totals from different suites do not get compared. No new file paths should come from a client.

### 2. Show the first incorrect value

Ask whether to show a zero-based index or human-readable position. Add one failing test for the first mismatch and one for an incorrect length. Change `checkAnswer` to return an outcome plus optional details. Preserve duplicate checks and keep full arrays out of responses. Update the example response.

### 3. Add a leaderboard

Clarify whether every revision competes or only the latest. Start with the existing history. Filter to a common suite and complete runs, then sort by total time with a deterministic tie break. Include a test that a fast incorrect run cannot win. If repeated runs matter, agree on best versus median before implementing.

## Questions worth expecting

| Question | Point to demonstrate |
| --- | --- |
| Why keep identical rows? | File and line define the benchmark. There are 57 cases and 52 distinct arrays. A repeated case can expose state leakage. |
| Why does the HTTP call take longer than the reported time? | It includes 57 child process startups, copying, validation and serialization. The score measures only the function calls. |
| Why one process per case? | It resets state and handles runaway code. The cost is startup overhead and a cold JavaScript runtime. Reusing a process changes those conditions. |
| Why one active evaluation? | It limits measurement interference on one machine. Multiple server processes would need coordination. |
| Why does a wrong answer return HTTP 201? | The evaluation report was created successfully. Whether the submitted bot solved the task is recorded separately. |
| What would you change for production? | Use separate execution hosts with OS quotas and denied network egress. Then consider durable storage, queued jobs, retries, resource budgets and repeated measurements as scale requires. |

## Handoff

The project folder contains the editable source. To work with Git history, clone the verified submission snapshot into a new directory.

```sh
git clone ./sort-bot.bundle sort-bot
cd sort-bot
npm ci
npm test
npm run demo
```

The bundle is a snapshot. Subsequent edits in the original folder will not appear in the clone. Make follow-up commits in the clone if you want to keep its history.
