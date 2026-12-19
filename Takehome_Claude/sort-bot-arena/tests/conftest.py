import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def client(tmp_path_factory):
    """One app for the whole session, backed by tiny fixture inputs (fast)."""
    var = tmp_path_factory.mktemp("var")
    settings = Settings(
        inputs_dir=FIXTURES, var_dir=var, case_timeout_s=2, memory_limit_mb=512,
        max_source_bytes=4096, max_custom_case_len=5000, max_repetitions=3,
    )  # fmt: skip
    with TestClient(create_app(settings)) as test_client:
        yield test_client
    shutil.rmtree(var, ignore_errors=True)


@pytest.fixture
def make_bot(client):
    counter = iter(range(10_000))

    def make(source="def sort(arr):\n    return sorted(arr)\n", **extra):
        body = {"name": f"bot-{next(counter)}-{time.time_ns()}", "source": source, **extra}
        response = client.post("/bots", json=body)
        assert response.status_code == 201, response.text
        return response.json()

    return make


@pytest.fixture
def evaluate(client):
    def run(bot_id, **body):
        response = client.post("/runs?wait=60", json={"bot_id": bot_id, **body})
        assert response.status_code == 202, response.text
        return response.json()

    return run
