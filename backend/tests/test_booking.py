from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import InboundEmail

LOAD = {
    "reference_number": "4521",
    "origin": "Dallas, TX",
    "destination": "Atlanta, GA",
    "pickup_date": "2026-01-15",
    "posted_rate": "1850.00",
    "max_rate": "2100.00",
}


async def me(client: AsyncClient, org: dict[str, str]) -> dict[str, Any]:
    return (await client.get("/api/auth/me", headers=org)).json()


async def create_carrier(client: AsyncClient, org: dict[str, str], mc_number: str) -> int:
    body = {"name": f"Carrier {mc_number}", "mc_number": mc_number, "email": "d@c.example"}
    return (await client.post("/api/carriers", json=body, headers=org)).json()["id"]


async def create_load(client: AsyncClient, org: dict[str, str]) -> int:
    return (await client.post("/api/loads", json=LOAD, headers=org)).json()["id"]


async def get_load(client: AsyncClient, org: dict[str, str], load_id: int) -> dict[str, Any]:
    return (await client.get(f"/api/loads/{load_id}", headers=org)).json()


async def add_draft(
    client: AsyncClient,
    session: AsyncSession,
    org: dict[str, str],
    load_id: int,
    carrier_id: int,
    decision: str,
) -> int:
    """Store an email as the agent leaves a drafted reply and return its id."""
    email = InboundEmail(
        org_id=(await me(client, org))["org_id"],
        from_email="dispatch@carrier.example",
        subject="Load 4521",
        body="We can do it.",
        status="drafted",
        load_id=load_id,
        carrier_id=carrier_id,
        decision=decision,
        offered_rate=1900,
        counter_rate=2000 if decision == "counter" else None,
        draft_reply=f"Reply for {decision}",
    )
    session.add(email)
    await session.commit()
    session.expunge_all()  # forget loaded rows, so requests read the database
    return email.id


async def approve(client: AsyncClient, org: dict[str, str], email_id: int) -> Any:
    return await client.post(f"/api/emails/{email_id}/approve", json={}, headers=org)


async def test_approving_accept_draft_books_the_load(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    carrier_id = await create_carrier(client, org_a, "111")
    load_id = await create_load(client, org_a)
    email_id = await add_draft(client, session, org_a, load_id, carrier_id, "accept")

    response = await approve(client, org_a, email_id)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "approved"
    assert body["reviewed_by_user_id"] == (await me(client, org_a))["id"]
    reviewed_at = datetime.fromisoformat(body["reviewed_at"])
    assert datetime.now(UTC) - reviewed_at < timedelta(minutes=1)
    load = await get_load(client, org_a, load_id)
    assert load["carrier_id"] == carrier_id
    assert load["status"] == "covered"


async def test_second_accept_for_same_load_is_409_and_stays_drafted(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    first_carrier = await create_carrier(client, org_a, "111")
    second_carrier = await create_carrier(client, org_a, "222")
    load_id = await create_load(client, org_a)
    first = await add_draft(client, session, org_a, load_id, first_carrier, "accept")
    second = await add_draft(client, session, org_a, load_id, second_carrier, "accept")
    assert (await approve(client, org_a, first)).status_code == 200

    response = await client.post(
        f"/api/emails/{second}/approve", json={"reply_text": "Edited"}, headers=org_a
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Load is no longer open"
    email = (await client.get(f"/api/emails/{second}", headers=org_a)).json()
    assert email["status"] == "drafted"
    assert email["draft_reply"] == "Reply for accept"
    assert email["reviewed_by_user_id"] is None
    assert email["reviewed_at"] is None
    load = await get_load(client, org_a, load_id)
    assert load["carrier_id"] == first_carrier
    assert load["status"] == "covered"


async def test_approving_counter_and_decline_leaves_load_open(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    carrier_id = await create_carrier(client, org_a, "111")
    load_id = await create_load(client, org_a)

    for decision in ("counter", "decline"):
        email_id = await add_draft(client, session, org_a, load_id, carrier_id, decision)
        response = await approve(client, org_a, email_id)
        assert response.status_code == 200
        assert response.json()["status"] == "approved"

    load = await get_load(client, org_a, load_id)
    assert load["carrier_id"] is None
    assert load["status"] == "open"


async def test_another_org_cannot_approve_or_book(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    carrier_id = await create_carrier(client, org_a, "111")
    load_id = await create_load(client, org_a)
    email_id = await add_draft(client, session, org_a, load_id, carrier_id, "accept")

    response = await approve(client, org_b, email_id)

    assert response.status_code == 404
    email = (await client.get(f"/api/emails/{email_id}", headers=org_a)).json()
    assert email["status"] == "drafted"
    load = await get_load(client, org_a, load_id)
    assert load["carrier_id"] is None
    assert load["status"] == "open"
