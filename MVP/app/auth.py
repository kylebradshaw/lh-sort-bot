"""Edit tokens for bots and suites, the local-only guard, and the security headers.

A token proves ownership of one bot or one suite; it does not identify a person.
"""

import hashlib
import hmac
import secrets

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import SUITE_NAMES
from .models import BotId, SuiteNameParam

_bearer = HTTPBearer(auto_error=False, description="The edit_token returned by POST /bots or POST /suites")

# No other site may frame these pages: /scalar shares an origin with the API, so a framed copy
# would pass the Origin check. no-store keeps the edit token out of any cache.
SECURITY_HEADERS = {
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> tuple[str, str]:
    """Return (token, hash). The caller shows the token once and stores only the hash."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def verify_token(token: str, token_hash: str) -> bool:
    return hmac.compare_digest(hash_token(token), token_hash)


def require_owner(
    bot_id: BotId,
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    token_hash = request.app.state.store.token_hash(bot_id)
    if token_hash is None:
        raise HTTPException(404, "Bot not found")
    if credentials is None:
        raise HTTPException(401, "Edit token required", headers={"WWW-Authenticate": "Bearer"})
    if not verify_token(credentials.credentials, token_hash):
        raise HTTPException(403, "Wrong edit token for this bot")


def require_suite_owner(
    name: SuiteNameParam,
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    """Check the suite's edit token. Returns the token hash that matched, for the delete to check again."""
    if name in SUITE_NAMES:
        raise HTTPException(403, "A built-in suite cannot be deleted")
    token_hash = request.app.state.store.suite_token_hash(name)
    if token_hash is None:
        raise HTTPException(404, "Suite not found")
    if credentials is None:
        raise HTTPException(401, "Edit token required", headers={"WWW-Authenticate": "Bearer"})
    if not verify_token(credentials.credentials, token_hash):
        raise HTTPException(403, "Wrong edit token for this suite")
    return token_hash


def install_local_only(app: FastAPI, allowed_hosts: tuple[str, ...]) -> None:
    """Refuse requests a web page could send to this server from a browser on the same machine.

    The Host allow-list stops DNS rebinding. The Origin check stops cross-site requests:
    browsers add Origin to them, and it must be exactly the scheme, host and port this
    request was sent to. A page on another localhost port is another origin and is refused.
    curl and other API clients do not send Origin.
    """

    @app.middleware("http")
    async def same_origin_only(request: Request, call_next):
        origin = request.headers.get("origin")
        own_origin = f"{request.url.scheme}://{request.headers.get('host', '')}"
        if origin is not None and origin.lower() != own_origin.lower():
            return JSONResponse(status_code=403, content={"detail": "Cross-origin requests are not allowed"})
        return await call_next(request)

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))


def install_security_headers(app: FastAPI) -> None:
    """Add SECURITY_HEADERS to every response. Install it last, so refused and failed requests get them too."""

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response
