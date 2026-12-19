"""Insertion sort. O(n) on nearly sorted input, O(n^2) otherwise: expect timeouts on the larger files."""


def sort(arr):
    for i in range(1, len(arr)):
        value, j = arr[i], i - 1
        while j >= 0 and arr[j] > value:
            arr[j + 1] = arr[j]
            j -= 1
        arr[j + 1] = value
    return arr
