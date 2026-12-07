"""Scheduled maintenance job handlers (enqueued by app/jobs/scheduler.py)."""

import logging

from app.db.base import make_session_factory
from app.jobs.handlers import register

log = logging.getLogger("maintenance")


@register("expire_actions")
def expire_actions() -> int:
    from app.approvals.actions import expire_stale

    with make_session_factory()() as s, s.begin():
        n = expire_stale(s)
    log.info("expired %s stale approvals", n)
    return n


@register("recover_stale")
def recover_stale_actions() -> int:
    from app.approvals.executor import recover_stale

    n = recover_stale()
    if n:
        log.warning("%s actions moved to needs_verification", n)
    return n


@register("corpus_refresh")
def corpus_refresh() -> None:
    """Sources are `refresh_mode: manual` today: collection runs from scripts/collect (Node). Nothing to do here yet;
    the job exists so the scheduler's daily tick completes instead of retrying into the dead letter queue."""
    log.info("corpus_refresh: automatic refresh is not implemented; run scripts/collect manually")
