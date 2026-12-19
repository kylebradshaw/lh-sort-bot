"""LSD radix sort, one byte per pass. O(n * key bytes), order-oblivious."""


def sort(arr):
    if not arr:
        return arr
    lo = min(arr)
    out = [x - lo for x in arr]  # shift so every key is non-negative
    top, shift = max(out), 0
    while top >> shift:
        buckets = [[] for _ in range(256)]
        for x in out:
            buckets[(x >> shift) & 255].append(x)
        out = [x for bucket in buckets for x in bucket]
        shift += 8
    return [x + lo for x in out]
