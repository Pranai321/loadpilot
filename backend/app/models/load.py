from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base
from app.models.carrier import Carrier


class Load(Base):
    __tablename__ = "loads"
    __table_args__ = (
        UniqueConstraint("org_id", "reference_number"),
        UniqueConstraint("org_id", "id"),
        CheckConstraint("status IN ('open', 'covered', 'delivered', 'cancelled')", name="status"),
        ForeignKeyConstraint(
            ["org_id", "carrier_id"],
            ["carriers.org_id", "carriers.id"],
            ondelete="SET NULL (carrier_id)",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    reference_number: Mapped[str]
    origin: Mapped[str]
    destination: Mapped[str]
    pickup_date: Mapped[date]
    posted_rate: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    max_rate: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    status: Mapped[str] = mapped_column(server_default="open")
    carrier_id: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    carrier: Mapped[Carrier | None] = relationship(foreign_keys="Load.carrier_id")
