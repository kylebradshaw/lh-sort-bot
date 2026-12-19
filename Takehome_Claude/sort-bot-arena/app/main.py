"""Application factory. `uvicorn app.main:app` serves the API and the UI."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from . import __version__, errors, store
from .cases import CaseStore
from .config import Settings, load_settings
from .db import Database
from .deps import Services
from .evaluator import Evaluator
from .library import algorithms
from .routers import bots, cases, insights, runs

STATIC = Path(__file__).with_name("static")

DESCRIPTION = """
Submit a sorting bot, evaluate it against 57 provided arrays, and see where it shines or breaks.

**Three resources.** A *bot* is code. A *case* is an array, with vital signs describing how disordered it is.
A *run* evaluates one bot revision against a set of cases and records a result per case.

Errors use `application/problem+json` (RFC 9457).
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
        db = Database(settings.db_path)
        case_store = CaseStore(settings.inputs_dir, settings.cache_dir)
        case_store.load_provided()
        for meta in store.custom_cases(db):
            case_store.restore_custom(meta)
        if db.one("SELECT COUNT(*) AS n FROM bots")["n"] == 0:
            # First start: load the reference library so the arena is never empty.
            for algo in algorithms().values():
                store.create_bot(
                    db, name=algo["name"].replace("_", "-"), author="reference",
                    description=algo["summary"], source=algo["source"], algorithm=algo["name"],
                )  # fmt: skip
        evaluator = Evaluator(db, case_store, settings)
        evaluator.start()
        app.state.services = Services(settings, db, case_store, evaluator)
        yield
        evaluator.stop()
        db.close()

    app = FastAPI(title="Sort Bot Arena", version=__version__, description=DESCRIPTION, lifespan=lifespan)
    errors.install(app)
    for module in (bots, runs, cases, insights):
        app.include_router(module.router)

    @app.get("/health", tags=["meta"], summary="Liveness and a few counters")
    def health():
        svc: Services = app.state.services
        return {
            "status": "ok",
            "version": __version__,
            "cases": len(svc.cases.list()),
            "bots": svc.db.one("SELECT COUNT(*) AS n FROM bots")["n"],
            "active_runs": svc.db.one("SELECT COUNT(*) AS n FROM runs WHERE status IN ('queued','running')")["n"],
        }

    @app.get("/", include_in_schema=False)
    def ui():
        return FileResponse(STATIC / "index.html")

    return app


app = create_app()
