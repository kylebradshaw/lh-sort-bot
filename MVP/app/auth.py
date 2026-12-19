"""Per-bot edit tokens. The token proves ownership of one bot; it does not identify a person."""

import hashlib
import hmac
import secrets

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

_bearer = HTTPBearer(auto_error=False, description="The edit_token returned by POST /bots")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> tuple[str, str]:
    """Return (token, hash). The caller shows the token once and stores only the hash."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def verify_token(token: str, token_hash: str) -> bool:
    return hmac.compare_digest(hash_token(token), token_hash)


def require_owner(
    bot_id: int,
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
