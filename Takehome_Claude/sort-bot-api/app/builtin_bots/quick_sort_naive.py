"""Textbook recursive quicksort, first element as pivot. Fine on random data, falls over on sorted input."""


def sort(arr):
    if len(arr) <= 1:
        return arr
    pivot, rest = arr[0], arr[1:]
    smaller = [x for x in rest if x < pivot]
    larger = [x for x in rest if x >= pivot]
    return sort(smaller) + [pivot] + sort(larger)
