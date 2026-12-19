"""Request and response models. These are the API contract (and the /docs page)."""

from __future__ import annotations

from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from . import policy

MAX_SOURCE_BYTES = 64 * 1024

Profile = Literal["quick", "standard", "full"]
RunStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
ResultStatus = Literal["passed", "wrong_output", "timeout", "crashed", "memory_exceeded"]
Size = Literal["small", "medium", "large"]
Family = Literal["distribution", "few_unique", "presorted", "random", "structured"]
BotSort = Literal["name", "created_at", "updated_at", "version"]
Order = Literal["asc", "desc"]

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class ErrorDetail(BaseModel):
    code: str = Field(description="Stable, machine-readable reason. Branch on this.", examples=["BOT_NOT_FOUND"])
    message: str = Field(description="Human-readable explanation.", examples=["no bot with id or name 'nope'"])
    details: Any = Field(default=None, description="Extra context, such as the list of invalid fields.")


class Error(BaseModel):
    """The shape of every non-2xx response."""

    error: ErrorDetail


def check_bot_source(source: str) -> str:
    """Static checks only: the code is never executed in the API process. See policy.py."""
    if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise ValueError(f"source is larger than {MAX_SOURCE_BYTES} bytes")
    problems = policy.check_source(source)
    if problems:
        raise ValueError("; ".join(problems))
    return source


# ---- bots -----------------------------------------------------------------
class BotCreate(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "name": "my-insertion-sort",
                    "description": "Insertion sort, written by hand",
                    "source": "def sort(arr):\n    for i in range(1, len(arr)):\n        value, j = arr[i], i - 1\n"
                    "        while j >= 0 and arr[j] > value:\n            arr[j + 1] = arr[j]\n            j -= 1\n"
                    "        arr[j + 1] = value\n    return arr\n",
                }
            ]
        }
    )

    name: str = Field(min_length=1, max_length=64, examples=["my-merge-sort"])
    description: str = Field(default="", max_length=500)
    source: str = Field(
        min_length=1,
        description="Python defining `sort(arr: list[int]) -> list[int]`, written in the sorting subset "
        "described by `GET /v1/rules`.",
        examples=["def sort(arr):\n    return sorted(arr)\n"],
    )

    _strip_name = field_validator("name")(lambda value: value.strip() or _fail("name must not be blank"))
    _check_source = field_validator("source")(check_bot_source)


class BotUpdate(BaseModel):
    """PATCH body: send only the fields you want to change."""

    model_config = ConfigDict(json_schema_extra={"examples": [{"description": "Now with a better description"}]})

    name: str | None = Field(default=None, min_length=1, max_length=64)
    description: str | None = Field(default=None, max_length=500)
    source: str | None = Field(default=None, min_length=1)

    _strip_name = field_validator("name")(lambda value: value if value is None else value.strip() or _fail("name must not be blank"))
    _check_source = field_validator("source")(lambda value: value if value is None else check_bot_source(value))

    @model_validator(mode="after")
    def _not_empty(self) -> "BotUpdate":
        if not self.model_fields_set:
            raise ValueError("send at least one of: name, description, source")
        return self


class BotSummary(BaseModel):
    id: str
    name: str
    description: str
    version: int
    created_at: str
    updated_at: str


class Bot(BotSummary):
    source: str


# ---- runs -----------------------------------------------------------------
class RunCreate(BaseModel):
    model_config = ConfigDict(json_schema_extra={"examples": [{"profile": "quick", "repeats": 3, "timeout_ms": 5000}]})

    profile: Profile | None = Field(
        default=None,
        description="quick = small file (19 cases), standard = small + medium (38), full = all 57. Default: quick.",
    )
    case_ids: list[str] | None = Field(
        default=None, min_length=1, max_length=57, description="Run exactly these cases instead of a profile."
    )
    repeats: int = Field(default=3, ge=1, le=10, description="Timed sort() calls per case; the median is reported.")
    timeout_ms: int = Field(default=5000, ge=100, le=30000, description="Time limit per case.")

    @model_validator(mode="after")
    def _one_selector(self) -> "RunCreate":
        if self.profile and self.case_ids:
            raise ValueError("send either profile or case_ids, not both")
        return self


class Progress(BaseModel):
    done: int
    total: int


class RunSummary(BaseModel):
    passed: int = 0
    wrong_output: int = 0
    timeout: int = 0
    crashed: int = 0
    memory_exceeded: int = 0
    total_time_ms: float = Field(default=0, description="Sum of time_ms over passed cases.")


class Run(BaseModel):
    id: str
    bot_id: str
    bot_version: int
    profile: Profile | None
    repeats: int
    timeout_ms: int
    status: RunStatus
    error: str | None = Field(description="Set only when status is `failed`: a server problem, not a bot problem.")
    progress: Progress
    summary: RunSummary
    created_at: str
    started_at: str | None
    finished_at: str | None


class CaseResult(BaseModel):
    case_id: str
    name: str
    family: Family
    n: int
    status: ResultStatus
    time_ms: float | None = Field(description="Median of times_ms. Null unless the case passed.")
    times_ms: list[float]
    error: str | None


# ---- sort now -------------------------------------------------------------
class SortResult(BaseModel):
    """What one bot did with one test case just now. Nothing is stored."""

    bot_id: str
    bot_name: str
    bot_version: int
    case_id: str
    name: str
    family: Family
    description: str = Field(description="What this test case looks like.")
    n: int = Field(description="How many numbers the case has.")
    status: ResultStatus
    time_ms: float | None = Field(description="Median of times_ms. Null unless the bot passed.")
    times_ms: list[float]
    error: str | None = Field(description="Why the bot did not pass. Null if it passed.")
    input_preview: list[int] = Field(description="The first 20 values of the input.")
    output_preview: list[int] | None = Field(
        description="The first 20 values the bot returned, right or wrong. Null if it returned nothing (timeout, crash)."
    )
    output: list[int] | None = Field(default=None, description="Everything the bot returned, only with ?include_output=true.")


# ---- cases ----------------------------------------------------------------
class Case(BaseModel):
    id: str
    size: Size
    line: int
    name: str
    family: Family
    description: str
    n: int


class CaseDetail(Case):
    preview: list[int] = Field(description="The first 20 values.")
    values: list[int] | None = Field(default=None, description="The whole array, only with ?include_values=true.")


# ---- rules ----------------------------------------------------------------
class Rules(BaseModel):
    summary: str
    max_source_bytes: int
    allowed_imports: list[str]
    allowed_builtins: list[str]
    allowed_attributes: list[str]
    not_allowed: list[str]


# ---- leaderboard ----------------------------------------------------------
class LeaderboardEntry(BaseModel):
    rank: int
    bot_id: str
    bot_name: str
    bot_version: int
    run_id: str
    passed: int
    total: int
    total_time_ms: float


def _fail(message: str):
    raise ValueError(message)
