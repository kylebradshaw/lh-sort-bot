"""Data operations for the lab: damage an array, or repair it.

Each operation is a pure function `(values, **params) -> values`, registered in
OPS with a kind ("damage", "repair" or "shape"). Random operations take a seed,
so a derived case is fully reproducible from its recipe.
"""

from __future__ import annotations

import random
from typing import Callable

OPS: dict[str, dict] = {}


def op(name: str, kind: str, summary: str, **params: str) -> Callable:
    def register(fn: Callable) -> Callable:
        OPS[name] = {"fn": fn, "kind": kind, "summary": summary, "params": params}
        return fn

    return register


@op("shuffle", "damage", "Fisher-Yates shuffle: destroys all order.", seed="int, default 0")
def shuffle(a: list[int], seed: int = 0) -> list[int]:
    a = list(a)
    random.Random(seed).shuffle(a)
    return a


@op("reverse", "damage", "Reverse the whole array (repairs a descending one).")
def reverse(a: list[int]) -> list[int]:
    return a[::-1]


@op("rotate", "damage", "Move the first `by` elements to the end.", by="int")
def rotate(a: list[int], by: int = 1) -> list[int]:
    if not a:
        return []
    by %= len(a)
    return a[by:] + a[:by]


@op("swap_pairs", "damage", "Swap `count` random pairs of positions.", count="int", seed="int, default 0")
def swap_pairs(a: list[int], count: int = 1, seed: int = 0) -> list[int]:
    a = list(a)
    rng = random.Random(seed)
    if len(a) >= 2:
        for _ in range(count):
            i, j = rng.randrange(len(a)), rng.randrange(len(a))
            a[i], a[j] = a[j], a[i]
    return a


@op("quantize", "shape", "Collapse values into `levels` buckets (creates duplicates).", levels="int")
def quantize(a: list[int], levels: int = 4) -> list[int]:
    if not a:
        return []
    lo, hi = min(a), max(a)
    span = max(1, hi - lo + 1)
    return [min(levels - 1, (x - lo) * levels // span) for x in a]


@op("sample", "shape", "Keep `n` evenly spaced elements (preserves the shape).", n="int")
def sample(a: list[int], n: int = 100) -> list[int]:
    if n >= len(a):
        return list(a)
    return [a[i * len(a) // n] for i in range(n)]


@op("head", "shape", "Keep the first `n` elements.", n="int")
def head(a: list[int], n: int = 100) -> list[int]:
    return a[:n]


@op("flip_descending_runs", "repair", "Reverse every strictly descending run in place.")
def flip_descending_runs(a: list[int]) -> list[int]:
    a = list(a)
    i, n = 0, len(a)
    while i < n:
        j = i + 1
        if j < n and a[j] < a[i]:
            while j < n and a[j] < a[j - 1]:
                j += 1
            a[i:j] = a[i:j][::-1]
        else:
            while j < n and a[j] >= a[j - 1]:
                j += 1
        i = j
    return a


@op("sort", "repair", "Full cure: sort ascending.")
def sort(a: list[int]) -> list[int]:
    return sorted(a)


class RecipeError(ValueError):
    """A recipe step was invalid; `.step` is its index."""

    def __init__(self, step: int, message: str):
        super().__init__(message)
        self.step = step


def apply_recipe(values: list[int], steps: list[dict]) -> list[int]:
    for index, step in enumerate(steps):
        params = dict(step)
        name = params.pop("op", None)
        spec = OPS.get(name)
        if spec is None:
            raise RecipeError(index, f"unknown op {name!r}; expected one of {sorted(OPS)}")
        unknown = set(params) - set(spec["params"])
        if unknown:
            raise RecipeError(index, f"op {name!r} does not take {sorted(unknown)}")
        for key, value in params.items():
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise RecipeError(index, f"{name}.{key} must be a non-negative integer")
        values = spec["fn"](values, **params)
    return values
