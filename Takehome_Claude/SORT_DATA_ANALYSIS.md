# Sort Bot Evaluation API: Deliverables, Data Analysis & Evaluation Permutations

> Pre-build research memo for the Layer Health backend take-home.
> Sources: `Sort Bot Evaluation API.pdf` (the brief) and the three input files in this folder,
> `inputs_small.txt`, `inputs_medium.txt`, `inputs_large.txt`. Every number below was measured
> directly from those files (Python 3, `-I` mode, no third-party libraries), not taken from the brief.

---

## 0. TL;DR

1. **The files are syntactically spotless, semantically "dirty on purpose," and have a few real defects.**
   No CR/LF issues, no BOM, no non-ASCII, no empty tokens, no negatives, no leading zeros. But:
   case 1 and case 12 are byte-identical in every file; case 8 in each file is a copy of case 4 from the
   next-smaller file; case 15 changes its cardinality between files (10 vs 20 distinct values); case 18 uses
   the same 16 values at every size; and cases 13 and 19 contain values that look like injected outliers and
   sentinel placeholders (`0`, `999`/`9999`).
2. **The 19 lines are a classic sort "certification suite."** They map almost one-to-one onto Bentley &
   McIlroy's 1993 test bed and onto the pattern sets used by pdqsort, Rust's driftsort/ipnsort and NumPy's
   benchmarks. Naming them, grouping them into families and fingerprinting them is cheap and shows real
   domain understanding.
3. **The interesting evaluation space has 6 axes:** input shape × input size × metric × input
   transformation (metamorphic tests) × bot behavior (correct, wrong, cheating, hostile) × scoring
   method. The brief asks only for "time to solve," but the data was clearly built to expose
   *adaptivity* and *worst-case* behavior, so the product should surface those.
4. **Key framing for the interview:** *health of the test suite* is a different question from
   *cleanliness of an input to a sort*. Duplicates, outliers and plateaus are the point of a sort
   benchmark, so they should be **flagged and explained, never cleaned**. The suite-level defects
   (duplicate cases, cross-file leakage, unlabeled cases, coverage gaps) are what to fix, and they are
   fixed with a manifest, fingerprints and a generator, not by editing the arrays.

---

## 1. Deliverables at the end of the project

### 1.1 What the brief explicitly requires

| # | Requirement (from the brief) | What "done" looks like | How the inputs are involved |
|---|---|---|---|
| R1 | Design and implement an API | FastAPI service, OpenAPI docs at `/docs`, versioned routes | Inputs are loaded as a read-only, versioned **test suite** resource |
| R2 | Users can submit a new bot (shortcuts OK) with **their own sorting code** | `POST /bots` with source code; `GET/PUT/PATCH/DELETE /bots/{id}` (CRUD) | Submission is validated by a quick smoke run on a tiny case (e.g. `small/08`, n=100) |
| R3 | Evaluation runs bots **against the provided inputs** | `POST /bots/{id}/evaluations` → run record → per-case results | All 57 arrays (19 cases × 3 files), or a selectable subset |
| R3a | Basic metrics: **time to solve** | Per-case wall time (median of k repeats), plus correctness | Time is reported per case *and* per family, so adaptivity is visible |
| R3b | CRUD API | Bots fully CRUD; runs are create/read/(cancel) | Test cases readable via `GET /suites/{id}/cases` |
| R4 | Document how to use the API | README with curl/HTTPie examples and real request/response bodies | Examples use real case IDs such as `large/07` |
| R5 | Document design choices | `DESIGN.md` or README section: data model, sandboxing, timing method, trade-offs | Explain why the suite is immutable and fingerprinted |
| R6 | Basic error handling and input validation | 400/404/409/413/422 with a consistent error envelope; timeouts become a result, not a 500 | Bad bot output (wrong length, unsorted, wrong multiset) is a **graded failure**, not an exception |
| R7 | Document AI tools used | A short "AI usage" section | n/a |
| R8 | Submit as a Git repository | Clean history, `make run` / `docker compose up`, tests | Inputs committed (12 MB total) or fetched by a script with checksums |

**Required README sections (verbatim from the brief):** running instructions; API docs with example
requests/responses; approach to bot evaluation; design decisions and trade-offs.

**Follow-up interview prep (from the brief):** be ready to defend alternatives considered and the code
and API structure; expect a **live-coding extension** of the API; have an **Excalidraw** diagram
(request flow + data model). The code should therefore have obvious extension seams, such as a new
metric, a new language runner, a new case or a leaderboard query.

### 1.2 What would "blow them away" (originality, thinking, documentation)

These are the differentiators this analysis supports, ranked by value per hour:

1. **A named, profiled test suite** (`GET /suites/v1/cases`): each case gets a slug (`sorted_asc`,
   `organ_pipe`, `gaussian_with_outliers`…), a family, a SHA-256 fingerprint and a computed
   "presortedness profile" (§3.3). This turns 57 anonymous lines into a dataset with a data card.
2. **A data-health report** (`GET /suites/v1/health`) with the real findings from §2 shown as
   severity-tagged flags. Pointing out that the interviewers' own data has a duplicate case and
   cross-file leakage, and explaining *why that matters for benchmarking* (caching bots can game it),
   is memorable and shows rigor.
3. **Correctness as a first-class metric.** A bot that is fast and wrong should lose. Verify
   output by (a) non-decreasing order and (b) multiset equality with the input (a hash or `Counter`),
   which catches bots that drop duplicates, which is the most common bug on cases 5, 6, 9, 15, 17 and 18.
4. **Empirical complexity fit.** The three files give 3 sizes per case, and cases 7/8 add 5× and 0.1×
   points. A log-log slope of time vs. n turns into "this bot behaves like O(n²) on `sorted_asc`",
   which is the most useful single insight a sort leaderboard can give.
5. **An "algorithm fingerprint" chart.** Time per case, normalized to the built-in sort, reads like a
   signature: naive quicksort spikes on sorted inputs, insertion sort spikes on random ones,
   Timsort is flat-and-low on runs. People can identify an algorithm from its fingerprint.
6. **Visual and physical manifestation** (see §4.4): index-vs-value scatter thumbnails per case,
   *Sound of Sorting*-style replays, or a "pancake-flipping robot" framing of moves and swaps.

---

## 2. Data health: is it clean or dirty, healthy or unhealthy?

### 2.1 Syntactic health (format): **clean**

Checked across all three files, every byte:

| Check | small | medium | large |
|---|---|---|---|
| Bytes | 86,163 | 1,027,167 | 11,881,562 |
| Lines with data | 19 | 19 | 19 |
| Trailing newline (→ empty "line 20") | yes | yes | yes |
| `\r` (Windows line endings) | 0 | 0 | 0 |
| UTF-8 BOM | no | no | no |
| Non-ASCII bytes | 0 | 0 | 0 |
| Characters outside `[0-9,\n-]` | 0 | 0 | 0 |
| Empty tokens (`,,` or trailing comma) | 0 | 0 | 0 |
| Negative numbers | 0 | 0 | 0 |
| Leading zeros (`007`) | 0 | 0 | 0 |
| Largest value | 999,989 (case 4) / 4,999,998 (case 7) | | fits easily in int32 |

The only parser trap is the **trailing newline**: a naive `split("\n")` yields a 20th empty line.

Total elements: about **22.1k (small), 221k (medium), 2.21M (large)**.

### 2.2 Semantic health (the suite as a benchmark): **several real defects**

| Severity | Finding | Evidence | Why it matters |
|---|---|---|---|
| ⚠️ Warn | **Case 1 and case 12 are identical** (both `0..n-1`, sorted) | byte-equal in all 3 files | One shape is double-weighted in any aggregate score, and a caching bot gets a free hit |
| ⚠️ Warn | **Cross-file leakage**: case 8 of file *k* equals case 4 of file *k−1* | `medium[8] == small[4]`, `large[8] == medium[4]` | A bot that memoizes by content hash sees "new" data it has already sorted; results across files aren't independent |
| ⚠️ Warn | **Size contract broken by design** | case 7 is 5× base (5k/50k/500k), case 8 is 0.1× base (100/1k/10k) | "Small/medium/large" is a file label, not an array size; store `n` per case |
| ℹ️ Info | **Case 15 is inconsistent** across files | 10 distinct values in small, 20 in medium/large | The case doesn't scale cleanly, which muddies complexity fits |
| ℹ️ Info | **Case 18 doesn't scale its alphabet** | same 16 values (3…94) with the same skewed frequencies at every size | Fine for "few unique," but it is a fixed alphabet, not a scaled distribution |
| ℹ️ Info | **Case 13 has injected outliers** | small: core ≈ N(502, 93), but 6 values >4σ (885, 2204, 2912, 4253, 7238, 8074) | Stretches the range 10× and penalizes counting/bucket/radix sorts. Intended "dirty" data |
| ℹ️ Info | **Case 19 looks like sentinel corruption** | sorted `0..n-1` where 3 slots were overwritten with the max (`999`/`9999`) and 3 with `0` | The classic shape of "missing value encoded as 0 / 999". Domain-realistic dirt |
| ℹ️ Info | **No case names, no manifest** | identity is the line number only | Reordering a file silently changes meaning; results can't be compared across suite versions |
| ℹ️ Info | **Coverage gaps** | no empty array, no n=1, no negatives, no int64 extremes, no floats/NaN, no all-equal-and-long case (17 is close), no adversarial "quicksort killer" | Edge cases the API should test itself (see §4.2) |

### 2.3 How to represent health

- **A health report resource** (JSON) with a list of `findings: [{code, severity, case_ids, evidence, recommendation}]`.
  Codes like `DUPLICATE_CASE`, `CROSS_SUITE_LEAK`, `SIZE_CONTRACT`, `OUTLIERS`, `SENTINEL_VALUES`,
  `NON_SCALING_ALPHABET`, `COVERAGE_GAP`. This is easy to render as badges in a UI.
- **Per-case data card**: `n`, `distinct`, `min/max`, `sha256`, `family`, `runs`, `inversion ratio`,
  `% already in place`, `entropy`, and a 64-point sparkline (downsampled index → value).
- **Two-level traffic light**: *format health* (parse OK?) vs. *benchmark health* (is this suite fair?).
  Keeping them separate is the main idea of this section.
- **Visual**: a 19×3 grid of index-vs-value scatter thumbnails. Duplicates (1/12) and leakage
  (4→8) jump out visually, and each pattern is recognizable at a glance.

### 2.4 How to fix it (without breaking the benchmark)

| Problem | Fix | Do *not* |
|---|---|---|
| Duplicate case 1/12 | De-duplicate by fingerprint in the suite manifest; keep both line refs as aliases, score once | Delete line 12 from the file (breaks positional references the interviewers may use) |
| Cross-file leakage | Record `fingerprint` per case and report "seen before"; optionally regenerate case 8 with a new seed | Ignore it (caching bots get unfair wins) |
| Unnamed cases | `suite_manifest.json`: `{file, line, slug, family, n, sha256}`, generated by a profiler and checked into the repo | Rely on line numbers in API responses |
| Outliers / sentinels (13, 19) | **Flag only.** They are deliberate stressors | Clip, winsorize or impute. That changes what is being measured |
| Coverage gaps | Add a separate *edge-case* suite (`suite: edge-v1`) generated with fixed seeds | Mix it into the provided suite (keep the interviewers' data pristine) |
| Reproducibility | Treat the suite as immutable and versioned (`suite_version`, `sha256` of each file); every run records which version it used | Mutate inputs in place; any change is a new version |
| Ingest validation | Strict parse (`int` only, bounded length, bounded magnitude), with error codes per line | Silently skip bad tokens |

---

## 3. The 19 test cases, decoded

Measured on `inputs_small.txt` (base n=1000); the same structure holds at 10k and 100k unless noted.

### 3.1 Case catalog

| # | Proposed slug | Family | n (S / M / L) | What it is (measured) |
|---|---|---|---|---|
| 1 | `sorted_asc` | presorted | 1k / 10k / 100k | `0..n-1` exactly |
| 2 | `sorted_desc` | presorted | 1k / 10k / 100k | `n..1` exactly |
| 3 | `nearly_sorted_swaps` | presorted | 1k / 10k / 100k | `0..n-1` with ~9–10% of positions swapped randomly (still a permutation) |
| 4 | `random_distinct` | random | 1k / 10k / 100k | distinct ints drawn from `[0, 10n)` |
| 5 | `few_unique_10` | few-unique | 1k / 10k / 100k | uniform over `{1..10}` |
| 6 | `few_unique_5` | few-unique | 1k / 10k / 100k | uniform over `{1..5}` |
| 7 | `random_distinct_5x` | random / scale | 5k / 50k / 500k | like 4, 5× larger |
| 8 | `random_distinct_tenth` | random / scale | 100 / 1k / 10k | like 4, 0.1×. **= previous file's case 4** |
| 9 | `alternating_binary` | few-unique | 1k / 10k / 100k | `0,1,0,1,…` |
| 10 | `reversed_blocks_100` | structured | 1k / 10k / 100k | ascending sequence of 100-wide blocks, each block reversed (`99..0, 199..100, …`) |
| 11 | `shuffled_sorted_blocks` | structured | 1k / 10k / 100k | sorted 100- to 200-wide blocks in shuffled order; 6 runs in S, 52 in M |
| 12 | `sorted_asc_dup` | presorted | 1k / 10k / 100k | **identical to case 1** |
| 13 | `gaussian_with_outliers` | distribution | 1k / 10k / 100k | ≈ Normal(mean≈n/2, sd≈n/10) rounded, plus a handful of large positive outliers |
| 14 | `organ_pipe` | structured | 1k / 10k / 100k | `0..n/2-1` then `n/2-1..0` (each value exactly twice) |
| 15 | `sorted_plateaus` | presorted / few-unique | 1k / 10k / 100k | sorted with 10 (S) or 20 (M, L) distinct values in long plateaus |
| 16 | `sine_wave` | structured | 1k / 10k / 100k | `≈ n/2 + (n/3)·sin(…)`, 8 periods (peaks every ~126 in S) |
| 17 | `sparse_spikes` | few-unique | 1k / 10k / 100k | all zeros except 5 random spikes |
| 18 | `skewed_few_unique_16` | few-unique | 1k / 10k / 100k | 16 fixed values (3…94) with non-uniform frequencies |
| 19 | `sorted_with_sentinels` | presorted / dirty | 1k / 10k / 100k | `0..n-1` with 3 slots overwritten by max and 3 by `0` |

### 3.2 Families (useful for scoring and UI)

- **Presorted / adaptive** (1, 2, 3, 12, 15, 19): rewards run detection (Timsort/Powersort) and
  punishes naive first/last-pivot quicksort.
- **Random / scaling** (4, 7, 8): the average-case baseline and the size ladder for complexity fitting.
- **Few-unique / duplicate-heavy** (5, 6, 9, 15, 17, 18): rewards 3-way partitioning (Dutch National
  Flag) and counting sort, punishes Lomuto partitioning, and exposes bots that drop duplicates.
- **Structured patterns** (10, 11, 14, 16): sawtooth, block and organ-pipe shapes. These are the
  classic "median-of-3 killer" family from Bentley & McIlroy.
- **Distribution / dirty** (13, 19): outliers and sentinels; punishes range-based sorts and
  tests robustness.

### 3.3 Presortedness measures to compute per case

From the adaptive-sorting literature (Estivill-Castro & Wood, *A Survey of Adaptive Sorting
Algorithms*, 1992). Each one explains a different algorithm's behavior:

| Measure | Definition | Explains |
|---|---|---|
| `Inv` | # inversions (pairs out of order), normalized by n(n−1)/2 | insertion sort cost |
| `Runs` | # ascending runs | natural merge sort / Timsort cost |
| `Rem` | n − longest increasing subsequence | how many elements must move |
| `Exc` | min swaps to sort | selection-style cost |
| `Dis` / `Max` | max distance an element is from its home | shell/insertion locality |
| `distinct / n`, entropy | cardinality | 3-way partition and counting sort benefit |

Measured examples (small): `Runs` is 1 for cases 1, 12, 15; 6 for case 11; 7 for case 19; 991 for case 10;
1000 for case 2. Inversions in case 10 are only ~50·n (each 100-block reversed), so **insertion sort
is effectively linear on case 10** even though it looks "mostly descending," which is a nice
counter-intuitive talking point.

### 3.4 Expected algorithm behavior (hypothesis matrix to verify with real runs)

✅ fast (≈ n or n log n, good constants) · ⚠️ degraded · ❌ quadratic or crash

| Case | Insertion | Naive QS (first pivot, Lomuto) | Random-pivot QS (2-way) | Merge | Heap | Built-in (Powersort) | Counting / radix |
|---|---|---|---|---|---|---|---|
| 1, 12 sorted | ✅ O(n) | ❌ O(n²) + **RecursionError** in Python | ✅ | ✅ | ✅ | ✅ O(n) | ✅ |
| 2 reversed | ❌ | ❌ + RecursionError | ✅ | ✅ | ✅ | ✅ O(n) | ✅ |
| 3 nearly sorted | ⚠️ (10% random positions → many inversions) | ⚠️ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 4, 7, 8 random | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ (range 10n) |
| 5, 6, 9, 18 few-unique | ❌ | ❌ (Lomuto on equal keys) | ⚠️ | ✅ | ✅ | ✅ | ✅✅ |
| 10 reversed blocks | ✅ (~50n inversions) | ⚠️ | ✅ | ✅ | ✅ | ✅ (reverses descending runs) | ✅ |
| 11 shuffled blocks | ❌ | ⚠️ | ✅ | ✅ | ✅ | ✅ (few runs) | ✅ |
| 13 gaussian+outliers | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ⚠️ (range blown up 10×) |
| 14 organ pipe | ❌ | ❌ | ✅ | ✅ | ✅ | ✅ (2 runs) | ✅ |
| 15 plateaus | ✅ | ❌ | ⚠️ | ✅ | ✅ | ✅ O(n) | ✅✅ |
| 16 sine | ❌ | ⚠️ | ✅ | ✅ | ✅ | ✅ (16 monotone stretches; non-strict descents fragment runs) | ✅ |
| 17 sparse spikes | ✅ | ❌ | ⚠️ | ✅ | ✅ | ✅ | ✅ |
| 19 sentinels | ✅ (~6n inversions) | ❌ | ✅ | ✅ | ✅ | ✅ (7 runs) | ✅ |

In pure Python, bubble/insertion sort on 100k random elements is roughly 10¹⁰ basic operations, which
means hours. **Timeouts are therefore a required, expected outcome**, not an error path. The
large file is effectively a "did you pick an O(n log n) algorithm" gate.

---

## 4. Popular open-source libraries & thought exercises using this kind of data

### 4.1 Production sort implementations whose test patterns match these inputs

| Project | What's relevant | Link |
|---|---|---|
| **Bentley & McIlroy, "Engineering a Sort Function" (1993)** | The original certification suite: `sawtooth, rand, stagger, plateau, shuffle` × `copy, reverse, reverse-front, reverse-back, sorted, dither`. Cases 10, 14, 15, 16 come from this lineage | *Software: Practice & Experience* 23(11) |
| **CPython `list.sort`**: Timsort, with the **Powersort** merge policy since Python 3.11 | `Objects/listsort.txt` is a masterpiece of design documentation (runs, galloping, minrun). This is the built-in a Python bot is up against | [listsort.txt](https://github.com/python/cpython/blob/main/Objects/listsort.txt), [Powersort](https://en.wikipedia.org/wiki/Powersort) |
| **pdqsort** (Orson Peters) | "Pattern-defeating quicksort." Its benchmark distributions (random, sorted, reverse, saw, pipe organ, push front/middle) are almost these 19 cases. Used by Go ≥1.19 `sort` and Boost | [orlp/pdqsort](https://github.com/orlp/pdqsort) |
| **Rust std: driftsort (stable) & ipnsort (unstable)**, Rust 1.81 | `sort-research-rs` benchmarks patterns like `random_d20` (few unique), `random_s95` (95% sorted), `saw_mixed`, `random_zipf`, and has a write-up on **sort correctness and safety** (Ord violations, panics) | [Voultapher/sort-research-rs](https://www.github.com/Voultapher/sort-research-rs) |
| **Java `Arrays.sort`**: dual-pivot quicksort (Yaroslavskiy) for primitives, TimSort for objects | Famous story: researchers using the KeY verifier found a **bug in Java's TimSort** (de Gouw et al., 2015). Correctness checking matters even for "solved" sorts | OpenJDK |
| **C++ `std::sort`** (introsort, Musser 1997) | Introsort = quicksort that falls back to heapsort at depth 2·log n. That is exactly the fix for naive QS on cases 1/2/12 | libstdc++ / libc++ |
| **NumPy `np.sort(kind=…)`** | Quicksort (introsort), stable (radix for ≤16-bit ints, else timsort), heapsort. Its ASV benchmarks use `ordered, reversed, uniform, sorted_block, random` | numpy/benchmarks |
| **DeepMind AlphaDev** (Nature, 2023) | An RL agent discovered faster sort3/sort5 sorting networks that were merged into LLVM libc++. A literal *sort bot* whose submission got accepted | Mankowitz et al. 2023 |

### 4.2 Evaluation, judging & sandboxing infrastructure

| Project | Relevance |
|---|---|
| **Judge0** | Open-source code-execution judge (60+ languages) built on `isolate`. It had sandbox-escape CVEs in 2024 (e.g. CVE-2024-28185), which is a good cautionary note for "run untrusted bot code" ([judge0/judge0](https://github.com/judge0/judge0)) |
| **isolate / nsjail / gVisor / Firecracker** | The usual sandbox layers: cgroups, namespaces, seccomp, microVMs |
| **Pyodide / WASM runtimes** | Deterministic, capability-less execution of Python bots |
| **pyperf / pytest-benchmark / hyperfine / Google Benchmark** | Timing methodology: warmups, repeats, median and IQR, CPU pinning, outlier rejection |
| **Hypothesis** (property-based testing) | Generates adversarial arrays and shrinks failures to minimal counterexamples, which suits validating bot correctness |

### 4.3 Classic thought exercises that live on this data

| Exercise | Connection to the inputs |
|---|---|
| **Dutch National Flag** (Dijkstra) | 3-way partitioning; exactly cases 5, 6, 9, 17, 18 |
| **0-1 principle for sorting networks** (Knuth) | A comparator network sorts all inputs iff it sorts all 0/1 inputs. Case 9 is a 0/1 input |
| **McIlroy, "A Killer Adversary for Quicksort"** (1999) | Builds inputs on the fly that force any quicksort quadratic. A natural "adversary bot" extension |
| **Comparison lower bound** log₂(n!) ≈ n log n vs **counting/radix O(n+k)** | Few-unique cases break the "n log n is optimal" intuition |
| **Adaptive sorting / measures of disorder** | Why cases 1, 2, 10, 11, 14, 19 can be sorted in ~linear time |
| **Pancake sorting** (Gates & Papadimitriou, 1979) | Sorting by prefix reversals. Maps well onto a *robot* that can only flip a spatula; case 2 is one flip |
| **Bead / gravity sort**, **spaghetti sort**, **sleep sort**, **bogosort**, **Stalin sort** | Fun "joke bots" for the demo. Sleep sort on case 7 large (max ≈ 5M) shows why value range matters |
| **Ford–Johnson merge-insertion** | Minimum-comparison sorting; relevant if the score counts comparisons instead of time |
| **The Sound of Sorting** (Timo Bingmann) / **Toptal sorting animations** | Visualize algorithms on *random, nearly sorted, reversed, few unique*, the same 4 core families as these inputs |

### 4.4 "Robot manifestation" ideas grounded in this data

- **Swap/compare trace → robot moves.** Instrument a bot with a wrapped comparator and record
  `compare(i,j)` / `swap(i,j)` events. Replay them as an arm moving blocks; cost = arm travel distance.
  Insertion sort on case 19 means the robot carries one block a long way; on case 10 it does lots of
  small local shuffles.
- **Pancake robot** for presorted families: count the flips needed.
- **Conveyor of comparators** (sorting network) for small n (case 8 small, n=100).
- **Fingerprint sparkline per case**: the 19 shapes are visually distinct and work as UI glyphs.

---

## 5. Permutations a bot could be evaluated on

The evaluation space is a product of six independent axes. Picking a sensible default slice is
an important design decision to document.

### Axis A: Input shape (19 cases → 5 families, §3.2)
Default: all 19 (de-duplicated to 18 by fingerprint), reported per case and per family.

### Axis B: Input size (3 files + the 5× and 0.1× cases)
Sizes available per family: ~100, 1k, 5k, 10k, 50k, 100k, 500k, giving a 7-point ladder on the random
family. **Complexity fit**: regress `log(time)` on `log(n)`; slope ≈1 → linear, ≈1.1 → n log n,
≈2 → quadratic. Report per family, because a bot can be linear on presorted and quadratic on random.

### Axis C: Metrics
| Metric | Notes |
|---|---|
| Correctness (required gate) | Non-decreasing **and** same multiset as input (Counter or sorted-hash compare). Catch: dropped dups, mutated input, wrong length, wrong types |
| Wall time (brief's requirement) | Median of k runs after a warmup; exclude parse and IPC time; report p50/p95 and IQR |
| CPU time | Separates sandbox overhead from algorithm work |
| Peak memory | Distinguishes in-place sorts from merge and counting sorts |
| Comparisons / swaps | Machine-independent; obtained with an instrumented key wrapper (Python bots only) |
| Timeout / crash / RecursionError | First-class outcomes with their own status, never a 500 |
| Adaptivity ratio | `time(sorted_asc) / time(random_distinct)` at equal n; close to 0 means adaptive |
| Stability | **Not observable on plain ints.** Evaluating it requires `(key, original_index)` records. A good "future extension" to mention |
| Speedup vs baseline | Relative to Python `sorted()` on the same machine and in the same run, which normalizes hardware |

### Axis D: Input transformations (metamorphic testing)
Generated from the provided cases without new data files. Each comes with an oracle:

| Transform | Oracle / relation | What it probes |
|---|---|---|
| Shuffle `x` | `sort(shuffle(x)) == sort(x)` | Output independent of order |
| Reverse | same | Presortedness sensitivity |
| Negate (`-x`) | `sort(-x) == -reverse(sort(x))` | **Negatives**, which the suite lacks |
| Add offset `2^40` | shifts output | Big ints, int32 overflow in compiled bots |
| Idempotence | `sort(sort(x)) == sort(x)` | Already-sorted handling |
| Concatenate `x + x` | output has every element twice | Duplicate handling |
| Prefix of length k (0, 1, 2) | trivial | **Empty and single-element** edge cases |
| Perturb k elements of a sorted case | k-dependent | The adaptivity curve (generalizes case 3 and 19) |
| Cast to float, inject NaN / None | policy-defined: reject with 422 or define ordering | Input-validation design |
| McIlroy adversary | n/a | Worst-case quicksort |

### Axis E: Bot behaviors to anticipate
- **Correct:** built-in wrapper, textbook algorithms, hybrids.
- **Wrong:** drops duplicates (`sorted(set(x))`), sorts descending, sorts as strings
  (`"10" < "9"`), off-by-one, mutates instead of returning, returns `None`.
- **Gaming:** caches by content hash (exploits dup case 1/12 and leakage case 8), detects the case by
  fingerprint and returns a precomputed answer, or calls the built-in sort (allowed? This is a
  documented policy choice, and the baseline-relative score makes it neutral).
- **Hostile:** infinite loop, memory bomb, fork bomb, network calls, filesystem reads (`open("inputs_large.txt")`),
  `sys.setrecursionlimit` abuse, giant output. Mitigations: subprocess with CPU/wall/RSS limits, no
  network, read-only temp dir, output size cap, and pass input through stdin instead of a path.

### Axis F: Scoring and ranking
| Scheme | Pro | Con |
|---|---|---|
| Sum of times | Simple | Dominated by the large file and case 7 |
| **Geometric mean of speedups vs `sorted()`** (SPEC-style) | Scale-free; every case counts equally | Needs a baseline run |
| Per-family score + worst-case penalty | Rewards robustness | More to explain |
| Pareto front (time × memory) | Honest about trade-offs | No single winner |
| Elo / head-to-head per case | Fun leaderboard | Overkill for v1 |

**Recommended default:** correctness gate → per-case median time → geometric-mean speedup vs
built-in, with a per-family breakdown and the complexity slope. Every run records `suite_version`
and the case fingerprints so results stay comparable.

### Size of the space
19 shapes × 3 sizes = **57 provided arrays** (56 unique), about 2.45M integers in total.
× ~10 metamorphic transforms ≈ 570 derived arrays. × k repeats for timing. That's why runs should
be **asynchronous jobs** (`202 Accepted` + polling or SSE), with a "quick" profile (small file only)
and a "full" profile.

---

## 6. Implications for the build (hand-off notes, no code)

1. Model the inputs as **`TestSuite` → `TestCase`** with `file, line, slug, family, n, sha256, profile`,
   loaded once at startup and immutable.
2. Make **correctness** and **timeout** first-class `CaseResult.status` values
   (`passed | wrong_output | timeout | crashed | memory_exceeded`).
3. Offer **evaluation profiles** (`quick` = small, `standard` = small+medium, `full` = all) so the demo
   is snappy and the large file stays opt-in.
4. Ship a **health endpoint** and **case catalog** built from §2 and §3. They are cheap to build and show
   data-modeling care.
5. Seed the system with **built-in bots** (Python `sorted`, insertion, naive quicksort, randomized
   quicksort, merge, heap, counting) so the leaderboard tells the story of §3.4 on first boot.

---

## Sources

- Brief: `Sort Bot Evaluation API.pdf` (this folder)
- Inputs: `inputs_small.txt`, `inputs_medium.txt`, `inputs_large.txt` (this folder; all statistics measured directly)
- [Voultapher/sort-research-rs](https://www.github.com/Voultapher/sort-research-rs) and the [ipnsort write-up](https://www.github.com/Voultapher/sort-research-rs/blob/main/writeup/ipnsort_introduction/text.md)
- [Rust core driftsort source](https://doc.rust-lang.org/src/core/slice/sort/stable/drift.rs.html)
- [Powersort (Wikipedia)](https://en.wikipedia.org/wiki/Powersort) · [python-checkins: switch to powersort](https://www.python.org/pipermail/python-checkins/2021-September/172195.html) · [Munro & Wild / Python adoption](https://arxiv.org/pdf/2209.06909)
- [judge0/judge0](https://github.com/judge0/judge0) · [CVE-2024-28185](https://www.rapid7.com/db/vulnerabilities/cve-2024-28185/)
- Bentley & McIlroy, *Engineering a Sort Function*, SP&E 1993 · McIlroy, *A Killer Adversary for Quicksort*, SP&E 1999 · Estivill-Castro & Wood, *A Survey of Adaptive Sorting Algorithms*, ACM CSUR 1992 · Mankowitz et al., *Faster sorting algorithms discovered using deep RL*, Nature 2023 · de Gouw et al., *OpenJDK's java.utils.Collection.sort() is broken*, CAV 2015
