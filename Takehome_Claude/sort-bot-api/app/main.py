"""Application factory.

    uvicorn app.main:create_app --factory

`create_app` builds the three long-lived objects (database, case store,
evaluator), hangs them on `app.state`, and mounts the routers under /v1.
Tests call it with their own Settings to get an isolated app.

The OpenAPI document is at /openapi.json and the interactive reference
(Scalar) is at /docs. The document lists the current bot names and the case ids
as choices, so the reference shows them as dropdowns.
"""

from __future__ import annotations

import copy
import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.responses import RedirectResponse
from scalar_fastapi import get_scalar_api_reference

from . import repo
from .cases import CaseStore
from .config import Settings, load_settings
from .db import Database
from .errors import register_error_handlers
from .evaluator import Evaluator
from .routers import bots, cases, runs, sort

log = logging.getLogger("sortbot")
BUILTIN_BOTS = Path(__file__).with_name("builtin_bots")

DESCRIPTION = """
Submit bots that sort arrays, run them against 57 provided test cases, and compare them.

**Sort something now**

Open `POST /v1/bots/{bot}/sort`, press **Test Request**, choose a bot and a test case from the two dropdowns, and
send. The response says whether the bot passed, how long it took, and shows what it returned.

**Evaluate a bot on a whole file**

1. `POST /v1/bots/{bot}/runs` starts a run of 19, 38 or all 57 cases.
2. `GET /v1/runs/{run_id}` shows progress, and `GET /v1/runs/{run_id}/results` the timing of every case.
3. `GET /v1/leaderboard` ranks the bots.

Seven reference bots are already there. To add your own, `POST /v1/bots` with Python that defines `sort(arr)`;
`GET /v1/rules` says what the code may contain. Reload this page afterwards to see the new bot in the dropdowns.
"""

TAGS = [
    {"name": "Sort now", "description": "Pick a bot and a test case, and get the result straight back. Nothing is stored."},
    {"name": "Bots", "description": "Create, read, update and delete bots. A bot is Python source that defines `sort(arr)`."},
    {"name": "Runs", "description": "Evaluate a bot against the test cases. Runs are asynchronous: start one, then poll it."},
    {"name": "Leaderboard", "description": "Compare bots by their latest completed run."},
    {"name": "Cases", "description": "The read-only test suite: 3 input files of 19 arrays each."},
    {"name": "Meta", "description": "Service health."},
]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(
        title="Sort Bot Evaluation API",
        version="1.0.0",
        description=DESCRIPTION,
        openapi_tags=TAGS,
        docs_url=None,  # no Swagger UI
        redoc_url=None,  # no ReDoc: the Scalar reference below replaces both
    )

    db = Database(settings.db_path)
    case_store = CaseStore(settings.data_dir)
    app.state.db = db
    app.state.cases = case_store
    app.state.evaluator = Evaluator(db, case_store, settings)

    interrupted = repo.fail_interrupted_runs(db)
    if interrupted:
        log.warning("marked %d interrupted run(s) as failed", interrupted)
    if settings.seed_builtin_bots:
        seed_builtin_bots(db)

    register_error_handlers(app)
    for router in (sort.router, bots.router, bots.rules_router, runs.router, cases.router):
        app.include_router(router, prefix="/v1")

    @app.get("/health", tags=["Meta"], summary="Health check")
    def health() -> dict:
        return {"status": "ok", "cases": len(case_store.list())}

    @app.get("/docs", include_in_schema=False)
    def api_reference():
        """Interactive API reference, rendered by Scalar from /openapi.json."""
        return get_scalar_api_reference(
            openapi_url=app.openapi_url,
            title=app.title,
            default_open_all_tags=True,
            telemetry=False,
        )

    @app.get("/", include_in_schema=False)
    def home():
        return RedirectResponse("/docs")

    app.openapi = lambda: with_current_choices(openapi_with_our_errors(app), db, case_store)

    return app


def openapi_with_our_errors(app: FastAPI) -> dict:
    """The generated OpenAPI document, minus FastAPI's own validation-error schema.

    FastAPI adds a 422 response in its default error format to every route that
    takes a parameter. This API never returns that format (errors.py converts
    it), so the document should not advertise it. Routes that can really return
    a 422 declare it themselves with `error_responses`.
    """
    if app.openapi_schema is None:
        spec = get_openapi(
            title=app.title, version=app.version, description=app.description, routes=app.routes, tags=app.openapi_tags
        )
        for operations in spec["paths"].values():
            for operation in operations.values():
                if "HTTPValidationError" in str(operation["responses"].get("422")):
                    del operation["responses"]["422"]
        for name in ("HTTPValidationError", "ValidationError"):
            spec["components"]["schemas"].pop(name, None)
        app.openapi_schema = spec
    return app.openapi_schema


def with_current_choices(spec: dict, db: Database, case_store: CaseStore) -> dict:
    """A copy of the OpenAPI document in which bot and case parameters list their current values.

    An `enum` is what makes an API reference show a dropdown instead of a text
    box. Bots come and go, so the list is read from the database every time the
    document is requested; the page shows a new bot after a reload. The server
    itself is more lenient than the document: a bot's id is accepted as well.
    """
    spec = copy.deepcopy(spec)
    bots, _ = repo.list_bots(db, limit=200, offset=0, sort="name", order="asc")
    case_ids = [case.id for case in case_store.list()]
    choices = {"bot": [bot["name"] for bot in bots], "case": case_ids, "case_id": case_ids}
    for operations in spec["paths"].values():
        for operation in operations.values():
            for parameter in operation.get("parameters", []):
                values = choices.get(parameter["name"])
                if values:
                    schema = parameter["schema"]  # optional parameters are "string or null": find the string
                    string = next((part for part in schema.get("anyOf", []) if part.get("type") == "string"), schema)
                    string["enum"] = values
    return spec


def seed_builtin_bots(db: Database) -> None:
    """Give an empty database a set of reference bots, so there is something to run and compare."""
    _, total = repo.list_bots(db, limit=1, offset=0)
    if total:
        return
    for path in sorted(BUILTIN_BOTS.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        description = source.split('"""')[1].strip().splitlines()[0]  # first line of the module docstring
        repo.create_bot(db, path.stem.replace("_", "-"), description, source)
