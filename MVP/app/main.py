"""Routes only. Handlers are plain def, so FastAPI runs them in its threadpool.

There is no module-level app: uvicorn calls create_app() itself, started with
`uvicorn app.main:create_app --factory`.
"""

from fastapi import Depends, FastAPI, HTTPException, Request, Response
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
    SuitesFilter,
    check_source,
)
from .observability import log_event
from .store import Store
from .suite import load_suite

def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    observability.setup_logging(settings.log_level)
    suite = load_suite(settings)
    store = Store()
    evaluator = Evaluator(settings, suite, store)
    cases_loaded = sum(len(cases) for cases in suite.values())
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
            suites = [name for name in SUITE_NAMES if name in body.suites]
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
            raise HTTPException(404, "Bot not found")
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
            unknown = [name for name in asked if name not in SUITE_NAMES]
            if unknown:
                names = ", ".join(SUITE_NAMES[:-1]) + " or " + SUITE_NAMES[-1]
                problem = f"unknown suite {unknown[0]!r}; use {names}"
                raise HTTPException(422, [{"type": "value_error", "loc": ["query", "suites"], "msg": problem}])
            wanted = [name for name in SUITE_NAMES if name in asked]
        rows = store.evaluation_rows(wanted, bot_id)
        if "text/html" in request.headers.get("accept", ""):
            if v == 2:
                return HTMLResponse(pages.evaluations_v2(rows, wanted, bot_id))
            return HTMLResponse(pages.evaluations_v1(rows, wanted, bot_id))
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
