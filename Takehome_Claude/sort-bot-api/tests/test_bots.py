from .conftest import GOOD, READS_FILES


def test_create_and_read_a_bot(client):
    created = client.post("/v1/bots", json={"name": "  mine ", "description": "d", "source": GOOD})
    assert created.status_code == 201
    bot = created.json()
    assert bot["name"] == "mine" and bot["version"] == 1 and bot["source"] == GOOD
    assert created.headers["location"] == f"/v1/bots/{bot['id']}"
    assert client.get(f"/v1/bots/{bot['id']}").json() == bot


def test_list_is_paginated_and_omits_source(client, make_bot):
    for name in ("a", "b", "c"):
        make_bot(name)
    page = client.get("/v1/bots", params={"limit": 2, "offset": 1}).json()
    assert page["total"] == 3 and [bot["name"] for bot in page["items"]] == ["b", "c"]
    assert "source" not in page["items"][0]


def test_duplicate_name_is_a_conflict(client, make_bot):
    make_bot("taken")
    response = client.post("/v1/bots", json={"name": "taken", "source": GOOD})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "BOT_NAME_TAKEN"


def test_source_is_validated_without_running_it(client):
    for source, problem in [
        ("def sort(arr:\n", "not valid Python"),
        ("def other(arr):\n    return arr\n", "must define a top-level function"),
        (READS_FILES, "line 2: `open` is not defined in the bot and is not an allowed builtin"),
        ("import os\n" + GOOD, "line 1: import of `os` is not allowed"),
        ("def sort():\n    return []\n", "must accept the array"),
        ("x = 1\n" * 20000 + GOOD, "larger than"),
    ]:
        response = client.post("/v1/bots", json={"name": "bad", "source": source})
        assert response.status_code == 422
        error = response.json()["error"]
        assert error["code"] == "VALIDATION_ERROR"
        assert error["details"][0]["field"] == "source" and problem in error["details"][0]["problem"]


def test_missing_fields_are_reported_per_field(client):
    error = client.post("/v1/bots", json={}).json()["error"]
    assert {detail["field"] for detail in error["details"]} == {"name", "source"}


def test_patch_bumps_version_only_when_source_changes(client, make_bot):
    bot = make_bot()
    url = f"/v1/bots/{bot['id']}"
    renamed = client.patch(url, json={"name": "renamed"}).json()
    assert renamed["name"] == "renamed" and renamed["version"] == 1
    edited = client.patch(url, json={"source": GOOD + "# faster\n"}).json()
    assert edited["version"] == 2 and edited["name"] == "renamed"
    assert client.patch(url, json={}).status_code == 422
    assert client.patch(url, json={"source": "nope"}).status_code == 422


def test_delete_removes_the_bot_and_its_runs(client, make_bot):
    bot = make_bot()
    run = client.post(f"/v1/bots/{bot['id']}/runs", json={"case_ids": ["small-08"]}).json()
    assert client.delete(f"/v1/bots/{bot['id']}").status_code == 204
    assert client.get(f"/v1/bots/{bot['id']}").status_code == 404
    assert client.get(f"/v1/runs/{run['id']}").status_code == 404


def test_unknown_bot_is_404_with_the_error_envelope(client):
    for response in (
        client.get("/v1/bots/nope"),
        client.patch("/v1/bots/nope", json={"name": "x"}),
        client.delete("/v1/bots/nope"),
        client.post("/v1/bots/nope/runs"),
    ):
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "BOT_NOT_FOUND"


def test_rules_are_published(client):
    rules = client.get("/v1/rules").json()
    assert "heapq" in rules["allowed_imports"] and "os" not in rules["allowed_imports"]
    assert "sorted" in rules["allowed_builtins"] and "open" not in rules["allowed_builtins"]
    assert "append" in rules["allowed_attributes"]


def test_a_bot_can_be_addressed_by_name_as_well_as_id(client, make_bot):
    bot = make_bot("merge-sort")
    assert client.get("/v1/bots/merge-sort").json()["id"] == bot["id"]
    assert client.patch("/v1/bots/merge-sort", json={"description": "by name"}).json()["description"] == "by name"
    run = client.post("/v1/bots/merge-sort/runs", json={"case_ids": ["small-08"]})
    assert run.status_code == 202 and run.json()["bot_id"] == bot["id"]
    assert client.delete("/v1/bots/merge-sort").status_code == 204


def test_an_id_wins_over_a_name_that_looks_like_it(client, make_bot):
    first = make_bot("first")
    make_bot(first["id"])  # a second bot whose *name* is the first bot's id
    assert client.get(f"/v1/bots/{first['id']}").json()["name"] == "first"


def test_bots_can_be_sorted(client, make_bot):
    for name in ("banana", "Apple", "cherry"):
        make_bot(name)
    client.patch("/v1/bots/banana", json={"source": GOOD + "# v2\n"})

    def names(**params):
        return [bot["name"] for bot in client.get("/v1/bots", params=params).json()["items"]]

    assert names() == ["banana", "Apple", "cherry"]  # default: oldest first
    assert names(sort="name") == ["Apple", "banana", "cherry"]  # case-insensitive
    assert names(sort="name", order="desc") == ["cherry", "banana", "Apple"]
    assert names(sort="version", order="desc")[0] == "banana"
    assert names(sort="updated_at", order="desc")[0] == "banana"
    assert client.get("/v1/bots", params={"sort": "source"}).status_code == 422
