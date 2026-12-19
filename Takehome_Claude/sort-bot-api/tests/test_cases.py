def test_the_suite_has_57_cases_in_three_sizes(client):
    cases = client.get("/v1/cases").json()
    assert len(cases) == 57
    assert cases[0] == {
        "id": "small-01", "size": "small", "line": 1, "name": "sorted_asc", "family": "presorted",
        "description": "Already sorted, 0..n-1.", "n": 1000,
    }  # fmt: skip
    assert client.get("/health").json() == {"status": "ok", "cases": 57}


def test_cases_filter_by_size_and_family(client):
    large = client.get("/v1/cases", params={"size": "large"}).json()
    assert len(large) == 19 and {case["n"] for case in large} == {10_000, 100_000, 500_000}
    random_small = client.get("/v1/cases", params={"size": "small", "family": "random"}).json()
    assert [case["name"] for case in random_small] == ["random", "random_5x", "random_tenth"]
    assert client.get("/v1/cases", params={"size": "gigantic"}).status_code == 422


def test_one_case_has_a_preview_and_optionally_all_values(client):
    case = client.get("/v1/cases/small-02").json()
    assert case["preview"][:3] == [1000, 999, 998] and len(case["preview"]) == 20
    assert "values" not in case
    assert "values" not in client.get("/v1/cases/small-02").json()  # still absent once the array is cached
    full = client.get("/v1/cases/small-08", params={"include_values": True}).json()
    assert len(full["values"]) == full["n"] == 100


def test_unknown_case_and_unknown_route_use_the_error_envelope(client):
    assert client.get("/v1/cases/small-99").json()["error"]["code"] == "CASE_NOT_FOUND"
    assert client.get("/v1/nothing-here").json()["error"]["code"] == "NOT_FOUND"
    assert client.put("/v1/cases").json()["error"]["code"] == "METHOD_NOT_ALLOWED"
