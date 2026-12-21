"""create outbound emails

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-21 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5f6a7b8c9d0"
down_revision: str | Sequence[str] | None = "d4e5f6a7b8c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "outbound_emails",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("org_id", sa.Integer(), nullable=False),
        sa.Column("inbound_email_id", sa.Integer(), nullable=False),
        sa.Column("to_email", sa.String(), nullable=False),
        sa.Column("subject", sa.String(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("gmail_thread_id", sa.String(), nullable=False),
        sa.Column("in_reply_to", sa.Text(), nullable=True),
        sa.Column("status", sa.String(), server_default="queued", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("gmail_message_id", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'sending', 'sent', 'failed')",
            name=op.f("ck_outbound_emails_status"),
        ),
        sa.ForeignKeyConstraint(
            ["org_id"],
            ["organizations.id"],
            name=op.f("fk_outbound_emails_org_id_organizations"),
            ondelete="CASCADE",
        ),
        # The reply and the email it answers always belong to the same organization.
        sa.ForeignKeyConstraint(
            ["org_id", "inbound_email_id"],
            ["inbound_emails.org_id", "inbound_emails.id"],
            name=op.f("fk_outbound_emails_org_id_inbound_emails"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outbound_emails")),
        # One email gets at most one reply.
        sa.UniqueConstraint(
            "org_id", "inbound_email_id", name=op.f("uq_outbound_emails_org_id_inbound_email_id")
        ),
    )
    op.create_index(op.f("ix_outbound_emails_org_id"), "outbound_emails", ["org_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_outbound_emails_org_id"), table_name="outbound_emails")
    op.drop_table("outbound_emails")
