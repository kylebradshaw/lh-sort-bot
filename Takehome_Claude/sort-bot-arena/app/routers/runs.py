from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response

from .. import store
from ..deps import Svc
from ..errors import ApiError, not_found
from ..schemas import Run, RunCreate, RunDetail, RunStatus

router = APIRouter(tags=["runs"])


def load_run(svc: Svc, run_id: str) -> dict:
    run = store.get_run(svc.db, run_id)
    if run is None:
        raise not_found("run", run_id)
    return run


@router.post(
    "/runs",
    response_model=RunDetail,
    status_code=202,
    summary="Evaluate a bot",
    description="Queues an evaluation and returns immediately with `202 Accepted`. Poll `GET /runs/{id}` "
    "(the `Location` header), or pass `?wait=N` to hold the request open for up to N seconds.",
)
def create_run(
    body: RunCreate,
    svc: Svc,
    response: Response,
    wait: Annotated[float, Query(ge=0, le=120, description="Seconds to wait for the run to finish before responding.")] = 0,
):
    bot = store.get_bot(svc.db, body.bot_id)
    if bot is None:
        raise ApiError(422, "Unknown bot.", [{"field": "bot_id", "message": f"no bot with id {body.bot_id!r}"}])
    if body.case_ids is not None:
        case_ids = list(dict.fromkeys(body.case_ids))
        missing = [cid for cid in case_ids if svc.cases.get(cid) is None]
        if missing:
            raise ApiError(422, "Unknown test case.", [{"field": "case_ids", "message": f"no such case: {missing}"}])
    else:
        case_ids = [c["id"] for suite in dict.fromkeys(body.suites or ["small"]) for c in svc.cases.list(suite)]
    if not case_ids:
        raise ApiError(422, "Nothing to run: the selection contains no test cases.")
    options = {
        "timeout_s": body.timeout_s or svc.settings.case_timeout_s,
        "repetitions": min(body.repetitions or 3, svc.settings.max_repetitions),
    }
    run = store.create_run(svc.db, bot=bot, case_ids=case_ids, options=options)
    svc.evaluator.submit(run["id"])
    if wait:
        svc.evaluator.wait(run["id"], wait)
        run = store.get_run(svc.db, run["id"])
    response.headers["Location"] = f"/runs/{run['id']}"
    return run


@router.get("/runs", response_model=list[Run], summary="List runs, newest first")
def list_runs(
    svc: Svc,
    bot_id: str | None = None,
    status: RunStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return store.list_runs(svc.db, bot_id=bot_id, status=status, limit=limit, offset=offset)


@router.get("/runs/{run_id}", response_model=RunDetail, summary="Get a run with per-case results")
def get_run(run_id: str, svc: Svc):
    return load_run(svc, run_id)


@router.post("/runs/{run_id}/cancel", response_model=RunDetail, summary="Cancel a queued or running run")
def cancel_run(run_id: str, svc: Svc):
    run = load_run(svc, run_id)
    if run["status"] not in ("queued", "running"):
        raise ApiError(409, f"Run is already {run['status']}.")
    svc.evaluator.cancel(run_id)
    return load_run(svc, run_id)


@router.delete("/runs/{run_id}", status_code=204, summary="Delete a finished run")
def delete_run(run_id: str, svc: Svc):
    run = load_run(svc, run_id)
    if run["status"] in ("queued", "running"):
        raise ApiError(409, "Run is still active. Cancel it first.")
    store.delete_run(svc.db, run_id)
