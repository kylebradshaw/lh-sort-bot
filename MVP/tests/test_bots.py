from conftest import BUILTIN, create, evaluate


def test_create_get_list(client):
    bot, _ = create(client, name="Mine")
    assert (bot["id"], bot["name"], bot["version"], bot["source"]) == (1, "Mine", 1, BUILTIN)
    assert client.get("/bots/1").json()["name"] == "Mine"
    assert [b["id"] for b in client.get("/bots").json()] == [1]


def test_create_responses_give_the_new_resource_location(client):
    assert client.post("/bots", json={"source": BUILTIN}).headers["Location"] == "/bots/1"
    response = client.post("/bots/1/evaluations", json={"suites": ["small"]})
    assert response.headers["Location"] == f"/evaluations/{response.json()['id']}"
    assert client.get(response.headers["Location"]).json() == response.json()


def test_lists_are_oldest_first(client):
    for _ in range(3):
        create(client)
    assert [b["id"] for b in client.get("/bots").json()] == [1, 2, 3]
    first, second = evaluate(client, 1), evaluate(client, 1)
    assert [e["id"] for e in client.get("/bots/1/evaluations").json()] == [first["id"], second["id"]]


def test_random_name_when_none_given(client):
    bot, _ = create(client)
    first, second = bot["name"].split(" ")
    assert first and "-" in second


def test_put_raises_version_on_source_change_only(client):
    bot, headers = create(client, name="Mine")
    renamed = client.put("/bots/1", json={"name": "Renamed", "source": BUILTIN}, headers=headers).json()
    assert (renamed["name"], renamed["version"]) == ("Renamed", 1)
    changed = client.put("/bots/1", json={"source": BUILTIN + "\n# v2\n"}, headers=headers).json()
    assert (changed["name"], changed["version"]) == ("Renamed", 2)


def test_delete_cascades_to_evaluations(client):
    bot, headers = create(client)
    evaluation = evaluate(client, bot["id"])
    assert client.delete("/bots/1", headers=headers).status_code == 204
    assert client.get("/bots/1").status_code == 404
    assert client.get(f"/evaluations/{evaluation['id']}").status_code == 404


def test_put_and_delete_need_the_edit_token(client):
    create(client)
    body = {"source": BUILTIN}
    missing = client.put("/bots/1", json=body)
    assert missing.status_code == 401 and missing.headers["WWW-Authenticate"] == "Bearer"
    assert client.put("/bots/1", json=body, headers={"Authorization": "Basic abc"}).status_code == 401
    wrong = {"Authorization": "Bearer not-the-token"}
    assert client.put("/bots/1", json=body, headers=wrong).status_code == 403
    assert client.delete("/bots/1", headers=wrong).status_code == 403
    assert client.get("/bots/1").status_code == 200


def test_one_bots_token_does_not_open_another(client):
    create(client)
    _, second_headers = create(client)
    assert client.delete("/bots/1", headers=second_headers).status_code == 403


def test_edit_token_is_only_in_the_create_response(client):
    bot, _ = create(client)
    assert bot["edit_token"]
    for payload in (client.get("/bots/1").json(), client.get("/bots").json()[0]):
        assert "edit_token" not in payload and "token_hash" not in payload
        assert bot["edit_token"] not in str(payload)


def test_missing_resources_are_404(client):
    headers = {"Authorization": "Bearer x"}
    assert client.get("/bots/9").status_code == 404
    assert client.put("/bots/9", json={"source": BUILTIN}, headers=headers).status_code == 404
    assert client.delete("/bots/9", headers=headers).status_code == 404
    assert client.post("/bots/9/evaluations").status_code == 404
    assert client.get("/bots/9/evaluations").status_code == 404
    assert client.get("/evaluations/9").status_code == 404


def test_bad_input_is_422(client):
    create(client)
    assert client.post("/bots", json={"source": BUILTIN, "langauge": "python"}).status_code == 422
    assert client.post("/bots/1/evaluations", json={"suite": ["small"]}).status_code == 422
    assert client.post("/bots", json={"source": ""}).status_code == 422
    assert client.post("/bots", json={}).status_code == 422
    assert client.get("/bots/abc").status_code == 422
    assert client.post("/bots/1/evaluations", json={"suites": ["huge"]}).status_code == 422
    assert client.post("/bots/1/evaluations", json={"suites": []}).status_code == 422

    syntax = client.post("/bots", json={"source": "def sort(arr):\n    return sorted(arr\n"})
    assert syntax.status_code == 422
    error = syntax.json()["detail"][0]
    assert error["loc"] == ["body", "source"] and "line" in error["msg"]


def test_source_must_be_clean_utf8_within_the_byte_limit(make_client):
    client = make_client(max_source_bytes=60)
    ok = "def sort(a):\n    return sorted(a)\n"
    assert client.post("/bots", json={"source": ok}).status_code == 201
    # 20 characters, 60 bytes: over the limit only when counted in bytes with the code around it
    over = ok + "# " + "\u20ac" * 20 + "\n"
    assert len(over) < 60 < len(over.encode("utf-8"))
    assert client.post("/bots", json={"source": over}).status_code == 422
    assert client.post("/bots", json={"source": "x = 1\x00"}).status_code == 422
    surrogate = client.post("/bots", content=b'{"source": "x = \'\\ud800\'"}', headers={"Content-Type": "application/json"})
    assert surrogate.status_code == 422


def test_non_ascii_source_round_trips_and_runs(client):
    source = '# tri rapide: caf\u00e9, \u6392\u5e8f, \U0001f680\nLABEL = "na\u00efve \u2192 sorted"\n\ndef sort(arr):\n    return sorted(arr)\n'
    bot, _ = create(client, source=source)
    stored = client.get(f"/bots/{bot['id']}").json()["source"]
    assert stored.encode("utf-8") == source.encode("utf-8")
    assert evaluate(client, bot["id"])["summary"]["passed"] == 3


def test_every_seed_bot_is_an_example_file_the_api_accepts(client):
    from app.seed import EXAMPLES_DIR, SEED_BOTS

    assert sorted(SEED_BOTS) == sorted(path.stem for path in EXAMPLES_DIR.glob("*.py"))
    for name in SEED_BOTS:
        create(client, source=(EXAMPLES_DIR / f"{name}.py").read_text(encoding="utf-8"), name=name)
    assert [bot["name"] for bot in client.get("/bots").json()] == list(SEED_BOTS)


def test_fillup_runs_every_suite():
    from app.config import SUITE_NAMES
    from app.fillup import SUITES

    assert SUITES == list(SUITE_NAMES)
