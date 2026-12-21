from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import InboundEmail

START = datetime(2026, 12, 1, tzinfo=UTC)
ZERO_LOADS = {"total": 0, "open": 0, "covered": 0, "delivered": 0, "cancelled": 0}
ZERO_OFFERS = {
    "pending": 0,
    "needs_review": 0,
    "drafted": 0,
    "approved": 0,
    "rejected": 0,
    "auto_replied": 0,
}


async def org_id_of(client: AsyncClient, org: dict[str, str]) -> int:
    return (await client.get("/api/auth/me", headers=org)).json()["org_id"]


async def create_load(client: AsyncClient, org: dict[str, str], number: str, status: str) -> int:
    body = {
        "reference_number": number,
        "origin": "Dallas, TX",
        "destination": "Atlanta, GA",
        "pickup_date": "2026-01-15",
        "posted_rate": "1850.00",
        "max_rate": "2100.00",
        "status": status,
    }
    return (await client.post("/api/loads", json=body, headers=org)).json()["id"]


async def create_carrier(client: AsyncClient, org: dict[str, str], name: str) -> int:
    body = {"name": name, "mc_number": "123456", "email": "d@c.example"}
    return (await client.post("/api/carriers", json=body, headers=org)).json()["id"]


async def add_emails(session: AsyncSession, emails: list[InboundEmail]) -> list[int]:
    session.add_all(emails)
    await session.commit()
    ids = [email.id for email in emails]
    session.expunge_all()
    return ids


async def get_summary(client: AsyncClient, org: dict[str, str]) -> dict[str, Any]:
    response = await client.get("/api/dashboard/summary", headers=org)
    assert response.status_code == 200
    return response.json()


def make_email(org_id: int, number: int, status: str, **fields: Any) -> InboundEmail:
    return InboundEmail(
        org_id=org_id,
        from_email=f"carrier{number}@example.com",
        subject=f"Email {number}",
        body="Offer",
        status=status,
        received_at=START + timedelta(minutes=number),
        **fields,
    )


async def test_summary_counts_match_seeded_data(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    for number, status in enumerate(["open", "open", "covered", "delivered", "cancelled", "open"]):
        await create_load(client, org_a, str(number), status)
    org_id = await org_id_of(client, org_a)
    statuses = ["pending"] * 3 + ["needs_review"] * 2 + ["drafted", "approved", "approved"]
    await add_emails(session, [make_email(org_id, n, s) for n, s in enumerate(statuses)])

    summary = await get_summary(client, org_a)

    assert summary["loads"] == {
        "total": 6,
        "open": 3,
        "covered": 1,
        "delivered": 1,
        "cancelled": 1,
    }
    assert summary["offers"] == {
        "pending": 3,
        "needs_review": 2,
        "drafted": 1,
        "approved": 2,
        "rejected": 0,
        "auto_replied": 0,
    }


async def test_summary_is_empty_for_new_org(client: AsyncClient, org_a: dict[str, str]) -> None:
    assert await get_summary(client, org_a) == {
        "loads": ZERO_LOADS,
        "offers": ZERO_OFFERS,
        "recent_activity": [],
    }


async def test_recent_activity_is_newest_first_max_ten_with_names(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    org_id = await org_id_of(client, org_a)
    load_id = await create_load(client, org_a, "4521", "open")
    carrier_id = await create_carrier(client, org_a, "Fast Freight")
    emails = [make_email(org_id, number, "pending") for number in range(11)]
    emails.append(
        make_email(
            org_id,
            11,
            "drafted",
            load_id=load_id,
            carrier_id=carrier_id,
            decision="counter",
            offered_rate=1900,
            counter_rate=2000,
        )
    )
    ids = await add_emails(session, emails)

    activity = (await get_summary(client, org_a))["recent_activity"]

    assert [item["id"] for item in activity] == list(reversed(ids))[:10]
    newest = activity[0]
    assert newest == {
        "id": ids[-1],
        "from_email": "carrier11@example.com",
        "subject": "Email 11",
        "status": "drafted",
        "decision": "counter",
        "offered_rate": "1900.00",
        "counter_rate": "2000.00",
        "received_at": newest["received_at"],
        "load_reference_number": "4521",
        "carrier_name": "Fast Freight",
    }
    assert datetime.fromisoformat(newest["received_at"]) == START + timedelta(minutes=11)
    assert activity[1]["load_reference_number"] is None
    assert activity[1]["carrier_name"] is None


async def test_summary_never_shows_another_orgs_data(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    await create_load(client, org_a, "1", "open")
    await add_emails(session, [make_email(await org_id_of(client, org_a), 1, "pending")])

    assert await get_summary(client, org_b) == {
        "loads": ZERO_LOADS,
        "offers": ZERO_OFFERS,
        "recent_activity": [],
    }
    summary_a = await get_summary(client, org_a)
    assert summary_a["loads"]["total"] == 1
    assert summary_a["offers"]["pending"] == 1
    assert len(summary_a["recent_activity"]) == 1


async def test_summary_requires_login(client: AsyncClient) -> None:
    response = await client.get("/api/dashboard/summary")

    assert response.status_code == 401
