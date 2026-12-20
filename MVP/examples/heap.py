"""Heap sort with the standard library heap."""

import heapq


def sort(arr):
    heapq.heapify(arr)
    return [heapq.heappop(arr) for _ in range(len(arr))]
