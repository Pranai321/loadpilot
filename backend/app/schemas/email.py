from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, computed_field

from app.agent.quotes import new_text
from app.schemas.auth import Email
from app.schemas.carrier import NonBlankText


def reject_nul(text: str) -> str:
    """Postgres cannot store the NUL character in text."""
    if "\x00" in text:
        raise ValueError("must not contain NUL characters")
    return text


NoNul = AfterValidator(reject_nul)
EmailStatus = Literal["pending", "drafted", "needs_review", "approved", "rejected", "auto_replied"]
Decision = Literal["accept", "counter", "decline"]
LlmOutcome = Literal["valid", "invalid", "error"]
ReplyStatus = Literal["queued", "sending", "sent", "failed"]

MAX_REPLIES = 5  # Counters per carrier and load.


class EmailCreate(BaseModel):
    from_email: Annotated[Email, NoNul]
    subject: Annotated[str, NoNul]
    body: Annotated[NonBlankText, NoNul]


def blank_to_none(text: str | None) -> str | None:
    """A reply that is empty after stripping counts as no reply."""
    if text is None:
        return None
    return text.strip() or None


class EmailApprove(BaseModel):
    reply_text: Annotated[Annotated[str, NoNul] | None, AfterValidator(blank_to_none)] = None


class EmailReject(BaseModel):
    reason: Annotated[NonBlankText, NoNul]


class EmailRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_email: str
    subject: str
    body: str
    received_at: datetime
    status: EmailStatus
    reviewed_by_user_id: int | None
    reviewed_at: datetime | None
    rejection_reason: str | None
    # The agent's results, so lists can show offers without one request per email.
    carrier_id: int | None
    load_id: int | None
    offered_rate: Decimal | None
    decision: Decision | None
    counter_rate: Decimal | None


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


class ReplyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: ReplyStatus
    to_email: str
    error: str | None
    sent_at: datetime | None


class ConversationMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    who: Literal["carrier", "us"]
    text: str
    price: Decimal | None
    time: datetime


class EmailDetail(EmailRead):
    draft_reply: str | None
    review_reason: str | None
    llm_calls: list[LlmCallRead]
    # Where an approval would send the reply; null when it would not be emailed.
    reply_to: str | None = None
    reply: ReplyRead | None
    # The earlier messages of this carrier about this load, oldest first.
    conversation: list[ConversationMessageRead] = []
    # For a counter: which one it is, such as 2 of 5.
    reply_number: int | None = None
    max_replies: int = MAX_REPLIES
    # A later email of this carrier about this load or in this thread.
    newer_email_id: int | None = None

    @computed_field
    @property
    def new_text(self) -> str:
        """The body without the earlier messages it quotes; empty if it only quotes."""
        return new_text(self.body)
