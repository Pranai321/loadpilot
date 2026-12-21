"""add auto_replied status to inbound emails

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-12-21 21:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "f6a7b8c9d0e1"
down_revision: str | Sequence[str] | None = "e5f6a7b8c9d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = "'pending', 'drafted', 'needs_review', 'approved', 'rejected'"


def replace_status_check(statuses: str) -> None:
    name = op.f("ck_inbound_emails_status")
    op.drop_constraint(name, "inbound_emails", type_="check")
    op.create_check_constraint(name, "inbound_emails", f"status IN ({statuses})")


def upgrade() -> None:
    replace_status_check(f"{STATUSES}, 'auto_replied'")


def downgrade() -> None:
    # The old check has no auto_replied. Approved is the closest: the reply was sent.
    op.execute("UPDATE inbound_emails SET status = 'approved' WHERE status = 'auto_replied'")
    replace_status_check(STATUSES)
