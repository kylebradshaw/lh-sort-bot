# What is in the input files

Three files, 19 lines each, one comma-separated array per line. Case ids here
are zero-based line numbers (`small-00` is line 1 of `inputs_small.txt`).

## Format: clean

Every token parses as a non-negative integer. No blanks, no stray characters, no
Windows line endings. The one trap is the trailing newline, which a naive
`split("\n")` turns into a 20th, empty array. The loader skips blank lines.

## The 19 conditions

Names are inferred from the data; the brief does not name them. Sizes are for
the small file; medium and large are 10× and 100×.

| # | Name | n | Health | Primary diagnosis | What it probes |
|---|---|---|---|---|---|
| 00 | sorted | 1,000 | 100 | healthy | Best case; adaptive sorts finish in one pass |
| 01 | reversed | 1,000 | 0 | inverted | Worst case for insertion/bubble; naive quicksort |
| 02 | nearly-sorted | 1,000 | 93.5 | outliers | About 9% of values replaced at random |
| 03 | random | 1,000 | 52.3 | chaotic | The baseline |
| 04 | few-unique-10 | 1,000 | 56.9 | low entropy | Duplicate handling |
| 05 | few-unique-5 | 1,000 | 61.8 | low entropy | Duplicate handling, harder |
| 06 | random-5x | 5,000 | 49.5 | chaotic | Scaling within one file |
| 07 | random-tenth | 100 | 54.9 | chaotic | Small-n overhead |
| 08 | alternating | 1,000 | 75.0 | low entropy | 0,1,0,1: two values, maximally interleaved |
| 09 | reversed-blocks | 1,000 | 90.1 | fractured | Blocks of 100, each written backwards |
| 10 | shuffled-chunks | 1,000 | 66.0 | fractured | Sorted chunks in shuffled order |
| 11 | sorted-again | 1,000 | 100 | healthy | Identical to 00 |
| 12 | bell-with-outliers | 1,000 | 49.3 | chaotic | Bell curve plus a few huge values: stretches the range for counting/radix sorts |
| 13 | pipe-organ | 1,000 | 50.1 | fractured | Up then down: two runs; hard on median-of-three quicksort |
| 14 | sorted-duplicates | 1,000 | 100 | healthy | Plateaus; stability and `<` versus `<=` bugs |
| 15 | sine-wave | 1,000 | 47.0 | fractured | Long alternating runs |
| 16 | spikes | 1,000 | 99.4 | outliers | Zeros with five large values |
| 17 | repeating-pattern | 1,000 | 53.5 | low entropy | The same 20 numbers, repeated |
| 18 | sorted-with-outliers | 1,000 | 99.1 | outliers | Sorted, six slots overwritten with 0 or the max |

## Things worth knowing

- **Sizes are not uniform.** Case 06 is five times the base size and case 07 is
  a tenth. Total elements: about 22 thousand, 221 thousand and 2.2 million.
- **Duplicates.** Cases 00 and 11 are byte-identical in every file. Case 07 of
  each file is case 03 of the next smaller file (`medium-07` = `small-03`).
- **The generator is recoverable.** The random cases match Python's
  `random.seed(42)`: `random.sample(range(10000), 1000)` reproduces `small-03`,
  and `randint(1, 10)` reproduces the start of `small-04`. Useful if the suite
  ever needs extending in the same style.
- **Case 18 looks like sentinel corruption**: the classic shape of a missing
  value recorded as 0 or 999. Case 12 looks like measurement outliers. Both are
  realistic "dirty data", and both are deliberate stressors, so the system flags
  them and never cleans them.
- **What is missing:** an empty array, a single element, negative numbers, an
  all-equal array, anything near the int64 limits, and a purpose-built
  quicksort killer. `GET /cases/audit` lists the gaps; `POST /cases` fills them.

## Why three sizes matter

The same 19 shapes at 1×, 10× and 100× make it possible to fit an empirical
scaling exponent per shape (`GET /bots/{id}/profile`). That converts three
timings into one statement: "this bot is linear on sorted input and quadratic on
reversed input".
