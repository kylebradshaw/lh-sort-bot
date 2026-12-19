"""Bubble sort with early exit: O(n) on sorted input, O(n^2) otherwise."""


def sort(arr):
    n = len(arr)
    while n > 1:
        last_swap = 0
        for i in range(1, n):
            if arr[i - 1] > arr[i]:
                arr[i - 1], arr[i] = arr[i], arr[i - 1]
                last_swap = i
        n = last_swap
    return arr
