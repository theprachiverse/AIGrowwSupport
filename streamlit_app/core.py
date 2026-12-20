"""Hosts the whole system inside one Streamlit process: the FastAPI app is called in-process (no network hop), the
job worker runs as a thread. Every screen talks to the same API the Next.js app uses, so the rules (privacy firewall,
approval hashes, roles) are enforced by the same code.

Order matters: secrets are copied into the environment BEFORE anything from `app.*` is imported (settings are read once).
Access is fail-closed: with neither Google sign-in nor an access code configured, nothing is shown.
"""

import hmac
import json
import os
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
DB_EPOCH = "2026-12-20"  # bump to start a fresh demo database; rows made by older rules are not carried over


class ApiError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


@dataclass(frozen=True)
class Identity:
    email: str
    role: str  # "approver" | "support"
    name: str


def _plain(v: Any) -> Any:
    if hasattr(v, "to_dict"):
        return v.to_dict()
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


def _secrets_to_env() -> None:
    """Streamlit secrets -> environment (a real environment variable wins). The [auth] table stays in st.secrets."""
    try:
        items = list(st.secrets.items())
    except Exception:  # no secrets file: running on environment variables alone
        return
    for key, value in items:
        if str(key).lower() == "auth":
            continue
        os.environ.setdefault(str(key), value if isinstance(value, str) else json.dumps(_plain(value)))


@dataclass
class Runtime:
    client: Any
    worker: threading.Thread
    db_kind: str


def _warm() -> None:
    """Load the search index and the embedding model in the background so the first question is not the slow one."""
    try:
        from app.retrieval import embed
        from app.retrieval.runtime import get_store

        get_store()
        embed.embed_query("exit load")
    except Exception:  # noqa: BLE001 - warming is an optimisation, never a reason to fail
        pass


@st.cache_resource(show_spinner="Starting GrowwAI (loading the search index)…")
def boot() -> Runtime:
    _secrets_to_env()
    os.environ.setdefault("APP_ENV", "prod")
    os.environ.setdefault("RUN_WORKER_IN_API", "true")  # one process: the worker is a thread below
    os.environ.setdefault("MCP_MODE", "mock")  # nothing reaches Google unless MCP_MODE=live and MCP_URL are set
    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    os.environ.setdefault("PLAY_STORE_FETCH", "true")  # a week with no stored reviews is read from the Play Store
    # Ephemeral SQLite: fine for a demo, resets when the host restarts the app. The file name carries DB_EPOCH, so a deploy that
    # changes how answers or pulses are made starts an empty database instead of mixing in rows made by the old rules. A
    # database the owner configured (DATABASE_URL secret) is never replaced.
    tmp = Path(tempfile.gettempdir())
    ours = {f"sqlite:///{(tmp / name).as_posix()}" for name in ("growwai.db", f"growwai-{DB_EPOCH}.db")}
    if (
        not os.environ.get("DATABASE_URL")
        or os.environ["DATABASE_URL"] in ours
        or os.environ.get("GW_DB_DEFAULT") == "1"
    ):
        os.environ["DATABASE_URL"] = f"sqlite:///{(tmp / f'growwai-{DB_EPOCH}.db').as_posix()}"
        os.environ["GW_DB_DEFAULT"] = "1"
    sys.path.insert(0, str(BACKEND))

    from app import auth, worker
    from app.db.base import Base, get_engine
    from app.settings import settings

    sqlite = settings.database_url.startswith("sqlite")
    if sqlite:
        import app.db.models  # noqa: F401  (registers every table)

        Base.metadata.create_all(get_engine())
    else:
        from alembic import command
        from alembic.config import Config

        cfg = Config(str(BACKEND / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND / "app" / "db" / "migrations"))
        command.upgrade(cfg, "head")
    try:
        from app.scripts import seed_sources

        seed_sources.main()
    except Exception:  # noqa: BLE001 - the Sources page then fills as answers cite pages
        pass

    from fastapi import Request
    from fastapi.testclient import TestClient

    from app.main import app
    from app.pipelines.draft_actions import User

    def _from_headers(request: Request) -> User:  # in-process only: the app is never served, so these headers are ours
        return User(email=request.headers["x-gw-user"], role=request.headers["x-gw-role"])  # type: ignore[arg-type]

    app.dependency_overrides[auth.current_user] = _from_headers
    t = worker.start_in_thread()
    threading.Thread(target=_warm, daemon=True, name="warm").start()
    return Runtime(
        client=TestClient(app, raise_server_exceptions=False), worker=t, db_kind="sqlite" if sqlite else "postgres"
    )


# ---------------------------------------------------------------- identity


def _allowed_users() -> dict[str, str]:
    from app.settings import settings

    return {k.lower(): v for k, v in settings.allowed_users.items()}


def _codes() -> dict[str, str]:
    return {
        k: v
        for k, v in (
            ("approver", os.environ.get("ACCESS_CODE_APPROVER", "")),
            ("support", os.environ.get("ACCESS_CODE_SUPPORT", "")),
        )
        if v
    }


def _google_configured() -> bool:
    try:
        return "auth" in st.secrets and bool(st.secrets["auth"].get("client_id"))
    except Exception:  # noqa: BLE001
        return False


def identity() -> Identity | None:
    if os.environ.get("APP_ENV") == "dev" and os.environ.get("STREAMLIT_LOCAL_DEV_USER"):  # same rule as LOCAL_DEV_USER
        return Identity(
            os.environ["STREAMLIT_LOCAL_DEV_USER"].lower(),
            os.environ.get("STREAMLIT_LOCAL_DEV_ROLE", "approver"),
            "Developer",
        )
    user = getattr(st, "user", None)
    if user is not None and getattr(user, "is_logged_in", False):
        email = str(getattr(user, "email", "")).lower()
        role = _allowed_users().get(email)
        if role and getattr(user, "email_verified", True):
            return Identity(email, role, str(getattr(user, "name", "") or email))
        return None
    return st.session_state.get("gw_identity")


def sign_out() -> None:
    st.session_state.pop("gw_identity", None)
    if getattr(getattr(st, "user", None), "is_logged_in", False):
        st.logout()


MAX_FAILED_CODES, FAIL_WINDOW_S = 8, 300


@st.cache_resource
def _failed_codes() -> list[float]:
    return []  # one list for the whole process: opening a new browser tab does not reset the count


def _locked_out() -> bool:
    now, fails = time.time(), _failed_codes()
    fails[:] = [t for t in fails if now - t < FAIL_WINDOW_S]
    return len(fails) >= MAX_FAILED_CODES


def gate() -> Identity:
    """Return the signed-in identity or draw the sign-in card and stop the script."""
    from streamlit_app import theme  # local import: theme only needs streamlit

    me = identity()
    if me is not None:
        return me
    theme.inject()
    google, codes = _google_configured(), _codes()
    _, mid, _ = st.columns([1, 1.4, 1])
    with mid, st.container(key="gate"):
        st.html(
            '<div class="gw-gate"><span class="gw-mark"></span><h2>Sign in to GrowwAI</h2>'
            "<p>Use an allow-listed Google account, or the access code you were given, to open the support queue, "
            "weekly pulse and approval gate.</p></div>"
        )
        if not google and not codes:
            st.error(
                "No sign-in is configured. Set an [auth] table (Google) or ACCESS_CODE_APPROVER / ACCESS_CODE_SUPPORT in the app secrets."
            )
            st.stop()
        if google:
            if getattr(getattr(st, "user", None), "is_logged_in", False):
                st.warning(f"{getattr(st.user, 'email', 'This account')} is not on the allow-list.")
                st.button("Sign out", on_click=st.logout)
            else:
                st.button("Sign in with Google", type="primary", on_click=st.login, width="stretch")
        if codes:
            with st.form("code_login", border=False):
                # "new-password" stops the browser filling a saved password: autofill paints its own pale field, and the access code is
                # something people paste, not a saved login
                code = st.text_input(
                    "Access code", type="password", placeholder="Access code", autocomplete="new-password"
                )
                if st.form_submit_button("Continue", width="stretch", type="primary" if not google else "secondary"):
                    if _locked_out():
                        st.error("Too many wrong codes. Wait a few minutes and try again.")
                    else:
                        for role, secret in codes.items():
                            if hmac.compare_digest(code.encode(), secret.encode()):
                                st.session_state["gw_identity"] = Identity(f"{role}@access-code", role, role.title())
                                st.rerun()
                        _failed_codes().append(time.time())
                        st.error("That code is not valid.")
    st.stop()


# ---------------------------------------------------------------- API


def api(
    method: str, path: str, *, json_body: Any = None, files: Any = None, params: dict[str, Any] | None = None
) -> Any:
    me = identity()
    if me is None:
        raise ApiError(401, "not signed in")
    r = boot().client.request(
        method, path, json=json_body, files=files, params=params, headers={"x-gw-user": me.email, "x-gw-role": me.role}
    )
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        raise ApiError(r.status_code, detail if isinstance(detail, str) else json.dumps(detail))
    return r.json() if r.content else None


def get(path: str, **params: Any) -> Any:
    return api("GET", path, params={k: v for k, v in params.items() if v is not None})


def post(path: str, body: Any = None, files: Any = None) -> Any:
    return api("POST", path, json_body=body, files=files)
