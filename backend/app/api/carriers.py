from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.security import CurrentUser, get_current_user
from app.models import Carrier
from app.schemas.carrier import MAX_INTEGER, CarrierCreate, CarrierRead, CarrierUpdate, RowId

router = APIRouter(prefix="/api/carriers", tags=["carriers"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]


async def get_carrier_or_404(
    session: AsyncSession, org_id: int, carrier_id: int, *, lock: bool = False
) -> Carrier:
    """Find a carrier in this org. Another org's carrier looks like a missing one."""
    query = select(Carrier).where(Carrier.id == carrier_id, Carrier.org_id == org_id)
    if lock:
        query = query.with_for_update()
    carrier = (await session.execute(query)).scalar_one_or_none()
    if carrier is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Carrier not found")
    return carrier


async def commit_carrier(session: AsyncSession) -> None:
    try:
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        if "uq_carriers_org_id_mc_number" in str(error.orig):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="MC number already exists"
            ) from error
        raise


@router.post("", status_code=status.HTTP_201_CREATED, response_model=CarrierRead)
async def create_carrier(
    data: CarrierCreate, session: SessionDep, current_user: CurrentUserDep
) -> Carrier:
    carrier = Carrier(org_id=current_user.org_id, **data.model_dump())
    session.add(carrier)
    await commit_carrier(session)
    return carrier


@router.get("", response_model=list[CarrierRead])
async def list_carriers(
    session: SessionDep,
    current_user: CurrentUserDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0, le=MAX_INTEGER)] = 0,
) -> Sequence[Carrier]:
    query = select(Carrier).where(Carrier.org_id == current_user.org_id)
    result = await session.execute(query.order_by(Carrier.id).limit(limit).offset(offset))
    return result.scalars().all()


@router.get("/{carrier_id}", response_model=CarrierRead)
async def get_carrier(
    carrier_id: RowId, session: SessionDep, current_user: CurrentUserDep
) -> Carrier:
    return await get_carrier_or_404(session, current_user.org_id, carrier_id)


@router.patch("/{carrier_id}", response_model=CarrierRead)
async def update_carrier(
    carrier_id: RowId, data: CarrierUpdate, session: SessionDep, current_user: CurrentUserDep
) -> Carrier:
    carrier = await get_carrier_or_404(session, current_user.org_id, carrier_id, lock=True)
    changes = data.model_dump(exclude_unset=True)
    if "opted_out" in changes:  # Always false: load offers may be sent again.
        del changes["opted_out"]
        carrier.opted_out_at = None
    for field, value in changes.items():
        setattr(carrier, field, value)
    await commit_carrier(session)
    return carrier


@router.delete("/{carrier_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_carrier(
    carrier_id: RowId, session: SessionDep, current_user: CurrentUserDep
) -> None:
    carrier = await get_carrier_or_404(session, current_user.org_id, carrier_id)
    await session.delete(carrier)
    await session.commit()
