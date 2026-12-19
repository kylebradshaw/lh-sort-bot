# Sort Bot Evaluation API — deliverables and input analysis

**The key design decision is what counts as a successful run.** A bot that returns its input unchanged would pass 9 of the 57 supplied cases. A bot that always returns the integers from zero through length minus one would pass 15. Report correctness for every case before comparing speed.

This is a planning document. The counts below come from the supplied files. No bots were run and no performance figures are claimed.

## What to hand in

The [assignment](<Sort Bot Evaluation API.pdf>) sets a **2–3 hour** expectation. Page 1 describes the API, page 2 covers evaluation and submission, and page 3 describes the live follow-up. Prioritize a small API that a reviewer can run, understand and change. The brief permits reference sorts and leaves the language and framework open.

| Deliverable from the brief | What a reviewer should be able to do |
| --- | --- |
| Git repository with a runnable backend | Follow the README from a clean checkout, locate the three inputs and start the API. |
| Bot submission and CRUD | Submit a user-authored sorting routine, list and retrieve bots, change a bot and delete it. See useful errors for invalid submissions and missing IDs. |
| Simple benchmark | Run a submitted bot against all three files and inspect time to solve. Show which input produced each outcome. |
| API and design documentation | Reproduce a submission and evaluation from example requests and responses. Understand how timing, validation, storage and failure handling work, what shortcuts were taken and which AI tools were used. |

**Scope choices to document.** The brief mentions CRUD without naming the resource. Apply it to bots and let callers create and read evaluations. Keep historical results tied to the bot revision that ran. The brief explicitly allows a contrived submission path. One option is for a user to supply a local function in a reviewed module, then register it through the API by name. Show how to add a new function end to end. A fixed menu of built-ins alone would miss the user-authored code requirement. Keep the demo limited to trusted local code. Public execution of arbitrary uploads needs a separate isolation design.

**Follow-up preparation.** Be ready to sketch the request path in [Excalidraw](https://excalidraw.com/) and change one part live. A useful rehearsal is adding a file filter to an evaluation while keeping the default of all 57 cases. The brief asks for familiarity with diagramming tools, with no diagram required at submission.

## What the files actually contain

Each physical line is one comma-separated integer array. Line numbers below start at 1. I parsed every line, compared full integer sequences for repeats and compared their numerically sorted copies for matching value counts. Pattern names describe observations, since the files have no labels or generator.

| Source | Base size N | Lines | Shortest (line 8) | Longest (line 7) | Total integers |
| --- | ---: | ---: | ---: | ---: | ---: |
| [inputs_small.txt](inputs_small.txt) | 1,000 | 19 | 100 | 5,000 | 22,100 |
| [inputs_medium.txt](inputs_medium.txt) | 10,000 | 19 | 1,000 | 50,000 | 221,000 |
| [inputs_large.txt](inputs_large.txt) | 100,000 | 19 | 10,000 | 500,000 | 2,210,000 |
| **Suite** | | **57** | **100** | **500,000** | **2,453,100** |

All other lines have length N. Every value is nonnegative. The largest value is 4,999,998 on large line 7. A parser or response model that assumes 100,000 elements is the maximum would miss the largest case.

**57 case identities, 52 distinct arrays, 43 distinct correct outputs** under ascending numeric order. Lines 1 and 12 match exactly in each file. Small line 4 equals medium line 8, and medium line 4 equals large line 8. Keep each occurrence as a separate case keyed by filename and line. These repeats let a reviewer check consistency across runs and file boundaries.

## All 19 patterns across the three sizes

Where three counts appear, they follow small / medium / large order. The last column offers questions to test, not observed runtimes.

| Line | Observed input | What it can reveal |
| ---: | --- | --- |
| 1 | Consecutive integers from 0 to N−1 | Can the bot recognize one ascending run and leave it intact? |
| 2 | Descending from N to 1 | Can it reverse a run? A bot that assumes zero is present loses N. |
| 3 | The values on line 1 with 93 / 961 / 9,503 positions changed | Do scattered long moves cost more than local swaps? |
| 4 | N distinct, irregularly ordered values with gaps | Baseline for general sorting. Generating a consecutive range fails. |
| 5 | Mixed values from 1 through 10 | Does it keep every copy and place 10 after 9? Text sorting puts 10 before 2. |
| 6 | Mixed values from 1 through 5 | With even more ties, can partitioning make progress? |
| 7 | 5N distinct, irregularly ordered values | Largest test of copying, memory, elapsed time and timeouts. |
| 8 | N/10 distinct, irregularly ordered values | Smallest case at each scale. Setup costs could swamp the sort. |
| 9 | Alternating 0 and 1, equally frequent | Check exact counts. Repeatedly partitioning equal keys may waste work. |
| 10 | Consecutive blocks of 100, each descending, blocks in order | Can the bot reverse local runs without disturbing their order? |
| 11 | Ascending blocks of 100, blocks shuffled | Is a bot that sorts chunks independently missing the final merge? |
| 12 | Exact repeat of line 1 | Compare against line 1 for unexpected state or inconsistent output. |
| 13 | Values clustered around N/2 with exactly five above N | Do outliers distort bucket allocation or disappear through clipping? |
| 14 | Climbs from 0 to N/2−1 and mirrors back, peak repeated | Test pivot choice and preservation of both copies of every value. |
| 15 | Sorted plateaus of 10 / 20 / 20 distinct values, each repeated 100 / 500 / 5,000 times | A strict increasing-order check would reject a correct answer. |
| 16 | Wave-like sequence with 16 direction changes when ties are ignored | Can it exploit long runs that alternate direction and include ties? |
| 17 | Exactly five distinct positive entries among N−5 zeros | A bot that returns all zeros looks ordered but loses every nonzero value. |
| 18 | Same 20-item pattern repeated, containing 16 distinct values | Can the bot preserve unequal frequencies across repeated blocks? |
| 19 | Six positions differ from line 1. Three are replaced by 0 and three by N−1 | Each endpoint occurs four times. Restoring the missing interior values would be wrong. |

## Which permutations matter?

A permutation preserves the number of copies of every value. With n elements and counts c₁ through cₖ, there are **n! / (c₁! × … × cₖ!)** distinct arrangements. Even small line 8 has 100! arrangements. Exhaustive testing makes sense for tiny examples. For larger inputs, choose representative arrangements and predict what must stay the same.

**A controlled comparison already exists.** Within each file, lines 1, 3, 10, 11 and 12 must produce exactly the same output. Line 2 shifts the range by one and line 19 changes the counts. Neither belongs to that group.

An adjacent drop is one step down between neighbors. An inversion is any pair in the wrong order, even far apart. Counting both on [inputs_large.txt](inputs_large.txt) shows why “nearly sorted” is ambiguous.

| Line | Adjacent drops | Inversions |
| ---: | ---: | ---: |
| 3 | 9,070 | 306,952,122 |
| 10 | 99,000 | 4,950,000 |
| 11 | 493 | 2,482,490,000 |

Line 11 has the fewest drops yet over 500 times as many inversions as line 10. Each pair of misplaced 100-element blocks contributes 10,000 inversions. A merge-based sort can use long ascending runs, while an adjacent-swap sort must undo every inversion. These counts describe the input and cannot establish which bot wins.

### Additional thought exercises

These are optional checks outside the supplied benchmark. Keep them separate so the official case count stays comparable.

| Change to try | Expected result or question |
| --- | --- |
| Reverse, rotate, randomly shuffle or interleave halves of one row | Every arrangement must yield the same sorted sequence. Try reverse(line 1) to isolate direction without line 2’s shift. |
| Swap neighbors, swap endpoints, move one item across the array or reverse a middle slice | Hold length and values fixed. How much does distance matter? |
| Compare alternating, grouped, shuffled and mostly grouped copies of line 9 | Same number of zeros and ones, different run lengths. Does the bot depend on the alternation? |
| Try empty, singleton, both orders of a pair, all equal, odd lengths and 99 / 100 / 101 items | Check base cases, ties and incomplete blocks absent from the files. |
| Mix negatives, zero, widely separated values and supported integer limits | Define the numeric domain. Check ordering without overflow or an impractically large counting array. |
| Sort twice, then concatenate a row with itself and sort | Sorting twice leaves a correct answer unchanged. Doubling the input must double every count. A no-op also passes the first check. |
| Tag equal keys with their original positions | Only tagged records expose stability. Identical bare integers cannot show whether equal items traded places. |

## How the evaluator should decide

1. **Identify the case.** Record the bot revision, run ID, filename, line and actual length. Reject malformed tokens with their location. Distinguish a broken fixture from a bot failure.
2. **Prepare a trusted answer.** Assume ascending numeric order and preserve duplicates. Make a sorted reference from the original. Give each invocation a fresh copy so an in-place bot cannot change the answer or the next run.
3. **Time the bot.** Use a monotonic clock and declare units. Exclude parsing, copying, reference sorting, validation and HTTP overhead. One pass is a simple baseline. For close comparisons, repeat on fresh copies and report the median per case.
4. **Check the whole output.** Require an integer array equal element by element to the reference. For example, mapping `[2, 1, 2]` to `[1, 1, 2]` preserves order, length and the set of keys while changing their counts. Reject it.
5. **Report coverage alongside time.** Distinguish correct, wrong answer, invalid output, exception, timeout and skipped cases. A fast failure earns no speed credit. Show passed cases out of 57 and per-case timings. The large file accounts for about 90% of all elements, so a single total can hide behavior on shorter rows.

## Open-source references to explore

These are examples to study, with no dependency or stack choice implied.

| Reference | Exercise with these files |
| --- | --- |
| [CPython list sort design notes](https://github.com/python/cpython/blob/main/Objects/listsort.txt) | Mark natural runs on lines 10, 11 and 16. Which runs can be reversed, and which need merging? |
| [NumPy sort](https://numpy.org/doc/stable/reference/generated/numpy.sort.html) and [bincount](https://numpy.org/doc/stable/reference/generated/numpy.bincount.html) | Compare a numeric reference sort with a frequency table. Line 9 needs two bins. Directly indexing large line 7 needs 4,999,999. |
| [Princeton Algorithms, three-way quicksort](https://algs4.cs.princeton.edu/23quicksort/) | Apply Dijkstra’s Dutch national flag exercise to line 17 with pivot zero. How much work remains after grouping equal values? |
| [Go standard library sorting tests](https://go.dev/src/sort/sort_test.go) | Borrow the Bentley–McIlroy approach of combining distributions with transformations. Reverse only half of line 15 or vary the period of line 18. |
| [fast-check for TypeScript](https://fast-check.dev/docs/get-started/quick-start/our-first-property-based-test/) and [Hypothesis for Python](https://hypothesis.readthedocs.io/en/latest/tutorial/introduction.html) | Generate short integer arrays and compare with a trusted sort. Use line 5 to target text ordering and line 19 to target lost duplicates. |
| [BenchmarkDotNet setup and cleanup](https://benchmarkdotnet.org/articles/features/setup-and-cleanup.html) | Decide when to restore a mutated array. What would the second invocation measure if the first sorted it in place? |

**AI usage for this analysis.** OpenAI Codex inspected the brief, profiled the local inputs with Python, checked references and drafted this document. The eventual repository should also disclose any tools used during implementation.
