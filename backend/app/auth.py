"""Google ID-token authentication and roles (R9). Roles come from ALLOWED_USERS; unknown or unverified emails get 403.

`verify_token` is a FastAPI dependency so tests (and local dev) can replace it; production verifies against Google.
"""

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException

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


def current_user(
    verify: Annotated[Callable[[str], dict[str, Any]], Depends(get_verifier)],
    authorization: Annotated[str, Header()] = "",
) -> User:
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
