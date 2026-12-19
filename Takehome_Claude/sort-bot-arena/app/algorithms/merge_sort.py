"""Merge sort (top-down). Reliable O(n log n) on every input, but never faster."""


def sort(arr):
    if len(arr) <= 1:
        return arr
    mid = len(arr) // 2
    left, right = sort(arr[:mid]), sort(arr[mid:])
    out, i, j = [], 0, 0
    while i < len(left) and j < len(right):
        if right[j] < left[i]:
            out.append(right[j])
            j += 1
        else:
            out.append(left[i])
            i += 1
    out.extend(left[i:])
    out.extend(right[j:])
    return out
