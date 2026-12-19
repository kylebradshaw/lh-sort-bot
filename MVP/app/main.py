"""Routes only. Handlers are plain def, so FastAPI runs them in its threadpool."""

from fastapi import Depends, FastAPI, HTTPException, Response

from . import auth, observability
from .config import SUITE_NAMES, Settings
from .evaluator import Evaluator, EvaluatorBusy
from .models import Bot, BotCreated, BotIn, Evaluation, EvaluationIn, Health, check_source
from .observability import log_event
from .store import Store
from .suite import load_suite

DESCRIPTION = "Submit Python sort bots and time them against the provided inputs. Runs untrusted code: local use only."


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    observability.setup_logging(settings.log_level)
    suite = load_suite(settings)
    store = Store()
    evaluator = Evaluator(settings, suite, store)
    cases_loaded = sum(len(cases) for cases in suite.values())
    log_event("startup", cases_loaded=cases_loaded, data_dir=settings.data_dir)

    app = FastAPI(title="Sort Bot Evaluation API", description=DESCRIPTION)
    app.state.settings = settings
    app.state.store = store
    app.state.evaluator = evaluator
    auth.install_local_only(app, settings.allowed_hosts)
    observability.install(app)  # added last, so it is outermost and logs refused requests too

    def valid_source(body: BotIn) -> str:
        problem = check_source(body.source, settings.max_source_bytes)
        if problem:
            raise HTTPException(422, [{"type": "value_error", "loc": ["body", "source"], "msg": problem}])
        return body.source

    @app.post("/bots", status_code=201, response_model=BotCreated)
    def create_bot(body: BotIn):
        source = valid_source(body)
        token, token_hash = auth.new_token()
        bot = store.create_bot(body.name, source, token_hash)
        log_event("bot_created", bot_id=bot.id, bot_version=bot.version)
        return BotCreated(**bot.model_dump(), edit_token=token)

    @app.get("/bots", response_model=list[Bot])
    def list_bots():
        return store.list_bots()

    @app.get("/bots/{bot_id}", response_model=Bot)
    def get_bot(bot_id: int):
        bot = store.get_bot(bot_id)
        if bot is None:
            raise HTTPException(404, "Bot not found")
        return bot

    @app.put("/bots/{bot_id}", response_model=Bot, dependencies=[Depends(auth.require_owner)])
    def update_bot(bot_id: int, body: BotIn):
        bot = store.update_bot(bot_id, body.name, valid_source(body))
        if bot is None:
            raise HTTPException(404, "Bot not found")
        log_event("bot_updated", bot_id=bot.id, bot_version=bot.version)
        return bot

    @app.delete("/bots/{bot_id}", status_code=204, dependencies=[Depends(auth.require_owner)])
    def delete_bot(bot_id: int):
        if not store.delete_bot(bot_id):
            raise HTTPException(404, "Bot not found")
        log_event("bot_deleted", bot_id=bot_id)
        return Response(status_code=204)

    @app.post("/bots/{bot_id}/evaluations", status_code=201, response_model=Evaluation)
    def create_evaluation(bot_id: int, body: EvaluationIn | None = None):
        requested = set(body.suites) if body and body.suites else set(SUITE_NAMES)
        suites = [name for name in SUITE_NAMES if name in requested]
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
        return evaluation

    @app.get("/bots/{bot_id}/evaluations", response_model=list[Evaluation])
    def list_evaluations(bot_id: int):
        evaluations = store.list_evaluations(bot_id)
        if evaluations is None:
            raise HTTPException(404, "Bot not found")
        return evaluations

    @app.get("/evaluations/{evaluation_id}", response_model=Evaluation)
    def get_evaluation(evaluation_id: int):
        evaluation = store.get_evaluation(evaluation_id)
        if evaluation is None:
            raise HTTPException(404, "Evaluation not found")
        return evaluation

    @app.get("/health", response_model=Health)
    def health():
        bots, evaluations = store.counts()
        return Health(
            status="ok",
            bots=bots,
            evaluations=evaluations,
            cases_loaded=cases_loaded,
            evaluator_busy=evaluator.lock.locked(),
        )

    return app


def __getattr__(name: str):
    """Build `app` on first use, so `uvicorn app.main:app` works and importing create_app stays cheap."""
    if name == "app":
        globals()["app"] = create_app()
        return globals()["app"]
    raise AttributeError(name)
