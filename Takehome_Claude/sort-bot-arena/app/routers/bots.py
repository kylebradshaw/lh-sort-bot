from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response

from .. import store
from ..deps import Svc
from ..errors import ApiError, not_found
from ..library import algorithms
from ..schemas import Algorithm, Bot, BotCreate, BotDetail, BotUpdate
from ..validation import check_source

router = APIRouter(tags=["bots"])


def load_bot(svc: Svc, bot_id: str) -> dict:
    bot = store.get_bot(svc.db, bot_id)
    if bot is None:
        raise not_found("bot", bot_id)
    return bot


@router.get("/algorithms", response_model=list[Algorithm], summary="Reference algorithms you can create a bot from")
def list_algorithms():
    return list(algorithms().values())


@router.post("/bots", response_model=BotDetail, status_code=201, summary="Submit a bot")
def create_bot(body: BotCreate, svc: Svc, response: Response):
    if body.algorithm is not None:
        reference = algorithms().get(body.algorithm)
        if reference is None:
            raise ApiError(422, "Unknown algorithm.", [{"field": "algorithm", "message": f"expected one of {sorted(algorithms())}"}])
        source = reference["source"]
    else:
        source = body.source
        check_source(source, svc.settings.max_source_bytes)
    bot = store.create_bot(
        svc.db, name=body.name, author=body.author, description=body.description, source=source, algorithm=body.algorithm
    )
    response.headers["Location"] = f"/bots/{bot['id']}"
    return bot


@router.get("/bots", response_model=list[Bot], summary="List bots")
def list_bots(
    svc: Svc,
    author: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return store.list_bots(svc.db, author=author, limit=limit, offset=offset)


@router.get("/bots/{bot_id}", response_model=BotDetail, summary="Get a bot, including its source")
def get_bot(bot_id: str, svc: Svc):
    return load_bot(svc, bot_id)


@router.patch("/bots/{bot_id}", response_model=BotDetail, summary="Update a bot (new source = new revision)")
def update_bot(bot_id: str, body: BotUpdate, svc: Svc):
    bot = load_bot(svc, bot_id)
    changes = body.model_dump(exclude_unset=True)
    if any(value is None for value in changes.values()):
        raise ApiError(422, "Fields cannot be set to null; omit them to leave them unchanged.")
    if "source" in changes:
        check_source(changes["source"], svc.settings.max_source_bytes)
    return store.update_bot(svc.db, bot, changes)


@router.delete("/bots/{bot_id}", status_code=204, summary="Delete a bot and its runs")
def delete_bot(bot_id: str, svc: Svc):
    load_bot(svc, bot_id)
    if store.has_active_runs(svc.db, bot_id):
        raise ApiError(409, "This bot has queued or running evaluations. Cancel them first.")
    store.delete_bot(svc.db, bot_id)
