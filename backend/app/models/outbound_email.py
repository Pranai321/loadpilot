from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base

# A reply answers an inbound email in its thread. A load offer is a new email that offers a load to
# a carrier; its thread is known only after it was sent.
KIND_FIELDS = (
    "(kind = 'reply' AND inbound_email_id IS NOT NULL AND gmail_thread_id IS NOT NULL) OR "
    "(kind = 'load_offer' AND load_id IS NOT NULL AND carrier_id IS NOT NULL AND rate IS NOT NULL)"
)


class OutboundEmail(Base):
    """A reply that a human approved, a counter that needs no approval, or a load offer.
    app/gmail/sender.py sends it."""

    __tablename__ = "outbound_emails"
    __table_args__ = (
        # One email gets at most one reply.
        UniqueConstraint("org_id", "inbound_email_id"),
        CheckConstraint("status IN ('queued', 'sending', 'sent', 'failed')", name="status"),
        CheckConstraint("kind IN ('reply', 'load_offer')", name="kind"),
        CheckConstraint(KIND_FIELDS, name="kind_fields"),
        ForeignKeyConstraint(
            ["org_id", "inbound_email_id"],
            ["inbound_emails.org_id", "inbound_emails.id"],
            ondelete="CASCADE",
        ),
        # An offer of a deleted load, or to a deleted carrier, is deleted too.
        ForeignKeyConstraint(
            ["org_id", "load_id"], ["loads.org_id", "loads.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["org_id", "carrier_id"], ["carriers.org_id", "carriers.id"], ondelete="CASCADE"
        ),
        # Each carrier gets one offer per load.
        Index(
            "uq_outbound_emails_load_offer",
            "org_id",
            "load_id",
            "carrier_id",
            unique=True,
            postgresql_where=text("kind = 'load_offer'"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(server_default="reply")
    inbound_email_id: Mapped[int | None]
    # Only for a load offer: the load, the carrier and the rate the email states.
    load_id: Mapped[int | None]
    carrier_id: Mapped[int | None]
    rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    to_email: Mapped[str]
    subject: Mapped[str]
    body: Mapped[str] = mapped_column(Text)
    gmail_thread_id: Mapped[str | None]
    # The Message-ID header of the email this replies to.
    in_reply_to: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(server_default="queued")
    error: Mapped[str | None] = mapped_column(Text)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    gmail_message_id: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
