"""The reference algorithm library: plain files in app/algorithms/."""

from __future__ import annotations

import ast
from functools import lru_cache
from pathlib import Path

ALGORITHMS_DIR = Path(__file__).with_name("algorithms")


@lru_cache
def algorithms() -> dict[str, dict]:
    out = {}
    for path in sorted(ALGORITHMS_DIR.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        doc = ast.get_docstring(ast.parse(source)) or ""
        out[path.stem] = {"name": path.stem, "summary": " ".join(doc.split()), "source": source}
    return out
