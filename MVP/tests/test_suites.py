import threading
import time

from conftest import BROKEN, create, evaluate

LINES = ["3,1,2", "10,-4,7,0,7"]


def create_suite(client, name="mine", lines=LINES, filename=None):
    """Create a suite from lines, or from a file in the data folder when filename is given."""
    body = {"name": name, "filename": filename} if filename else {"name": name, "lines": lines}
    response = client.post("/suites", json=body)
    assert response.status_code == 201, response.text
    return response, {"Authorization": f"Bearer {response.json()['edit_token']}"}


def test_create_get_list_delete(client):
    response, headers = create_suite(client)
    suite = response.json()
    assert response.headers["Location"] == "/suites/mine"
    assert (suite["name"], suite["builtin"], suite["cases"], suite["lines"]) == ("mine", False, 2, LINES)
    assert suite["filename"] is None, "the lines were sent, so there is no file"
    assert suite.pop("edit_token"), "the token is in the create response only"
    assert client.get("/suites/mine").json() == suite
    listed = client.get("/suites").json()
    assert [(row["name"], row["builtin"], row["cases"]) for row in listed] == [
        ("small", True, 3),
        ("medium", True, 3),
        ("large", True, 3),
        ("mine", False, 2),
    ]
    assert "lines" not in listed[0]
    assert [row["filename"] for row in listed] == ["inputs_small.txt", "inputs_medium.txt", "inputs_large.txt", None]
    assert client.get("/suites/small").json()["lines"][0] == "3,1,2"
    assert client.delete("/suites/mine", headers=headers).status_code == 204
    assert client.get("/suites/mine").status_code == 404
    assert len(client.get("/suites").json()) == 3
    assert client.app.state.store._suite_token_hashes == {}


def test_a_bot_is_evaluated_against_a_custom_suite(client):
    create_suite(client)
    bot, _ = create(client)
    evaluation = evaluate(client, bot["id"], ["mine"])
    assert evaluation["suites"] == ["mine"]
    assert [(case["suite"], case["line"], case["size"], case["status"]) for case in evaluation["results"]] == [
        ("mine", 1, 3, "ok"),
        ("mine", 2, 5, "ok"),
    ]
    assert evaluation["summary"]["score"] > 0 and set(evaluation["summary"]["by_suite"]) == {"mine"}
    mixed = evaluate(client, bot["id"], ["mine", "small"])
    assert mixed["suites"] == ["small", "mine"], "built-in suites first, whatever order the client sent"
    assert mixed["summary"]["cases"] == 5
    default = client.post(f"/bots/{bot['id']}/evaluations").json()
    assert default["suites"] == ["small", "medium", "large"], "no body still means the built-in suites"


def test_a_wrong_bot_fails_a_custom_suite(client):
    create_suite(client)
    bot, _ = create(client, source=BROKEN)
    evaluation = evaluate(client, bot["id"], ["mine"])
    assert [case["status"] for case in evaluation["results"]] == ["wrong_output"] * 2
    assert evaluation["summary"]["score"] is None


def test_evaluations_can_be_filtered_to_a_custom_suite(client):
    create_suite(client)
    create(client, name="first")
    evaluate(client, 1, ["small"]), evaluate(client, 1, ["mine"]), evaluate(client, 1, ["small", "mine"])
    assert [row["id"] for row in client.get("/evaluations?suites=mine").json()] == [2]
    assert [row["id"] for row in client.get("/evaluations?suites=mine,small").json()] == [3]
    browser = {"Accept": "text/html"}
    page = client.get("/evaluations?suites=mine", headers=browser).text
    assert "<h2>Suites: mine</h2>" in page and "<h2>Suites: small</h2>" not in page
    assert '<a class="current" href="/evaluations?v=1&suites=mine">mine</a>' in page
    assert "<th>mine</th>" in client.get("/evaluations?v=2", headers=browser).text
    assert "suites=mine" in client.get("/evaluations", headers=browser).text, "every page links to the custom suite"


def test_bad_suites_are_refused(make_client):
    client = make_client(max_suite_lines=3, max_suite_values=10)

    def post(name="mine", lines=LINES):
        return client.post("/suites", json={"name": name, "lines": lines})

    for lines in (["3, 1, 2"], ["a,b"], [""], ["1,,2"], ["1,2,"], ["1.5"], [], ["1", "2", "3", "4"], ["1,2,3,4,5,6", "1,2,3,4,5"]):
        assert post(lines=lines).status_code == 422, lines
    error = post(lines=["1,2", "x"]).json()["detail"][0]
    assert error["loc"] == ["body", "lines"] and error["msg"].startswith("line 2 is not integers")
    for name in ("Mine", "a,b", "a b", "", "x" * 41, "<b>"):
        assert post(name=name).status_code == 422, name
    assert client.post("/suites", json={"name": "mine"}).status_code == 422
    assert client.post("/suites", json={"name": "mine", "lines": LINES, "extra": 1}).status_code == 422
    assert client.get("/suites").json()[-1]["name"] == "large", "nothing was stored"


def test_delete_needs_the_suite_edit_token(client):
    _, headers = create_suite(client)
    _, other_headers = create_suite(client, name="other")
    bot, bot_headers = create(client)
    evaluate(client, bot["id"], ["mine"])
    missing = client.delete("/suites/mine")
    assert missing.status_code == 401 and missing.headers["WWW-Authenticate"] == "Bearer"
    for wrong in ({"Authorization": "Bearer not-the-token"}, other_headers, bot_headers):
        assert client.delete("/suites/mine", headers=wrong).status_code == 403
    assert client.get("/suites/mine").status_code == 200 and len(client.get("/evaluations").json()) == 1
    assert "edit_token" not in client.get("/suites/mine").json()
    assert client.delete("/suites/mine", headers=headers).status_code == 204


def test_suite_names_are_unique_and_built_in_suites_are_read_only(client):
    _, headers = create_suite(client)
    assert client.post("/suites", json={"name": "mine", "lines": ["1"]}).status_code == 409
    assert client.post("/suites", json={"name": "small", "lines": ["1"]}).status_code == 409
    assert client.get("/suites/mine").json()["lines"] == LINES, "the first suite is kept"
    assert client.delete("/suites/small").status_code == 403
    assert client.delete("/suites/small", headers=headers).status_code == 403
    assert client.get("/suites/small").status_code == 200
    assert client.delete("/suites/nope", headers=headers).status_code == 404
    assert client.get("/suites/nope").status_code == 404


def test_unknown_suite_is_422_and_names_the_choices(client):
    create_suite(client)
    bot, _ = create(client)
    response = client.post(f"/bots/{bot['id']}/evaluations", json={"suites": ["huge"]})
    assert response.status_code == 422
    assert response.json()["detail"][0] == {
        "type": "value_error",
        "loc": ["body", "suites"],
        "msg": "unknown suite 'huge'; use small, medium, large or mine",
    }
    assert "or mine" in client.get("/evaluations?suites=huge").json()["detail"][0]["msg"]


def test_delete_removes_the_evaluations_that_ran_the_suite(client):
    _, headers = create_suite(client)
    bot, _ = create(client)
    evaluate(client, bot["id"], ["small"]), evaluate(client, bot["id"], ["mine"]), evaluate(client, bot["id"], ["small", "mine"])
    assert client.delete("/suites/mine", headers=headers).status_code == 204
    assert [row["id"] for row in client.get("/evaluations").json()] == [1]
    assert client.get("/evaluations/2").status_code == 404
    assert list(client.app.state.store._evaluation_sources) == [1]
    assert client.post(f"/bots/{bot['id']}/evaluations", json={"suites": ["mine"]}).status_code == 422


def test_suite_deleted_during_a_run_discards_the_result(client):
    _, headers = create_suite(client)
    slow = "import time\n\ndef sort(arr):\n    time.sleep(0.15)\n    return sorted(arr)\n"
    bot, _ = create(client, source=slow)
    evaluator = client.app.state.evaluator
    done = {}
    worker = threading.Thread(
        target=lambda: done.update(response=client.post(f"/bots/{bot['id']}/evaluations", json={"suites": ["mine"]}))
    )
    worker.start()
    while not evaluator.lock.locked() and worker.is_alive():
        time.sleep(0.01)
    assert client.delete("/suites/mine", headers=headers).status_code == 204
    worker.join()
    assert done["response"].status_code == 404
    assert done["response"].json() == {"detail": "A suite was deleted during the run"}
    assert client.app.state.store.counts() == (1, 0)


def test_suite_replaced_during_a_run_discards_the_result(client):
    _, headers = create_suite(client)
    slow = "import time\n\ndef sort(arr):\n    time.sleep(0.15)\n    return sorted(arr)\n"
    bot, _ = create(client, source=slow)
    evaluator = client.app.state.evaluator
    done = {}
    worker = threading.Thread(target=lambda: done.update(evaluation=evaluator.run(bot["id"], ["mine"])))
    worker.start()
    while not evaluator.lock.locked() and worker.is_alive():
        time.sleep(0.01)
    assert client.delete("/suites/mine", headers=headers).status_code == 204
    create_suite(client, lines=["9,8,7,6"])
    worker.join()
    assert done["evaluation"] is None, "the run used the old lines, so it is not stored under the new suite"
    assert client.get("/evaluations").json() == []


def test_a_checked_token_does_not_delete_a_suite_that_took_the_name(client):
    _, headers = create_suite(client)
    store = client.app.state.store
    old_hash = store.suite_token_hash("mine")
    assert client.delete("/suites/mine", headers=headers).status_code == 204
    create_suite(client, lines=["9,8,7,6"])
    assert store.delete_suite("mine", old_hash) is False, "the old owner's check does not open the new suite"
    assert client.delete("/suites/mine", headers=headers).status_code == 403
    assert client.get("/suites/mine").json()["lines"] == ["9,8,7,6"]
    assert store.delete_suite("small", "") is False


def test_a_suite_is_created_from_a_file_in_the_data_folder(client, tmp_path):
    (tmp_path / "inputs_uniq.txt").write_text("4,2,9\n\n  7,7,1,0  \n", encoding="ascii")
    response, headers = create_suite(client, name="uniq", filename="inputs_uniq.txt")
    suite = response.json()
    assert (suite["name"], suite["filename"], suite["builtin"], suite["cases"]) == ("uniq", "inputs_uniq.txt", False, 2)
    assert suite["lines"] == ["4,2,9", "7,7,1,0"], "blank lines and spaces around a line are dropped"
    assert suite.pop("edit_token") and client.get("/suites/uniq").json() == suite
    assert client.get("/suites").json()[-1]["filename"] == "inputs_uniq.txt"
    bot, _ = create(client)
    evaluation = evaluate(client, bot["id"], ["uniq"])
    assert [(case["line"], case["size"], case["status"]) for case in evaluation["results"]] == [(1, 3, "ok"), (2, 4, "ok")]
    assert [row["id"] for row in client.get("/evaluations?suites=uniq").json()] == [1]
    (tmp_path / "inputs_uniq.txt").unlink()
    assert client.get("/suites/uniq").json()["lines"] == ["4,2,9", "7,7,1,0"], "the store keeps the data, not the file"
    assert client.delete("/suites/uniq", headers=headers).status_code == 204


def test_a_built_in_file_can_be_loaded_again_under_another_name(client):
    response, _ = create_suite(client, name="small-again", filename="inputs_small.txt")
    assert response.json()["lines"] == client.get("/suites/small").json()["lines"]


def test_a_suite_takes_lines_or_a_filename_and_not_both(client):
    def problem(body):
        response = client.post("/suites", json={"name": "mine", **body})
        assert response.status_code == 422, body
        error = response.json()["detail"][0]
        return error["loc"], error["msg"]

    assert problem({"lines": LINES, "filename": "inputs_small.txt"}) == (["body", "filename"], "send lines or filename, not both")
    assert problem({}) == (["body", "lines"], "send lines or filename")
    assert problem({"lines": None, "filename": None}) == (["body", "lines"], "send lines or filename")
    assert client.get("/suites/mine").status_code == 404


def test_a_filename_only_opens_a_text_file_in_the_data_folder(client, tmp_path):
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("1,2,3\n", encoding="ascii")
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder" / "inside.txt").write_text("1,2,3\n", encoding="ascii")
    (tmp_path / "link.txt").symlink_to(outside)
    (tmp_path / "words.txt").write_text("not,numbers\n", encoding="ascii")
    (tmp_path / "binary.txt").write_bytes(b"1,2,\xff\n")
    (tmp_path / "empty.txt").write_text("\n\n", encoding="ascii")

    def post(filename):
        return client.post("/suites", json={"name": "mine", "filename": filename})

    names = ("../outside.txt", "..\\outside.txt", str(outside), "folder/inside.txt", "/etc/hosts", ".hidden.txt", "..txt")
    for filename in names + ("inputs_small", "notes.md", "", "x" * 80 + ".txt", "a b.txt"):
        response = post(filename)
        assert response.status_code == 422, filename
        assert response.json()["detail"][0]["type"] in ("string_pattern_mismatch", "string_too_long"), filename
    missing = post("inputs_nope.txt").json()["detail"][0]
    assert missing == {"type": "value_error", "loc": ["body", "filename"], "msg": "no file named 'inputs_nope.txt' in the data folder"}
    assert post("link.txt").json()["detail"][0]["msg"] == "no file named 'link.txt' in the data folder"
    assert post("folder").status_code == 422
    assert post("words.txt").json()["detail"][0]["msg"].startswith("line 1 is not integers")
    assert post("binary.txt").json()["detail"][0]["msg"].startswith("line 1 is not integers")
    assert post("empty.txt").json()["detail"][0]["msg"] == "a suite needs at least one line"
    assert str(tmp_path) not in post("inputs_nope.txt").text, "the answer does not show the server's folder"
    assert client.get("/suites/mine").status_code == 404
