"""Sorts, but silently drops duplicates. Output is sorted and still wrong."""


def sort(arr):
    return sorted(set(arr))
