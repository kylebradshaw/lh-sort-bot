"""Quicksort with a random pivot and three-way partitioning. Handles sorted input and duplicates well."""

import random


def sort(arr):
    stack = [(0, len(arr) - 1)]  # explicit stack instead of recursion
    while stack:
        low, high = stack.pop()
        if low >= high:
            continue
        pivot = arr[random.randint(low, high)]
        lt, i, gt = low, low, high  # arr[low:lt] < pivot, arr[lt:i] == pivot, arr[gt+1:high+1] > pivot
        while i <= gt:
            if arr[i] < pivot:
                arr[lt], arr[i] = arr[i], arr[lt]
                lt += 1
                i += 1
            elif arr[i] > pivot:
                arr[i], arr[gt] = arr[gt], arr[i]
                gt -= 1
            else:
                i += 1
        stack.append((low, lt - 1))
        stack.append((gt + 1, high))
    return arr
