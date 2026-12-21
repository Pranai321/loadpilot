from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class OutboundEmail(Base):
    """A reply that a human approved, or a counter that needs no approval. app/gmail/sender.py
    sends it."""

    __tablename__ = "outbound_emails"
    __table_args__ = (
        # One email gets at most one reply.
        UniqueConstraint("org_id", "inbound_email_id"),
        CheckConstraint("status IN ('queued', 'sending', 'sent', 'failed')", name="status"),
        ForeignKeyConstraint(
            ["org_id", "inbound_email_id"],
            ["inbound_emails.org_id", "inbound_emails.id"],
            ondelete="CASCADE",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    inbound_email_id: Mapped[int]
    to_email: Mapped[str]
    subject: Mapped[str]
    body: Mapped[str] = mapped_column(Text)
    gmail_thread_id: Mapped[str]
    # The Message-ID header of the email this replies to.
    in_reply_to: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(server_default="queued")
    error: Mapped[str | None] = mapped_column(Text)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    gmail_message_id: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
