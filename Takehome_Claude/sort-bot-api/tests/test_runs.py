from app import repo

from .conftest import DIVIDES_BY_ZERO, DROPS_DUPLICATES, GOOD, NEVER_ENDS


def start(client, bot, **body):
    response = client.post(f"/v1/bots/{bot['id']}/runs", json=body)
    assert response.status_code == 202, response.text
    return client.get(response.headers["location"]).json()


def results(client, run, **params):
    return client.get(f"/v1/runs/{run['id']}/results", params=params).json()


def test_a_correct_bot_passes_every_small_case(client, make_bot):
    run = start(client, make_bot())  # no body: the quick profile
    assert run["status"] == "completed" and run["profile"] == "quick" and run["bot_version"] == 1
    assert run["progress"] == {"done": 19, "total": 19}
    assert run["summary"]["passed"] == 19 and run["summary"]["total_time_ms"] > 0
    first = results(client, run)[0]
    assert first["case_id"] == "small-01" and first["name"] == "sorted_asc" and first["n"] == 1000
    assert first["status"] == "passed" and len(first["times_ms"]) == 3 and first["time_ms"] > 0


def test_a_wrong_answer_is_a_result_with_a_reason(client, make_bot):
    run = start(client, make_bot(source=DROPS_DUPLICATES))
    assert run["status"] == "completed"  # the run finished; the bot was wrong
    assert run["summary"]["wrong_output"] > 0 and run["summary"]["passed"] > 0
    wrong = results(client, run, status="wrong_output")
    by_id = {result["case_id"]: result for result in wrong}
    assert by_id["small-05"]["error"] == "expected 1000 elements, got 10"
    assert by_id["small-05"]["time_ms"] is None
    assert "small-04" not in by_id  # distinct values: dropping duplicates changes nothing


def test_an_endless_bot_times_out(client, make_bot):
    run = start(client, make_bot(source=NEVER_ENDS), case_ids=["small-08"], timeout_ms=100)
    assert run["status"] == "completed" and run["profile"] is None
    assert run["summary"]["timeout"] == 1
    assert results(client, run)[0]["status"] == "timeout"


def test_an_exception_in_the_bot_is_a_crash(client, make_bot):
    run = start(client, make_bot(source=DIVIDES_BY_ZERO), case_ids=["small-08"])
    assert results(client, run)[0]["error"].startswith("ZeroDivisionError")
    assert run["summary"]["crashed"] == 1


def test_run_options_are_validated(client, make_bot):
    url = f"/v1/bots/{make_bot()['id']}/runs"
    assert client.post(url, json={"repeats": 0}).status_code == 422
    assert client.post(url, json={"timeout_ms": 5}).status_code == 422
    assert client.post(url, json={"profile": "huge"}).status_code == 422
    assert client.post(url, json={"profile": "quick", "case_ids": ["small-01"]}).status_code == 422
    unknown = client.post(url, json={"case_ids": ["small-01", "tiny-99"]})
    assert unknown.status_code == 422
    assert unknown.json()["error"] == {"code": "UNKNOWN_CASE", "message": "these case ids do not exist", "details": ["tiny-99"]}


def test_a_bot_with_an_active_run_is_busy(client, make_bot):
    bot = make_bot()
    db = client.app.state.db
    queued = repo.create_run(db, bot, "quick", ["small-08"], 3, 5000)  # queued, never executed
    for response in (
        client.post(f"/v1/bots/{bot['id']}/runs"),
        client.patch(f"/v1/bots/{bot['id']}", json={"name": "x"}),
        client.delete(f"/v1/bots/{bot['id']}"),
    ):
        assert response.status_code == 409 and response.json()["error"]["code"] == "BOT_BUSY"

    cancelled = client.post(f"/v1/runs/{queued['id']}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    again = client.post(f"/v1/runs/{queued['id']}/cancel")
    assert again.status_code == 409 and again.json()["error"]["code"] == "RUN_NOT_ACTIVE"
    assert client.delete(f"/v1/bots/{bot['id']}").status_code == 204


def test_a_cancelled_run_is_skipped_by_the_worker(client, make_bot):
    bot = make_bot()
    db = client.app.state.db
    run = repo.create_run(db, bot, "quick", ["small-08"], 3, 5000)
    client.post(f"/v1/runs/{run['id']}/cancel")
    client.app.state.evaluator.execute(run["id"], bot["source"])
    after = client.get(f"/v1/runs/{run['id']}").json()
    assert after["status"] == "cancelled" and after["progress"]["done"] == 0


def test_runs_interrupted_by_a_restart_are_marked_failed(client, make_bot):
    db = client.app.state.db
    run = repo.create_run(db, make_bot(), "quick", ["small-08"], 3, 5000)
    assert repo.fail_interrupted_runs(db) == 1  # what create_app does on startup
    after = client.get(f"/v1/runs/{run['id']}").json()
    assert after["status"] == "failed" and "restarted" in after["error"]


def test_runs_can_be_listed_and_filtered(client, make_bot):
    a, b = make_bot("a"), make_bot("b")
    start(client, a, case_ids=["small-08"])
    start(client, b, case_ids=["small-08"])
    assert client.get("/v1/runs").json()["total"] == 2
    only_a = client.get("/v1/runs", params={"bot": a["id"], "status": "completed"}).json()
    assert only_a["total"] == 1 and only_a["items"][0]["bot_id"] == a["id"]
    assert client.get("/v1/runs", params={"bot": "b"}).json()["items"][0]["bot_id"] == b["id"]  # by name
    assert client.get("/v1/runs", params={"bot": "nobody"}).status_code == 404
    assert client.get("/v1/runs", params={"status": "nonsense"}).status_code == 422
    assert client.get("/v1/runs/nope").json()["error"]["code"] == "RUN_NOT_FOUND"


def test_leaderboard_ranks_by_passed_then_time_for_the_current_version(client, make_bot):
    good, wrong = make_bot("good"), make_bot("wrong", DROPS_DUPLICATES)
    start(client, wrong)
    start(client, good)
    board = client.get("/v1/leaderboard").json()
    assert [entry["bot_name"] for entry in board] == ["good", "wrong"]
    assert board[0]["rank"] == 1 and board[0]["passed"] == 19 and board[0]["total"] == 19
    assert client.get("/v1/leaderboard", params={"profile": "full"}).json() == []

    # Editing the code takes the bot off the board until the new version is run.
    client.patch(f"/v1/bots/{good['id']}", json={"source": GOOD + "# v2\n"})
    assert [entry["bot_name"] for entry in client.get("/v1/leaderboard").json()] == ["wrong"]
