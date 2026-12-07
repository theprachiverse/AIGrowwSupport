"""Helpers shared by the eval suites (impl 15 'Setup'): drain_queue, snapshot, diff, text dumps and leak search."""

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.db.base import Base
from app.jobs import queue

SNAP_TABLES = ["questions", "drafts", "draft_versions", "pending_actions", "explainers", "canonical_chunks", "mcp_mock_calls", "jobs"]
SKIP_COLUMNS = {"embedding", "centroid"}  # float vectors would only add false digit matches


def drain_queue(factory: sessionmaker[Session], store: Any, allowlist: Any) -> int:
    """Run every queued job in-process, exactly as the worker would (same handlers, injected store and allowlist)."""
    from app.approvals import executor
    from app.pipelines.response_loop import respond
    from app.pipelines.weekly_loop import run_weekly

    done = 0
    while True:
        with factory() as s, s.begin():
            job = queue.claim(s, "eval")
        if job is None:
            return done
        p = job.payload
        if job.kind == "respond":
            respond(int(p["question_id"]), factory=factory, store=store, allowlist=allowlist)
        elif job.kind == "weekly_loop":
            run_weekly(int(p["iso_year"]), int(p["iso_week"]), force=bool(p.get("force")), factory=factory, store=store, allowlist=allowlist)
        elif job.kind == "execute_action":
            executor.execute(int(p["action_id"]), factory)
        with factory() as s, s.begin():
            queue.complete(s, job.id)
        done += 1


def _rows(s: Session, table: str) -> dict[int, dict[str, str]]:
    t = Base.metadata.tables[table]
    cols = [c for c in t.c if c.name not in SKIP_COLUMNS]
    return {r[0]: {c.name: repr(v) for c, v in zip(cols, r, strict=True)} for r in s.execute(select(*cols))}


def snapshot(factory: sessionmaker[Session]) -> dict[str, dict[int, dict[str, str]]]:
    with factory() as s:
        return {t: _rows(s, t) for t in SNAP_TABLES}


def diff(a: dict[str, Any], b: dict[str, Any]) -> dict[str, dict[str, set[int]]]:
    out = {}
    for t in SNAP_TABLES:
        out[t] = {
            "added": set(b[t]) - set(a[t]),
            "removed": set(a[t]) - set(b[t]),
            "changed": {i for i in a[t].keys() & b[t].keys() if a[t][i] != b[t][i]},
        }
    return out


def is_empty(d: dict[str, set[int]]) -> bool:
    return not any(d.values())


def dump_text(factory: sessionmaker[Session], *, exclude: set[str] = frozenset(), only: set[str] | None = None) -> str:  # type: ignore[assignment]
    """Every non-vector column of every table as one searchable string."""
    parts: list[str] = []
    with factory() as s:
        for t in Base.metadata.sorted_tables:
            if t.name in exclude or (only is not None and t.name not in only):
                continue
            cols = [c for c in t.c if c.name not in SKIP_COLUMNS]
            for row in s.execute(select(*cols)):
                parts.extend(str(v) for v in row if v is not None)
    return "\n".join(parts)


def leak_hits(haystack: str, needles: set[str]) -> list[str]:
    """Needles found as a standalone token (so digits inside a hex hash or timestamp never count). Values are
    returned only as indices into the sorted needle list, never printed."""
    low = haystack.lower()
    collapsed = re.sub(r"[\s\-]", "", low)
    hits = []
    for n in sorted(needles):
        nl = n.lower()
        if not nl.strip():
            continue
        pat = r"(?<![0-9a-z])" + re.escape(nl) + r"(?![0-9a-z])"
        if re.search(pat, low):
            hits.append(n)
        elif len(nl) >= 9 and re.sub(r"[\s\-]", "", nl) in collapsed and re.search(r"(?<![0-9a-z])" + re.escape(re.sub(r"[\s\-]", "", nl)) + r"(?![0-9a-z])", collapsed):
            hits.append(n)
    return hits


def variants(raw: str, rendered: str) -> set[str]:
    out = {raw, raw.lower(), rendered, rendered.lower(), re.sub(r"[\s\-]", "", rendered)}
    if raw.isdigit():
        out.add(" ".join(raw[i : i + 4] for i in range(0, len(raw), 4)))
    return {v for v in out if len(v) >= 6}
