"""Build the cases of a suite: raw bytes, expected output and a sorted() baseline per case.

The built-in suites come from the input files, once, at startup. A user's suite comes from POST /suites.
"""

import time
from dataclasses import dataclass
from pathlib import Path

from .config import SUITE_NAMES, Settings


@dataclass(frozen=True)
class Case:
    suite: str
    line: int
    size: int
    raw: bytes
    expected: bytes
    baseline_ns: int


# Baseline sort from which all future sorts will be compared.
def _baseline_ns(values: list[int], repeats: int) -> int:
    best = None
    for _ in range(max(repeats, 1)):
        start = time.perf_counter_ns()
        sorted(values)
        elapsed = time.perf_counter_ns() - start
        best = elapsed if best is None else min(best, elapsed)
    return max(best or 1, 1)


def build_cases(name: str, lines: list[bytes], repeats: int) -> list[Case]:
    """One case for each line of comma-separated integers. A blank line is skipped but still counted."""
    cases = []
    for number, raw in enumerate(lines, start=1):
        raw = raw.strip()
        if not raw:
            continue
        values = [int(item) for item in raw.split(b",")]
        cases.append(
            Case(
                suite=name,
                line=number,
                size=len(values),
                raw=raw,
                expected=",".join(map(str, sorted(values))).encode("ascii"),
                baseline_ns=_baseline_ns(values, repeats),
            )
        )
    return cases


def load_suite(settings: Settings) -> dict[str, list[Case]]:
    """The built-in suites, read from the files in the data folder."""
    suite: dict[str, list[Case]] = {}
    for name in SUITE_NAMES:
        path = Path(settings.data_dir) / f"inputs_{name}.txt"
        if not path.is_file():
            raise RuntimeError(f"Input file not found: {path}. Set SORTBOT_DATA_DIR.")
        suite[name] = build_cases(name, path.read_bytes().splitlines(), settings.baseline_repeats)
    return suite
