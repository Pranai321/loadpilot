from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agent.llm import LlmClient, get_llm_client
from app.agent.runner import process_email
from app.core.db import get_session
from app.core.security import CurrentUser, get_current_user
from app.models import InboundEmail
from app.schemas.carrier import MAX_INTEGER, RowId
from app.schemas.email import (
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
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_INTEGER)] = 0,
) -> Sequence[InboundEmail]:
    query = select(InboundEmail).where(InboundEmail.org_id == current_user.org_id)
    if status is not None:
        query = query.where(InboundEmail.status == status)
    newest_first = query.order_by(InboundEmail.received_at.desc(), InboundEmail.id.desc())
    result = await session.execute(newest_first.limit(limit).offset(offset))
    return result.scalars().all()


@router.get("/{email_id}", response_model=EmailDetail)
async def get_email(
    email_id: RowId, session: SessionDep, current_user: CurrentUserDep
) -> InboundEmail:
    """Return one email with its LLM calls. Another org's email looks like a missing one."""
    query = org_email_query(current_user.org_id, email_id).options(
        selectinload(InboundEmail.llm_calls)
    )
    email = (await session.execute(query)).scalar_one_or_none()
    if email is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email not found")
    return email


@router.post("/{email_id}/process", response_model=EmailDetail)
async def process(
    email_id: RowId, session: SessionDep, current_user: CurrentUserDep, llm_client: LlmClientDep
) -> InboundEmail:
    """Run the AI agent on a pending email. It stores a draft or sends the email to review.
    Nothing is ever sent to the carrier."""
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


@router.post("/{email_id}/approve", response_model=EmailDetail)
async def approve(
    email_id: RowId, data: EmailApprove, session: SessionDep, current_user: CurrentUserDep
) -> InboundEmail:
    """Record that a human approved the reply, optionally edited. Nothing is sent."""
    email = await get_email_for_review(session, current_user, email_id)
    if data.reply_text is not None:
        email.draft_reply = data.reply_text
    if email.draft_reply is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Email has no draft reply; send reply_text",
        )

    record_review(email, current_user, "approved")
    await session.commit()
    return await get_email(email_id, session, current_user)


@router.post("/{email_id}/reject", response_model=EmailDetail)
async def reject(
    email_id: RowId, data: EmailReject, session: SessionDep, current_user: CurrentUserDep
) -> InboundEmail:
    """Record that a human rejected the draft. The agent's review_reason is kept."""
    email = await get_email_for_review(session, current_user, email_id)
    email.rejection_reason = data.reason
    record_review(email, current_user, "rejected")
    await session.commit()
    return await get_email(email_id, session, current_user)
