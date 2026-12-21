from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.loads import get_load_or_404
from app.core.db import get_session
from app.core.security import CurrentUser, get_current_user
from app.gmail.load_offer import load_offer_email
from app.gmail.reply import can_send
from app.models import Carrier, OutboundEmail
from app.schemas.carrier import RowId
from app.schemas.offer import (
    LoadOfferCreate,
    LoadOfferRead,
    LoadOffers,
    LoadOffersQueued,
    SkippedCarrier,
)

router = APIRouter(prefix="/api/loads/{load_id}/offers", tags=["offers"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=LoadOffersQueued)
async def send_offers(
    load_id: RowId, data: LoadOfferCreate, session: SessionDep, current_user: CurrentUserDep
) -> LoadOffersQueued:
    """Queue an email that offers the load to each carrier. The background sender sends them;
    this endpoint never calls Google. A carrier who opted out or already got this load is
    skipped."""
    org_id = current_user.org_id
    # The lock makes a second request for the same load wait, so no carrier gets it twice.
    load = await get_load_or_404(session, org_id, load_id, lock=True)
    carrier_ids = list(dict.fromkeys(data.carrier_ids))
    # key_share: a carrier cannot be deleted before the commit, but STOP can still opt it out.
    query = select(Carrier).where(Carrier.org_id == org_id, Carrier.id.in_(carrier_ids))
    carriers = {
        carrier.id: carrier
        for carrier in await session.scalars(query.with_for_update(key_share=True))
    }
    if len(carriers) != len(carrier_ids):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Carrier not found")
    if load.status != "open":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Load is not open")
    if not can_send(org_id):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Sending is off")

    offered_query = select(OutboundEmail.carrier_id).where(
        OutboundEmail.org_id == org_id,
        OutboundEmail.kind == "load_offer",
        OutboundEmail.load_id == load.id,
    )
    offered = set(await session.scalars(offered_query))
    email = load_offer_email(
        load.reference_number, load.origin, load.destination, load.pickup_date, load.posted_rate
    )
    result = LoadOffersQueued(queued=[], skipped=[])
    for carrier_id in carrier_ids:
        carrier = carriers[carrier_id]
        if carrier.opted_out:
            result.skipped.append(SkippedCarrier(carrier_id=carrier_id, reason="Opted out"))
            continue
        if carrier_id in offered:
            result.skipped.append(SkippedCarrier(carrier_id=carrier_id, reason="Already offered"))
            continue
        session.add(
            OutboundEmail(
                org_id=org_id,
                kind="load_offer",
                load_id=load.id,
                carrier_id=carrier_id,
                rate=load.posted_rate,
                to_email=carrier.email,
                subject=email.subject,
                body=email.body,
            )
        )
        result.queued.append(carrier_id)
    await session.commit()
    return result


@router.get("", response_model=LoadOffers)
async def list_offers(
    load_id: RowId, session: SessionDep, current_user: CurrentUserDep
) -> LoadOffers:
    """Every carrier this load was offered to, oldest first, with what happened to the email."""
    org_id = current_user.org_id
    load = await get_load_or_404(session, org_id, load_id)
    query = (
        select(OutboundEmail, Carrier.name)
        .join(
            Carrier,
            and_(Carrier.org_id == OutboundEmail.org_id, Carrier.id == OutboundEmail.carrier_id),
        )
        .where(
            OutboundEmail.org_id == org_id,
            OutboundEmail.kind == "load_offer",
            OutboundEmail.load_id == load.id,
        )
        .order_by(OutboundEmail.created_at, OutboundEmail.id)
    )
    offers = [
        LoadOfferRead(
            carrier_id=offer.carrier_id,
            carrier_name=name,
            to_email=offer.to_email,
            rate=offer.rate,
            status=offer.status,
            created_at=offer.created_at,
            sent_at=offer.sent_at,
            error=offer.error,
        )
        for offer, name in (await session.execute(query)).all()
    ]
    return LoadOffers(sending_enabled=can_send(org_id), offers=offers)
