from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Carrier, Load, Organization


async def create_organization(session: AsyncSession) -> Organization:
    organization = Organization(name="Acme Brokerage")
    session.add(organization)
    await session.flush()
    return organization


def build_load(org_id: int, carrier_id: int | None = None) -> Load:
    return Load(
        org_id=org_id,
        reference_number="4521",
        origin="Dallas, TX",
        destination="Atlanta, GA",
        pickup_date=date(2026, 1, 15),
        posted_rate=Decimal("1850.00"),
        max_rate=Decimal("2100.50"),
        carrier_id=carrier_id,
    )


async def test_load_is_saved_with_its_carrier(session: AsyncSession) -> None:
    organization = await create_organization(session)
    carrier = Carrier(
        org_id=organization.id,
        name="Fast Freight",
        mc_number="123456",
        email="dispatch@fastfreight.example",
    )
    session.add(carrier)
    await session.flush()
    new_load = build_load(organization.id, carrier.id)
    session.add(new_load)
    await session.commit()
    session.expunge_all()

    result = await session.execute(
        select(Load)
        .where(Load.id == new_load.id, Load.org_id == organization.id)
        .options(selectinload(Load.carrier))
    )
    load = result.scalar_one()

    assert load.reference_number == "4521"
    assert load.origin == "Dallas, TX"
    assert load.destination == "Atlanta, GA"
    assert load.pickup_date == date(2026, 1, 15)
    assert load.posted_rate == Decimal("1850.00")
    assert load.max_rate == Decimal("2100.50")
    assert load.status == "open"
    assert load.created_at.tzinfo is not None
    assert load.carrier_id == carrier.id
    assert load.carrier is not None
    assert load.carrier.name == "Fast Freight"
    assert load.carrier.mc_number == "123456"


async def test_duplicate_reference_number_in_same_org_is_rejected(session: AsyncSession) -> None:
    organization = await create_organization(session)
    session.add(build_load(organization.id))
    await session.flush()

    session.add(build_load(organization.id))
    with pytest.raises(IntegrityError, match="uq_loads_org_id_reference_number"):
        await session.flush()


async def test_load_cannot_use_a_carrier_from_another_org(session: AsyncSession) -> None:
    org_a = await create_organization(session)
    org_b = await create_organization(session)
    carrier_b = Carrier(
        org_id=org_b.id,
        name="Other Freight",
        mc_number="654321",
        email="dispatch@otherfreight.example",
    )
    session.add(carrier_b)
    await session.flush()

    session.add(build_load(org_a.id, carrier_b.id))
    with pytest.raises(IntegrityError, match="fk_loads_org_id_carriers"):
        await session.flush()
