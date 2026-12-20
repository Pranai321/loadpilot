from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.carriers import get_carrier_or_404
from app.core.db import get_session
from app.core.security import CurrentUser, get_current_user
from app.models import Carrier, InboundEmail, Load
from app.schemas.carrier import MAX_INTEGER, RowId
from app.schemas.load import (
    RATES_ERROR,
    LoadCreate,
    LoadListItem,
    LoadRead,
    LoadStatus,
    LoadUpdate,
)

router = APIRouter(prefix="/api/loads", tags=["loads"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]


async def get_load_or_404(
    session: AsyncSession, org_id: int, load_id: int, *, lock: bool = False
) -> Load:
    """Find a load in this org. Another org's load looks like a missing one."""
    query = select(Load).where(Load.id == load_id, Load.org_id == org_id)
    if lock:
        query = query.with_for_update()
    load = (await session.execute(query)).scalar_one_or_none()
    if load is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Load not found")
    return load


async def commit_load(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        if "uq_loads_org_id_reference_number" in str(error.orig):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="Reference number already exists"
            ) from error
        # The carrier was deleted after the endpoint checked it.
        if "fk_loads_org_id_carriers" in str(error.orig):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Carrier not found"
            ) from error
        raise


@router.post("", status_code=status.HTTP_201_CREATED, response_model=LoadRead)
async def create_load(data: LoadCreate, session: SessionDep, current_user: CurrentUserDep) -> Load:
    if data.carrier_id is not None:
        await get_carrier_or_404(session, current_user.org_id, data.carrier_id)
    load = Load(org_id=current_user.org_id, **data.model_dump())
    session.add(load)
    await commit_load(session)
    return load


@router.get("", response_model=list[LoadListItem])
async def list_loads(
    session: SessionDep,
    current_user: CurrentUserDep,
    status: LoadStatus | None = None,
    carrier_id: RowId | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_INTEGER)] = 0,
) -> list[LoadListItem]:
    """List loads with each one's offer count and carrier name, in one query."""
    org_id = current_user.org_id
    offer_counts = (
        select(InboundEmail.load_id, func.count().label("offer_count"))
        .where(InboundEmail.org_id == org_id, InboundEmail.load_id.is_not(None))
        .group_by(InboundEmail.load_id)
        .subquery()
    )
    query = (
        select(
            Load,
            func.coalesce(offer_counts.c.offer_count, 0).label("offer_count"),
            Carrier.name.label("carrier_name"),
        )
        .outerjoin(offer_counts, offer_counts.c.load_id == Load.id)
        .outerjoin(Carrier, and_(Carrier.id == Load.carrier_id, Carrier.org_id == Load.org_id))
        .where(Load.org_id == org_id)
    )
    if status is not None:
        query = query.where(Load.status == status)
    if carrier_id is not None:
        query = query.where(Load.carrier_id == carrier_id)
    result = await session.execute(query.order_by(Load.id).limit(limit).offset(offset))
    return [
        LoadListItem.model_validate(
            {
                **LoadRead.model_validate(load).model_dump(),
                "offer_count": offer_count,
                "carrier_name": carrier_name,
            }
        )
        for load, offer_count, carrier_name in result.all()
    ]


@router.get("/{load_id}", response_model=LoadRead)
async def get_load(load_id: RowId, session: SessionDep, current_user: CurrentUserDep) -> Load:
    return await get_load_or_404(session, current_user.org_id, load_id)


@router.patch("/{load_id}", response_model=LoadRead)
async def update_load(
    load_id: RowId, data: LoadUpdate, session: SessionDep, current_user: CurrentUserDep
) -> Load:
    # The lock makes a second edit wait, so both rates are checked against current values.
    load = await get_load_or_404(session, current_user.org_id, load_id, lock=True)
    changes = data.model_dump(exclude_unset=True)
    if data.carrier_id is not None:
        await get_carrier_or_404(session, current_user.org_id, data.carrier_id)

    posted_rate = changes.get("posted_rate", load.posted_rate)
    max_rate = changes.get("max_rate", load.max_rate)
    if max_rate < posted_rate:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=RATES_ERROR)

    for field, value in changes.items():
        setattr(load, field, value)
    await commit_load(session)
    return load


@router.delete("/{load_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_load(load_id: RowId, session: SessionDep, current_user: CurrentUserDep) -> None:
    load = await get_load_or_404(session, current_user.org_id, load_id)
    await session.delete(load)
    await session.commit()
