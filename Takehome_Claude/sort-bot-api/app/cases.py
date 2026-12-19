"""The test suite: 3 input files x 19 lines = 57 read-only test cases.

Each file has one comma-separated integer array per line. Line k has the same
*shape* in every file (line 1 is always "already sorted", line 14 is always an
organ pipe), so a case id is `{size}-{line}`, for example `large-07`.

The names below are ours: the files carry no labels. They come from profiling
the data (see docs/DESIGN.md, "What the data looks like").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

SIZES = ("small", "medium", "large")

# A run "profile" is a named subset of the suite, so a quick check stays quick.
PROFILES = {"quick": ("small",), "standard": ("small", "medium"), "full": SIZES}

# (name, family, description) for lines 1..19.
CATALOG = [
    ("sorted_asc", "presorted", "Already sorted, 0..n-1."),
    ("sorted_desc", "presorted", "Strictly descending, n..1."),
    ("nearly_sorted", "presorted", "Sorted, with about 10% of positions swapped at random."),
    ("random", "random", "Distinct random integers."),
    ("few_unique_10", "few_unique", "Random draws from only 10 distinct values."),
    ("few_unique_5", "few_unique", "Random draws from only 5 distinct values."),
    ("random_5x", "random", "Distinct random integers, 5x the file's base size."),
    ("random_tenth", "random", "Distinct random integers, 1/10 of the file's base size."),
    ("alternating_binary", "few_unique", "0,1,0,1,... repeated."),
    ("reversed_blocks", "structured", "Ascending overall, but every block of 100 is reversed."),
    ("shuffled_blocks", "structured", "Sorted blocks placed in shuffled order."),
    ("sorted_asc_again", "presorted", "Identical to line 1 (a duplicate in the provided data)."),
    ("gaussian_outliers", "distribution", "Bell-curve values plus a few huge outliers."),
    ("organ_pipe", "structured", "Ascends to the middle, then descends."),
    ("sorted_plateaus", "presorted", "Sorted, with long runs of equal values."),
    ("sine_wave", "structured", "Values follow a sine wave (8 periods)."),
    ("sparse_spikes", "few_unique", "All zeros except 5 spikes."),
    ("skewed_few_unique", "few_unique", "16 distinct values with uneven frequencies."),
    ("sorted_with_sentinels", "distribution", "Sorted, with 6 slots overwritten by 0 or the maximum."),
]
FAMILIES = tuple(sorted({family for _, family, _ in CATALOG}))

_LINE = re.compile(r"-?\d+(,-?\d+)*")


@dataclass
class Case:
    id: str
    size: str
    line: int
    name: str
    family: str
    description: str
    n: int
    raw: str = field(repr=False)  # the line exactly as it appears in the file

    @cached_property
    def values(self) -> list[int]:
        return [int(token) for token in self.raw.split(",")]

    @cached_property
    def expected(self) -> list[int]:
        """The answer key. Computed once, on first use."""
        return sorted(self.values)


class CaseStore:
    def __init__(self, data_dir: Path):
        self._cases: dict[str, Case] = {}
        for size in SIZES:
            path = data_dir / f"inputs_{size}.txt"
            if not path.is_file():
                raise RuntimeError(f"missing input file: {path}")
            lines = path.read_text(encoding="ascii").splitlines()
            if len(lines) != len(CATALOG):
                raise RuntimeError(f"{path.name}: expected {len(CATALOG)} lines, found {len(lines)}")
            for number, (raw, (name, family, description)) in enumerate(zip(lines, CATALOG), start=1):
                if not _LINE.fullmatch(raw):
                    raise RuntimeError(f"{path.name} line {number}: not a comma-separated list of integers")
                case_id = f"{size}-{number:02d}"
                self._cases[case_id] = Case(
                    id=case_id, size=size, line=number, name=name, family=family,
                    description=description, n=raw.count(",") + 1, raw=raw,
                )  # fmt: skip

    def get(self, case_id: str) -> Case | None:
        return self._cases.get(case_id)

    def list(self, size: str | None = None, family: str | None = None) -> list[Case]:
        return [
            case
            for case in self._cases.values()
            if (size is None or case.size == size) and (family is None or case.family == family)
        ]

    def ids_for_profile(self, profile: str) -> list[str]:
        return [case.id for case in self._cases.values() if case.size in PROFILES[profile]]
