import time

LOOP = "def sort(arr):\n    while True:\n        pass\n"


def by_status(run):
    out = {}
    for result in run["results"]:
        out.setdefault(result["status"], []).append(result)
    return out


def test_correct_bot_passes_everything(make_bot, evaluate):
    run = evaluate(make_bot()["id"], suites=["small", "medium"])
    assert run["status"] == "completed"
    assert run["summary"] == {"total": 12, "done": 12, "passed": 12, "failed": 0, "total_best_ns": run["summary"]["total_best_ns"]}
    first = run["results"][0]
    assert first["best_ns"] > 0 and first["median_ns"] >= first["best_ns"] and first["repetitions"] >= 1


def test_in_place_bot_may_return_none(make_bot, evaluate):
    run = evaluate(make_bot("def sort(arr):\n    arr.sort()\n")["id"])
    assert run["summary"]["passed"] == 6


def test_cheater_is_caught_by_verification(make_bot, evaluate):
    run = evaluate(make_bot("def sort(arr):\n    return arr\n")["id"])
    statuses = {r["case_id"]: r for r in run["results"]}
    assert statuses["small-00"]["status"] == "passed"  # already sorted: returning it is correct
    assert statuses["small-01"]["status"] == "wrong_output"
    assert "not sorted" in statuses["small-01"]["detail"]


def test_lossy_bot_gets_a_specific_explanation(make_bot, evaluate):
    run = evaluate(make_bot("def sort(arr):\n    return sorted(set(arr))\n")["id"], case_ids=["small-03"])
    assert run["results"][0]["status"] == "wrong_output"
    assert "expected 40 elements" in run["results"][0]["detail"]


def test_failure_modes(make_bot, evaluate):
    expectations = {
        "def sort(arr):\n    raise ValueError('boom')\n": ("error", "ValueError: boom"),
        "def sort(arr):\n    return 'nope'\n": ("error", "must return a list"),
        "def sort(arr):\n    return [0.5] * len(arr)\n": ("error", "non-integer"),
        "import os\ndef sort(arr):\n    os._exit(7)\n": ("crashed", "exit code 7"),
        "def sort(arr):\n    return sort(arr)\n": ("error", "RecursionError"),
        "def sort(arr):\n    return [0] * (10 ** 10)\n": ("error", "MemoryError"),
    }
    for source, (status, needle) in expectations.items():
        result = evaluate(make_bot(source)["id"], case_ids=["small-02"])["results"][0]
        assert result["status"] == status, (source, result)
        assert needle in result["detail"], (needle, result)
        assert result["best_ns"] is None


def test_timeout(make_bot, evaluate):
    run = evaluate(make_bot(LOOP)["id"], case_ids=["small-00"], timeout_s=0.5)
    assert run["status"] == "completed"
    assert run["results"][0]["status"] == "timeout"


def test_runs_pin_the_revision_they_ran(client, make_bot, evaluate):
    bot = make_bot()
    first = evaluate(bot["id"], case_ids=["small-00"])
    client.patch(f"/bots/{bot['id']}", json={"source": "def sort(arr):\n    return arr\n"})
    second = evaluate(bot["id"], case_ids=["small-01"])
    assert (first["bot_revision"], second["bot_revision"]) == (1, 2)
    # The leaderboard only counts the current revision's results.
    entry = next(e for e in client.get("/leaderboard").json()["entries"] if e["bot_id"] == bot["id"])
    assert set(entry["cells"]) == {"small-01"}


def test_request_validation(client, make_bot):
    bot = make_bot()
    bad = [
        {"bot_id": "bot_missing"},
        {"bot_id": bot["id"], "case_ids": ["nope-99"]},
        {"bot_id": bot["id"], "suites": ["small"], "case_ids": ["small-00"]},
        {"bot_id": bot["id"], "suites": ["gigantic"]},
        {"bot_id": bot["id"], "timeout_s": 0},
    ]
    for body in bad:
        assert client.post("/runs", json=body).status_code == 422, body
    assert client.get("/runs/run_missing").status_code == 404


def test_cancel_and_delete(client, make_bot):
    blocker = client.post("/runs", json={"bot_id": make_bot(LOOP)["id"], "case_ids": ["small-00", "small-01"], "timeout_s": 1}).json()
    queued = client.post("/runs", json={"bot_id": make_bot()["id"]}).json()
    assert queued["status"] == "queued"
    assert client.delete(f"/runs/{queued['id']}").status_code == 409  # still active

    assert client.post(f"/runs/{queued['id']}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/runs/{queued['id']}/cancel").status_code == 409  # already finished
    assert client.delete(f"/bots/{blocker['bot_id']}").status_code == 409  # has an active run

    client.post(f"/runs/{blocker['id']}/cancel")
    deadline = time.time() + 10
    while client.get(f"/runs/{blocker['id']}").json()["status"] in ("queued", "running"):
        assert time.time() < deadline
        time.sleep(0.1)
    final = client.get(f"/runs/{blocker['id']}").json()
    assert final["status"] == "cancelled" and final["summary"]["done"] < 2

    assert client.delete(f"/runs/{queued['id']}").status_code == 204
    assert client.get(f"/runs/{queued['id']}").status_code == 404
    assert any(r["id"] == blocker["id"] for r in client.get(f"/runs?bot_id={blocker['bot_id']}&status=cancelled").json())
