"""Runtime settings. Every knob is an environment variable with a safe default."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default: str) -> str:
    return os.environ.get(f"SORTBOT_{name}", default)


@dataclass(frozen=True)
class Settings:
    inputs_dir: Path  # where inputs_{small,medium,large}.txt live
    var_dir: Path  # SQLite file and the binary case cache (safe to delete)
    case_timeout_s: float  # wall-clock budget for one bot on one test case
    memory_limit_mb: int  # address-space cap for a bot process
    max_source_bytes: int  # largest bot source we accept
    max_custom_case_len: int  # largest user-supplied array
    max_repetitions: int  # upper bound on timed repetitions per case

    @property
    def db_path(self) -> Path:
        return self.var_dir / "sortbot.sqlite3"

    @property
    def cache_dir(self) -> Path:
        return self.var_dir / "cases"


def load_settings() -> Settings:
    return Settings(
        inputs_dir=Path(_env("INPUTS_DIR", str(ROOT / "data"))),
        var_dir=Path(_env("VAR_DIR", str(ROOT / "var"))),
        case_timeout_s=float(_env("CASE_TIMEOUT_S", "10")),
        memory_limit_mb=int(_env("MEMORY_LIMIT_MB", "1024")),
        max_source_bytes=int(_env("MAX_SOURCE_BYTES", str(64 * 1024))),
        max_custom_case_len=int(_env("MAX_CUSTOM_CASE_LEN", "1000000")),
        max_repetitions=int(_env("MAX_REPETITIONS", "5")),
    )
