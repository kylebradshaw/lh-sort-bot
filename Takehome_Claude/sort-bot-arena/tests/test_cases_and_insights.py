import struct


def test_catalog(client):
    cases = client.get("/cases").json()
    assert len(cases) == 18 and {c["suite"] for c in cases} == {"small", "medium", "large"}
    sorted_case = client.get("/cases/small-00").json()
    assert sorted_case["vitals"]["health"] == 100 and sorted_case["diagnosis"][0]["code"] == "healthy"
    assert [c["id"] for c in client.get("/cases?suite=small&diagnosis=inverted").json()] == ["small-01"]
    assert client.get("/cases/small-99").status_code == 404


def test_values_paging_and_binary(client):
    page = client.get("/cases/small-00/values?offset=10&limit=5").json()
    assert page["values"] == [10, 11, 12, 13, 14] and page["total"] == 40
    raw = client.get("/cases/small-00/values", headers={"Accept": "application/octet-stream"}).content
    assert struct.unpack("<40q", raw) == tuple(range(40))
    assert client.get("/cases/small-00/values?limit=0").status_code == 422


def test_upload_derive_and_delete(client, make_bot, evaluate):
    uploaded = client.post("/cases", json={"name": "mine", "values": [3, 1, 2, -5, 2**40]})
    assert uploaded.status_code == 201 and uploaded.json()["suite"] == "custom" and uploaded.json()["n"] == 5

    # Dirty input is rejected with the position of the offending element.
    for values in ([1, "2"], [1.5], [True], [2**63], "1,2,3"):
        assert client.post("/cases", json={"name": "bad", "values": values}).status_code == 422, values
    assert client.post("/cases", json={"name": "big", "values": [0] * 5001}).status_code == 413

    recipe = {"from": "small-00", "steps": [{"op": "reverse"}]}
    preview = client.post("/cases/preview", json={"derive": recipe}).json()
    assert preview["diagnosis"][0]["code"] == "inverted" and "id" not in preview

    derived = client.post("/cases", json={"name": "flipped", "derive": recipe}).json()
    assert derived["derived_from"] == "small-00" and derived["vitals"]["health"] == 0

    for bad in ({"from": "nope", "steps": []}, {"from": "small-00", "steps": [{"op": "explode"}]},
                {"from": "small-00", "steps": [{"op": "rotate", "by": -1}]}, {"from": "small-00", "steps": [{"op": "sort", "x": 1}]}):
        assert client.post("/cases", json={"name": "bad", "derive": bad}).status_code == 422, bad

    # Custom cases are runnable, including the empty array.
    empty = client.post("/cases", json={"name": "empty", "values": []}).json()
    run = evaluate(make_bot()["id"], case_ids=[derived["id"], empty["id"], uploaded.json()["id"]])
    assert run["summary"]["passed"] == 3

    assert client.delete("/cases/small-00").status_code == 403
    assert client.delete(f"/cases/{derived['id']}").status_code == 204
    assert client.get(f"/cases/{derived['id']}").status_code == 404


def test_leaderboard_ranks_correctness_before_speed(client, make_bot, evaluate):
    good = make_bot()
    cheat = make_bot("def sort(arr):\n    return arr\n")
    evaluate(good["id"], suites=["medium"])
    evaluate(cheat["id"], suites=["medium"])
    entries = client.get("/leaderboard?suite=medium").json()["entries"]
    ranks = {e["bot_id"]: e["rank"] for e in entries}
    assert ranks[good["id"]] < ranks[cheat["id"]]
    assert [e["rank"] for e in entries] == list(range(1, len(entries) + 1))


def test_profile_fits_scaling_exponent(client, make_bot, evaluate):
    quadratic = make_bot(
        "def sort(arr):\n    for i in range(1, len(arr)):\n        x, j = arr[i], i - 1\n"
        "        while j >= 0 and arr[j] > x:\n            arr[j + 1] = arr[j]\n            j -= 1\n        arr[j + 1] = x\n    return arr\n"
    )
    evaluate(quadratic["id"], suites=["small", "medium", "large"])
    profile = client.get(f"/bots/{quadratic['id']}/profile").json()
    families = {f["index"]: f for f in profile["families"]}
    assert families[1]["exponent"] > 1.6  # reversed input: insertion sort is quadratic
    assert families[0]["exponent"] < 1.4  # sorted input: linear
    assert profile["adaptivity"] > 5


def test_trace_counts_operations(client, make_bot):
    insertion = make_bot("def sort(arr):\n    for i in range(1, len(arr)):\n        j = i\n        while j > 0 and arr[j - 1] > arr[j]:\n            arr[j - 1], arr[j] = arr[j], arr[j - 1]\n            j -= 1\n")
    healthy = client.get(f"/bots/{insertion['id']}/trace?case_id=small-00&n=20").json()
    assert healthy["status"] == "passed" and healthy["comparisons"] == 19 and healthy["writes"] == 0
    sick = client.get(f"/bots/{insertion['id']}/trace?case_id=small-01&n=20").json()
    assert sick["comparisons"] == 190 and sick["writes"] == 380  # n(n-1)/2 comparisons, two writes per swap
    assert sick["in_place"] and len(sick["events"]) == sick["reads"] + sick["writes"]
    assert client.get(f"/bots/{insertion['id']}/trace?case_id=nope").status_code == 404


def test_suite_audit_flags_duplicates_and_gaps(client):
    client.post("/cases", json={"name": "twin", "derive": {"from": "small-00", "steps": []}})
    findings = {f["code"]: f for f in client.get("/cases/audit").json()}
    assert "small-00" in findings["duplicate_case"]["case_ids"]
    assert "negative numbers" not in findings.get("coverage_gap", {"finding": ""})["finding"]  # an earlier test uploaded -5
