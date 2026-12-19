"""API contracts. These Pydantic models are the public shape of the service;
the OpenAPI document at /docs is generated from them."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

Name = Annotated[str, Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9][A-Za-z0-9 _.\-]*$")]
INT64 = 2**63

SuiteName = Literal["small", "medium", "large", "custom"]
RunStatus = Literal["queued", "running", "completed", "cancelled", "failed"]
ResultStatus = Literal["passed", "wrong_output", "timeout", "error", "crashed"]

EXAMPLE_SOURCE = "def sort(arr):\n    return sorted(arr)\n"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # typos in field names are errors, not silently ignored


# ---- bots -----------------------------------------------------------------
class BotCreate(Strict):
    """Provide `source` (your own code) or `algorithm` (a reference implementation), not both."""

    name: Name = Field(examples=["my-first-bot"])
    author: str = Field("anonymous", min_length=1, max_length=60)
    description: str = Field("", max_length=500)
    source: str | None = Field(None, description="Python source defining `sort(arr)`.", examples=[EXAMPLE_SOURCE])
    algorithm: str | None = Field(None, description="Name from GET /algorithms.", examples=["merge_sort"])

    @model_validator(mode="after")
    def _one_of(self):
        if (self.source is None) == (self.algorithm is None):
            raise ValueError("provide exactly one of `source` or `algorithm`")
        return self


class BotUpdate(Strict):
    """Partial update. Changing `source` creates a new revision; old runs keep pointing at the old one."""

    name: Name | None = None
    author: str | None = Field(None, min_length=1, max_length=60)
    description: str | None = Field(None, max_length=500)
    source: str | None = None


class Bot(BaseModel):
    id: str
    name: str
    author: str
    description: str
    algorithm: str | None = Field(description="Reference algorithm this bot was created from, if any.")
    revision: int = Field(description="Increments every time the source changes.")
    source_sha256: str
    created_at: str
    updated_at: str


class BotDetail(Bot):
    source: str


class Algorithm(BaseModel):
    name: str
    summary: str
    source: str


# ---- cases ----------------------------------------------------------------
class Finding(BaseModel):
    code: Literal["healthy", "inverted", "outliers", "fractured", "low_entropy", "chaotic"]
    finding: str
    treatment: str
    ideal_cost: str


class Vitals(BaseModel):
    n: int
    min: int | None
    max: int | None
    distinct: int
    inversions: int = Field(description="Pairs out of order. 0 means sorted.")
    inversion_ratio: float
    runs: int = Field(description="Maximal non-decreasing runs. 1 means sorted.")
    monotone_runs: int = Field(description="Maximal runs in either direction.")
    rem: int = Field(description="Fewest elements to remove to leave a sorted array.")
    health: float = Field(description="100 = sorted, about 50 = random, 0 = strictly reversed.")


class Case(BaseModel):
    id: str
    suite: SuiteName
    index: int | None = Field(description="Line number in the provided file (0-18). The same index across suites is the same shape at a different size.")
    family: str | None
    name: str
    description: str
    origin: Literal["provided", "custom"]
    derived_from: str | None
    recipe: list[dict[str, Any]] | None
    n: int
    sha256: str
    vitals: Vitals
    diagnosis: list[Finding] = Field(description="Primary finding first.")
    preview: list[list[int]] = Field(description="[min, max] per bucket, at most 160 buckets: enough to draw the shape.")
    created_at: str | None


class AuditFinding(BaseModel):
    code: Literal["duplicate_case", "size_mismatch", "coverage_gap"]
    severity: Literal["warning", "info"]
    case_ids: list[str]
    finding: str
    recommendation: str


class Derive(Strict):
    source: str = Field(alias="from", description="Id of the case to start from.", examples=["small-03"])
    steps: list[dict[str, Any]] = Field(
        max_length=20, description="Operations from GET /cases/ops, applied in order.", examples=[[{"op": "sort"}, {"op": "swap_pairs", "count": 5, "seed": 1}]]
    )
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class CaseCreate(Strict):
    """Provide `values` (your own array) or `derive` (a recipe applied to an existing case)."""

    name: Name = Field(examples=["quicksort-killer"])
    description: str = Field("", max_length=500)
    values: list[Annotated[StrictInt, Field(ge=-INT64, lt=INT64)]] | None = None
    derive: Derive | None = None

    @model_validator(mode="after")
    def _one_of(self):
        if (self.values is None) == (self.derive is None):
            raise ValueError("provide exactly one of `values` or `derive`")
        return self


class Preview(Strict):
    """Dry run of a recipe: returns vitals and preview without saving anything."""

    derive: Derive


class CaseValues(BaseModel):
    case_id: str
    offset: int
    limit: int
    total: int
    values: list[int]


class Op(BaseModel):
    name: str
    kind: Literal["damage", "repair", "shape"]
    summary: str
    params: dict[str, str]


# ---- runs -----------------------------------------------------------------
class RunCreate(Strict):
    bot_id: str
    suites: list[SuiteName] | None = Field(None, description="Run every case in these suites. Defaults to ['small'].")
    case_ids: list[str] | None = Field(None, max_length=200, description="Or run exactly these cases.")
    timeout_s: float | None = Field(None, gt=0, le=60, description="Wall-clock limit per case.")
    repetitions: int | None = Field(None, ge=1, le=20, description="Max timed repetitions per case; the best is reported.")

    @model_validator(mode="after")
    def _not_both(self):
        if self.suites is not None and self.case_ids is not None:
            raise ValueError("provide `suites` or `case_ids`, not both")
        return self


class CaseResult(BaseModel):
    case_id: str
    status: ResultStatus
    best_ns: int | None = Field(description="Fastest repetition, in nanoseconds. Null unless passed.")
    median_ns: int | None
    repetitions: int
    wall_ms: int | None = Field(description="Whole process, including interpreter start and input loading.")
    peak_kb: int | None
    detail: str | None = Field(description="Why it did not pass: the mismatch, exception or limit.")


class RunSummary(BaseModel):
    total: int
    done: int
    passed: int
    failed: int
    total_best_ns: int = Field(description="Sum of best_ns over passed cases.")


class Run(BaseModel):
    id: str
    bot_id: str
    bot_revision: int
    status: RunStatus
    case_ids: list[str]
    timeout_s: float
    repetitions: int
    error: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None
    summary: RunSummary


class RunDetail(Run):
    results: list[CaseResult]


# ---- insights -------------------------------------------------------------
class Cell(BaseModel):
    status: ResultStatus
    best_ns: int | None
    ratio: float | None = Field(description="best_ns divided by the fastest bot's best_ns on this case.")


class LeaderboardEntry(BaseModel):
    rank: int
    bot_id: str
    name: str
    author: str
    revision: int
    passed: int
    attempted: int
    total_best_ns: int
    score: float | None = Field(description="Geometric mean of `ratio` over passed cases. 1.0 = fastest everywhere.")
    cells: dict[str, Cell]


class Leaderboard(BaseModel):
    suite: SuiteName
    case_ids: list[str]
    entries: list[LeaderboardEntry]


class FamilyProfile(BaseModel):
    index: int
    family: str
    health: float
    points: dict[str, Cell | None] = Field(description="Latest result per suite.")
    exponent: float | None = Field(description="Empirical k in time ~ n^k, fitted across the sizes that passed.")


class BotProfile(BaseModel):
    bot_id: str
    revision: int
    families: list[FamilyProfile]
    adaptivity: float | None = Field(description="Time on random data divided by time on sorted data at the same size. >1 means the bot exploits healthy input.")
    strongest: str | None
    weakest: str | None


class Trace(BaseModel):
    bot_id: str
    revision: int
    case_id: str
    n: int
    values: list[int] = Field(description="The (downsampled) input the bot was given.")
    status: ResultStatus
    detail: str | None
    comparisons: int | None
    reads: int | None
    writes: int | None
    in_place: bool | None
    truncated: bool | None
    events: list[list[int]] = Field(description="[0, i] = read index i; [1, i, v] = write v at index i.")
