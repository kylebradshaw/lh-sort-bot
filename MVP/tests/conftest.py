import dataclasses
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import SUITE_NAMES, Settings
from app.main import create_app

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
BUILTIN = (EXAMPLES / "builtin.py").read_text(encoding="utf-8")
BROKEN = (EXAMPLES / "broken.py").read_text(encoding="utf-8")


@pytest.fixture
def make_client(tmp_path):
    """Build a client over tiny inputs (three short lines per suite) with short limits."""
    for index, name in enumerate(SUITE_NAMES):
        lines = ["3,1,2", "5,4,3,2,1,0", ",".join(str((i * 7) % 11) for i in range(20 * (index + 1)))]
        (tmp_path / f"inputs_{name}.txt").write_text("\n".join(lines) + "\n", encoding="ascii")
    base = Settings(data_dir=tmp_path, case_timeout_s=0.5, budget_s=2, log_level="INFO", baseline_repeats=1)

    def build(**overrides) -> TestClient:
        return TestClient(create_app(dataclasses.replace(base, **overrides)), base_url="http://localhost")

    return build


@pytest.fixture
def client(make_client):
    return make_client()


def create(client, source=BUILTIN, name=None):
    """Create a bot and return (bot, auth headers)."""
    body = {"source": source}
    if name:
        body["name"] = name
    response = client.post("/bots", json=body)
    assert response.status_code == 201, response.text
    bot = response.json()
    return bot, {"Authorization": f"Bearer {bot['edit_token']}"}


def evaluate(client, bot_id, suites=("small",)):
    response = client.post(f"/bots/{bot_id}/evaluations", json={"suites": list(suites)})
    assert response.status_code == 201, response.text
    return response.json()
