import logging
import threading
import time

from app.harness import LIMITS
from conftest import BROKEN, BUILTIN, create, evaluate


def statuses(evaluation):
    return [case["status"] for case in evaluation["results"]]


def test_builtin_passes_every_case_with_a_score(client):
    bot, _ = create(client)
    evaluation = client.post(f"/bots/{bot['id']}/evaluations").json()
    summary = evaluation["summary"]
    assert evaluation["suites"] == ["small", "medium", "large"] and evaluation["bot_version"] == 1
    assert statuses(evaluation) == ["ok"] * 9
    assert (summary["cases"], summary["passed"], summary["by_status"]["ok"]) == (9, 9, 9)
    assert summary["score"] > 0 and summary["total_time_ms"] > 0
    assert set(summary["by_suite"]) == {"small", "medium", "large"}
    first = evaluation["results"][0]
    assert (first["suite"], first["line"], first["size"]) == ("small", 1, 3)
    assert first["ratio"] > 0 and first["wall_ms"] >= first["time_ms"] and first["detail"] == ""
    assert client.get(f"/evaluations/{evaluation['id']}").json() == evaluation
    assert client.get(f"/bots/{bot['id']}/evaluations").json() == [evaluation]


def test_wrong_answer_never_gets_a_time_or_score(client):
    bot, _ = create(client, source=BROKEN)
    evaluation = evaluate(client, bot["id"], ["small", "medium"])
    assert statuses(evaluation) == ["wrong_output"] * 6
    assert evaluation["results"][0]["detail"] == "expected 3 elements, got 2"
    assert all(case["ratio"] is None for case in evaluation["results"])
    summary = evaluation["summary"]
    assert summary["score"] is None and summary["total_time_ms"] is None
    assert summary["by_suite"]["small"] == {"cases": 3, "passed": 0, "time_ms": None, "score": None}


def test_wrong_order_and_wrong_type_are_explained(client):
    unsorted_bot, _ = create(client, source="def sort(arr):\n    return list(arr)\n")
    assert "first difference at index 0" in evaluate(client, unsorted_bot["id"])["results"][0]["detail"]
    in_place, _ = create(client, source="def sort(arr):\n    arr.sort()\n")
    assert evaluate(client, in_place["id"])["results"][0]["detail"] == "sort() returned None; return the sorted list"
    as_tuple, _ = create(client, source="def sort(arr):\n    return tuple(sorted(arr))\n")
    assert evaluate(client, as_tuple["id"])["results"][0]["detail"] == "sort() returned tuple; return a list"


def test_crash_is_an_error_with_stderr_in_detail(client):
    bot, _ = create(client, source="def sort(arr):\n    raise RuntimeError('boom')\n")
    evaluation = evaluate(client, bot["id"])
    assert statuses(evaluation) == ["error"] * 3
    assert "RuntimeError: boom" in evaluation["results"][0]["detail"]
    assert evaluation["results"][0]["time_ms"] is None


def test_missing_sort_function_is_an_error(client):
    bot, _ = create(client, source="x = 1\n")
    assert "must define a function sort(arr)" in evaluate(client, bot["id"])["results"][0]["detail"]


def test_print_in_a_bot_does_not_break_the_result(client):
    bot, _ = create(client, source="def sort(arr):\n    print('debug', arr)\n    return sorted(arr)\n")
    assert statuses(evaluate(client, bot["id"])) == ["ok"] * 3


def test_infinite_loop_is_a_timeout(client):
    bot, _ = create(client, source="def sort(arr):\n    while True:\n        pass\n")
    evaluation = evaluate(client, bot["id"])
    assert statuses(evaluation) == ["timeout"] * 3
    assert evaluation["summary"]["by_status"]["timeout"] == 3


def test_spent_budget_marks_the_rest_skipped(make_client):
    client = make_client(budget_s=0.3)
    bot, _ = create(client, source="import time\n\ndef sort(arr):\n    time.sleep(0.2)\n    return sorted(arr)\n")
    evaluation = client.post(f"/bots/{bot['id']}/evaluations").json()
    assert statuses(evaluation)[:2] == ["ok", "ok"]
    assert set(statuses(evaluation)[2:]) == {"skipped"}
    assert evaluation["summary"]["score"] is None
    assert evaluation["summary"]["by_suite"]["large"]["passed"] == 0


def test_stderr_flood_gives_a_bounded_detail(client):
    source = "import sys\n\ndef sort(arr):\n    sys.stderr.write('x' * 2_000_000)\n    raise SystemExit(3)\n"
    bot, _ = create(client, source=source)
    case = evaluate(client, bot["id"])["results"][0]
    assert case["status"] == "error" and 0 < len(case["detail"]) <= 500


def test_busy_evaluator_returns_503(client):
    bot, _ = create(client)
    evaluator = client.app.state.evaluator
    with evaluator.lock:
        assert client.get("/health").json()["evaluator_busy"] is True
        response = client.post(f"/bots/{bot['id']}/evaluations")
    assert response.status_code == 503 and response.headers["Retry-After"] == "5"
    assert client.get("/health").json()["evaluator_busy"] is False
    assert client.post(f"/bots/{bot['id']}/evaluations", json={"suites": ["small"]}).status_code == 201


def test_put_during_a_run_leaves_the_evaluation_on_the_old_version(client):
    slow = "import time\n\ndef sort(arr):\n    time.sleep(0.15)\n    return sorted(arr)\n"
    bot, headers = create(client, source=slow)
    evaluator = client.app.state.evaluator
    done = {}
    worker = threading.Thread(target=lambda: done.update(evaluation=evaluator.run(bot["id"], ["small"])))
    worker.start()
    while not evaluator.lock.locked() and worker.is_alive():
        time.sleep(0.01)
    updated = client.put(f"/bots/{bot['id']}", json={"source": BROKEN}, headers=headers)
    worker.join()
    assert updated.json()["version"] == 2
    assert done["evaluation"].bot_version == 1
    assert done["evaluation"].summary.passed == 3


def test_bot_deleted_during_a_run_discards_the_result(client):
    slow = "import time\n\ndef sort(arr):\n    time.sleep(0.15)\n    return sorted(arr)\n"
    bot, headers = create(client, source=slow)
    evaluator = client.app.state.evaluator
    done = {}
    worker = threading.Thread(target=lambda: done.update(evaluation=evaluator.run(bot["id"], ["small"])))
    worker.start()
    while not evaluator.lock.locked() and worker.is_alive():
        time.sleep(0.01)
    assert client.delete(f"/bots/{bot['id']}", headers=headers).status_code == 204
    worker.join()
    assert done["evaluation"] is None
    assert client.app.state.store.counts() == (0, 0)


def test_evaluation_is_logged_without_source_or_token(client, caplog):
    secret_marker = "SECRET_MARKER_IN_SOURCE"
    with caplog.at_level(logging.INFO, logger="sortbot"):
        bot, _ = create(client, source=f"# {secret_marker}\n" + BROKEN)
        response = client.post(f"/bots/{bot['id']}/evaluations", json={"suites": ["small"]})
    request_id = response.headers["X-Request-ID"]
    end = next(line for line in caplog.messages if line.startswith("evaluation_end"))
    assert f"bot_id={bot['id']}" in end and "wrong_output=3" in end and f"request_id={request_id}" in end
    assert any(line.startswith("case_failed") for line in caplog.messages)
    assert secret_marker not in caplog.text and bot["edit_token"] not in caplog.text


def test_bot_cannot_start_another_process(client):
    source = "import os\n\ndef sort(arr):\n    if os.fork() == 0:\n        os._exit(0)\n    return sorted(arr)\n"
    bot, _ = create(client, source=source)
    case = evaluate(client, bot["id"])["results"][0]
    assert case["status"] == "error" and "Error" in case["detail"]


def test_a_forged_harness_header_cannot_flood_the_log_or_the_result(client, caplog):
    # The bot shares a process with the harness and can write its own header to the result file (fd 3).
    names = ",".join(f"FAKE{i}" for i in range(500))
    forge_limits = (
        "import os\n\ndef sort(arr):\n"
        f"    os.write(3, b'1 list \\x1b[2J{names}\\n' + ','.join(map(str, sorted(arr))).encode())\n"
        "    os._exit(0)\n"
    )
    with caplog.at_level(logging.WARNING, logger="sortbot"):
        bot, _ = create(client, source=forge_limits)
        case = evaluate(client, bot["id"])["results"][0]
    assert case["status"] == "ok" and case["time_ms"] == 0.000001  # the forged header was read
    assert not any("FAKE" in line or "\x1b" in line for line in caplog.messages)
    assert client.app.state.evaluator._warned_limits <= set(LIMITS)

    forge_kind = "import os\n\ndef sort(arr):\n    os.write(3, b'1 ' + b'A' * 100_000 + b' -\\n')\n    os._exit(0)\n"
    bot, _ = create(client, source=forge_kind)
    detail = evaluate(client, bot["id"])["results"][0]["detail"]
    assert detail == "sort() returned " + "A" * 40 + "; return a list"


def test_all_evaluations_are_listed_without_case_results(client):
    create(client, name="first")
    create(client, source=BROKEN, name="second")
    evaluate(client, 1), evaluate(client, 2), evaluate(client, 1, suites=("small", "medium"))
    rows = client.get("/evaluations").json()
    assert [(row["id"], row["bot_id"], row["bot_name"]) for row in rows] == [(1, 1, "first"), (2, 2, "second"), (3, 1, "first")]
    assert "results" not in rows[0] and rows[0]["summary"]["score"] > 0 and rows[1]["summary"]["score"] is None
    assert [row["source"] for row in rows] == [BUILTIN, BROKEN, BUILTIN]


def test_a_row_keeps_the_source_its_evaluation_ran(client):
    _, headers = create(client)
    evaluate(client, 1)
    changed = BUILTIN + "\n# <second> version\n"
    client.put("/bots/1", json={"source": changed}, headers=headers)
    evaluate(client, 1)
    rows = client.get("/evaluations").json()
    assert [(row["bot_version"], row["source"]) for row in rows] == [(1, BUILTIN), (2, changed)]
    page = client.get("/evaluations", headers={"Accept": "text/html"}).text
    assert page.count('<pre class="source">') == 2 and "# &lt;second&gt; version" in page and "<second>" not in page
    client.delete("/bots/1", headers=headers)
    assert client.app.state.store._evaluation_sources == {}


def test_all_evaluations_can_be_filtered_by_suites_and_bot(client):
    create(client), create(client)
    evaluate(client, 1), evaluate(client, 2), evaluate(client, 1, suites=("small", "medium"))

    def ids(query):
        return [row["id"] for row in client.get(f"/evaluations?{query}").json()]

    assert ids("suites=small") == [1, 2]
    assert ids("suites=medium,small") == [3], "the order in the query does not matter"
    assert ids("suites=large") == []
    assert ids("bot_id=1") == [1, 3]
    assert ids("bot_id=1&suites=small") == [1]
    assert ids("bot_id=99") == []
    assert client.get("/evaluations?suites=huge").status_code == 422
    assert client.get("/evaluations?v=3").status_code == 422


def test_a_browser_gets_a_comparison_page(client):
    create(client, name="<b>bold</b>")
    create(client, source=BROKEN, name="broken")
    evaluate(client, 1), evaluate(client, 2)
    browser = {"Accept": "text/html,application/xhtml+xml"}
    ranking = client.get("/evaluations", headers=browser)
    assert ranking.status_code == 200 and ranking.headers["content-type"].startswith("text/html")
    assert "Evaluations: ranking" in ranking.text and "3 wrong_output" in ranking.text
    assert "&lt;b&gt;bold&lt;/b&gt;" in ranking.text and "<b>bold</b>" not in ranking.text
    assert ranking.text.index("bold") < ranking.text.index("broken (bot 2)"), "the scored bot is ranked first"
    by_suite = client.get("/evaluations?v=2", headers=browser)
    assert "Evaluations: bot by suite" in by_suite.text and "not all cases passed" in by_suite.text
    assert "not run" in by_suite.text
    assert client.get("/evaluations?v=2").headers["content-type"] == "application/json"
