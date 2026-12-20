"""SQLAlchemy models for every table in impl 6 (`0001_initial`).

User- or LLM-derived text uses RedactedTextType / CleanJSONType (enforced at the storage boundary);
official corpus text (`chunks.text`) is plain Text. Generated/PG-only objects (the `tsv` column, the HNSW and GIN
indexes, the `question_weekly_counts` view) live only in the migration SQL.
"""

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import (
    Base,
    BigIntPK,
    CleanJSONType,
    EmbeddingType,
    RedactedTextType,
    bigint_array,
    text_array,
)

TS = DateTime(timezone=True)


def _pk() -> Mapped[int]:
    return mapped_column(BigIntPK, primary_key=True)


def _fk(target: str, **kw: Any) -> Mapped[int]:
    return mapped_column(BigInteger, ForeignKey(target), **kw)


# ---------- corpus ----------
class Source(Base):
    __tablename__ = "sources"
    __table_args__ = (
        CheckConstraint("publisher IN ('AMC','AMFI','SEBI','GROWW')"),
        CheckConstraint("kind IN ('corpus','educational')"),
        CheckConstraint("format IN ('html','html_snapshot','pdf','pdf_snapshot','nav_txt')"),
        CheckConstraint("refresh_mode IN ('auto','manual')"),
        CheckConstraint("volatility IN ('stable','volatile','mixed')"),
        CheckConstraint("m1_status IN ('confirmed','to_confirm')"),
    )
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    url: Mapped[str] = mapped_column(Text, unique=True)
    title: Mapped[str] = mapped_column(Text)
    publisher: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    scheme: Mapped[str | None] = mapped_column(Text)
    format: Mapped[str] = mapped_column(Text)
    refresh_mode: Mapped[str] = mapped_column(Text)
    volatility: Mapped[str] = mapped_column(Text)
    m1_status: Mapped[str] = mapped_column(Text)
    snapshot_path: Mapped[str | None] = mapped_column(Text)
    content_hash: Mapped[str | None] = mapped_column(Text)
    last_checked_at: Mapped[datetime | None] = mapped_column(TS)
    status: Mapped[str] = mapped_column(Text, default="active", server_default="active")


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    source_id: Mapped[str] = mapped_column(Text, ForeignKey("sources.id"))
    section: Mapped[str | None] = mapped_column(Text)
    page: Mapped[int | None] = mapped_column(Integer)
    context_header: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(Text)
    scheme: Mapped[str | None] = mapped_column(Text)
    topic: Mapped[str | None] = mapped_column(Text)
    volatile: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    as_of: Mapped[date | None] = mapped_column(Date)
    embedding: Mapped[list[float]] = mapped_column(EmbeddingType)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")


# ---------- weekly loop ----------
class ReviewUpload(Base):
    __tablename__ = "review_uploads"
    id: Mapped[int] = _pk()
    filename: Mapped[str | None] = mapped_column(Text)
    uploaded_by: Mapped[str | None] = mapped_column(Text)
    uploaded_at: Mapped[datetime | None] = mapped_column(TS, server_default=func.now())
    rows_total: Mapped[int | None] = mapped_column(Integer)
    rows_kept: Mapped[int | None] = mapped_column(Integer)
    rows_dropped_pii: Mapped[int | None] = mapped_column(Integer)
    rows_duplicate: Mapped[int | None] = mapped_column(Integer)


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (Index("reviews_date_idx", "review_date"),)
    id: Mapped[int] = _pk()
    upload_id: Mapped[int | None] = _fk("review_uploads.id", nullable=True)
    external_review_id: Mapped[str] = mapped_column(Text, unique=True)
    review_date: Mapped[date] = mapped_column(Date)
    rating: Mapped[int | None] = mapped_column(SmallInteger)
    text: Mapped[str] = mapped_column(RedactedTextType)
    had_pii: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    embedding: Mapped[list[float] | None] = mapped_column(EmbeddingType, nullable=True)


class WeeklyRun(Base):
    __tablename__ = "weekly_runs"
    __table_args__ = (UniqueConstraint("iso_year", "iso_week", "revision"),)
    id: Mapped[int] = _pk()
    iso_year: Mapped[int] = mapped_column(Integer)
    iso_week: Mapped[int] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    status: Mapped[str] = mapped_column(Text)
    step: Mapped[str | None] = mapped_column(Text)
    attention_reason: Mapped[str | None] = mapped_column(Text)
    stats: Mapped[dict[str, Any]] = mapped_column(CleanJSONType, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(TS)
    finished_at: Mapped[datetime | None] = mapped_column(TS)


class Theme(Base):
    __tablename__ = "themes"
    id: Mapped[int] = _pk()
    weekly_run_id: Mapped[int] = _fk("weekly_runs.id")
    label: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    review_count: Mapped[int] = mapped_column(Integer)
    rank: Mapped[int] = mapped_column(Integer)
    is_top3: Mapped[bool] = mapped_column(Boolean)
    centroid: Mapped[list[float] | None] = mapped_column(EmbeddingType, nullable=True)


class ThemeReview(Base):
    __tablename__ = "theme_reviews"
    theme_id: Mapped[int] = _fk("themes.id", primary_key=True)
    review_id: Mapped[int] = _fk("reviews.id", primary_key=True)
    distance: Mapped[float | None] = mapped_column(Float)


class Confusion(Base):
    __tablename__ = "confusions"
    id: Mapped[int] = _pk()
    weekly_run_id: Mapped[int] = _fk("weekly_runs.id")
    theme_id: Mapped[int | None] = _fk("themes.id", nullable=True)
    statement: Mapped[str] = mapped_column(RedactedTextType)
    evidence_review_ids: Mapped[list[int]] = mapped_column(bigint_array())


class Pulse(Base):
    __tablename__ = "pulses"
    id: Mapped[int] = _pk()
    weekly_run_id: Mapped[int] = _fk("weekly_runs.id", unique=True)
    body: Mapped[str] = mapped_column(RedactedTextType)
    word_count: Mapped[int] = mapped_column(Integer)
    actions: Mapped[Any] = mapped_column(CleanJSONType)
    status: Mapped[str] = mapped_column(Text)


class PulseQuote(Base):
    __tablename__ = "pulse_quotes"
    pulse_id: Mapped[int] = _fk("pulses.id", primary_key=True)
    review_id: Mapped[int] = _fk("reviews.id", primary_key=True)
    position: Mapped[int | None] = mapped_column(SmallInteger)


class Explainer(Base):
    __tablename__ = "explainers"
    id: Mapped[int] = _pk()
    code: Mapped[str | None] = mapped_column(Text, unique=True)
    weekly_run_id: Mapped[int | None] = _fk("weekly_runs.id", nullable=True)
    confusion_id: Mapped[int | None] = _fk("confusions.id", nullable=True)
    title: Mapped[str] = mapped_column(RedactedTextType)
    bullets: Mapped[Any] = mapped_column(CleanJSONType)
    links: Mapped[list[str]] = mapped_column(text_array())
    status: Mapped[str] = mapped_column(Text)
    published_at: Mapped[datetime | None] = mapped_column(TS)
    retired_reason: Mapped[str | None] = mapped_column(Text)


class CanonicalChunk(Base):
    __tablename__ = "canonical_chunks"
    id: Mapped[int] = _pk()
    explainer_id: Mapped[int] = _fk("explainers.id")
    bullet_idx: Mapped[int] = mapped_column(SmallInteger)
    text: Mapped[str] = mapped_column(Text)
    source_id: Mapped[str] = mapped_column(Text, ForeignKey("sources.id"))
    chunk_id: Mapped[str | None] = mapped_column(Text, ForeignKey("chunks.id"), nullable=True)
    embedding: Mapped[list[float]] = mapped_column(EmbeddingType)


# ---------- response loop ----------
class QuestionCluster(Base):
    __tablename__ = "question_clusters"
    id: Mapped[int] = _pk()
    canonical_text: Mapped[str] = mapped_column(RedactedTextType)
    topic: Mapped[str] = mapped_column(Text)
    scheme: Mapped[str | None] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(EmbeddingType)
    created_at: Mapped[datetime | None] = mapped_column(TS, server_default=func.now())


class Question(Base):
    __tablename__ = "questions"
    id: Mapped[int] = _pk()
    text: Mapped[str] = mapped_column(RedactedTextType)
    pii_redacted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    pii_types: Mapped[list[str]] = mapped_column(text_array(), default=list)
    received_at: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    iso_year: Mapped[int] = mapped_column(Integer)
    iso_week: Mapped[int] = mapped_column(Integer)
    intent: Mapped[str | None] = mapped_column(Text)
    topic: Mapped[str | None] = mapped_column(Text)
    scheme: Mapped[str | None] = mapped_column(Text)
    cluster_id: Mapped[int | None] = _fk("question_clusters.id", nullable=True)
    status: Mapped[str] = mapped_column(Text, default="queued", server_default="queued")


class PulseRepeatedQuestion(Base):
    __tablename__ = "pulse_repeated_questions"
    pulse_id: Mapped[int] = _fk("pulses.id", primary_key=True)
    cluster_id: Mapped[int] = _fk("question_clusters.id", primary_key=True)
    count: Mapped[int] = mapped_column(Integer)


class Draft(Base):
    __tablename__ = "drafts"
    id: Mapped[int] = _pk()
    question_id: Mapped[int] = _fk("questions.id", unique=True)
    route: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(RedactedTextType)
    citation_url: Mapped[str] = mapped_column(Text)
    footer: Mapped[str] = mapped_column(Text)
    routing_note: Mapped[str] = mapped_column(Text)
    explainer_id: Mapped[int | None] = _fk("explainers.id", nullable=True)
    docs_searched: Mapped[list[str] | None] = mapped_column(text_array(), nullable=True)
    status: Mapped[str] = mapped_column(Text)
    decided_by: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(TS)
    reject_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1, server_default="1")


class DraftVersion(Base):
    __tablename__ = "draft_versions"
    __table_args__ = (UniqueConstraint("draft_id", "version"),)
    id: Mapped[int] = _pk()
    draft_id: Mapped[int] = _fk("drafts.id")
    version: Mapped[int] = mapped_column(Integer)
    body: Mapped[str] = mapped_column(RedactedTextType)
    edited_by: Mapped[str | None] = mapped_column(Text)
    edited_at: Mapped[datetime | None] = mapped_column(TS, server_default=func.now())


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (CheckConstraint("(draft_id IS NULL) <> (explainer_id IS NULL)"),)
    id: Mapped[int] = _pk()
    draft_id: Mapped[int | None] = _fk("drafts.id", nullable=True)
    explainer_id: Mapped[int | None] = _fk("explainers.id", nullable=True)
    text: Mapped[str] = mapped_column(RedactedTextType)
    chunk_id: Mapped[str] = mapped_column(Text, ForeignKey("chunks.id"))


class ReviewerFlag(Base):
    __tablename__ = "reviewer_flags"
    __table_args__ = (CheckConstraint("layer IN ('validator','llm','guard','privacy')"),)
    id: Mapped[int] = _pk()
    draft_id: Mapped[int] = _fk("drafts.id")
    code: Mapped[str] = mapped_column(Text)
    message: Mapped[str] = mapped_column(RedactedTextType)
    layer: Mapped[str] = mapped_column(Text)


class ExplainerUsage(Base):
    __tablename__ = "explainer_usages"
    explainer_id: Mapped[int] = _fk("explainers.id", primary_key=True)
    question_id: Mapped[int] = _fk("questions.id", primary_key=True)
    similarity: Mapped[float] = mapped_column(Float)
    at: Mapped[datetime | None] = mapped_column(TS, server_default=func.now())


# ---------- approvals ----------
class PendingAction(Base):
    __tablename__ = "pending_actions"
    __table_args__ = (
        CheckConstraint(
            "type IN ('GDOC_APPEND_PULSE','GDOC_APPEND_EXPLAINER','GMAIL_DRAFT_PULSE','GMAIL_SEND_PULSE','PUBLISH_CANONICAL_EXPLAINER')"
        ),
    )
    id: Mapped[int] = _pk()
    weekly_run_id: Mapped[int | None] = _fk("weekly_runs.id", nullable=True)
    type: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[int | None] = mapped_column(BigInteger)
    target: Mapped[Any] = mapped_column(CleanJSONType)
    payload: Mapped[Any] = mapped_column(CleanJSONType)
    payload_hash: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text)
    approved_by: Mapped[str | None] = mapped_column(Text)
    approved_at: Mapped[datetime | None] = mapped_column(TS)
    approved_hash: Mapped[str | None] = mapped_column(Text)
    claimed_at: Mapped[datetime | None] = mapped_column(TS)
    executed_at: Mapped[datetime | None] = mapped_column(TS)
    external_ref: Mapped[str | None] = mapped_column(Text)
    external_url: Mapped[str | None] = mapped_column(
        Text
    )  # where a human reviews the result (the doc, the Gmail draft)
    error: Mapped[str | None] = mapped_column(Text)
    # who a send goes to when the approver changed the default list. Plain JSON (not CleanJSONType, which would redact addresses),
    # filled only by actions.clean_recipients, bound into the action hash, masked in the audit log. NULL = the GMAIL_PULSE_TO setting.
    recipients: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime | None] = mapped_column(TS, server_default=func.now())


# ---------- ops ----------
class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (Index("jobs_claim_idx", "status", "run_after", "priority"),)
    id: Mapped[int] = _pk()
    kind: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(CleanJSONType)  # IDs only
    status: Mapped[str] = mapped_column(Text, default="queued", server_default="queued")
    priority: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, server_default="3")
    run_after: Mapped[datetime] = mapped_column(TS, server_default=func.now())
    locked_by: Mapped[str | None] = mapped_column(Text)
    locked_at: Mapped[datetime | None] = mapped_column(TS)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime | None] = mapped_column(TS, server_default=func.now())


class AgentTrace(Base):
    __tablename__ = "agent_traces"
    id: Mapped[int] = _pk()
    subject_type: Mapped[str] = mapped_column(Text)
    subject_id: Mapped[int] = mapped_column(BigInteger)
    agent: Mapped[str] = mapped_column(Text)
    step: Mapped[int] = mapped_column(Integer)
    tool: Mapped[str | None] = mapped_column(Text)
    tool_args: Mapped[Any] = mapped_column(CleanJSONType, nullable=True)
    result_summary: Mapped[Any] = mapped_column(CleanJSONType, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    cache_read_tokens: Mapped[int | None] = mapped_column(Integer)
    request_id: Mapped[str | None] = mapped_column(Text)
    at: Mapped[datetime | None] = mapped_column(TS, server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = _pk()
    actor: Mapped[str] = mapped_column(Text)
    entity: Mapped[str] = mapped_column(Text)
    entity_id: Mapped[int] = mapped_column(BigInteger)
    action: Mapped[str] = mapped_column(Text)
    from_status: Mapped[str | None] = mapped_column(Text)
    to_status: Mapped[str | None] = mapped_column(Text)
    meta: Mapped[Any] = mapped_column(CleanJSONType, nullable=True)
    at: Mapped[datetime | None] = mapped_column(TS, server_default=func.now())


class McpMockCall(Base):
    __tablename__ = "mcp_mock_calls"
    id: Mapped[int] = _pk()
    action_id: Mapped[int | None] = mapped_column(BigInteger)
    server: Mapped[str | None] = mapped_column(Text)
    tool: Mapped[str | None] = mapped_column(Text)
    args: Mapped[Any] = mapped_column(CleanJSONType, nullable=True)
    at: Mapped[datetime | None] = mapped_column(TS, server_default=func.now())


class EvalRun(Base):
    __tablename__ = "eval_runs"
    id: Mapped[int] = _pk()
    suite: Mapped[str] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(TS, server_default=func.now())
    passed: Mapped[int | None] = mapped_column(Integer)
    failed: Mapped[int | None] = mapped_column(Integer)
    report: Mapped[Any] = mapped_column(CleanJSONType, nullable=True)
