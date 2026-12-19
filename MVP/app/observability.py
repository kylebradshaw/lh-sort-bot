"""Logging, the request id, and the catch-all 500 response."""

import logging
import time
import uuid
from contextvars import ContextVar

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger("sortbot")
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


def setup_logging(level: str) -> None:
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(handler)
    logger.setLevel(level.upper())


def log_event(event: str, level: int = logging.INFO, **fields: object) -> None:
    """Write one key=value line. Never pass bot source or tokens here."""
    pairs = " ".join(f"{key}={value}" for key, value in fields.items())
    logger.log(level, "%s %s request_id=%s", event, pairs, request_id_var.get())


def install(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Same shape as the FastAPI default, without echoing the input: a source can be
        # 100 KB, and text that is not valid UTF-8 cannot be written back as JSON.
        errors = [{"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"detail": errors})

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        request_id = uuid.uuid4().hex[:12]
        request_id_var.set(request_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled_error path=%s request_id=%s", request.url.path, request_id)
            response = JSONResponse(
                status_code=500,
                content={"detail": "Internal Server Error", "request_id": request_id},
            )
        response.headers["X-Request-ID"] = request_id
        log_event(
            "request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=round((time.perf_counter() - start) * 1000, 1),
        )
        return response
