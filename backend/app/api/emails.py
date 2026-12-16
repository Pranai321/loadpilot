from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.db import get_session
from app.core.security import CurrentUser, get_current_user
from app.models import InboundEmail
from app.schemas.carrier import MAX_INTEGER, RowId
from app.schemas.email import EmailCreate, EmailDetail, EmailRead, EmailStatus

router = APIRouter(prefix="/api/emails", tags=["emails"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]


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
    query = (
        select(InboundEmail)
        .where(InboundEmail.id == email_id, InboundEmail.org_id == current_user.org_id)
        .options(selectinload(InboundEmail.llm_calls))
    )
    email = (await session.execute(query)).scalar_one_or_none()
    if email is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Email not found")
    return email
