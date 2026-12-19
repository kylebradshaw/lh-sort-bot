# The option space

The brief is open-ended on purpose. This is the map of what could be built,
what this repository chose, and what is left on the table. Each section ends
with a recommendation.

## 1. How does a bot get submitted? (the central contract)

| # | Contract | Request looks like | Good | Bad |
|---|---|---|---|---|
| A | **Pick a built-in** | `{"algorithm": "merge_sort"}` | Zero risk, trivial | Not really "your bot" |
| B | **Source code, function contract** | `{"source": "def sort(arr): ..."}` | Real submissions; simplest mental model | Must sandbox; one language |
| C | **Source code, operation contract** | Bot gets `compare(i, j)` and `swap(i, j)`, never the values | Exact operation counts; no cheating by peeking; maps onto a physical robot | Excludes counting/radix sorts; unfamiliar |
| D | **Configuration, not code** | `{"strategy": "quick", "pivot": "median3", "cutoff": 16}` | Safe, searchable, great for tuning leaderboards | Limited expressiveness |
| E | **Remote bot (webhook)** | `{"url": "https://my-bot/sort"}`; the arena POSTs arrays | Any language; no sandbox at all | Network time swamps sort time; needs retries, auth |
| F | **Pull model** | Bot fetches a case, posts back an answer and its own timing | Simplest server | Timing is self-reported, so worthless competitively |
| G | **Artifact upload** | Upload a WASM module or container image | Any language, strong isolation | Heavy toolchain for a toy |

**Built:** A and B, plus a tracing mode that recovers most of C's benefit
(exact comparison/read/write counts) without changing the contract.
**Worth discussing:** C as a second "league", because it makes results
hardware-independent, and E because it reframes the product as a protocol.

## 2. How is evaluation requested and delivered?

| Option | Shape | When it wins |
|---|---|---|
| Synchronous | `POST /evaluate` returns results | Tiny inputs only |
| **Async job + polling** | `202`, `Location`, `GET /runs/{id}` | Default; built |
| Long poll | `POST /runs?wait=30` | Scripts and demos; built |
| Server-sent events | `GET /runs/{id}/events` | Live progress bars |
| Webhook callback | `{"callback_url": ...}` | Server-to-server integrations |
| Batch / tournament | `POST /tournaments {bot_ids, suite}` | Fair head-to-head: same machine, interleaved |

## 3. What gets measured?

| Metric | Deterministic? | Notes |
|---|---|---|
| Wall time (best/median of k) | No | What the brief asks for; built |
| Comparisons, reads, writes | **Yes** | Built (`/trace`); the fairest cross-machine metric |
| Peak memory | Mostly | Built (`peak_kb`); separates in-place from copying sorts |
| Scaling exponent across sizes | Derived | Built (`/profile`); only possible because the suite has three sizes |
| Adaptivity (random time / sorted time) | Derived | Built; "does it exploit healthy data?" |
| Excess work = operations / the case's ideal cost | Derived | Natural next step: "did more than the patient needed" |
| Stability | Yes | Needs (key, tag) records; not built |
| Correctness class | Yes | Built: wrong length, unsorted at i, not a permutation |

## 4. Presenting large arrays without shipping them

The large file is 11 MB of text; one array has 500,000 elements.

| Trick | Payload | Built? |
|---|---|---|
| **Min/max envelope**: `[min, max]` per bucket, 160 buckets | about 2 KB at any n | Yes (`preview`), drawn as the glyph on every card |
| **Vitals instead of values**: six numbers that say what matters | 200 bytes | Yes |
| **Binary transfer**: raw int64 with HTTP range requests | 8 bytes/element, seekable | Yes (`Accept: application/octet-stream`) |
| **Paged JSON** | `offset`/`limit` | Yes |
| Recipe instead of data: store "sorted, then 5 swaps, seed 1" | tens of bytes | Yes for custom cases; the provided random cases could be stored as seed 42 too |
| Multi-resolution (pyramid) previews for zoom | log n levels | No |
| Sonification: play the array as pitch | | No; charming demo |
| Permutation image: plot rank against position as a bitmap | n pixels | No; sorted is a diagonal, random is static |

## 5. Health, dirt and repair

Asked directly: is the data healthy or unhealthy, clean or dirty, how can that
be shown, and how can it be fixed?

- **Clean or dirty (format):** clean. Every token is a valid integer.
- **Healthy or unhealthy (order):** that is exactly what the 19 cases vary. Six
  diagnoses cover them: healthy, inverted, outliers, fractured, low entropy,
  chaotic.
- **Sound or unsound (benchmark):** two duplicated arrays per file, mixed sizes,
  missing edge cases. Reported by `/cases/audit`.
- **Representation:** vitals and a diagnosis on every case; a colour-coded glyph
  and health bar in the UI; an audit list for the suite.
- **Fixing:** every diagnosis names its treatment and the treatment's cost.
  Repairs are recipes that create a new case, never edits to the original.

Further ideas not built:

| Idea | What it adds |
|---|---|
| Treatment plan as executable steps | `GET /cases/{id}/treatment` returns the minimal repair (which k elements to move, which runs to flip) and applies it as a recipe |
| "Triage league" | Bots get the vitals as a second argument: `sort(arr, vitals)`. Scores reward choosing the right treatment |
| Prognosis | Predict a bot's time on an unseen case from its vitals and the bot's profile, then check the prediction |
| Dirty-input suite | Arrays with nulls, strings, NaN, sentinel values. The bot's job becomes clean-then-sort, with a stated policy |
| Dose-response curves | Sweep `swap_pairs(count)` from 0 to n and plot each bot's time: a picture of how fragile it is |

## 6. Puzzles hiding in this data

| Puzzle | Rule | Uses |
|---|---|---|
| **Nemesis** | Craft an array of at most 1,000 elements that maximises a chosen bot's comparisons | `POST /cases`, `/trace` |
| **Golf** | Sort `small-07` (n=100) in the fewest comparisons; the floor is 525 (⌈log2 100!⌉) | `/trace` |
| **Minimum cure** | Given a case, find the shortest recipe that makes it healthy | `/cases/preview` |
| **Guess the patient** | Shown only the vitals, name the shape; or shown the glyph, predict which bot wins | catalog |
| **Break the champion** | Find the smallest damage (fewest swaps) that knocks the top bot off rank 1 | data lab |
| **Reverse the generator** | Recover the seed and distribution of a random case (the provided ones are seed 42) | values endpoint |

The data lab is the workbench for most of these: it already shows that five
swaps cost bubble sort a 4,000-fold slowdown and that curing a random array
crashes a naive quicksort.

## 7. A physical bot

The trace endpoint emits an instruction stream: `[0, i]` read position i,
`[1, i, v]` write value v at position i. That is already a program for a
machine.

| Manifestation | How |
|---|---|
| **Robot arm sorting blocks** | 100 blocks of different heights (`small-07` is exactly n=100). Reads are "weigh/measure", writes are "place". Operation counts become real seconds and real wear, so the leaderboard is physically true |
| **LED strip** | One LED per element, brightness as value; replay events at a fixed rate. The cheapest build |
| **Pen plotter** | Draw the permutation before and after each pass; the sort's signature as a print |
| **Conveyor with diverters** | Models merge and radix sorts, where the arm model is unfair |
| **Cost model** | Give each operation a price (move = 10, compare = 1) and re-rank: selection sort, which minimises writes, suddenly looks good |

The last row is the interesting one for an API: a `cost_model` parameter on the
leaderboard turns one set of traces into many rankings.

## 8. Recommendation

For the submission: contracts A and B, async runs, verification with
explanations, vitals and diagnosis, the audit, and the data lab. That is this
repository. It stays small enough to live-code on, and each extra idea above is
a self-contained extension rather than a rewrite.

If trimming for the 2 to 3 hour guideline, cut in this order: replay UI, data
lab UI, profile, audit. Keep revisions, async runs, verification and vitals:
those are the design.
