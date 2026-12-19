"""Insertion sort: O(n + inversions). Superb on nearly sorted data, hopeless on
large disordered data."""


def sort(arr):
    for i in range(1, len(arr)):
        x = arr[i]
        j = i - 1
        while j >= 0 and arr[j] > x:
            arr[j + 1] = arr[j]
            j -= 1
        arr[j + 1] = x
    return arr
