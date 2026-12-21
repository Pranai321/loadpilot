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
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.llm_call import LlmCall
from app.models.outbound_email import OutboundEmail


class InboundEmail(Base):
    __tablename__ = "inbound_emails"
    __table_args__ = (
        UniqueConstraint("org_id", "id"),
        # Polling the same Gmail message twice never stores it twice.
        UniqueConstraint("org_id", "gmail_message_id"),
        CheckConstraint(
            "status IN ('pending', 'drafted', 'needs_review', 'approved', 'rejected', "
            "'auto_replied')",
            name="status",
        ),
        CheckConstraint("decision IN ('accept', 'counter', 'decline')", name="decision"),
        ForeignKeyConstraint(
            ["org_id", "carrier_id"],
            ["carriers.org_id", "carriers.id"],
            ondelete="SET NULL (carrier_id)",
        ),
        ForeignKeyConstraint(
            ["org_id", "load_id"],
            ["loads.org_id", "loads.id"],
            ondelete="SET NULL (load_id)",
        ),
        ForeignKeyConstraint(
            ["org_id", "reviewed_by_user_id"],
            ["users.org_id", "users.id"],
            ondelete="SET NULL (reviewed_by_user_id)",
        ),
        Index(None, "org_id", "status"),
        Index(None, "org_id", "load_id"),
        Index(None, "org_id", "carrier_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    from_email: Mapped[str]
    subject: Mapped[str]
    body: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    status: Mapped[str] = mapped_column(server_default="pending")

    # Set only for emails from Gmail. The thread id and the email's own Message-ID header are
    # needed to reply in the same thread.
    gmail_message_id: Mapped[str | None]
    gmail_thread_id: Mapped[str | None]
    message_id_header: Mapped[str | None] = mapped_column(Text)

    # Filled in by the AI agent.
    carrier_id: Mapped[int | None]
    load_id: Mapped[int | None]
    offered_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    decision: Mapped[str | None]
    counter_rate: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    draft_reply: Mapped[str | None] = mapped_column(Text)
    review_reason: Mapped[str | None] = mapped_column(Text)

    # Filled in when a human approves or rejects the email.
    reviewed_by_user_id: Mapped[int | None]
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)

    llm_calls: Mapped[list[LlmCall]] = relationship(viewonly=True, order_by=LlmCall.id)
    reply: Mapped[OutboundEmail | None] = relationship(viewonly=True)
