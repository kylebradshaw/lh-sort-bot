from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, Query, Response
from fastapi.responses import FileResponse

from .. import store
from ..deps import Svc
from ..errors import ApiError, not_found
from ..schemas import AuditFinding, Case, CaseCreate, CaseValues, Op, Preview, SuiteName
from ..transforms import OPS, RecipeError, apply_recipe
from ..vitals import compute_vitals, diagnose, preview

router = APIRouter(tags=["cases"])


def load_case(svc: Svc, case_id: str) -> dict:
    case = svc.cases.get(case_id)
    if case is None:
        raise not_found("case", case_id)
    return case


def derive_values(svc: Svc, derive) -> list[int]:
    if svc.cases.get(derive.source) is None:
        raise ApiError(422, "Unknown base case.", [{"field": "derive.from", "message": f"no case with id {derive.source!r}"}])
    try:
        return apply_recipe(svc.cases.values(derive.source), derive.steps)
    except RecipeError as exc:
        raise ApiError(422, "Invalid recipe.", [{"field": f"derive.steps.{exc.step}", "message": str(exc)}]) from None


@router.get("/cases/ops", response_model=list[Op], summary="Operations available to recipes")
def list_ops():
    return [{"name": name, **{k: spec[k] for k in ("kind", "summary", "params")}} for name, spec in OPS.items()]


@router.get(
    "/cases/audit",
    response_model=list[AuditFinding],
    summary="Is the benchmark itself healthy?",
    description="Case vitals describe one array. This audits the *suite*: duplicates that double-count a shape, "
    "cases whose size does not match their suite, and edge cases nobody is testing.",
)
def audit(svc: Svc):
    cases = svc.cases.list()
    findings = []
    by_hash: dict[str, list[str]] = {}
    for case in cases:
        by_hash.setdefault(case["sha256"], []).append(case["id"])
    for ids in by_hash.values():
        if len(ids) > 1:
            findings.append(
                {
                    "code": "duplicate_case",
                    "severity": "warning",
                    "case_ids": ids,
                    "finding": f"{' and '.join(ids)} contain exactly the same array.",
                    "recommendation": "Score the shape once, or a bot that caches by content gets a free win.",
                }
            )
    for suite in ("small", "medium", "large"):
        sizes = [c["n"] for c in cases if c["suite"] == suite]
        if not sizes:
            continue
        typical = max(set(sizes), key=sizes.count)
        odd = [c["id"] for c in cases if c["suite"] == suite and c["n"] != typical]
        if odd:
            findings.append(
                {
                    "code": "size_mismatch",
                    "severity": "info",
                    "case_ids": odd,
                    "finding": f"Suite {suite!r} is nominally n={typical}, but these cases are a different size.",
                    "recommendation": "Never compare raw times across cases; normalise by n or compare bots case by case.",
                }
            )
    gaps = {
        "an empty array": any(c["n"] == 0 for c in cases),
        "a single-element array": any(c["n"] == 1 for c in cases),
        "negative numbers": any(c["n"] and c["vitals"]["min"] < 0 for c in cases),
        "an all-equal array": any(c["n"] > 1 and c["vitals"]["distinct"] == 1 for c in cases),
    }
    missing = [what for what, covered in gaps.items() if not covered]
    if missing:
        findings.append(
            {
                "code": "coverage_gap",
                "severity": "info",
                "case_ids": [],
                "finding": "No case contains " + ", ".join(missing) + ".",
                "recommendation": "Add custom cases (POST /cases) for the edges the provided data never exercises.",
            }
        )
    return findings


@router.post(
    "/cases/preview",
    response_model=Case,
    response_model_exclude={"id", "sha256", "created_at"},
    summary="Dry-run a recipe: see the vitals without saving",
)
def preview_case(body: Preview, svc: Svc):
    values = derive_values(svc, body.derive)
    vitals = compute_vitals(values)
    return {
        "id": "", "suite": "custom", "index": None, "family": None, "name": "preview", "description": "",
        "origin": "custom", "derived_from": body.derive.source, "recipe": body.derive.steps, "n": len(values),
        "sha256": "", "vitals": vitals, "diagnosis": diagnose(vitals), "preview": preview(values), "created_at": None,
    }  # fmt: skip


@router.get("/cases", response_model=list[Case], summary="List test cases with vitals and diagnosis")
def list_cases(svc: Svc, suite: SuiteName | None = None, diagnosis: str | None = Query(None, description="Filter by primary diagnosis code.")):
    cases = svc.cases.list(suite)
    if diagnosis:
        cases = [c for c in cases if c["diagnosis"][0]["code"] == diagnosis]
    return cases


@router.post("/cases", response_model=Case, status_code=201, summary="Create a custom case (upload or derive)")
def create_case(body: CaseCreate, svc: Svc, response: Response):
    values = body.values if body.values is not None else derive_values(svc, body.derive)
    if len(values) > svc.settings.max_custom_case_len:
        raise ApiError(413, f"Arrays are limited to {svc.settings.max_custom_case_len} elements.")
    meta = svc.cases.add_custom(
        store.new_id("case"),
        values,
        {
            "name": body.name,
            "description": body.description,
            "origin": "custom",
            "derived_from": body.derive.source if body.derive else None,
            "recipe": body.derive.steps if body.derive else None,
            "created_at": store.now(),
        },
    )
    store.save_custom_case(svc.db, meta)
    response.headers["Location"] = f"/cases/{meta['id']}"
    return meta


@router.get("/cases/{case_id}", response_model=Case, summary="Get one case")
def get_case(case_id: str, svc: Svc):
    return load_case(svc, case_id)


@router.get(
    "/cases/{case_id}/values",
    response_model=CaseValues,
    summary="Read the array itself, a page at a time",
    description="JSON pages by default. Send `Accept: application/octet-stream` to download the whole array as raw "
    "little-endian int64 (8 bytes per element; HTTP range requests are supported).",
)
def get_values(
    case_id: str,
    svc: Svc,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=10_000)] = 1_000,
    accept: Annotated[str | None, Header()] = None,
):
    case = load_case(svc, case_id)
    if accept and "application/octet-stream" in accept:
        return FileResponse(svc.cases.path(case_id), media_type="application/octet-stream", filename=f"{case_id}.i64")
    with svc.cases.path(case_id).open("rb") as fh:
        fh.seek(offset * 8)
        from ..cases import from_bytes

        values = from_bytes(fh.read(limit * 8))
    return {"case_id": case_id, "offset": offset, "limit": limit, "total": case["n"], "values": values}


@router.delete("/cases/{case_id}", status_code=204, summary="Delete a custom case")
def delete_case(case_id: str, svc: Svc):
    case = load_case(svc, case_id)
    if case["origin"] != "custom":
        raise ApiError(403, "Provided test cases are read-only.")
    svc.cases.remove(case_id)
    store.delete_custom_case(svc.db, case_id)
