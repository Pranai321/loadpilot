from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Carrier(Base):
    __tablename__ = "carriers"
    __table_args__ = (
        UniqueConstraint("org_id", "mc_number"),
        UniqueConstraint("org_id", "id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str]
    mc_number: Mapped[str]
    email: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # When the carrier asked to stop getting load offers.
    opted_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def opted_out(self) -> bool:
        return self.opted_out_at is not None
