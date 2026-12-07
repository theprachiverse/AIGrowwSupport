"""initial schema (impl 6): corpus, weekly loop, response loop, approvals, ops

The DDL lives in 0001_initial.sql, copied verbatim from Docs/implementation.md so the two cannot drift.
PostgreSQL + pgvector only (CREATE EXTENSION vector, tsvector, hnsw/gin indexes, a view).

Revision ID: 0001
Revises:
"""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

_SQL = Path(__file__).with_suffix(".sql")

_DROP = """
DROP VIEW IF EXISTS question_weekly_counts;
DROP TABLE IF EXISTS eval_runs, mcp_mock_calls, audit_log, agent_traces, jobs, pending_actions,
  explainer_usages, reviewer_flags, claims, draft_versions, drafts, pulse_repeated_questions, questions,
  question_clusters, canonical_chunks, explainers, pulse_quotes, pulses, confusions, theme_reviews, themes,
  weekly_runs, reviews, review_uploads, chunks, sources CASCADE;
"""


def upgrade() -> None:
    # exec_driver_sql: no bind-parameter parsing of ":" or "%" inside the DDL
    op.get_bind().exec_driver_sql(_SQL.read_text(encoding="utf-8"))


def downgrade() -> None:
    op.get_bind().exec_driver_sql(_DROP)
