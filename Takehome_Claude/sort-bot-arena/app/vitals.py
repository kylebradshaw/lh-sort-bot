"""Vital signs for an array: how "healthy" (close to sorted) is it, and why?

Sorting literature calls these *measures of presortedness*. We reuse them as a
health chart, because they answer the question an evaluator actually cares
about: how much work does this input *need*, and did the bot do more than that?

    inversions      pairs (i < j) with a[i] > a[j]. 0 means sorted.
    runs            maximal non-decreasing runs. 1 means sorted.
    monotone_runs   maximal runs in either direction (what Timsort detects).
    rem             fewest elements you must remove to leave a sorted array
                    (n minus the longest non-decreasing subsequence).
    distinct        number of distinct values.

Everything here is pure Python and O(n log n), so it is easy to test and has no
dependencies. The results are cached on disk by the case store.
"""

from __future__ import annotations

from bisect import bisect_right
from typing import Sequence


def count_inversions(a: Sequence[int]) -> int:
    """Exact inversion count via bottom-up merging with C-speed primitives."""
    n = len(a)
    if n < 2:
        return 0
    width = 256
    chunks: list[list[int]] = []
    total = 0
    for start in range(0, n, width):
        chunk = list(a[start : start + width])
        # Insertion-count inside a small chunk using a growing sorted list.
        seen: list[int] = []
        for x in chunk:
            pos = bisect_right(seen, x)
            total += len(seen) - pos
            seen.insert(pos, x)
        chunks.append(seen)
    while len(chunks) > 1:
        merged: list[list[int]] = []
        for i in range(0, len(chunks), 2):
            if i + 1 == len(chunks):
                merged.append(chunks[i])
                continue
            left, right = chunks[i], chunks[i + 1]
            size = len(left)
            total += sum(size - bisect_right(left, x) for x in right)
            left = left + right
            left.sort()  # two sorted runs: Timsort merges them in O(n)
            merged.append(left)
        chunks = merged
    return total


def count_runs(a: Sequence[int]) -> int:
    """Number of maximal non-decreasing runs."""
    if not a:
        return 0
    return 1 + sum(1 for i in range(len(a) - 1) if a[i] > a[i + 1])


def count_monotone_runs(a: Sequence[int]) -> int:
    """Maximal runs that are non-decreasing *or* strictly decreasing."""
    n = len(a)
    if n == 0:
        return 0
    runs, i = 0, 0
    while i < n:
        runs += 1
        j = i + 1
        if j < n and a[j] < a[i]:
            while j < n and a[j] < a[j - 1]:
                j += 1
        else:
            while j < n and a[j] >= a[j - 1]:
                j += 1
        i = j
    return runs


def longest_nondecreasing_subsequence(a: Sequence[int]) -> int:
    tails: list[int] = []
    for x in a:
        pos = bisect_right(tails, x)
        if pos == len(tails):
            tails.append(x)
        else:
            tails[pos] = x
    return len(tails)


def compute_vitals(a: Sequence[int]) -> dict:
    n = len(a)
    inversions = count_inversions(a)
    max_inversions = n * (n - 1) // 2
    rem = n - longest_nondecreasing_subsequence(a)
    return {
        "n": n,
        "min": min(a) if n else None,
        "max": max(a) if n else None,
        "distinct": len(set(a)),
        "inversions": inversions,
        "inversion_ratio": round(inversions / max_inversions, 6) if max_inversions else 0.0,
        "runs": count_runs(a),
        "monotone_runs": count_monotone_runs(a),
        "rem": rem,
        # 100 = sorted, about 50 = random, 0 = strictly reversed.
        "health": round(100 * (1 - inversions / max_inversions), 1) if max_inversions else 100.0,
    }


def diagnose(v: dict) -> list[dict]:
    """Turn vitals into findings, each with the treatment that exploits it.

    The first finding is the primary diagnosis. The rules are deliberately
    simple thresholds: they are explainable, and easy to change in an interview.
    """
    n = v["n"]
    findings: list[dict] = []
    if n < 2 or v["inversions"] == 0:
        findings.append(
            {
                "code": "healthy",
                "finding": "Already sorted.",
                "treatment": "None needed. One verification pass (n-1 comparisons) proves it.",
                "ideal_cost": "O(n)",
            }
        )
    elif v["monotone_runs"] == 1:
        findings.append(
            {
                "code": "inverted",
                "finding": "Strictly descending: every pair is out of order.",
                "treatment": "One in-place reversal. No comparisons beyond detecting the run.",
                "ideal_cost": "O(n)",
            }
        )
    else:
        if v["rem"] <= 0.10 * n:
            findings.append(
                {
                    "code": "outliers",
                    "finding": f"Sorted apart from {v['rem']} displaced element(s) "
                    f"({100 * v['rem'] / n:.2g}% of the array).",
                    "treatment": "Pull the displaced elements out and re-insert them by binary search.",
                    "ideal_cost": "O(n + k log n)",
                }
            )
        if v["monotone_runs"] <= max(2, 0.02 * n):
            findings.append(
                {
                    "code": "fractured",
                    "finding": f"Made of {v['monotone_runs']} already-ordered pieces "
                    f"(runs, some possibly descending).",
                    "treatment": "Flip the descending pieces, then merge the pieces (natural merge sort).",
                    "ideal_cost": "O(n log r)",
                }
            )
        if v["distinct"] <= max(2, 0.02 * n):
            findings.append(
                {
                    "code": "low_entropy",
                    "finding": f"Only {v['distinct']} distinct values among {n} elements.",
                    "treatment": "Count occurrences instead of comparing (counting sort or 3-way partitioning).",
                    "ideal_cost": "O(n + d)",
                }
            )
        if not findings:
            findings.append(
                {
                    "code": "chaotic",
                    "finding": "No exploitable order: runs are short and most elements are displaced.",
                    "treatment": "A full comparison sort. Nothing cheaper is available without assumptions.",
                    "ideal_cost": "O(n log n)",
                }
            )
    return findings


def preview(a: Sequence[int], buckets: int = 160) -> list[list[int]]:
    """Downsample to [min, max] per bucket so a UI can draw any size cheaply."""
    n = len(a)
    if n == 0:
        return []
    buckets = min(buckets, n)
    out = []
    for b in range(buckets):
        chunk = a[b * n // buckets : (b + 1) * n // buckets]
        out.append([min(chunk), max(chunk)])
    return out
