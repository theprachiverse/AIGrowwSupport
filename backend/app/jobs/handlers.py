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


def dispatch(kind: str, payload: dict[str, Any]) -> Any:
    try:
        handler = HANDLERS[kind]
    except KeyError:
        raise KeyError(f"no handler registered for job kind {kind!r}") from None
    return handler(**payload)


@register("noop")
def _noop(**_: Any) -> None:
    """Dummy job used by the Phase 2 exit check and the worker tests."""
