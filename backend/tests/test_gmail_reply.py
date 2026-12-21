"""Approving a Gmail email queues its reply. Nothing here calls Google."""

from collections.abc import Sequence
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import event, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, settings
from app.gmail.reply import reply_subject
from app.models import Carrier, InboundEmail, Load, OutboundEmail

CARRIER = "dispatch@fastfreight.example"
DRAFT = "Thanks, $1,900 works for us."


async def org_id_of(client: AsyncClient, org: dict[str, str]) -> int:
    return (await client.get("/api/auth/me", headers=org)).json()["org_id"]


@pytest.fixture
async def org_id(
    client: AsyncClient, org_a: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> int:
    """Org A owns the connected inbox, and sending is on."""
    org_id = await org_id_of(client, org_a)
    monkeypatch.setattr(settings, "gmail_send_enabled", True)
    monkeypatch.setattr(settings, "gmail_org_id", org_id)
    return org_id


async def add_carrier(
    session: AsyncSession, org_id: int, mc: str = "1", email: str = CARRIER
) -> int:
    carrier = Carrier(org_id=org_id, name=f"Carrier {mc}", mc_number=mc, email=email)
    session.add(carrier)
    await session.commit()
    return carrier.id


async def add_email(session: AsyncSession, org_id: int, **values: Any) -> int:
    """Store a drafted Gmail email and return its id."""
    fields = {
        "from_email": CARRIER,
        "subject": "Load 4521",
        "body": "We can do it for $1,900.",
        "status": "drafted",
        "draft_reply": DRAFT,
        "gmail_message_id": "m1",
        "gmail_thread_id": "thread-1",
        "message_id_header": "<m1@mail.example>",
    }
    email = InboundEmail(org_id=org_id, **{**fields, **values})
    session.add(email)
    await session.commit()
    session.expunge_all()  # forget loaded rows, so requests read the database
    return email.id


async def queued(session: AsyncSession) -> Sequence[OutboundEmail]:
    return (await session.scalars(select(OutboundEmail))).all()


async def approve(
    client: AsyncClient, org: dict[str, str], email_id: int, text: str | None = None
) -> Any:
    url = f"/api/emails/{email_id}/approve"
    return await client.post(url, json={"reply_text": text}, headers=org)


async def test_approving_a_gmail_email_queues_one_reply(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], org_id: int
) -> None:
    carrier_id = await add_carrier(session, org_id)
    email_id = await add_email(session, org_id, carrier_id=carrier_id)

    before = (await client.get(f"/api/emails/{email_id}", headers=org_a)).json()
    assert (before["reply_to"], before["reply"]) == (CARRIER, None)
    session.expunge_all()

    response = await approve(client, org_a, email_id)

    assert response.status_code == 200
    assert response.json()["reply_to"] is None
    assert response.json()["reply"] == {
        "status": "queued",
        "to_email": CARRIER,
        "error": None,
        "sent_at": None,
    }
    [reply] = await queued(session)
    assert (reply.org_id, reply.inbound_email_id) == (org_id, email_id)
    assert (reply.to_email, reply.subject, reply.body) == (CARRIER, "Re: Load 4521", DRAFT)
    assert (reply.gmail_thread_id, reply.in_reply_to) == ("thread-1", "<m1@mail.example>")


async def test_the_edited_reply_is_queued(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], org_id: int
) -> None:
    await add_carrier(session, org_id)
    email_id = await add_email(session, org_id)

    await approve(client, org_a, email_id, "We accept, see you Friday.")

    [reply] = await queued(session)
    assert reply.body == "We accept, see you Friday."


async def test_a_needs_review_email_matches_the_carrier_ignoring_case(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], org_id: int
) -> None:
    await add_carrier(session, org_id)
    email_id = await add_email(
        session, org_id, status="needs_review", from_email="Dispatch@FastFreight.example"
    )

    assert (await approve(client, org_a, email_id)).status_code == 200

    [reply] = await queued(session)
    assert reply.to_email == CARRIER


async def test_the_address_is_the_linked_carriers_not_the_senders(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], org_id: int
) -> None:
    carrier_id = await add_carrier(session, org_id, email="office@fastfreight.example")
    await add_carrier(session, org_id, mc="2")
    email_id = await add_email(session, org_id, carrier_id=carrier_id)

    await approve(client, org_a, email_id)

    [reply] = await queued(session)
    assert reply.to_email == "office@fastfreight.example"


@pytest.mark.parametrize(
    "case",
    ["unknown sender", "two carriers", "not from Gmail", "sending off", "no org", "other org"],
)
async def test_approve_works_but_queues_nothing(
    client: AsyncClient,
    session: AsyncSession,
    org_a: dict[str, str],
    org_b: dict[str, str],
    org_id: int,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    org, owner_id = org_a, org_id
    values: dict[str, Any] = {}
    if case == "two carriers":
        await add_carrier(session, org_id, mc="2")
    elif case == "not from Gmail":
        values = {"gmail_message_id": None, "gmail_thread_id": None, "message_id_header": None}
    elif case == "sending off":
        monkeypatch.setattr(settings, "gmail_send_enabled", False)
    elif case == "no org":
        monkeypatch.setattr(settings, "gmail_org_id", None)
    elif case == "other org":
        org, owner_id = org_b, await org_id_of(client, org_b)
    if case == "unknown sender":
        # Another org knows the sender; that must not count.
        await add_carrier(session, await org_id_of(client, org_b))
    else:
        await add_carrier(session, owner_id)
    email_id = await add_email(session, owner_id, **values)

    before = (await client.get(f"/api/emails/{email_id}", headers=org)).json()
    response = await approve(client, org, email_id)

    assert before["reply_to"] is None
    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert response.json()["reply"] is None
    assert await queued(session) == []


async def test_booking_conflict_queues_nothing(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], org_id: int
) -> None:
    carrier_id = await add_carrier(session, org_id)
    body = {
        "reference_number": "4521",
        "origin": "Dallas, TX",
        "destination": "Atlanta, GA",
        "pickup_date": "2027-01-15",
        "posted_rate": "1800.00",
        "max_rate": "2000.00",
    }
    load_id = (await client.post("/api/loads", json=body, headers=org_a)).json()["id"]
    accept = {"carrier_id": carrier_id, "load_id": load_id, "decision": "accept"}
    first = await add_email(session, org_id, **accept)
    second = await add_email(session, org_id, **accept, gmail_message_id="m2")

    assert (await approve(client, org_a, first)).status_code == 200
    assert (await approve(client, org_a, second)).status_code == 409

    [reply] = await queued(session)
    assert reply.inbound_email_id == first
    load = await session.get_one(Load, load_id)
    assert (load.status, load.carrier_id) == ("covered", carrier_id)


async def test_reject_queues_nothing(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], org_id: int
) -> None:
    await add_carrier(session, org_id)
    email_id = await add_email(session, org_id)

    url = f"/api/emails/{email_id}/reject"
    response = await client.post(url, json={"reason": "Too high"}, headers=org_a)

    assert response.status_code == 200
    assert await queued(session) == []


async def test_approving_twice_queues_one_reply(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], org_id: int
) -> None:
    await add_carrier(session, org_id)
    email_id = await add_email(session, org_id)

    assert (await approve(client, org_a, email_id)).status_code == 200
    assert (await approve(client, org_a, email_id)).status_code == 409

    assert len(await queued(session)) == 1


async def test_another_org_cannot_see_or_queue_the_reply(
    client: AsyncClient,
    session: AsyncSession,
    org_a: dict[str, str],
    org_b: dict[str, str],
    org_id: int,
) -> None:
    await add_carrier(session, org_id)
    email_id = await add_email(session, org_id)

    assert (await approve(client, org_b, email_id)).status_code == 404
    assert await queued(session) == []

    await approve(client, org_a, email_id)
    assert (await client.get(f"/api/emails/{email_id}", headers=org_b)).status_code == 404
    assert (await client.get("/api/emails", headers=org_b)).json() == []


async def test_the_list_runs_no_query_for_replies(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], org_id: int
) -> None:
    await add_carrier(session, org_id)
    email_id = await add_email(session, org_id)
    await approve(client, org_a, email_id)
    session.expunge_all()
    statements: list[str] = []

    def note(_connection: Any, _cursor: Any, statement: str, *_: Any) -> None:
        statements.append(statement)

    connection = (await session.connection()).sync_connection
    event.listen(connection, "before_cursor_execute", note)
    try:
        [listed] = (await client.get("/api/emails", headers=org_a)).json()
        assert not any("outbound_emails" in statement for statement in statements)
        assert not any("FROM carriers" in statement for statement in statements)
        assert "reply" not in listed and "reply_to" not in listed

        await client.get(f"/api/emails/{email_id}", headers=org_a)
        assert any("outbound_emails" in statement for statement in statements)
    finally:
        event.remove(connection, "before_cursor_execute", note)


@pytest.mark.parametrize(
    ("subject", "expected"),
    [("Load", "Re: Load"), ("RE: Load", "RE: Load"), ("re:Load", "re:Load"), ("", "Re: ")],
)
def test_reply_subject(subject: str, expected: str) -> None:
    assert reply_subject(subject) == expected


def test_sending_is_off_by_default() -> None:
    assert Settings.model_fields["gmail_send_enabled"].default is False
