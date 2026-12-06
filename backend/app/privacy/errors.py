"""FastAPI error handlers that never echo input values (impl §5).

FastAPI's default 422 body includes the offending `input`, which would hand raw text (possibly
PII) back to the client and into any proxy log. These handlers keep location, message and type only.
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from .types import PIILeakError, redact

__all__ = ["PIILeakError", "install_error_handlers", "pii_handler", "validation_handler"]


async def validation_handler(_req: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = [
        {"loc": list(e["loc"]), "msg": str(redact(str(e["msg"])).text), "type": e["type"]}
        for e in exc.errors()  # deliberately no "input" and no "ctx"
    ]
    return JSONResponse(status_code=422, content={"detail": errors})


async def pii_handler(_req: Request, exc: Exception) -> JSONResponse:
    # PIILeakError messages carry PII types only, never the text
    return JSONResponse(status_code=422, content={"detail": str(exc)})


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, validation_handler)
    app.add_exception_handler(PIILeakError, pii_handler)
