from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.api.deps import DB
from app.auth import require
from app.db.models import Draft, Job, PendingAction, WeeklyRun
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


@router.get("/metrics")
def metrics(s: DB, _u: User = Depends(require("support"))) -> dict[str, object]:
    def counts(col: object) -> dict[str, int]:
        return {str(k): int(n) for k, n in s.execute(select(col, func.count()).group_by(col))}  # type: ignore[call-overload]

    last = s.scalars(select(WeeklyRun).order_by(WeeklyRun.id.desc())).first()
    return {
        "jobs": counts(Job.status), "drafts": counts(Draft.status), "actions": counts(PendingAction.status),
        "last_weekly_run": {"iso_year": last.iso_year, "iso_week": last.iso_week, "status": last.status} if last else None,
    }  # fmt: skip
