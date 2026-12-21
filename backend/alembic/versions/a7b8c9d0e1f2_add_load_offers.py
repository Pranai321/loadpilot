"""add load offers to outbound emails and opt-out to carriers

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
Create Date: 2026-12-21 23:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a7b8c9d0e1f2"
down_revision: str | Sequence[str] | None = "f6a7b8c9d0e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KIND_FIELDS = (
    "(kind = 'reply' AND inbound_email_id IS NOT NULL AND gmail_thread_id IS NOT NULL) OR "
    "(kind = 'load_offer' AND load_id IS NOT NULL AND carrier_id IS NOT NULL AND rate IS NOT NULL)"
)


def upgrade() -> None:
    # Every existing row is a reply, so it gets the default and passes the new checks.
    op.add_column(
        "outbound_emails", sa.Column("kind", sa.String(), server_default="reply", nullable=False)
    )
    op.add_column("outbound_emails", sa.Column("load_id", sa.Integer(), nullable=True))
    op.add_column("outbound_emails", sa.Column("carrier_id", sa.Integer(), nullable=True))
    op.add_column("outbound_emails", sa.Column("rate", sa.Numeric(10, 2), nullable=True))
    op.alter_column("outbound_emails", "inbound_email_id", nullable=True)
    op.alter_column("outbound_emails", "gmail_thread_id", nullable=True)
    op.create_check_constraint(
        op.f("ck_outbound_emails_kind"), "outbound_emails", "kind IN ('reply', 'load_offer')"
    )
    op.create_check_constraint(
        op.f("ck_outbound_emails_kind_fields"), "outbound_emails", KIND_FIELDS
    )
    op.create_foreign_key(
        op.f("fk_outbound_emails_org_id_loads"),
        "outbound_emails",
        "loads",
        ["org_id", "load_id"],
        ["org_id", "id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        op.f("fk_outbound_emails_org_id_carriers"),
        "outbound_emails",
        "carriers",
        ["org_id", "carrier_id"],
        ["org_id", "id"],
        ondelete="CASCADE",
    )
    op.create_index(
        "uq_outbound_emails_load_offer",
        "outbound_emails",
        ["org_id", "load_id", "carrier_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'load_offer'"),
    )
    op.add_column("carriers", sa.Column("opted_out_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("carriers", "opted_out_at")
    # The old table has no place for load offers: they are deleted.
    op.execute("DELETE FROM outbound_emails WHERE kind = 'load_offer'")
    op.drop_index("uq_outbound_emails_load_offer", table_name="outbound_emails")
    op.drop_constraint(op.f("fk_outbound_emails_org_id_carriers"), "outbound_emails", "foreignkey")
    op.drop_constraint(op.f("fk_outbound_emails_org_id_loads"), "outbound_emails", "foreignkey")
    op.drop_constraint(op.f("ck_outbound_emails_kind_fields"), "outbound_emails", "check")
    op.drop_constraint(op.f("ck_outbound_emails_kind"), "outbound_emails", "check")
    op.alter_column("outbound_emails", "gmail_thread_id", nullable=False)
    op.alter_column("outbound_emails", "inbound_email_id", nullable=False)
    op.drop_column("outbound_emails", "rate")
    op.drop_column("outbound_emails", "carrier_id")
    op.drop_column("outbound_emails", "load_id")
    op.drop_column("outbound_emails", "kind")
