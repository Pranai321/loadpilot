from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.auth import Email

# The largest number a Postgres integer column can hold.
MAX_INTEGER = 2_147_483_647

RowId = Annotated[int, Field(ge=1, le=MAX_INTEGER)]
NonBlankText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class CarrierCreate(BaseModel):
    name: NonBlankText
    mc_number: NonBlankText
    email: Email


class CarrierUpdate(BaseModel):
    name: NonBlankText | None = None
    mc_number: NonBlankText | None = None
    email: Email | None = None
    # Only false: a broker can undo an opt-out, but only the carrier can opt out (by replying STOP).
    opted_out: Literal[False] | None = None

    @model_validator(mode="after")
    def reject_null(self) -> Self:
        """Leaving a field out means "keep it"; sending null is an error."""
        for field in self.model_fields_set:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class CarrierRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    mc_number: str
    email: str
    created_at: datetime
    # The carrier asked to get no more load offers.
    opted_out: bool
