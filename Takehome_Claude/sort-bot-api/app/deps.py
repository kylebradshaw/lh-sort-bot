"""Shared request dependencies: the long-lived objects built in main.create_app."""

from __future__ import annotations

from fastapi import Request

from .cases import CaseStore
from .db import Database
from .evaluator import Evaluator


def get_db(request: Request) -> Database:
    return request.app.state.db


def get_cases(request: Request) -> CaseStore:
    return request.app.state.cases


def get_evaluator(request: Request) -> Evaluator:
    return request.app.state.evaluator
