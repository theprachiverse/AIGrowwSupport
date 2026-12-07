"""pending_actions.claimed_at: when a worker started executing (stale recovery measures from here, not from approval)

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE pending_actions ADD COLUMN claimed_at TIMESTAMPTZ")


def downgrade() -> None:
    op.execute("ALTER TABLE pending_actions DROP COLUMN claimed_at")
