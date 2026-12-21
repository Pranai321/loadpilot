"""add gmail fields to inbound emails

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-21 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = "c3d4e5f6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nullable: emails created through the API have no Gmail message.
    op.add_column("inbound_emails", sa.Column("gmail_message_id", sa.String(), nullable=True))
    op.add_column("inbound_emails", sa.Column("gmail_thread_id", sa.String(), nullable=True))
    op.add_column("inbound_emails", sa.Column("message_id_header", sa.Text(), nullable=True))
    # NULLs count as different values, so any number of emails can have no Gmail message.
    op.create_unique_constraint(
        op.f("uq_inbound_emails_org_id_gmail_message_id"),
        "inbound_emails",
        ["org_id", "gmail_message_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("uq_inbound_emails_org_id_gmail_message_id"), "inbound_emails", type_="unique"
    )
    op.drop_column("inbound_emails", "message_id_header")
    op.drop_column("inbound_emails", "gmail_thread_id")
    op.drop_column("inbound_emails", "gmail_message_id")
