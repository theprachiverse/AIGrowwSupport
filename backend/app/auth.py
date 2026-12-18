"""Google ID-token authentication and roles (R9). Roles come from ALLOWED_USERS; unknown or unverified emails get 403.

`verify_token` is a FastAPI dependency so tests (and local dev) can replace it; production verifies against Google.
"""

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException, Request

from app.pipelines.draft_actions import User
from app.settings import settings


def google_verify(token: str) -> dict[str, Any]:
    from google.auth.transport import requests as g_requests
    from google.oauth2 import id_token

    if not settings.google_client_id:  # fail closed: never verify without pinning the audience to our client id
        raise ValueError("GOOGLE_CLIENT_ID is not configured")
    return dict(id_token.verify_oauth2_token(token, g_requests.Request(), settings.google_client_id))


def get_verifier() -> Callable[[str], dict[str, Any]]:
    return google_verify


_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def _local_dev_user(request: Request) -> User | None:
    """The fixed local user, only for a dev-environment API reached from the same machine. Never in eval or prod."""
    if not settings.local_dev_user or settings.app_env != "dev":
        return None
    if request.client is None or request.client.host not in _LOOPBACK:
        return None
    return User(email=settings.local_dev_user.lower(), role=settings.local_dev_role)


def current_user(
    request: Request,
    verify: Annotated[Callable[[str], dict[str, Any]], Depends(get_verifier)],
    authorization: Annotated[str, Header()] = "",
) -> User:
    local = _local_dev_user(request)
    if local is not None:
        return local
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    try:
        info = verify(authorization[7:].strip())
    except ValueError as exc:
        raise HTTPException(401, "invalid token") from exc
    email = str(info.get("email", "")).lower()
    role = {k.lower(): v for k, v in settings.allowed_users.items()}.get(email)
    if not role or not info.get("email_verified"):
        raise HTTPException(403, "not allowed")
    return User(email=email, role=role)


def require(role: str) -> Callable[..., User]:
    """`support` accepts both roles; `approver` only approvers."""

    def dep(user: Annotated[User, Depends(current_user)]) -> User:
        if role == "approver" and user.role != "approver":
            raise HTTPException(403, "approver role required")
        return user

    return dep
