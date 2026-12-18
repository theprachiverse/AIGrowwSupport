"""pending_actions.external_url (where to review the result) and the GMAIL_SEND_PULSE action type

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

_OLD = "'GDOC_APPEND_PULSE','GDOC_APPEND_EXPLAINER','GMAIL_DRAFT_PULSE','PUBLISH_CANONICAL_EXPLAINER'"
_NEW = (
    "'GDOC_APPEND_PULSE','GDOC_APPEND_EXPLAINER','GMAIL_DRAFT_PULSE','GMAIL_SEND_PULSE','PUBLISH_CANONICAL_EXPLAINER'"
)


def _swap(types: str) -> None:
    op.execute("ALTER TABLE pending_actions DROP CONSTRAINT pending_actions_type_check")
    op.execute(f"ALTER TABLE pending_actions ADD CONSTRAINT pending_actions_type_check CHECK (type IN ({types}))")


def upgrade() -> None:
    op.execute("ALTER TABLE pending_actions ADD COLUMN external_url TEXT")
    _swap(_NEW)


def downgrade() -> None:
    op.execute("DELETE FROM pending_actions WHERE type = 'GMAIL_SEND_PULSE'")
    _swap(_OLD)
    op.execute("ALTER TABLE pending_actions DROP COLUMN external_url")
