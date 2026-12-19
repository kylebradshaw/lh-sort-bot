"""The test-case catalog: the 57 provided arrays plus user-made ones.

Arrays are parsed once and cached as raw little-endian int64 files, alongside a
pre-sorted copy (the answer key). Everything else in the system refers to a case
by id and only touches the metadata, so an 11 MB text file is never re-parsed
and never travels through the API unless a client explicitly asks for a slice.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from array import array
from pathlib import Path

from .vitals import compute_vitals, diagnose, preview

log = logging.getLogger("sortbot.cases")

SUITES = ("small", "medium", "large")
CATALOG_VERSION = 3  # bump to invalidate cached metadata

# Names inferred by inspecting the data (see docs/DATA.md). The brief only says
# "19 test cases designed to highlight strengths and weaknesses".
FAMILIES: list[tuple[str, str]] = [
    ("sorted", "Already ascending."),
    ("reversed", "Strictly descending."),
    ("nearly-sorted", "Ascending, with roughly 9% of elements replaced by a random value."),
    ("random", "Uniform random, all distinct."),
    ("few-unique-10", "Random draws from just 10 values."),
    ("few-unique-5", "Random draws from just 5 values."),
    ("random-5x", "Uniform random at five times the base size."),
    ("random-tenth", "Uniform random at one tenth of the base size."),
    ("alternating", "0, 1, 0, 1, ... two values, maximally interleaved."),
    ("reversed-blocks", "Ascending blocks of 100, each block written backwards."),
    ("shuffled-chunks", "Sorted chunks laid out in shuffled order."),
    ("sorted-again", "Byte-for-byte duplicate of case 00."),
    ("bell-with-outliers", "Bell-shaped random values with duplicates and a few huge outliers."),
    ("pipe-organ", "Climbs to the middle, then descends: two long runs."),
    ("sorted-duplicates", "Ascending with long plateaus of equal values."),
    ("sine-wave", "A smooth wave: alternating long ascending and descending runs."),
    ("spikes", "All zeros except five large values."),
    ("repeating-pattern", "The same 20 numbers repeated end to end."),
    ("sorted-with-outliers", "Ascending, except six positions overwritten with the min or max."),
]


def to_bytes(values) -> bytes:
    return array("q", values).tobytes()


def from_bytes(blob: bytes) -> list[int]:
    out = array("q")
    out.frombytes(blob)
    return out.tolist()


class CaseStore:
    """Read-mostly catalog. Metadata lives in memory; arrays live on disk."""

    def __init__(self, inputs_dir: Path, cache_dir: Path):
        self.inputs_dir = inputs_dir
        self.cache_dir = cache_dir
        self._meta: dict[str, dict] = {}
        self._lock = threading.Lock()

    # ---- building -------------------------------------------------------
    def load_provided(self) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        for suite in SUITES:
            src = self.inputs_dir / f"inputs_{suite}.txt"
            if not src.exists():
                log.warning("missing input file %s; suite %r will be empty", src, suite)
                continue
            stamp = {"v": CATALOG_VERSION, "size": src.stat().st_size, "mtime": int(src.stat().st_mtime)}
            index_path = self.cache_dir / f"{suite}.catalog.json"
            if index_path.exists():
                cached = json.loads(index_path.read_text())
                if cached.get("stamp") == stamp:
                    for meta in cached["cases"]:
                        self._meta[meta["id"]] = meta
                    continue
            log.info("indexing %s (first start only)...", src.name)
            metas = []
            with src.open() as fh:
                for index, line in enumerate(fh):
                    line = line.strip()
                    if not line:
                        continue
                    values = [int(tok) for tok in line.split(",")]
                    slug, blurb = FAMILIES[index] if index < len(FAMILIES) else (f"case-{index}", "")
                    metas.append(
                        self._write(
                            case_id=f"{suite}-{index:02d}",
                            values=values,
                            extra={
                                "suite": suite,
                                "index": index,
                                "family": slug,
                                "name": f"{slug} ({suite})",
                                "description": blurb,
                                "origin": "provided",
                                "recipe": None,
                                "derived_from": None,
                                "created_at": None,
                            },
                        )
                    )
            index_path.write_text(json.dumps({"stamp": stamp, "cases": metas}))
            for meta in metas:
                self._meta[meta["id"]] = meta

    def _write(self, case_id: str, values: list[int], extra: dict) -> dict:
        blob = to_bytes(values)
        (self.cache_dir / f"{case_id}.bin").write_bytes(blob)
        (self.cache_dir / f"{case_id}.sorted.bin").write_bytes(to_bytes(sorted(values)))
        vitals = compute_vitals(values)
        return {
            "id": case_id,
            **extra,
            "n": len(values),
            "sha256": hashlib.sha256(blob).hexdigest(),
            "vitals": vitals,
            "diagnosis": diagnose(vitals),
            "preview": preview(values),
        }

    # ---- custom cases ---------------------------------------------------
    def add_custom(self, case_id: str, values: list[int], extra: dict) -> dict:
        meta = self._write(case_id, values, {"suite": "custom", "index": None, "family": None, **extra})
        with self._lock:
            self._meta[case_id] = meta
        return meta

    def restore_custom(self, meta: dict) -> None:
        if (self.cache_dir / f"{meta['id']}.bin").exists():
            self._meta[meta["id"]] = meta

    def remove(self, case_id: str) -> None:
        with self._lock:
            self._meta.pop(case_id, None)
        for suffix in (".bin", ".sorted.bin"):
            (self.cache_dir / f"{case_id}{suffix}").unlink(missing_ok=True)

    # ---- reading --------------------------------------------------------
    def get(self, case_id: str) -> dict | None:
        return self._meta.get(case_id)

    def list(self, suite: str | None = None) -> list[dict]:
        metas = [m for m in self._meta.values() if suite is None or m["suite"] == suite]
        order = {s: i for i, s in enumerate((*SUITES, "custom"))}
        return sorted(metas, key=lambda m: (order.get(m["suite"], 9), m["index"] if m["index"] is not None else 0, m["id"]))

    def path(self, case_id: str) -> Path:
        return self.cache_dir / f"{case_id}.bin"

    def sorted_path(self, case_id: str) -> Path:
        return self.cache_dir / f"{case_id}.sorted.bin"

    def values(self, case_id: str) -> list[int]:
        return from_bytes(self.path(case_id).read_bytes())
