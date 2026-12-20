"""FastAPI app factory. Routers arrive in Phase 9; the privacy hooks are wired here from Phase 1."""

import os
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api import actions, admin, drafts, explainers, health, questions, sources, weekly
from app.privacy.errors import install_error_handlers
from app.privacy.logging import configure_logging
from app.settings import settings

# Credential isolation (impl 11): only the worker may hold Google / MCP credentials and LLM keys. The API only records
# decisions. (ANTHROPIC_API_KEY is not listed: the SDK also reads it from developer shells.)
WORKER_ONLY_ENV = (
    "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN", "MCP_GDOCS_COMMAND", "MCP_GDOCS_ARGS", "MCP_GMAIL_COMMAND", "MCP_GMAIL_ARGS",
    "MCP_URL", "MCP_AUTH_TOKEN", "GEMINI_API_KEY", "GROQ_API_KEY",
)  # fmt: skip


def assert_no_worker_credentials(environ: "os._Environ[str] | dict[str, str] | None" = None) -> None:
    env = os.environ if environ is None else environ
    present = [k for k in WORKER_ONLY_ENV if env.get(k)]
    if present:
        raise RuntimeError(f"API process must not hold worker-only credentials: {', '.join(present)}")


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if not settings.run_worker_in_api:
        yield
        return
    from app import worker  # imported late: the API alone never needs the job machinery

    t = worker.start_in_thread()
    try:
        yield
    finally:
        worker.stop_thread(t)


def create_app() -> FastAPI:
    # RUN_WORKER_IN_API=true puts the worker in this process (a small single-container host), so the credential split
    # cannot hold there: that mode is an explicit, documented trade (Docs/deploy.md), never the default.
    if not settings.run_worker_in_api:
        assert_no_worker_credentials()
    configure_logging()  # PII-scrubbing log pipeline, before anything can log
    app = FastAPI(title="Groww Support & Feedback API", version="0.1.0", lifespan=_lifespan)
    install_error_handlers(app)  # 422 bodies never echo input values
    app.add_middleware(
        CORSMiddleware, allow_origins=settings.frontend_origins, allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Authorization", "Content-Type"], expose_headers=["X-Request-ID"],
    )  # fmt: skip

    @app.middleware("http")
    async def request_id(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        # No body or query logging anywhere: the id is the only thing that ties a log line to a request.
        rid = uuid.uuid4().hex[:16]
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        return response

    for r in (
        admin.router,
        health.router,
        questions.router,
        drafts.router,
        weekly.router,
        actions.router,
        sources.router,
        explainers.router,
    ):
        app.include_router(r)
    return app


app = create_app()
