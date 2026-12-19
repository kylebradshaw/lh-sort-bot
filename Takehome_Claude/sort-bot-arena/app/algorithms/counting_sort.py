"""Counting sort: no comparisons at all. O(n + value range), so it flies when
values are few and dies (memory) when the range is huge."""


def sort(arr):
    if not arr:
        return arr
    lo, hi = min(arr), max(arr)
    counts = [0] * (hi - lo + 1)
    for x in arr:
        counts[x - lo] += 1
    out = []
    for offset, count in enumerate(counts):
        if count:
            out.extend([lo + offset] * count)
    return out
