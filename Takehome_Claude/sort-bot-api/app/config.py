"""Runtime settings. Every knob is an environment variable with a sensible default."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    data_dir: Path  # folder holding inputs_{small,medium,large}.txt
    db_path: Path  # SQLite file (created on first start)
    memory_limit_mb: int = 1024  # address-space cap for one bot process
    seed_builtin_bots: bool = True  # insert the reference bots into an empty database


def load_settings() -> Settings:
    env = os.environ.get
    return Settings(
        data_dir=Path(env("SORTBOT_DATA_DIR", str(ROOT / "data"))),
        db_path=Path(env("SORTBOT_DB_PATH", str(ROOT / "var" / "sortbot.sqlite3"))),
        memory_limit_mb=int(env("SORTBOT_MEMORY_LIMIT_MB", "1024")),
    )
