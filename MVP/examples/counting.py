"""Counting sort. Linear time, but it needs one counter for each value from the minimum to the maximum."""


def sort(arr):
    if not arr:
        return arr
    low = min(arr)
    counts = [0] * (max(arr) - low + 1)
    for value in arr:
        counts[value - low] += 1
    result = []
    for offset, count in enumerate(counts):
        result.extend([low + offset] * count)
    return result
