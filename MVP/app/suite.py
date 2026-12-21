"""Load the input files once: raw bytes, expected output and a sorted() baseline per case."""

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


def load_suite(settings: Settings) -> dict[str, list[Case]]:
    suite: dict[str, list[Case]] = {}
    for name in SUITE_NAMES:
        path = Path(settings.data_dir) / f"inputs_{name}.txt"
        if not path.is_file():
            raise RuntimeError(f"Input file not found: {path}. Set SORTBOT_DATA_DIR.")
        cases = []
        for number, raw in enumerate(path.read_bytes().splitlines(), start=1):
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
                    baseline_ns=_baseline_ns(values, settings.baseline_repeats),
                )
            )
        suite[name] = cases
    return suite
