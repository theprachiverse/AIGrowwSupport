"""pending_actions.recipients: who a GMAIL_SEND_PULSE goes to when an approver changed the default list

A plain JSON column on purpose (not the PII-scanned type): it holds email addresses an approver typed. It is filled only by a
strict validator, bound into the action hash, and written to the audit log masked. NULL means "the GMAIL_PULSE_TO setting".

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE pending_actions ADD COLUMN IF NOT EXISTS recipients JSON")


def downgrade() -> None:
    op.execute("ALTER TABLE pending_actions DROP COLUMN IF EXISTS recipients")
