"""Quicksort with a random pivot and three-way partition.

A fixed pivot (first, last or middle) meets inputs in the suites that make the recursion as
deep as the list is long, and Python then raises RecursionError. A random pivot avoids that.
"""

import random


def sort(arr):
    if len(arr) <= 1:
        return arr
    pivot = random.choice(arr)
    smaller = [value for value in arr if value < pivot]
    equal = [value for value in arr if value == pivot]
    larger = [value for value in arr if value > pivot]
    return sort(smaller) + equal + sort(larger)
