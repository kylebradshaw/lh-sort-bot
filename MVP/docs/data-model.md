# Data model

This document describes the data that the Sort Bot Evaluation API holds, how the parts relate, and why the model has this shape. The models are in [`app/models.py`](../app/models.py), the storage is in [`app/store.py`](../app/store.py), and the input cases are in [`app/suite.py`](../app/suite.py).

![The data model: Bot, Evaluation, CaseResult, Summary, SuiteSummary, Case, the edit token hash and the source snapshot](data-model.svg)

The editable source of the picture is [`data-model.excalidraw`](data-model.excalidraw). Open it at [excalidraw.com](https://excalidraw.com). The SVG is a plain drawing of the same shapes, so write it again after you change the diagram.

## The short version

- A bot is Python source with a name and a version number.
- An evaluation is one run of one bot version over one or more suites. It never changes after the run.
- An evaluation holds one case result for each input line and one summary with a score for each suite.
- A case is one line of an input file. The server reads the cases at startup and does not store them with the bots.
- All of it lives in memory in one process. A restart clears the bots and the evaluations.

## Entities

### Bot

A bot is the only resource that a client can change. Storage: `Store._bots`, a dictionary from id to `Bot`.

| Field | Type | Meaning |
| --- | --- | --- |
| `id` | integer | Primary key. The store counts up from 1 and never uses an id again. |
| `name` | string, at most 80 characters | A label. Not unique. The server picks one when the client sends none. |
| `source` | string, at most 100 KB | Python source that defines `sort(arr)`. |
| `version` | integer | Starts at 1. Goes up by 1 on a `PUT` that changes the source. A `PUT` with the same source, or one that changes only the name, keeps the version. |
| `created_at`, `updated_at` | UTC time | Set by the server. |

### Edit token hash

Storage: `Store._token_hashes`, a dictionary from bot id to a SHA-256 hash. `POST /bots` returns the token one time. The server keeps the hash only, and no response contains the hash. The token proves that the caller owns one bot. It does not identify a person.

### Evaluation

Storage: `Store._evaluations`, a dictionary from id to `Evaluation`.

| Field | Type | Meaning |
| --- | --- | --- |
| `id` | integer | Primary key, counted up from 1. |
| `bot_id` | integer | The bot that ran. |
| `bot_version` | integer | The bot's version at the start of the run. |
| `suites` | list of suite names | The suites that ran, always in the order of `SUITE_NAMES`, whatever order the client sent. |
| `created_at` | UTC time | When the run finished. |
| `summary` | `Summary` | The totals and the scores. |
| `results` | list of `CaseResult` | One for each input line, in run order. |

### Source snapshot

Storage: `Store._evaluation_sources`, a dictionary from evaluation id to the source that the run used. A bot keeps only its newest source, so this snapshot is how an old evaluation still shows its code after a `PUT`. `GET /evaluations` returns it in each row as `source`.

### CaseResult

One input line in one evaluation. It is a value inside `Evaluation.results` and has no id of its own.

| Field | Type | Meaning |
| --- | --- | --- |
| `suite`, `line` | suite name, integer | Together they identify the case: the file and the line number in the file. |
| `size` | integer | Number of elements in the input. |
| `status` | `ok`, `wrong_output`, `error`, `timeout` or `skipped` | How the case ended. |
| `time_ms` | number or null | The `sort(arr)` call only. |
| `wall_ms` | number or null | The whole subprocess. |
| `ratio` | number or null | `time_ms` divided by the `sorted()` baseline of the same case. Null unless the status is `ok`. |
| `detail` | string | Why the case is not `ok`. Empty when it is. |

### Summary and SuiteSummary

`Summary` is a value inside `Evaluation.summary`. The server computes it one time, at the end of the run, from the case results.

| Field | Meaning |
| --- | --- |
| `suites`, `cases`, `passed` | What ran and how many cases were `ok`. |
| `by_status` | A count for each of the five statuses. |
| `total_time_ms` | Sum of `time_ms`. Null unless every case passed. |
| `score` | Geometric mean of `ratio`. 1.0 matches `sorted()`, and lower is better. Null unless every case passed. |
| `by_suite` | One `SuiteSummary` for each suite that ran: `cases`, `passed`, `time_ms` and `score`, with the same null rule for each suite. |

### Case

One line of an input file. `load_suite()` reads the files at startup and keeps the cases in `Evaluator.suite`, a dictionary from suite name to a list of `Case`. A case is not in the `Store` and no route returns it.

| Field | Meaning |
| --- | --- |
| `suite`, `line`, `size` | The file, the line number and the number of elements. |
| `raw` | The bytes of the line, sent to the bot on stdin. |
| `expected` | The correct output, computed with `sorted()`. |
| `baseline_ns` | The best of 5 `sorted()` runs on this input. The divisor of every `ratio`. |

### EvaluationRow

`GET /evaluations` returns rows of this shape. It is a read view and the server does not store it: an evaluation without `results`, plus the bot's name and the source snapshot. The name is the bot's name now. The source is the source at the time of the run.

## Relations and rules

| Relation | Rule |
| --- | --- |
| Bot to Evaluation | One to many. `DELETE /bots/{id}` removes the bot, its token hash, its evaluations and their source snapshots in one locked step. |
| Bot to edit token hash | One to one. |
| Evaluation to source snapshot | One to one. |
| Evaluation to CaseResult | One to many: one for each case in the suites that ran. A case that did not run because the time budget was spent is stored as `skipped`, so the count is always complete. |
| Evaluation to Summary to SuiteSummary | One summary, with one suite summary for each suite that ran. |
| CaseResult to Case | Many to one, by `(suite, line)`. A soft reference: nothing checks it after the run. |

Three rules protect the data:

- An evaluation is a record of a finished run. No route changes one. The only way to remove one is to delete its bot.
- The evaluator copies the bot (source and version) before the run. A `PUT` during the run does not change what is measured or what the evaluation records.
- If the bot is deleted during the run, the store refuses the new evaluation and the client gets `404`. No evaluation can point at a bot that does not exist.

## Why this shape

| Decision | Reason | What it costs |
| --- | --- | --- |
| The evaluation is its own resource | A bot keeps its history, and each run shows where an algorithm is strong or weak | A second id and three more routes |
| The version is a number on the bot, and each evaluation keeps the source it ran | Small. Old results stay tied to the code that made them, and one bot's versions can be compared | The source is stored again for every evaluation. Old versions cannot be listed or run again |
| Case results and the summary are values inside the evaluation | They have no life apart from the evaluation, and one `GET` returns the whole run | No route can query cases across evaluations |
| The summary is stored, not computed on each read | It cannot change, because the evaluation cannot change | Some data is held two times |
| Scores are null unless every case passed | A fast wrong answer must never rank above a slow correct one | A bot with one failed case has no score for that suite |
| Cases are loaded from files and are not in the store | The inputs are fixed for the life of the process | A new data set needs a restart |
| The edit token is kept as a hash | A copy of the server's memory does not give anyone the tokens | A lost token cannot be shown again |

## Data sets

A data set is called a suite in the code and in the API. It is one text file, `data/inputs_<name>.txt`, with one case on each line.

![How a data set moves through the service, and the steps to add one](data-sets.svg)

The editable source is [`data-sets.excalidraw`](data-sets.excalidraw).

### Add a data set

The suite names are in two places on purpose. `SUITE_NAMES` in `app/config.py` is a plain tuple that the loader, the routes and the pages loop over. `SuiteName` in `app/models.py` is a literal type, which is what makes the OpenAPI document list the names. A test fails if the two differ.

To add a data set named `huge`:

1. Add the file `data/inputs_huge.txt`: one case on each line, integers with commas between them.
2. Add `"huge"` to `SUITE_NAMES` in `app/config.py`. The position sets the order in every response and the column order on the page.
3. Add `"huge"` to `SuiteName` in `app/models.py`.
4. Add `"huge"` to `SUITES` in `app/fillup.py`. A test fails if you do not.
5. Run `python -m app.export_openapi`, then update the tests and the README text that name three suites or 57 cases.

Nothing else changes. The loader computes the expected output and the baseline for the new cases. The evaluator, the summary, the `suites` filter with its error message, and both `/evaluations` pages with their filter links read the names from `SUITE_NAMES`.

This was checked on 2026-12-20 with a two-line file and steps 1 to 3 only: the new suite could be evaluated, it got a score, the `suites` filter accepted it and the `v=2` page showed a column for it. Four tests failed, as expected: the fill-up list, the committed OpenAPI file and two tests that count the suites or the cases.

Two limits to know before the file is large. The evaluation budget is 60 s for all the suites of one run, so a slow bot gets more `skipped` cases when it runs more suites. An evaluation with no `suites` in the body runs every suite, so it gets longer.

A data set that a user uploads at run time is a larger change. The suite becomes a resource with its own routes, the name is checked against the store and not against a literal type, and the baselines are computed on upload. The `Case` shape and the evaluator do not change.

### Compare across data sets

What works now:

- Every evaluation has a score for each suite in `summary.by_suite`.
- The `v=2` page of `GET /evaluations` shows one row for each bot and one column for each suite, with the bot's best score in each cell.
- A score is a ratio to `sorted()` on the same input, so the scores of two suites have the same unit.

What does not work now:

- The JSON route has no ranking for one suite across all evaluations. The `suites` filter keeps evaluations that ran exactly those suites, so an evaluation over all three suites is not in `suites=small`, although it holds a small-suite score.
- The total `score` of an evaluation over `small` and one over `small,medium,large` cannot be compared, because they cover different inputs.
- No route shows how one bot's time grows with input size.

How to add it:

1. A query parameter `covers=small` on `GET /evaluations` that keeps every evaluation with a score in `by_suite["small"]` and sorts by that score. The logic exists in `evaluations_v2` in `app/pages.py`. Move it to a function that the route and the page share.
2. Time against size. Each case result has `size` and `time_ms`, so one evaluation over all the suites gives 57 points for a growth curve. This needs no new stored data.
3. Less noise on small inputs. The baseline is the best of 5 warm runs and a bot gets one cold run, so `sorted()` itself scores about 1.5 on the small suite and about 1.0 on the large suite. Until a bot also gets several runs and the median, a small difference between two suites means little.

## Memory

The service limits the memory of a bot. It does not measure it. The harness sets an address-space limit of 1,024 MB for each case (`memory_limit_mb` in `app/config.py`). Linux enforces the limit and the case ends as `error`. macOS refuses the limit, and the server logs `limit_not_enforced` one time. No response has a memory number.

To add a peak-memory metric:

1. In `app/harness.py`, after the `sort(arr)` call, read `resource.getrusage(resource.RUSAGE_SELF).ru_maxrss` and add it to the header line. The unit is kilobytes on Linux and bytes on macOS, so convert it there.
2. In `app/evaluator.py`, read the new header field and pass it to `_result`.
3. In `app/models.py`, add `peak_memory_kb: int | None` to `CaseResult`, and a maximum for each suite to `SuiteSummary`.
4. Run `python -m app.export_openapi` and add a test.

The number is the peak of the whole subprocess: the interpreter, the parsed input and the bot. To see the bot's part, subtract the peak of a bot that returns `sorted(arr)` on the same case. As with `time_ms`, the bot shares a process with the harness and can forge the number.

## From memory to a database

The `Store` methods are the only code that touches the dictionaries, so a database replaces one file. The dictionaries map to tables in this way:

| Now | Table |
| --- | --- |
| `Store._bots` and `Store._token_hashes` | `bots`, with a `token_hash` column |
| `Store._evaluations` and `Store._evaluation_sources` | `evaluations`, with `bot_id` as a foreign key that deletes on cascade, a `source` column and the summary as JSON |
| `Evaluation.results` | `case_results`, with the key `(evaluation_id, suite, line)` |
| `Evaluator.suite` | Stays in memory, loaded from the files. It becomes a `suites` table only when users can upload a data set |
