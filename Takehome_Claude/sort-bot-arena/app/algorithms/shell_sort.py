"""Shell sort (Ciura gaps): insertion sort over shrinking strides."""


def sort(arr):
    gaps = [1, 4, 10, 23, 57, 132, 301, 701]
    while gaps[-1] * 2.25 < len(arr):
        gaps.append(int(gaps[-1] * 2.25))
    for gap in reversed(gaps):
        for i in range(gap, len(arr)):
            x = arr[i]
            j = i
            while j >= gap and arr[j - gap] > x:
                arr[j] = arr[j - gap]
                j -= gap
            arr[j] = x
    return arr
