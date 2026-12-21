"""Build the cases of a suite: raw bytes, expected output and a sorted() baseline per case.

The built-in suites come from the input files, once, at startup. A user's suite comes from POST /suites: from lines in the request, or from a file in the data folder.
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


def read_lines(data_dir: Path, filename: str) -> list[str] | None:
    """The lines of a text file in the data folder that are not blank, or None if there is no such file.

    Only a file directly in the data folder is read. The route checks that filename is a plain
    name; the folder check here also refuses a link that points out of the data folder.
    """
    folder = Path(data_dir).resolve()
    path = (folder / filename).resolve()
    if path.parent != folder or not path.is_file():
        return None
    # A byte that is not ASCII becomes a replacement character, which the check on the lines refuses.
    text = path.read_text(encoding="ascii", errors="replace")
    return [line.strip() for line in text.splitlines() if line.strip()]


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
