"""Request and response models, plus the submit-time check on bot source."""

import ast
from datetime import datetime
from typing import Annotated, Literal

from fastapi import Path, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator

# New Suite add here
SuiteName = Literal["small", "medium", "large"]
Status = Literal["ok", "wrong_output", "error", "timeout", "skipped"]
STATUSES: tuple[str, ...] = ("ok", "wrong_output", "error", "timeout", "skipped")

# Path parameters. The docs pages fill in the example before a test request.
BotId = Annotated[int, Path(description="The bot's id", examples=[1])]
EvaluationId = Annotated[int, Path(description="The evaluation's id", examples=[1])]

# Query parameters of GET /evaluations. They have no example, so the docs pages send no filter by default.
PageVersion = Annotated[
    int, Query(ge=1, le=2, description="Which page a browser gets: 1 is the ranking, 2 is the bot by suite table")
]
SuitesFilter = Annotated[
    str | None,
    Query(description="Keep the evaluations that ran exactly these suites, comma-separated: `small` or `small,medium`"),
]
BotFilter = Annotated[int | None, Query(description="Keep the evaluations of this bot")]


class Error(BaseModel):
    detail: str


class BotIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(
        default=None,
        max_length=80,
        description="A label. Not unique. The server picks one when it is omitted.",
        examples=["builtin"],
    )
    source: str = Field(
        min_length=1,
        description="Python source that defines sort(arr) and returns the sorted list. UTF-8, at most 100 KB.",
        examples=["def sort(arr):\n    return sorted(arr)\n"],
    )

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
    version: int = Field(description="Starts at 1 and goes up each time the source changes")
    created_at: datetime
    updated_at: datetime


class BotCreated(Bot):
    edit_token: str = Field(description="Shown once. Send it as a bearer token to PUT or DELETE this bot.")


class EvaluationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suites: list[SuiteName] | None = Field(
        default=None,
        min_length=1,
        description="Which input suites to run. All three when omitted.",
        examples=[["small"]],
    )


class CaseResult(BaseModel):
    suite: SuiteName
    line: int = Field(description="Line number of the case in the suite's input file")
    size: int = Field(description="Number of elements in the input")
    status: Status
    time_ms: float | None = Field(description="The sort() call only, measured in the harness")
    wall_ms: float | None = Field(description="The whole subprocess, measured by the server")
    ratio: float | None = Field(description="time_ms divided by the sorted() baseline; null unless ok")
    detail: str = Field(default="", description="Why the case is not ok; empty when it is")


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
    total_time_ms: float | None = Field(description="Sum of time_ms; null unless every case passed")
    score: float | None = Field(
        description="Geometric mean of ratio: 1.0 matches sorted(), lower is better; null unless every case passed"
    )
    by_suite: dict[SuiteName, SuiteSummary]


class Evaluation(BaseModel):
    id: int
    bot_id: int
    bot_version: int = Field(description="The version of the bot that this evaluation measured")
    suites: list[SuiteName]
    created_at: datetime
    summary: Summary
    results: list[CaseResult]


class EvaluationRow(BaseModel):
    """One evaluation without its per-case results, for lists that compare bots."""

    id: int
    bot_id: int
    bot_name: str
    bot_version: int
    source: str = Field(description="The source this evaluation ran; a later PUT does not change it")
    suites: list[SuiteName]
    created_at: datetime
    summary: Summary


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
