"""One error shape for the whole API.

Every non-2xx response looks like:

    {"error": {"code": "BOT_NOT_FOUND", "message": "...", "details": ...}}

Clients branch on `code` (stable), people read `message` (free to change).
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: object = None):
        self.status, self.code, self.message, self.details = status, code, message, details


_MEANING = {404: "Not found", 409: "Conflict with the current state", 422: "Invalid request"}


def error_responses(*statuses: int) -> dict:
    """OpenAPI documentation for the error statuses a route can return (always the same shape)."""
    from .schemas import Error

    return {status: {"model": Error, "description": _MEANING[status]} for status in statuses}


def _body(code: str, message: str, details: object = None) -> dict:
    return {"error": {"code": code, "message": message, "details": details}}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    def api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(_body(exc.code, exc.message, exc.details), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"field": ".".join(str(part) for part in err["loc"][1:]), "problem": err["msg"].removeprefix("Value error, ")}
            for err in exc.errors()
        ]
        return JSONResponse(_body("VALIDATION_ERROR", "request is invalid", details), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    def http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        # Unknown routes and wrong methods, so they use the same envelope too.
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "HTTP_ERROR")
        return JSONResponse(_body(code, str(exc.detail)), status_code=exc.status_code)
