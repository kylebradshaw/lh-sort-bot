"""Settings. Defaults come from the environment so tests can pass their own."""

import os
from dataclasses import dataclass, field
from pathlib import Path

# The built-in suites, one file each in the data folder. Users add more with POST /suites.
SUITE_NAMES = ("small", "medium", "large")
DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(_env("SORTBOT_DATA_DIR", str(DEFAULT_DATA_DIR))))
    case_timeout_s: float = field(default_factory=lambda: float(_env("SORTBOT_CASE_TIMEOUT_S", "5")))
    budget_s: float = field(default_factory=lambda: float(_env("SORTBOT_BUDGET_S", "60")))
    log_level: str = field(default_factory=lambda: _env("SORTBOT_LOG_LEVEL", "INFO"))
    allowed_hosts: tuple[str, ...] = field(
        default_factory=lambda: tuple(_env("SORTBOT_ALLOWED_HOSTS", "localhost,127.0.0.1").split(","))
    )
    max_source_bytes: int = 100_000
    max_suite_lines: int = 100
    max_suite_values: int = 3_000_000
    memory_limit_mb: int = 1_024
    max_output_bytes: int = 16_000_000
    stderr_tail_chars: int = 500
    baseline_repeats: int = 5
    retry_after_s: int = 5
