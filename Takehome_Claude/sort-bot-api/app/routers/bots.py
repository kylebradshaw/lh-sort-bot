"""CRUD for bots. A bot is a named piece of Python that defines `sort(arr)`."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response

from .. import policy, repo, schemas
from ..db import Database
from ..deps import get_db
from ..errors import ApiError, error_responses

router = APIRouter(prefix="/bots", tags=["Bots"])
rules_router = APIRouter(tags=["Bots"])

# Anywhere a bot appears in a path, its id or its name works: /v1/bots/merge-sort
# The API reference offers the current names as a dropdown (see main.with_current_choices).
BotRef = Annotated[str, Path(description="The bot's name, or its id.", examples=["merge-sort"])]


def bot_or_404(db: Database, ref: str) -> dict:
    bot = repo.get_bot(db, ref)
    if bot is None:
        raise ApiError(404, "BOT_NOT_FOUND", f"no bot with id or name {ref!r}")
    return bot


def refuse_if_busy(db: Database, bot_id: str) -> None:
    if repo.has_active_run(db, bot_id):
        raise ApiError(409, "BOT_BUSY", "this bot has a run in progress; wait for it or cancel it first")


@router.post("", response_model=schemas.Bot, status_code=201, summary="Create a bot", responses=error_responses(409, 422))
def create_bot(body: schemas.BotCreate, response: Response, db: Database = Depends(get_db)):
    """Submit Python that defines `sort(arr)`. The code is checked against the rules but not run yet."""
    try:
        bot = repo.create_bot(db, body.name, body.description, body.source)
    except repo.NameTaken:
        raise ApiError(409, "BOT_NAME_TAKEN", f"a bot named {body.name!r} already exists") from None
    response.headers["Location"] = f"/v1/bots/{bot['id']}"
    return bot


@router.get("", response_model=schemas.Page[schemas.BotSummary], summary="List bots", responses=error_responses(422))
def list_bots(
    sort: schemas.BotSort = "created_at",
    order: schemas.Order = "asc",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Database = Depends(get_db),
):
    """Every bot, without its source. To rank bots by how well they sort, use the leaderboard."""
    items, total = repo.list_bots(db, limit, offset, sort, order)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/{bot}", response_model=schemas.Bot, summary="Get a bot", responses=error_responses(404))
def get_bot(bot: BotRef, db: Database = Depends(get_db)):
    """One bot, including its source code."""
    return bot_or_404(db, bot)


@router.patch("/{bot}", response_model=schemas.Bot, summary="Update a bot", responses=error_responses(404, 409, 422))
def update_bot(bot: BotRef, body: schemas.BotUpdate, db: Database = Depends(get_db)):
    """Change only the fields you send. Changing `source` raises the bot's `version` by one."""
    found = bot_or_404(db, bot)
    refuse_if_busy(db, found["id"])
    try:
        return repo.update_bot(db, found["id"], body.model_dump(exclude_unset=True))
    except repo.NameTaken:
        raise ApiError(409, "BOT_NAME_TAKEN", f"a bot named {body.name!r} already exists") from None


@router.delete("/{bot}", status_code=204, summary="Delete a bot", responses=error_responses(404, 409))
def delete_bot(bot: BotRef, db: Database = Depends(get_db)):
    """Deletes the bot together with its runs and results."""
    found = bot_or_404(db, bot)
    refuse_if_busy(db, found["id"])
    repo.delete_bot(db, found["id"])


@rules_router.get("/rules", response_model=schemas.Rules, summary="What bot code may contain")
def get_rules():
    """Anything not listed here is rejected when the bot is submitted."""
    return {
        "summary": "A bot is Python that defines sort(arr) using only the syntax, imports, builtins and attributes listed here.",
        "max_source_bytes": schemas.MAX_SOURCE_BYTES,
        "allowed_imports": list(policy.ALLOWED_IMPORTS),
        "allowed_builtins": list(policy.ALLOWED_BUILTINS),
        "allowed_attributes": sorted(policy.ALLOWED_ATTRIBUTES),
        "not_allowed": [
            "any other import, builtin or attribute",
            "names or attributes that start with an underscore",
            "classes, try/except, raise, with, global, generators, decorators, f-strings, async",
            "assigning to attributes (for example random.seed = ...)",
        ],
    }
