"""Fast and wrong: it drops one element, so every case is wrong_output."""


def sort(arr):
    return sorted(arr)[1:]
