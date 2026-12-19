"""Triage sort: examine the patient before operating.

One O(n) pass takes the vitals (is it sorted? reversed? how many distinct
values?) and picks the cheapest treatment. Falls back to Timsort."""


def sort(arr):
    n = len(arr)
    if n < 2:
        return arr
    ascending = descending = True
    prev = arr[0]
    for x in arr:
        if x < prev:
            ascending = False
        elif x > prev:
            descending = False
        prev = x
    if ascending:
        return arr  # healthy: discharge
    if descending:
        arr.reverse()  # inverted: one reversal
        return arr
    sample = set(arr[:: max(1, n // 512)])
    if len(sample) <= 32:
        counts = {}
        for x in arr:
            counts[x] = counts.get(x, 0) + 1
        if len(counts) <= 64:  # low entropy: count, do not compare
            out = []
            for value in sorted(counts):
                out.extend([value] * counts[value])
            return out
    return sorted(arr)
