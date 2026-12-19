"""Shared services, created once at startup and handed to routes."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from .cases import CaseStore
from .config import Settings
from .db import Database
from .evaluator import Evaluator


@dataclass
class Services:
    settings: Settings
    db: Database
    cases: CaseStore
    evaluator: Evaluator


def get_services(request: Request) -> Services:
    return request.app.state.services


Svc = Annotated[Services, Depends(get_services)]
