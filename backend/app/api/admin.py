"""Owner-only maintenance: clear the run data of a demo deployment.

Everything the system produced (questions, drafts, reviews, themes, pulses, explainers, approvals, traces, jobs) goes; the
corpus tables (`sources`, `chunks`) stay, because they describe the documents, not a run. Needs the approver role and the typed
word CLEAR, and leaves one audit row saying who did it.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import DB
from app.auth import require
from app.db.base import Base
from app.db.models import AuditLog
from app.pipelines.draft_actions import User

router = APIRouter()
KEEP = {"sources", "chunks"}


class ClearRequest(BaseModel):
    confirm: str


@router.post("/admin/clear-demo-data")
def clear_demo_data(body: ClearRequest, s: DB, user: User = Depends(require("approver"))) -> dict[str, Any]:
    if body.confirm != "CLEAR":
        raise HTTPException(400, "type CLEAR to confirm")
    removed: dict[str, int] = {}
    for table in reversed(Base.metadata.sorted_tables):  # children before parents
        if table.name in KEEP:
            continue
        n = int(s.scalar(select(func.count()).select_from(table)) or 0)
        if n:
            s.execute(table.delete())
            removed[table.name] = n
    s.add(
        AuditLog(actor=user.email, entity="system", entity_id=0, action="cleared_demo_data", meta={"tables": removed})
    )
    s.commit()
    return {"removed": removed}
