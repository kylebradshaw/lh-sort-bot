import random
from concurrent.futures import ThreadPoolExecutor

from app import auth
from app.evaluator import geometric_mean, summarize
from app.models import CaseResult
from app.store import Store, random_name
from conftest import BUILTIN, create


def test_every_response_has_a_request_id(client):
    first = client.get("/health").headers["X-Request-ID"]
    second = client.get("/bots/9").headers["X-Request-ID"]
    assert first and second and first != second


def test_health_reports_counts(client):
    create(client)
    assert client.get("/health").json() == {
        "status": "ok",
        "bots": 1,
        "evaluations": 0,
        "cases_loaded": 9,
        "evaluator_busy": False,
    }


def test_unhandled_error_is_a_generic_500_with_request_id(client, monkeypatch):
    def explode():
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(client.app.state.store, "list_bots", explode)
    response = client.get("/bots")
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal Server Error", "request_id": response.headers["X-Request-ID"]}


def test_concurrent_creates_get_distinct_ids():
    store = Store()
    with ThreadPoolExecutor(max_workers=16) as pool:
        bots = list(pool.map(lambda _: store.create_bot(None, "def sort(a): return a", "hash"), range(200)))
    assert sorted(bot.id for bot in bots) == list(range(1, 201))
    assert store.counts() == (200, 0)


def test_geometric_mean():
    assert geometric_mean([2.0, 8.0]) == 4.0
    assert geometric_mean([1.0, 1.0, 1.0]) == 1.0
    assert geometric_mean([2.0, None]) is None
    assert geometric_mean([]) is None


def test_summary_is_null_for_a_suite_with_a_failed_case():
    def case(suite, status, ratio):
        ok = status == "ok"
        return CaseResult(suite=suite, line=1, size=3, status=status, time_ms=2.0 if ok else None, wall_ms=30.0, ratio=ratio)

    summary = summarize(["small", "medium"], [case("small", "ok", 2.0), case("small", "ok", 8.0), case("medium", "timeout", None)])
    assert summary.by_suite["small"].score == 4.0 and summary.by_suite["small"].time_ms == 4.0
    assert summary.by_suite["medium"].score is None and summary.by_suite["medium"].time_ms is None
    assert summary.score is None and summary.total_time_ms is None
    assert summary.by_status == {"ok": 2, "wrong_output": 0, "error": 0, "timeout": 1, "skipped": 0}


def test_name_generator_is_repeatable_with_a_seed():
    assert random_name(random.Random(7)) == random_name(random.Random(7))
    first, second = random_name(random.Random(7)).split(" ")
    assert first.isalpha() and second.split("-")[1].isdigit()


def test_token_hash_and_verify():
    token, token_hash = auth.new_token()
    assert token not in token_hash and len(token_hash) == 64
    assert auth.verify_token(token, token_hash)
    assert not auth.verify_token(token + "x", token_hash)
    assert not auth.verify_token("caf\u00e9", token_hash)


def test_requests_from_other_hosts_and_origins_are_refused(client):
    body = {"source": BUILTIN}
    rebound = client.post("/bots", json=body, headers={"Host": "evil.example"})
    assert rebound.status_code == 400 and rebound.headers["X-Request-ID"]
    cross_site = client.post("/bots", json=body, headers={"Origin": "https://evil.example"})
    assert cross_site.status_code == 403
    assert client.post("/bots", json=body, headers={"Origin": "null"}).status_code == 403
    for other_origin in ("http://localhost:3000", "https://localhost", "http://localhost.evil.example", "http://127.0.0.1"):
        assert client.post("/bots", json=body, headers={"Origin": other_origin}).status_code == 403
    assert client.post("/bots", json=body, headers={"Origin": "http://localhost"}).status_code == 201
    assert client.app.state.store.counts() == (1, 0)
