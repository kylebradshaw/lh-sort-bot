"""Quicksort with a middle pivot and three-way partition."""


def sort(arr):
    if len(arr) <= 1:
        return arr
    pivot = arr[len(arr) // 2]
    smaller = [value for value in arr if value < pivot]
    equal = [value for value in arr if value == pivot]
    larger = [value for value in arr if value > pivot]
    return sort(smaller) + equal + sort(larger)
