"""The API reference: an OpenAPI document, rendered by Scalar instead of Swagger UI."""


def test_docs_page_is_scalar_and_points_at_the_openapi_document(client):
    page = client.get("/docs")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert "@scalar/api-reference" in page.text and "/openapi.json" in page.text
    assert "swagger" not in page.text.lower()
    assert client.get("/redoc").status_code == 404


def test_home_redirects_to_the_docs(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307 and response.headers["location"] == "/docs"


def test_openapi_documents_our_error_shape_not_fastapis_default(client):
    spec = client.get("/openapi.json").json()
    assert "HTTPValidationError" not in spec["components"]["schemas"]
    assert "Error" in spec["components"]["schemas"]
    create = spec["paths"]["/v1/bots"]["post"]
    assert create["summary"] == "Create a bot"
    assert create["responses"]["422"]["content"]["application/json"]["schema"]["$ref"].endswith("/Error")
    assert set(spec["paths"]["/v1/bots/{bot}"]["delete"]["responses"]) == {"204", "404", "409"}


def test_every_operation_has_a_summary_and_a_tag(client):
    spec = client.get("/openapi.json").json()
    for path, operations in spec["paths"].items():
        for method, operation in operations.items():
            assert operation.get("summary") and operation.get("tags"), f"{method.upper()} {path}"


def parameter(spec, path, method, name):
    return next(p for p in spec["paths"][path][method]["parameters"] if p["name"] == name)


def test_bots_and_cases_are_offered_as_choices_so_the_reference_shows_dropdowns(client, make_bot):
    spec = client.get("/openapi.json").json()
    assert "enum" not in parameter(spec, "/v1/bots/{bot}/sort", "post", "bot")["schema"]  # no bots yet

    make_bot("zeta")
    make_bot("alpha")
    spec = client.get("/openapi.json").json()
    for path, method in [("/v1/bots/{bot}/sort", "post"), ("/v1/bots/{bot}/runs", "post"), ("/v1/bots/{bot}", "delete")]:
        assert parameter(spec, path, method, "bot")["schema"]["enum"] == ["alpha", "zeta"]
    run_filter = parameter(spec, "/v1/runs", "get", "bot")["schema"]
    assert {"type": "string", "enum": ["alpha", "zeta"]} in run_filter["anyOf"]

    case_ids = parameter(spec, "/v1/bots/{bot}/sort", "post", "case")["schema"]["enum"]
    assert len(case_ids) == 57 and case_ids[0] == "small-01" and case_ids[-1] == "large-19"
    assert parameter(spec, "/v1/cases/{case_id}", "get", "case_id")["schema"]["enum"] == case_ids


def test_the_choices_follow_the_database(client, make_bot):
    make_bot("first")
    client.get("/openapi.json")
    make_bot("second")
    client.delete("/v1/bots/first")
    spec = client.get("/openapi.json").json()
    assert parameter(spec, "/v1/bots/{bot}/sort", "post", "bot")["schema"]["enum"] == ["second"]


def test_sort_now_is_the_first_thing_on_the_page(client):
    spec = client.get("/openapi.json").json()
    assert spec["tags"][0]["name"] == "Sort now"
    assert spec["paths"]["/v1/bots/{bot}/sort"]["post"]["tags"] == ["Sort now"]
