from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.api.deps import DB
from app.auth import require
from app.db.models import AgentTrace, Draft, Job, PendingAction, WeeklyRun
from app.pipelines.draft_actions import User

router = APIRouter()


@router.get("/health")
def health() -> dict[str, str]:
    # Deliberately minimal: no environment, version or dependency details.
    return {"status": "ok"}


@router.get("/me")
def me(user: User = Depends(require("support"))) -> dict[str, str]:
    """Who the caller is and the role the allow-list gives them, so the UI can hide actions the API would refuse."""
    return {"email": user.email, "role": user.role}


def llm_usage(s: DB) -> dict[str, object]:
    """Model calls and tokens (counts only, never text) per weekly run and for questions, from agent_traces.

    Theme labelling traces carry `run_id * 100 + theme_no` as their subject id; everything else carries the run id."""
    rows = s.execute(
        select(
            AgentTrace.subject_type, AgentTrace.agent, AgentTrace.subject_id, func.count(),
            func.coalesce(func.sum(AgentTrace.tokens_in), 0), func.coalesce(func.sum(AgentTrace.tokens_out), 0),
        ).group_by(AgentTrace.subject_type, AgentTrace.agent, AgentTrace.subject_id)
    ).all()  # fmt: skip
    runs = {r.id: r for r in s.scalars(select(WeeklyRun))}
    weekly: dict[int, list[int]] = {}
    q_ids: set[int] = set()
    q = [0, 0, 0]
    for subject, agent, sid, calls, tin, tout in rows:
        if subject == "weekly_run":
            rid = int(sid) // 100 if agent == "theme_labeler" else int(sid)
            acc = weekly.setdefault(rid, [0, 0, 0])
        elif subject == "question":
            q_ids.add(int(sid))
            acc = q
        else:
            continue
        acc[0] += int(calls)
        acc[1] += int(tin)
        acc[2] += int(tout)
    return {
        "weekly_runs": [
            {"iso_year": runs[rid].iso_year, "iso_week": runs[rid].iso_week, "calls": a[0], "tokens_in": a[1], "tokens_out": a[2]}
            for rid, a in sorted(weekly.items()) if rid in runs
        ],
        "questions": {"count": len(q_ids), "calls": q[0], "tokens_in": q[1], "tokens_out": q[2]},
    }  # fmt: skip


@router.get("/metrics")
def metrics(s: DB, _u: User = Depends(require("support"))) -> dict[str, object]:
    def counts(col: object) -> dict[str, int]:
        return {str(k): int(n) for k, n in s.execute(select(col, func.count()).group_by(col))}  # type: ignore[call-overload]

    last = s.scalars(select(WeeklyRun).order_by(WeeklyRun.id.desc())).first()
    return {
        "jobs": counts(Job.status), "drafts": counts(Draft.status), "actions": counts(PendingAction.status),
        "last_weekly_run": {"iso_year": last.iso_year, "iso_week": last.iso_week, "status": last.status} if last else None,
        "llm_usage": llm_usage(s),
    }  # fmt: skip
