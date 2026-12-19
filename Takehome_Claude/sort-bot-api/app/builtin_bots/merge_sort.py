"""Top-down merge sort. O(n log n) on every input, uses O(n) extra memory."""


def sort(arr):
    if len(arr) <= 1:
        return arr
    middle = len(arr) // 2
    left, right = sort(arr[:middle]), sort(arr[middle:])
    merged, i, j = [], 0, 0
    while i < len(left) and j < len(right):
        if left[i] <= right[j]:
            merged.append(left[i])
            i += 1
        else:
            merged.append(right[j])
            j += 1
    merged.extend(left[i:])
    merged.extend(right[j:])
    return merged
