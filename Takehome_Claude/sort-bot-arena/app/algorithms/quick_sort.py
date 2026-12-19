"""Quicksort done carefully: median-of-three pivot, three-way partition (so
duplicates are cheap) and an explicit stack (so no recursion limit)."""


def sort(arr):
    stack = [(0, len(arr) - 1)]
    while stack:
        lo, hi = stack.pop()
        if lo >= hi:
            continue
        mid = (lo + hi) // 2
        a, b, c = arr[lo], arr[mid], arr[hi]
        pivot = a + b + c - min(a, b, c) - max(a, b, c)
        lt, i, gt = lo, lo, hi
        while i <= gt:
            x = arr[i]
            if x < pivot:
                arr[lt], arr[i] = x, arr[lt]
                lt += 1
                i += 1
            elif x > pivot:
                arr[i], arr[gt] = arr[gt], x
                gt -= 1
            else:
                i += 1
        stack.append((lo, lt - 1))
        stack.append((gt + 1, hi))
    return arr
