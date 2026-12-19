def test_crud_lifecycle(client, make_bot):
    bot = make_bot(author="ada", description="first")
    assert bot["revision"] == 1 and bot["id"].startswith("bot_")

    assert client.get(f"/bots/{bot['id']}").json()["source"].startswith("def sort")
    assert any(b["id"] == bot["id"] for b in client.get("/bots?author=ada").json())

    renamed = client.patch(f"/bots/{bot['id']}", json={"description": "second"}).json()
    assert renamed["description"] == "second" and renamed["revision"] == 1  # metadata only

    edited = client.patch(f"/bots/{bot['id']}", json={"source": "def sort(arr):\n    arr.sort()\n"}).json()
    assert edited["revision"] == 2 and edited["source_sha256"] != bot["source_sha256"]

    assert client.delete(f"/bots/{bot['id']}").status_code == 204
    assert client.get(f"/bots/{bot['id']}").status_code == 404


def test_create_from_reference_algorithm(client):
    names = [a["name"] for a in client.get("/algorithms").json()]
    assert "merge_sort" in names
    response = client.post("/bots", json={"name": "ref-merge", "algorithm": "merge_sort"})
    assert response.status_code == 201 and response.json()["algorithm"] == "merge_sort"
    assert response.headers["location"] == f"/bots/{response.json()['id']}"


def test_validation_errors_are_problem_json(client, make_bot):
    cases = [
        ({"name": "x"}, "exactly one"),  # neither source nor algorithm
        ({"name": "x", "source": "def sort(a) return a"}, "syntax error on line 1"),
        ({"name": "x", "source": "def other(a):\n    return a\n"}, "top-level function"),
        ({"name": "x", "source": "def sort():\n    return []\n"}, "first argument"),
        ({"name": "x", "source": "#" * 5000 + "\ndef sort(a): return a"}, "larger than"),
        ({"name": "x", "algorithm": "bogosort"}, "expected one of"),
        ({"name": "", "source": "def sort(a): return a"}, "at least 1 character"),
        ({"name": "x", "source": "def sort(a): return a", "sauce": 1}, "Extra inputs"),
    ]
    for body, needle in cases:
        response = client.post("/bots", json=body)
        assert response.status_code == 422, body
        assert response.headers["content-type"].startswith("application/problem+json")
        assert needle in str(response.json()), (needle, response.json())

    bot = make_bot()
    duplicate = client.post("/bots", json={"name": bot["name"], "source": bot["source"]})
    assert duplicate.status_code == 409
    assert client.get("/bots/bot_missing").status_code == 404
    assert client.patch(f"/bots/{bot['id']}", json={"name": None}).status_code == 422
