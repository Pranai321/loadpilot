from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agent.conversation import (
    counters_sent,
    earlier_emails,
    load_offer,
    messages_of,
    newer_email_id,
)
from app.agent.llm import LlmClient, get_llm_client
from app.agent.runner import process_email
from app.api.loads import get_load_or_404
from app.core.db import get_session
from app.core.security import CurrentUser, get_current_user
from app.gmail.reply import queued_reply, reply_address
from app.models import InboundEmail
from app.schemas.carrier import MAX_INTEGER, RowId
from app.schemas.email import (
    ConversationMessageRead,
    EmailApprove,
    EmailCreate,
    EmailDetail,
    EmailRead,
    EmailReject,
    EmailStatus,
)

router = APIRouter(prefix="/api/emails", tags=["emails"])

REVIEWABLE_STATUSES = ("drafted", "needs_review")

SessionDep = Annotated[AsyncSession, Depends(get_session)]
CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]
LlmClientDep = Annotated[LlmClient, Depends(get_llm_client)]


def org_email_query(org_id: int, email_id: int) -> Select[tuple[InboundEmail]]:
    return select(InboundEmail).where(InboundEmail.id == email_id, InboundEmail.org_id == org_id)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=EmailRead)
async def create_email(
    data: EmailCreate, session: SessionDep, current_user: CurrentUserDep
) -> InboundEmail:
    """Store an inbound email. This stands in for a real mail webhook."""
    email = InboundEmail(org_id=current_user.org_id, **data.model_dump())
    session.add(email)
    await session.commit()
    return email


@router.get("", response_model=list[EmailRead])
async def list_emails(
    session: SessionDep,
    current_user: CurrentUserDep,
    status: EmailStatus | None = None,
    load_id: RowId | None = None,
    carrier_id: RowId | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_INTEGER)] = 0,
) -> Sequence[InboundEmail]:
    # Filters only narrow this org's rows: another org's id gives an empty list.
    query = select(InboundEmail).where(InboundEmail.org_id == current_user.org_id)
    if status is not None:
        query = query.where(InboundEmail.status == status)
    if load_id is not None:
        query = query.where(InboundEmail.load_id == load_id)
    if carrier_id is not None:
        query = query.where(InboundEmail.carrier_id == carrier_id)
    newest_first = query.order_by(InboundEmail.received_at.desc(), InboundEmail.id.desc())
    result = await session.execute(newest_first.limit(limit).offset(offset))
    return result.scalars().all()


@router.get("/{email_id}", response_model=EmailDetail)
async def get_email(
    email_id: RowId, session: SessionDep, current_user: CurrentUserDep
) -> EmailDetail:
    """Return one email with its LLM calls, its reply and the conversation. Another org's
    email looks like a missing one."""
    query = org_email_query(current_user.org_id, email_id).options(
        selectinload(InboundEmail.llm_calls), selectinload(InboundEmail.reply)
    )
    email = (await session.execute(query)).scalar_one_or_none()
    if email is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email not found")
    detail = EmailDetail.model_validate(email)
    if email.status in REVIEWABLE_STATUSES:
        detail.reply_to = await reply_address(session, email)
    detail.newer_email_id = await newer_email_id(session, email)
    if email.carrier_id is not None and email.load_id is not None:
        earlier = await earlier_emails(session, email, email.carrier_id, email.load_id)
        offer = await load_offer(session, email, email.carrier_id, email.load_id)
        detail.conversation = [
            ConversationMessageRead.model_validate(message)
            for message in messages_of(earlier, offer)
        ]
        if email.decision == "counter":
            detail.reply_number = len(counters_sent(earlier, offer)) + 1
    return detail


@router.post("/{email_id}/process", response_model=EmailDetail)
async def process(
    email_id: RowId, session: SessionDep, current_user: CurrentUserDep, llm_client: LlmClientDep
) -> EmailDetail:
    """Run the AI agent on a pending email. It stores a draft or sends the email to review.
    It never sends anything to the carrier, not even an automatic counter."""
    # The row lock makes a second request for the same email wait, then get 409.
    query = org_email_query(current_user.org_id, email_id).with_for_update()
    email = (await session.execute(query)).scalar_one_or_none()
    if email is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email not found")
    if email.status != "pending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is not pending")

    await process_email(session, email, llm_client)
    await session.commit()
    return await get_email(email_id, session, current_user)


async def get_email_for_review(
    session: AsyncSession, current_user: CurrentUser, email_id: int
) -> InboundEmail:
    """Lock the email so two reviewers cannot both decide it, and check it awaits review."""
    query = org_email_query(current_user.org_id, email_id).with_for_update()
    email = (await session.execute(query)).scalar_one_or_none()
    if email is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email not found")
    if email.status not in REVIEWABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email is not awaiting review"
        )
    return email


def record_review(email: InboundEmail, current_user: CurrentUser, new_status: str) -> None:
    email.status = new_status
    email.reviewed_by_user_id = current_user.id
    email.reviewed_at = datetime.now(UTC)


async def book_load_if_accepted(
    session: AsyncSession, current_user: CurrentUser, email: InboundEmail
) -> None:
    """Give an accept draft's load to its carrier. Only a human approval books a load.

    The load row lock makes a second approval for the same load wait, then get 409,
    so a load is never booked twice.
    """
    if email.decision != "accept" or email.load_id is None or email.carrier_id is None:
        return
    load = await get_load_or_404(session, current_user.org_id, email.load_id, lock=True)
    if load.status != "open":
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Load is no longer open")
    load.carrier_id = email.carrier_id
    load.status = "covered"


@router.post("/{email_id}/approve", response_model=EmailDetail)
async def approve(
    email_id: RowId, data: EmailApprove, session: SessionDep, current_user: CurrentUserDep
) -> EmailDetail:
    """Record that a human approved the reply, optionally edited. The same transaction books the
    load of an accept draft and queues the reply for the background sender, if it can be emailed.
    This endpoint never calls Google."""
    email = await get_email_for_review(session, current_user, email_id)
    if data.reply_text is not None:
        email.draft_reply = data.reply_text
    if email.draft_reply is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Email has no draft reply; send reply_text",
        )

    # On 409 this rolls back, so the edited reply is discarded too and nothing is queued.
    await book_load_if_accepted(session, current_user, email)
    reply = await queued_reply(session, email)
    if reply is not None:
        session.add(reply)
    record_review(email, current_user, "approved")
    await session.commit()
    return await get_email(email_id, session, current_user)


@router.post("/{email_id}/reject", response_model=EmailDetail)
async def reject(
    email_id: RowId, data: EmailReject, session: SessionDep, current_user: CurrentUserDep
) -> EmailDetail:
    """Record that a human rejected the draft. The agent's review_reason is kept."""
    email = await get_email_for_review(session, current_user, email_id)
    email.rejection_reason = data.reason
    record_review(email, current_user, "rejected")
    await session.commit()
    return await get_email(email_id, session, current_user)
