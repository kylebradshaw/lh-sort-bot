"""Request and response models, plus the submit-time check on bot source."""

import ast
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

SuiteName = Literal["small", "medium", "large"]
Status = Literal["ok", "wrong_output", "error", "timeout", "skipped"]
STATUSES: tuple[str, ...] = ("ok", "wrong_output", "error", "timeout", "skipped")


class BotIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    source: str = Field(min_length=1, description="Python source that defines sort(arr) and returns the sorted list")

    @field_validator("name")
    @classmethod
    def blank_name_means_none(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return value.strip()


class Bot(BaseModel):
    id: int
    name: str
    source: str
    version: int
    created_at: datetime
    updated_at: datetime


class BotCreated(Bot):
    edit_token: str = Field(description="Shown once. Send it as a bearer token to PUT or DELETE this bot.")


class EvaluationIn(BaseModel):
    suites: list[SuiteName] | None = Field(default=None, min_length=1)


class CaseResult(BaseModel):
    suite: SuiteName
    line: int
    size: int
    status: Status
    time_ms: float | None = Field(description="The sort() call only, measured in the harness")
    wall_ms: float | None = Field(description="The whole subprocess, measured by the server")
    ratio: float | None = Field(description="time_ms divided by the sorted() baseline; null unless ok")
    detail: str = ""


class SuiteSummary(BaseModel):
    cases: int
    passed: int
    time_ms: float | None
    score: float | None


class Summary(BaseModel):
    suites: list[SuiteName]
    cases: int
    passed: int
    by_status: dict[Status, int]
    total_time_ms: float | None
    score: float | None
    by_suite: dict[SuiteName, SuiteSummary]


class Evaluation(BaseModel):
    id: int
    bot_id: int
    bot_version: int
    suites: list[SuiteName]
    created_at: datetime
    summary: Summary
    results: list[CaseResult]


class Health(BaseModel):
    status: str
    bots: int
    evaluations: int
    cases_loaded: int
    evaluator_busy: bool


def check_source(source: str, max_bytes: int) -> str | None:
    """Return why the source is not acceptable, or None. Parses the code; never runs it."""
    try:
        encoded = source.encode("utf-8")
    except UnicodeEncodeError:
        return "source is not valid UTF-8 text"
    if len(encoded) > max_bytes:
        return f"source is {len(encoded)} bytes; the limit is {max_bytes}"
    if "\x00" in source:
        return "source holds a NUL character"
    try:
        ast.parse(source)
    except SyntaxError as exc:
        return f"source is not valid Python: {exc.msg} (line {exc.lineno})"
    except (ValueError, RecursionError, MemoryError) as exc:
        return f"source cannot be parsed: {type(exc).__name__}"
    return None
