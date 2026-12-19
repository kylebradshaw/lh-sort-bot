"""Heap sort: in place, O(n log n) always, indifferent to existing order."""


def sort(arr):
    n = len(arr)

    def sift_down(root, end):
        while True:
            child = 2 * root + 1
            if child > end:
                return
            if child + 1 <= end and arr[child] < arr[child + 1]:
                child += 1
            if arr[root] < arr[child]:
                arr[root], arr[child] = arr[child], arr[root]
                root = child
            else:
                return

    for start in range(n // 2 - 1, -1, -1):
        sift_down(start, n - 1)
    for end in range(n - 1, 0, -1):
        arr[0], arr[end] = arr[end], arr[0]
        sift_down(0, end - 1)
    return arr
