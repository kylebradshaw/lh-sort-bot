"""In-place heap sort. O(n log n) on every input and no extra memory, but slow constant factors."""


def sort(arr):
    n = len(arr)

    def sift_down(root, end):
        while (child := 2 * root + 1) < end:
            if child + 1 < end and arr[child + 1] > arr[child]:
                child += 1
            if arr[root] >= arr[child]:
                return
            arr[root], arr[child] = arr[child], arr[root]
            root = child

    for start in range(n // 2 - 1, -1, -1):
        sift_down(start, n)
    for end in range(n - 1, 0, -1):
        arr[0], arr[end] = arr[end], arr[0]
        sift_down(0, end)
    return arr
