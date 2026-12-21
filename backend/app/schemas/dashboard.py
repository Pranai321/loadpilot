from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel

from app.schemas.email import Decision, EmailStatus


class LoadCounts(BaseModel):
    total: int
    open: int
    covered: int
    delivered: int
    cancelled: int


class OfferCounts(BaseModel):
    pending: int
    needs_review: int
    drafted: int
    approved: int
    rejected: int
    auto_replied: int


class ActivityItem(BaseModel):
    id: int
    from_email: str
    subject: str
    status: EmailStatus
    decision: Decision | None
    offered_rate: Decimal | None
    counter_rate: Decimal | None
    received_at: datetime
    load_reference_number: str | None
    carrier_name: str | None


class DashboardSummary(BaseModel):
    loads: LoadCounts
    offers: OfferCounts
    recent_activity: list[ActivityItem]
