"""Textbook quicksort, first element as pivot. Fast on random data; collapses to
O(n^2) and overflows the stack on sorted or reversed input."""


def sort(arr):
    def quick(lo, hi):
        if lo >= hi:
            return
        pivot, i = arr[lo], lo
        for j in range(lo + 1, hi + 1):
            if arr[j] < pivot:
                i += 1
                arr[i], arr[j] = arr[j], arr[i]
        arr[lo], arr[i] = arr[i], arr[lo]
        quick(lo, i - 1)
        quick(i + 1, hi)

    quick(0, len(arr) - 1)
    return arr
