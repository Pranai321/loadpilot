from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app.core.db import get_session
from app.core.security import CurrentUser, get_current_user
from app.models import Carrier, InboundEmail, Load
from app.schemas.dashboard import ActivityItem, DashboardSummary, LoadCounts, OfferCounts

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]

RECENT_ACTIVITY_LIMIT = 10


async def count_by_status(
    session: AsyncSession,
    org_id_column: InstrumentedAttribute[int],
    status_column: InstrumentedAttribute[str],
    org_id: int,
) -> dict[str, int]:
    """Count one org's rows per status in the database; statuses with no rows are absent."""
    query = (
        select(status_column, func.count()).where(org_id_column == org_id).group_by(status_column)
    )
    return {row_status: count for row_status, count in (await session.execute(query)).all()}


@router.get("/summary", response_model=DashboardSummary)
async def summary(session: SessionDep, current_user: CurrentUserDep) -> DashboardSummary:
    org_id = current_user.org_id

    load_counts = await count_by_status(session, Load.org_id, Load.status, org_id)
    email_counts = await count_by_status(session, InboundEmail.org_id, InboundEmail.status, org_id)

    # Joins use org_id too, so a row can only ever pick up names from its own org.
    recent_query = (
        select(
            InboundEmail.id,
            InboundEmail.from_email,
            InboundEmail.subject,
            InboundEmail.status,
            InboundEmail.decision,
            InboundEmail.offered_rate,
            InboundEmail.counter_rate,
            InboundEmail.received_at,
            Load.reference_number.label("load_reference_number"),
            Carrier.name.label("carrier_name"),
        )
        .outerjoin(Load, and_(Load.id == InboundEmail.load_id, Load.org_id == InboundEmail.org_id))
        .outerjoin(
            Carrier,
            and_(Carrier.id == InboundEmail.carrier_id, Carrier.org_id == InboundEmail.org_id),
        )
        .where(InboundEmail.org_id == org_id)
        .order_by(InboundEmail.received_at.desc(), InboundEmail.id.desc())
        .limit(RECENT_ACTIVITY_LIMIT)
    )
    recent = (await session.execute(recent_query)).mappings().all()

    return DashboardSummary(
        loads=LoadCounts(
            total=sum(load_counts.values()),
            open=load_counts.get("open", 0),
            covered=load_counts.get("covered", 0),
            delivered=load_counts.get("delivered", 0),
            cancelled=load_counts.get("cancelled", 0),
        ),
        offers=OfferCounts(
            pending=email_counts.get("pending", 0),
            needs_review=email_counts.get("needs_review", 0),
            drafted=email_counts.get("drafted", 0),
            approved=email_counts.get("approved", 0),
            rejected=email_counts.get("rejected", 0),
            auto_replied=email_counts.get("auto_replied", 0),
        ),
        recent_activity=[ActivityItem.model_validate(dict(row)) for row in recent],
    )
