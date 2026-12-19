"""Write the OpenAPI document to docs/openapi.json.

Run from the MVP folder after any change to a route or model:

    python -m app.export_openapi
"""

import json
from pathlib import Path

from fastapi import FastAPI

from .main import create_app

OPENAPI_FILE = Path(__file__).resolve().parent.parent / "docs" / "openapi.json"


def openapi_text(app: FastAPI) -> str:
    return json.dumps(app.openapi(), indent=2) + "\n"


if __name__ == "__main__":
    OPENAPI_FILE.parent.mkdir(exist_ok=True)
    OPENAPI_FILE.write_text(openapi_text(create_app()), encoding="utf-8")
    print(f"Wrote {OPENAPI_FILE}")
