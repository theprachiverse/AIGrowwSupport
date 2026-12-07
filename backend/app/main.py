"""FastAPI app factory. Routers arrive in Phase 9; the privacy hooks are wired here from Phase 1."""

import os

from fastapi import FastAPI

from app.privacy.errors import install_error_handlers
from app.privacy.logging import configure_logging

# Credential isolation (impl 11): only the worker may hold Google / MCP credentials. The API only records decisions.
WORKER_ONLY_ENV = (
    "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN", "MCP_GDOCS_COMMAND", "MCP_GDOCS_ARGS", "MCP_GMAIL_COMMAND", "MCP_GMAIL_ARGS",
)  # fmt: skip


def assert_no_worker_credentials(environ: "os._Environ[str] | dict[str, str] | None" = None) -> None:
    env = os.environ if environ is None else environ
    present = [k for k in WORKER_ONLY_ENV if env.get(k)]
    if present:
        raise RuntimeError(f"API process must not hold worker-only credentials: {', '.join(present)}")


def create_app() -> FastAPI:
    assert_no_worker_credentials()
    configure_logging()  # PII-scrubbing log pipeline, before anything can log
    app = FastAPI(title="Groww Support & Feedback API", version="0.1.0")
    install_error_handlers(app)  # 422 bodies never echo input values

    @app.get("/health")
    def health() -> dict[str, str]:
        # Deliberately minimal: no environment, version or dependency details.
        return {"status": "ok"}

    return app


app = create_app()
