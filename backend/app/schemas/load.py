from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.schemas.carrier import NonBlankText, RowId

RATES_ERROR = "max_rate must be greater than or equal to posted_rate"


def to_cents(rate: Decimal) -> Decimal:
    return rate.quantize(Decimal("0.01"))


# The limits match the Numeric(10, 2) columns.
Rate = Annotated[Decimal, Field(gt=0, max_digits=10, decimal_places=2), AfterValidator(to_cents)]
LoadStatus = Literal["open", "covered", "delivered", "cancelled"]


class LoadCreate(BaseModel):
    reference_number: NonBlankText
    origin: NonBlankText
    destination: NonBlankText
    pickup_date: date
    posted_rate: Rate
    max_rate: Rate
    status: LoadStatus = "open"
    carrier_id: RowId | None = None

    @model_validator(mode="after")
    def check_rates(self) -> Self:
        if self.max_rate < self.posted_rate:
            raise ValueError(RATES_ERROR)
        return self


class LoadUpdate(BaseModel):
    reference_number: NonBlankText | None = None
    origin: NonBlankText | None = None
    destination: NonBlankText | None = None
    pickup_date: date | None = None
    posted_rate: Rate | None = None
    max_rate: Rate | None = None
    status: LoadStatus | None = None
    carrier_id: RowId | None = None

    @model_validator(mode="after")
    def reject_null(self) -> Self:
        """Only carrier_id may be null: that removes the carrier from the load."""
        for field in self.model_fields_set - {"carrier_id"}:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class LoadRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    reference_number: str
    origin: str
    destination: str
    pickup_date: date
    posted_rate: Decimal
    max_rate: Decimal
    status: LoadStatus
    carrier_id: int | None
    created_at: datetime


class LoadListItem(LoadRead):
    offer_count: int
    carrier_name: str | None
