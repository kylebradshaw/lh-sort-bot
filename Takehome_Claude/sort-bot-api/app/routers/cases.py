"""Read-only catalog of the 57 provided test cases."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query

from .. import schemas
from ..cases import CaseStore
from ..deps import get_cases
from ..errors import ApiError, error_responses

router = APIRouter(prefix="/cases", tags=["Cases"])


@router.get("", response_model=list[schemas.Case], summary="List test cases", responses=error_responses(422))
def list_cases(
    size: schemas.Size | None = None,
    family: schemas.Family | None = None,
    cases: CaseStore = Depends(get_cases),
):
    """The 57 provided arrays: 19 shapes in three sizes."""
    return cases.list(size, family)


@router.get(
    "/{case_id}",
    response_model=schemas.CaseDetail,
    response_model_exclude_none=True,
    summary="Get a test case",
    responses=error_responses(404, 422),
)
def get_case(
    case_id: str = Path(examples=["small-14"]),
    include_values: bool = Query(False, description="Also return the whole array (up to 500,000 numbers)."),
    cases: CaseStore = Depends(get_cases),
):
    """A case's description and its first 20 values."""
    case = cases.get(case_id)
    if case is None:
        raise ApiError(404, "CASE_NOT_FOUND", f"no case with id {case_id}; ids look like small-01 .. large-19")
    return schemas.CaseDetail(
        id=case.id, size=case.size, line=case.line, name=case.name, family=case.family,
        description=case.description, n=case.n, preview=case.values[:20],
        values=case.values if include_values else None,
    )  # fmt: skip
