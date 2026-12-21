from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.carrier import RowId
from app.schemas.email import ReplyStatus

MAX_CARRIERS_PER_REQUEST = 100
SkipReason = Literal["Opted out", "Already offered"]


class LoadOfferCreate(BaseModel):
    carrier_ids: Annotated[list[RowId], Field(min_length=1, max_length=MAX_CARRIERS_PER_REQUEST)]


class SkippedCarrier(BaseModel):
    carrier_id: int
    reason: SkipReason


class LoadOffersQueued(BaseModel):
    queued: list[int]  # Carrier ids.
    skipped: list[SkippedCarrier]


class LoadOfferRead(BaseModel):
    carrier_id: int
    carrier_name: str
    to_email: str
    rate: Decimal
    status: ReplyStatus
    created_at: datetime
    sent_at: datetime | None
    error: str | None


class LoadOffers(BaseModel):
    # False when emails of this brokerage are not sent, so new offers would be refused.
    sending_enabled: bool
    offers: list[LoadOfferRead]
