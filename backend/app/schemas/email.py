from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict

from app.schemas.auth import Email
from app.schemas.carrier import NonBlankText


def reject_nul(text: str) -> str:
    """Postgres cannot store the NUL character in text."""
    if "\x00" in text:
        raise ValueError("must not contain NUL characters")
    return text


NoNul = AfterValidator(reject_nul)
EmailStatus = Literal["pending", "drafted", "needs_review", "approved", "rejected"]
Decision = Literal["accept", "counter", "decline"]
LlmOutcome = Literal["valid", "invalid", "error"]


class EmailCreate(BaseModel):
    from_email: Annotated[Email, NoNul]
    subject: Annotated[str, NoNul]
    body: Annotated[NonBlankText, NoNul]


class EmailRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_email: str
    subject: str
    body: str
    received_at: datetime
    status: EmailStatus


class LlmCallRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    provider: str
    model: str
    attempt: int
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    outcome: LlmOutcome
    error_message: str | None
    created_at: datetime


class EmailDetail(EmailRead):
    carrier_id: int | None
    load_id: int | None
    offered_rate: Decimal | None
    decision: Decision | None
    counter_rate: Decimal | None
    draft_reply: str | None
    review_reason: str | None
    llm_calls: list[LlmCallRead]
