"""Sort now: pick a bot and a case, get the answer in the response."""

import threading

from .conftest import DIVIDES_BY_ZERO, DROPS_DUPLICATES, NEVER_ENDS


def test_sorts_a_case_and_answers_in_the_same_response(client, make_bot):
    bot = make_bot("good")
    response = client.post("/v1/bots/good/sort", params={"case": "small-04"})
    assert response.status_code == 200, response.text
    result = response.json()

    assert (result["bot_id"], result["bot_name"], result["bot_version"]) == (bot["id"], "good", 1)
    assert (result["case_id"], result["name"], result["family"], result["n"]) == ("small-04", "random", "random", 1000)
    assert result["status"] == "passed" and result["error"] is None
    assert result["time_ms"] > 0 and len(result["times_ms"]) == 3

    given = client.get("/v1/cases/small-04", params={"include_values": True}).json()["values"]
    assert result["input_preview"] == given[:20]
    assert result["output_preview"] == sorted(given)[:20]
    assert result["output"] is None  # only on request


def test_the_whole_output_is_returned_on_request(client, make_bot):
    make_bot("good")
    result = client.post("/v1/bots/good/sort", params={"case": "small-08", "include_output": True, "repeats": 1}).json()
    given = client.get("/v1/cases/small-08", params={"include_values": True}).json()["values"]
    assert result["output"] == sorted(given) and len(result["times_ms"]) == 1


def test_the_bot_can_be_given_by_id(client, make_bot):
    bot = make_bot("good")
    assert client.post(f"/v1/bots/{bot['id']}/sort", params={"case": "small-08"}).json()["status"] == "passed"


def test_nothing_is_stored_so_the_leaderboard_is_unaffected(client, make_bot):
    make_bot("good")
    client.post("/v1/bots/good/sort", params={"case": "small-08"})
    assert client.get("/v1/runs").json()["total"] == 0
    assert client.get("/v1/leaderboard").json() == []


def test_a_wrong_bot_is_a_result_and_shows_what_it_returned(client, make_bot):
    make_bot("lossy", DROPS_DUPLICATES)
    response = client.post("/v1/bots/lossy/sort", params={"case": "small-06"})  # 5 distinct values
    result = response.json()
    assert response.status_code == 200
    assert result["status"] == "wrong_output" and result["time_ms"] is None
    assert "expected 1000 elements, got 5" in result["error"]
    assert len(result["output_preview"]) == 5


def test_a_crash_and_a_timeout_are_results_with_no_output(client, make_bot):
    make_bot("crash", DIVIDES_BY_ZERO)
    crashed = client.post("/v1/bots/crash/sort", params={"case": "small-08"}).json()
    assert crashed["status"] == "crashed" and crashed["error"].startswith("ZeroDivisionError")
    assert crashed["output_preview"] is None

    make_bot("forever", NEVER_ENDS)
    slow = client.post("/v1/bots/forever/sort", params={"case": "small-08", "timeout_ms": 300}).json()
    assert slow["status"] == "timeout" and slow["output_preview"] is None


def test_bad_requests(client, make_bot):
    make_bot("good")
    missing_bot = client.post("/v1/bots/nope/sort", params={"case": "small-08"})
    assert missing_bot.status_code == 404 and missing_bot.json()["error"]["code"] == "BOT_NOT_FOUND"

    unknown_case = client.post("/v1/bots/good/sort", params={"case": "tiny-01"})
    assert unknown_case.status_code == 422 and unknown_case.json()["error"]["code"] == "UNKNOWN_CASE"
    assert unknown_case.json()["error"]["details"] == ["tiny-01"]

    no_case = client.post("/v1/bots/good/sort")
    assert no_case.status_code == 422 and no_case.json()["error"]["details"][0]["field"] == "case"

    too_patient = client.post("/v1/bots/good/sort", params={"case": "small-08", "timeout_ms": 60000})
    assert too_patient.status_code == 422 and too_patient.json()["error"]["code"] == "VALIDATION_ERROR"


def test_it_waits_while_another_bot_is_being_timed(client, make_bot):
    """A sort-now request must never run beside a benchmark's process, only between two of them."""
    make_bot("good")
    evaluator = client.app.state.evaluator
    answers = []
    request = threading.Thread(target=lambda: answers.append(client.post("/v1/bots/good/sort", params={"case": "small-08"})))

    with evaluator._one_process:  # as if a run were in the middle of a case
        request.start()
        request.join(timeout=1.0)
        assert request.is_alive() and not answers
    request.join(timeout=20)
    assert answers and answers[0].json()["status"] == "passed"
