"""Counting sort. Not comparison-based: O(n + range of values), so it loves inputs with few distinct values."""


def sort(arr):
    if not arr:
        return arr
    low = min(arr)
    counts = [0] * (max(arr) - low + 1)
    for value in arr:
        counts[value - low] += 1
    result = []
    for offset, count in enumerate(counts):
        if count:
            result.extend([low + offset] * count)
    return result
