"""Runs: start an evaluation, watch it, read its results, cancel it. Plus the leaderboard."""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response

from .. import repo, schemas
from ..cases import CaseStore
from ..db import Database
from ..deps import get_cases, get_db, get_evaluator
from ..errors import ApiError, error_responses
from ..evaluator import Evaluator
from .bots import BotRef, bot_or_404, refuse_if_busy

router = APIRouter(tags=["Runs"])


def run_or_404(db: Database, run_id: str) -> dict:
    run = repo.get_run(db, run_id)
    if run is None:
        raise ApiError(404, "RUN_NOT_FOUND", f"no run with id {run_id}")
    return run


@router.post(
    "/bots/{bot}/runs",
    response_model=schemas.Run,
    status_code=202,
    summary="Run a bot against the test cases",
    responses=error_responses(404, 409, 422),
)
def start_run(
    bot: BotRef,
    response: Response,
    background: BackgroundTasks,
    body: schemas.RunCreate | None = None,
    db: Database = Depends(get_db),
    cases: CaseStore = Depends(get_cases),
    evaluator: Evaluator = Depends(get_evaluator),
):
    """Queue an evaluation and return at once. Poll `GET /v1/runs/{run_id}` until the status is no longer `queued` or `running`."""
    body = body or schemas.RunCreate()
    found = bot_or_404(db, bot)
    refuse_if_busy(db, found["id"])

    if body.case_ids:
        profile = None
        case_ids = list(dict.fromkeys(body.case_ids))  # drop repeats, keep order
        unknown = [case_id for case_id in case_ids if cases.get(case_id) is None]
        if unknown:
            raise ApiError(422, "UNKNOWN_CASE", "these case ids do not exist", unknown)
    else:
        profile = body.profile or "quick"
        case_ids = cases.ids_for_profile(profile)

    run = repo.create_run(db, found, profile, case_ids, body.repeats, body.timeout_ms)
    background.add_task(evaluator.execute, run["id"], found["source"])
    response.headers["Location"] = f"/v1/runs/{run['id']}"
    return run


@router.get("/runs", response_model=schemas.Page[schemas.Run], summary="List runs", responses=error_responses(422))
def list_runs(
    bot: str | None = Query(None, description="Only runs of this bot (id or name).", examples=["merge-sort"]),
    status: schemas.RunStatus | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Database = Depends(get_db),
):
    """Newest first."""
    bot_id = bot_or_404(db, bot)["id"] if bot else None
    items, total = repo.list_runs(db, bot_id, status, limit, offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/runs/{run_id}", response_model=schemas.Run, summary="Get a run", responses=error_responses(404))
def get_run(run_id: str, db: Database = Depends(get_db)):
    """Status, progress and a summary of the results so far."""
    return run_or_404(db, run_id)


@router.get(
    "/runs/{run_id}/results",
    response_model=list[schemas.CaseResult],
    summary="Get a run's per-case results",
    responses=error_responses(404, 422),
)
def list_results(
    run_id: str,
    status: schemas.ResultStatus | None = None,
    db: Database = Depends(get_db),
    cases: CaseStore = Depends(get_cases),
):
    """One entry per finished case, in the order they ran. Available while the run is still going."""
    run_or_404(db, run_id)
    results = []
    for result in repo.list_results(db, run_id, status):
        case = cases.get(result["case_id"])
        results.append({**result, "name": case.name, "family": case.family, "n": case.n})
    return results


@router.post("/runs/{run_id}/cancel", response_model=schemas.Run, summary="Cancel a run", responses=error_responses(404, 409))
def cancel_run(run_id: str, db: Database = Depends(get_db)):
    """Stop a queued or running run. A running one stops after its current case; finished results are kept."""
    run = run_or_404(db, run_id)
    if not repo.set_run_status(db, run_id, "cancelled", only_if=repo.ACTIVE):
        raise ApiError(409, "RUN_NOT_ACTIVE", f"run is already {run['status']}")
    return repo.get_run(db, run_id)


@router.get(
    "/leaderboard",
    response_model=list[schemas.LeaderboardEntry],
    tags=["Leaderboard"],
    summary="Rank the bots",
    responses=error_responses(422),
)
def leaderboard(profile: schemas.Profile = "quick", db: Database = Depends(get_db)):
    """Each bot's latest completed run of this profile, ranked by cases passed, then total time."""
    return repo.leaderboard(db, profile)
