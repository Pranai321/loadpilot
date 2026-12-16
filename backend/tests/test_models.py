from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Carrier, InboundEmail, LlmCall, Load, Organization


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


def build_email(org_id: int, **values: object) -> InboundEmail:
    return InboundEmail(
        org_id=org_id, from_email="ana@fast.example", subject="Load 4521", body="Hello", **values
    )


def build_llm_call(org_id: int, email_id: int, outcome: str = "valid") -> LlmCall:
    return LlmCall(
        org_id=org_id,
        email_id=email_id,
        provider="openai",
        model="test-model",
        attempt=1,
        latency_ms=900,
        outcome=outcome,
    )


async def create_carrier_and_load(session: AsyncSession, org_id: int) -> tuple[Carrier, Load]:
    carrier = Carrier(
        org_id=org_id, name="Fast Freight", mc_number="123456", email="ana@fast.example"
    )
    load = build_load(org_id)
    session.add_all([carrier, load])
    await session.flush()
    return carrier, load


@pytest.mark.parametrize("column", ["carrier_id", "load_id"])
async def test_email_cannot_use_a_row_from_another_org(session: AsyncSession, column: str) -> None:
    org_a = await create_organization(session)
    org_b = await create_organization(session)
    carrier_b, load_b = await create_carrier_and_load(session, org_b.id)
    row_id = {"carrier_id": carrier_b.id, "load_id": load_b.id}[column]
    table = {"carrier_id": "carriers", "load_id": "loads"}[column]

    session.add(build_email(org_a.id, **{column: row_id}))
    with pytest.raises(IntegrityError, match=f"fk_inbound_emails_org_id_{table}"):
        await session.flush()


async def test_llm_call_cannot_use_an_email_from_another_org(session: AsyncSession) -> None:
    org_a = await create_organization(session)
    org_b = await create_organization(session)
    email_b = build_email(org_b.id)
    session.add(email_b)
    await session.flush()

    session.add(build_llm_call(org_a.id, email_b.id))
    with pytest.raises(IntegrityError, match="fk_llm_calls_org_id_inbound_emails"):
        await session.flush()


async def test_deleting_a_carrier_or_load_clears_only_that_column(session: AsyncSession) -> None:
    organization = await create_organization(session)
    carrier, load = await create_carrier_and_load(session, organization.id)
    email = build_email(organization.id, carrier_id=carrier.id, load_id=load.id)
    session.add(email)
    await session.flush()

    await session.delete(carrier)
    await session.flush()
    await session.refresh(email)
    assert (email.org_id, email.carrier_id, email.load_id) == (organization.id, None, load.id)

    await session.delete(load)
    await session.flush()
    await session.refresh(email)
    assert (email.org_id, email.carrier_id, email.load_id) == (organization.id, None, None)


@pytest.mark.parametrize("column", ["status", "decision"])
async def test_email_rejects_unknown_values(session: AsyncSession, column: str) -> None:
    organization = await create_organization(session)

    session.add(build_email(organization.id, **{column: "lost"}))
    with pytest.raises(IntegrityError, match=f"ck_inbound_emails_{column}"):
        await session.flush()


async def test_llm_call_rejects_an_unknown_outcome(session: AsyncSession) -> None:
    organization = await create_organization(session)
    email = build_email(organization.id)
    session.add(email)
    await session.flush()

    session.add(build_llm_call(organization.id, email.id, outcome="lost"))
    with pytest.raises(IntegrityError, match="ck_llm_calls_outcome"):
        await session.flush()
