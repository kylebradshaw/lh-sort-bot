"""Routes only. Handlers are plain def, so FastAPI runs them in its threadpool.

There is no module-level app: uvicorn calls create_app() itself, started with
`uvicorn app.main:create_app --factory`.
"""

from typing import Annotated

from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse

from . import auth, docs, observability, pages
from .config import SUITE_NAMES, Settings
from .evaluator import Evaluator, EvaluatorBusy
from .models import (
    Bot,
    BotCreated,
    BotFilter,
    BotId,
    BotIn,
    Evaluation,
    EvaluationId,
    EvaluationIn,
    EvaluationRow,
    Health,
    PageVersion,
    Suite,
    SuiteCreated,
    SuiteIn,
    SuiteInfo,
    SuiteNameParam,
    SuitesFilter,
    check_lines,
    check_source,
)
from .observability import log_event
from .store import Store
from .suite import build_cases, load_suite, read_lines


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    observability.setup_logging(settings.log_level)
    store = Store()
    cases_loaded = 0
    for name, cases in load_suite(settings).items():
        store.add_suite(name, cases, filename=f"inputs_{name}.txt")  # no token hash: built in
        cases_loaded += len(cases)
    evaluator = Evaluator(settings, store)
    log_event("startup", cases_loaded=cases_loaded, data_dir=settings.data_dir)

    app = FastAPI(title=docs.TITLE, version=docs.VERSION, description=docs.DESCRIPTION, openapi_tags=docs.TAGS)
    app.state.settings = settings
    app.state.store = store
    app.state.evaluator = evaluator
    auth.install_local_only(app, settings.allowed_hosts)
    observability.install(app)  # added after the guard, so it logs refused requests too
    auth.install_security_headers(app)  # added last, so it is outermost and covers every response
    docs.install(app)

    def valid_source(body: BotIn) -> str:
        problem = check_source(body.source, settings.max_source_bytes)
        if problem:
            raise HTTPException(422, [{"type": "value_error", "loc": ["body", "source"], "msg": problem}])
        return body.source

    def known_suites(asked: list[str], loc: list[str]) -> list[str]:
        """The asked suites in the store's order. An unknown name is a 422."""
        names = store.suite_names()
        for name in asked:
            if name not in names:
                problem = f"unknown suite {name!r}; use {', '.join(names[:-1])} or {names[-1]}"
                raise HTTPException(422, [{"type": "value_error", "loc": loc, "msg": problem}])
        return [name for name in names if name in asked]

    def suite_lines(body: SuiteIn) -> list[str]:
        """The lines of a new suite: from the request, or from a file in the data folder. One of the two."""

        def refuse(where: str, problem: str):
            raise HTTPException(422, [{"type": "value_error", "loc": ["body", where], "msg": problem}])

        if body.lines is not None and body.filename is not None:
            refuse("filename", "send lines or filename, not both")
        if body.lines is None and body.filename is None:
            refuse("lines", "send lines or filename")
        if body.filename is not None:
            where = "filename"
            lines = read_lines(settings.data_dir, body.filename)
            if lines is None:
                refuse(where, f"no file named {body.filename!r} in the data folder")
        else:
            where = "lines"
            lines = body.lines
        problem = check_lines(lines, settings.max_suite_lines, settings.max_suite_values)
        if problem:
            refuse(where, problem)
        return [line.strip() for line in lines]

    @app.post("/bots", status_code=201, response_model=BotCreated, tags=["bots"], summary="Submit a bot")
    def create_bot(body: BotIn, response: Response):
        """The source is parsed, never run, at this point. The `edit_token` is shown in this response only."""
        source = valid_source(body)
        token, token_hash = auth.new_token()
        bot = store.create_bot(body.name, source, token_hash)
        log_event("bot_created", bot_id=bot.id, bot_version=bot.version)
        response.headers["Location"] = f"/bots/{bot.id}"
        return BotCreated(**bot.model_dump(), edit_token=token)

    @app.get("/bots", response_model=list[Bot], tags=["bots"], summary="List bots")
    def list_bots():
        """Oldest first."""
        return store.list_bots()

    @app.get("/bots/{bot_id}", response_model=Bot, tags=["bots"], summary="Get a bot", responses=docs.NOT_FOUND)
    def get_bot(bot_id: BotId):
        bot = store.get_bot(bot_id)
        if bot is None:
            raise HTTPException(404, "Bot not found")
        return bot

    @app.put(
        "/bots/{bot_id}",
        response_model=Bot,
        dependencies=[Depends(auth.require_owner)],
        tags=["bots"],
        summary="Replace a bot's source",
        responses=docs.OWNER_ONLY,
    )
    def update_bot(bot_id: BotId, body: BotIn):
        """Needs the bot's edit token. `version` goes up only when the source changes; an omitted name is kept."""
        bot = store.update_bot(bot_id, body.name, valid_source(body))
        if bot is None:
            raise HTTPException(404, "Bot not found")
        log_event("bot_updated", bot_id=bot.id, bot_version=bot.version)
        return bot

    @app.delete(
        "/bots/{bot_id}",
        status_code=204,
        dependencies=[Depends(auth.require_owner)],
        tags=["bots"],
        summary="Delete a bot and its evaluations",
        responses=docs.OWNER_ONLY,
    )
    def delete_bot(bot_id: BotId):
        """Needs the bot's edit token."""
        if not store.delete_bot(bot_id):
            raise HTTPException(404, "Bot not found")
        log_event("bot_deleted", bot_id=bot_id)
        return Response(status_code=204)

    @app.post(
        "/suites",
        status_code=201,
        response_model=SuiteCreated,
        tags=["suites"],
        summary="Create a suite",
        responses=docs.SUITE_EXISTS,
    )
    def create_suite(body: Annotated[SuiteIn, Body(openapi_examples=docs.SUITE_EXAMPLES)], response: Response):
        """Send the data as `lines`, or name a text file in the server's data folder as `filename`: one of the two.

        Each line is one case. The expected output and the `sorted()` baseline of each case are computed now.
        Both forms give the same suite. The `edit_token` is shown in this response only."""
        lines = suite_lines(body)
        raw_lines = [line.encode("ascii") for line in lines]
        cases = build_cases(body.name, raw_lines, settings.baseline_repeats)  # outside the store's lock
        token, token_hash = auth.new_token()
        suite = store.add_suite(body.name, cases, token_hash, body.filename)
        if suite is None:
            raise HTTPException(409, f"A suite named {body.name!r} exists")
        log_event("suite_created", suite=body.name, cases=len(cases), filename=body.filename)
        response.headers["Location"] = f"/suites/{body.name}"
        return SuiteCreated(**suite.model_dump(), lines=lines, edit_token=token)

    @app.get("/suites", response_model=list[SuiteInfo], tags=["suites"], summary="List suites")
    def list_suites():
        """Built-in suites first, then your own, oldest first. Without the lines."""
        return store.list_suites()

    @app.get("/suites/{name}", response_model=Suite, tags=["suites"], summary="Get a suite", responses=docs.NOT_FOUND)
    def get_suite(name: SuiteNameParam):
        """With its lines. The built-in `large` suite is about 12 MB."""
        suite = store.get_suite(name)
        if suite is None:
            raise HTTPException(404, "Suite not found")
        return suite

    @app.delete(
        "/suites/{name}",
        status_code=204,
        tags=["suites"],
        summary="Delete a suite and the evaluations that ran it",
        responses=docs.SUITE_OWNER_ONLY,
    )
    def delete_suite(name: SuiteNameParam, token_hash: str = Depends(auth.require_suite_owner)):
        """Needs the suite's edit token. A built-in suite cannot be deleted."""
        if not store.delete_suite(name, token_hash):
            raise HTTPException(404, "Suite not found")
        log_event("suite_deleted", suite=name)
        return Response(status_code=204)

    @app.post(
        "/bots/{bot_id}/evaluations",
        status_code=201,
        response_model=Evaluation,
        tags=["evaluations"],
        summary="Run a bot and wait for the result",
        responses=docs.EVALUATOR_BUSY,
    )
    def create_evaluation(bot_id: BotId, response: Response, body: EvaluationIn | None = None):
        """One evaluation runs at a time. A bot that crashes, times out or answers wrong still gives `201`;
        look at each case's `status`."""
        if body and body.suites:
            suites = known_suites(body.suites, ["body", "suites"])
        else:
            suites = list(SUITE_NAMES)
        try:
            evaluation = evaluator.run(bot_id, suites)
        except EvaluatorBusy:
            raise HTTPException(
                503,
                "Another evaluation is running; try again shortly",
                headers={"Retry-After": str(settings.retry_after_s)},
            )
        if evaluation is None:
            if store.get_bot(bot_id) is None:
                raise HTTPException(404, "Bot not found")
            raise HTTPException(404, "A suite was deleted during the run")
        response.headers["Location"] = f"/evaluations/{evaluation.id}"
        return evaluation

    @app.get(
        "/bots/{bot_id}/evaluations",
        response_model=list[Evaluation],
        tags=["evaluations"],
        summary="List a bot's evaluations",
        responses=docs.NOT_FOUND,
    )
    def list_evaluations(bot_id: BotId):
        """Oldest first."""
        evaluations = store.list_evaluations(bot_id)
        if evaluations is None:
            raise HTTPException(404, "Bot not found")
        return evaluations

    @app.get(
        "/evaluations",
        response_model=list[EvaluationRow],
        tags=["evaluations"],
        summary="List and compare all evaluations",
        responses=docs.EVALUATION_PAGES,
    )
    def list_all_evaluations(request: Request, v: PageVersion = 1, suites: SuitesFilter = None, bot_id: BotFilter = None):
        """Every evaluation of every bot, oldest first, without the per-case results.

        API clients get JSON. A browser gets a page that compares the bots: `v=1` ranks the
        evaluations by score, `v=2` shows each bot's best score for each suite.
        """
        wanted = None
        if suites:
            asked = [name.strip() for name in suites.split(",") if name.strip()]
            wanted = known_suites(asked, ["query", "suites"])
        rows = store.evaluation_rows(wanted, bot_id)
        if "text/html" in request.headers.get("accept", ""):
            suite_names = store.suite_names()
            if v == 2:
                return HTMLResponse(pages.evaluations_v2(rows, wanted, bot_id, suite_names))
            return HTMLResponse(pages.evaluations_v1(rows, wanted, bot_id, suite_names))
        return rows

    @app.get(
        "/evaluations/{evaluation_id}",
        response_model=Evaluation,
        tags=["evaluations"],
        summary="Get an evaluation",
        responses=docs.NOT_FOUND,
    )
    def get_evaluation(evaluation_id: EvaluationId):
        evaluation = store.get_evaluation(evaluation_id)
        if evaluation is None:
            raise HTTPException(404, "Evaluation not found")
        return evaluation

    @app.get("/health", response_model=Health, tags=["service"], summary="Service status")
    def health():
        """Answers while an evaluation is running."""
        bots, evaluations = store.counts()
        return Health(
            status="ok",
            bots=bots,
            evaluations=evaluations,
            cases_loaded=cases_loaded,
            evaluator_busy=evaluator.lock.locked(),
        )

    return app
