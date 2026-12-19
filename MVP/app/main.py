"""Routes only. Handlers are plain def, so FastAPI runs them in its threadpool."""

from fastapi import Depends, FastAPI, HTTPException, Query, Response

from . import auth, docs, observability
from .config import SUITE_NAMES, Settings
from .evaluator import Evaluator, EvaluatorBusy
from .models import Bot, BotCreated, BotIn, Evaluation, EvaluationIn, Health, check_source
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
    observability.install(app)  # added last, so it is outermost and logs refused requests too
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
    def list_bots(
        limit: int = Query(50, ge=1, le=200, description="Most bots to return"),
        offset: int = Query(0, ge=0, description="Bots to skip"),
    ):
        """Oldest first."""
        return store.list_bots(limit, offset)

    @app.get("/bots/{bot_id}", response_model=Bot, tags=["bots"], summary="Get a bot", responses=docs.NOT_FOUND)
    def get_bot(bot_id: int):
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
    def update_bot(bot_id: int, body: BotIn):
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
    def delete_bot(bot_id: int):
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
    def create_evaluation(bot_id: int, response: Response, body: EvaluationIn | None = None):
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
    def list_evaluations(
        bot_id: int,
        limit: int = Query(50, ge=1, le=200, description="Most evaluations to return"),
        offset: int = Query(0, ge=0, description="Evaluations to skip"),
    ):
        """Oldest first."""
        evaluations = store.list_evaluations(bot_id, limit, offset)
        if evaluations is None:
            raise HTTPException(404, "Bot not found")
        return evaluations

    @app.get(
        "/evaluations/{evaluation_id}",
        response_model=Evaluation,
        tags=["evaluations"],
        summary="Get an evaluation",
        responses=docs.NOT_FOUND,
    )
    def get_evaluation(evaluation_id: int):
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


app = create_app()
