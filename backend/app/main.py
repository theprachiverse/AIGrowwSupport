"""FastAPI app factory. Routers arrive in Phase 9; the privacy hooks are wired here from Phase 1."""

from fastapi import FastAPI

from app.privacy.errors import install_error_handlers
from app.privacy.logging import configure_logging


def create_app() -> FastAPI:
    configure_logging()  # PII-scrubbing log pipeline, before anything can log
    app = FastAPI(title="Groww Support & Feedback API", version="0.1.0")
    install_error_handlers(app)  # 422 bodies never echo input values

    @app.get("/health")
    def health() -> dict[str, str]:
        # Deliberately minimal: no environment, version or dependency details.
        return {"status": "ok"}

    return app


app = create_app()
