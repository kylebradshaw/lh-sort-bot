"""Each test gets its own app with an empty SQLite file. The real input files are used.

Starlette's TestClient runs background tasks before a request returns, so in
tests a run is already finished by the time `POST .../runs` gives its response.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

GOOD = "def sort(arr):\n    return sorted(arr)\n"
DROPS_DUPLICATES = "def sort(arr):\n    return sorted(set(arr))\n"
NEVER_ENDS = "def sort(arr):\n    while True:\n        pass\n"
DIVIDES_BY_ZERO = "def sort(arr):\n    return [len(arr) // 0]\n"
READS_FILES = "def sort(arr):\n    open('/etc/passwd')\n    return sorted(arr)\n"


@pytest.fixture
def client(tmp_path):
    settings = Settings(data_dir=DATA_DIR, db_path=tmp_path / "test.sqlite3", seed_builtin_bots=False)
    return TestClient(create_app(settings))


@pytest.fixture
def make_bot(client):
    def make(name="bot", source=GOOD):
        response = client.post("/v1/bots", json={"name": name, "source": source})
        assert response.status_code == 201, response.text
        return response.json()

    return make
