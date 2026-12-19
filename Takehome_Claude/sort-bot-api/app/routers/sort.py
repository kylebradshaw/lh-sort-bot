"""Sort now: one bot, one test case, the answer in the response.

This is the quick way to see a bot work. The bot goes through exactly the same
sandbox as in a run (policy check, limits, timing, verification), but nothing is
stored, so trying a bot never changes the leaderboard. For a whole file, and for
results that are kept, start a run instead.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from .. import schemas
from ..cases import CATALOG, CaseStore
from ..db import Database
from ..deps import get_cases, get_db, get_evaluator
from ..errors import ApiError, error_responses
from ..evaluator import Evaluator
from .bots import BotRef, bot_or_404

router = APIRouter(tags=["Sort now"])

PREVIEW = 20
SHAPES = ", ".join(f"`{line:02d}` {name}" for line, (name, _, _) in enumerate(CATALOG, start=1))


@router.post(
    "/bots/{bot}/sort",
    response_model=schemas.SortResult,
    summary="Sort one test case with a bot, now",
    responses=error_responses(404, 422),
)
def sort_now(
    bot: BotRef,
    case: str = Query(
        description=f"The test case to sort, as `size-shape`. Sizes: `small`, `medium`, `large`. Shapes: {SHAPES}.",
        examples=["small-04"],
    ),
    repeats: int = Query(3, ge=1, le=10, description="Timed sort() calls; the median is reported."),
    timeout_ms: int = Query(5000, ge=100, le=10000, description="Time limit for one sort() call."),
    include_output: bool = Query(False, description="Also return the whole output (up to 500,000 numbers)."),
    db: Database = Depends(get_db),
    cases: CaseStore = Depends(get_cases),
    evaluator: Evaluator = Depends(get_evaluator),
):
    """Runs the bot on the case and waits for the answer: whether it passed, how long it took, and what it returned.

    The response always has status `200` when the request itself was fine. A bot that is wrong, slow or broken is
    reported in `status` and `error`. If a run is in progress, this waits for that run's current case to finish first,
    so the two never distort each other's timings.
    """
    found = bot_or_404(db, bot)
    chosen = cases.get(case)
    if chosen is None:
        raise ApiError(422, "UNKNOWN_CASE", "this case id does not exist; ids look like small-01 .. large-19", [case])

    outcome = evaluator.measure(found["source"], chosen, repeats=repeats, timeout_ms=timeout_ms)
    return {
        "bot_id": found["id"], "bot_name": found["name"], "bot_version": found["version"],
        "case_id": chosen.id, "name": chosen.name, "family": chosen.family, "description": chosen.description, "n": chosen.n,
        "status": outcome.status, "time_ms": outcome.time_ms, "times_ms": outcome.times_ms, "error": outcome.error,
        "input_preview": chosen.values[:PREVIEW],
        "output_preview": None if outcome.output is None else outcome.output[:PREVIEW],
        "output": outcome.output if include_output else None,
    }  # fmt: skip
