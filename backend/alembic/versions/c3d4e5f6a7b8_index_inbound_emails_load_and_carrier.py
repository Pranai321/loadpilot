"""index inbound emails by load and carrier

Revision ID: c3d4e5f6a7b8
Revises: 89eabfd99e37
Create Date: 2026-12-19 18:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "c3d4e5f6a7b8"
down_revision: str | Sequence[str] | None = "89eabfd99e37"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The email filters and each load's offer_count look emails up by load or carrier.
    op.create_index(
        op.f("ix_inbound_emails_org_id_load_id"), "inbound_emails", ["org_id", "load_id"]
    )
    op.create_index(
        op.f("ix_inbound_emails_org_id_carrier_id"), "inbound_emails", ["org_id", "carrier_id"]
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_inbound_emails_org_id_carrier_id"), table_name="inbound_emails")
    op.drop_index(op.f("ix_inbound_emails_org_id_load_id"), table_name="inbound_emails")
