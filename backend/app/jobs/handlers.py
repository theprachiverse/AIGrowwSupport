"""Job handler registry: `kind` -> callable(**payload). Later phases register their handlers here.

Handlers receive the payload IDs as keyword arguments and open their own sessions.
Unknown kinds raise KeyError, so the job retries and finally goes `dead` rather than being silently dropped.
"""

from collections.abc import Callable
from typing import Any

Handler = Callable[..., Any]
HANDLERS: dict[str, Handler] = {}


def register(kind: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        if kind in HANDLERS:
            raise ValueError(f"handler for {kind!r} already registered")
        HANDLERS[kind] = fn
        return fn

    return deco


def load_all() -> None:
    """Import every module that registers handlers. Registration is an import side effect, so a worker that only
    imports this module would know `noop` and nothing else (every real job would retry into `dead`)."""
    import app.approvals.executor  # noqa: F401
    import app.jobs.maintenance  # noqa: F401
    import app.pipelines.response_loop  # noqa: F401
    import app.pipelines.weekly_loop  # noqa: F401


def dispatch(kind: str, payload: dict[str, Any]) -> Any:
    if kind not in HANDLERS:
        load_all()
    try:
        handler = HANDLERS[kind]
    except KeyError:
        raise KeyError(f"no handler registered for job kind {kind!r}") from None
    return handler(**payload)


@register("noop")
def _noop(**_: Any) -> None:
    """Dummy job used by the Phase 2 exit check and the worker tests."""
