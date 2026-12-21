"""Load offers: a broker emails a new load to chosen carriers, and their replies continue as a
negotiation. Nothing here calls OpenAI or Google."""

import base64
from datetime import date, timedelta
from decimal import Decimal
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default
from typing import Any

import pytest
from conftest import SENDER, Sessions, add_org
from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from test_negotiation import START, Deal, answer, api, auto, deal, result

from app.agent.llm import FakeLlmClient
from app.agent.runner import SYSTEM_PROMPT
from app.core.config import settings
from app.gmail.client import MAYBE_SENT, FakeGmailClient, GmailMessage
from app.gmail.load_offer import STOP_LINE, load_offer_email
from app.gmail.poller import poll_once
from app.gmail.sender import build_raw, send_next
from app.models import Carrier, Load, OutboundEmail
from app.worker import process_next_email

__all__ = ["api", "auto", "deal"]  # Fixtures from test_negotiation.

OFFER = load_offer_email("4521", "Dallas, TX", "Atlanta, GA", date(2027, 1, 15), Decimal("1800"))
REPLY_SUBJECT = f"Re: {OFFER.subject}"
QUOTE = "\n\nOn Mon, Jan 11, 2027 Summit <loads@summit.example> wrote:\n" + "\n".join(
    f"> {line}" for line in OFFER.body.splitlines()
)


def read_raw(raw: str) -> EmailMessage:
    message = message_from_bytes(base64.urlsafe_b64decode(raw), policy=default)
    assert isinstance(message, EmailMessage)
    return message


# The email


def test_offer_email() -> None:
    assert OFFER.subject == "Load 4521: Dallas, TX to Atlanta, GA, pickup Jan 15"
    lines = OFFER.body.splitlines()
    for line in ["Load: 4521", "Origin: Dallas, TX", "Destination: Atlanta, GA", "Pickup: Jan 15"]:
        assert line in lines
    assert "Rate: $1,800" in lines
    assert "reply with your rate" in OFFER.body
    assert lines[-1] == STOP_LINE == "Reply STOP to stop receiving load offers."


def test_offer_email_with_cents() -> None:
    email = load_offer_email("7", "A", "B", date(2027, 12, 3), Decimal("1850.50"))

    assert email.subject.endswith("pickup Dec 3")
    assert "Rate: $1,850.50" in email.body.splitlines()


def test_non_english_place_names_survive() -> None:
    email = load_offer_email("LD-9", "Zürich", "São Paulo – Ñuñoa", date(2027, 1, 5), Decimal(900))

    message = read_raw(build_raw(SENDER, email.subject, email.body, None))

    assert message["Subject"] == "Load LD-9: Zürich to São Paulo – Ñuñoa, pickup Jan 5"
    assert "Destination: São Paulo – Ñuñoa" in message.get_content()


def test_line_break_cannot_add_a_header_or_a_line() -> None:
    email = load_offer_email(
        "1", "Dallas\r\nBcc: x@evil.example", "B\nRate: $1", date(2027, 1, 5), 9
    )

    message = read_raw(build_raw(SENDER, email.subject, email.body, None))

    assert message["Bcc"] is None
    assert "Origin: Dallas Bcc: x@evil.example" in email.body.splitlines()
    assert [line for line in email.body.splitlines() if line.startswith("Rate:")] == ["Rate: $9"]


def test_long_values_keep_the_line_limit() -> None:
    email = load_offer_email("1", "A" * 3000, "B", date(2027, 1, 5), Decimal(900))

    raw = base64.urlsafe_b64decode(build_raw(SENDER, email.subject, email.body, None))

    assert max(len(line) for line in raw.split(b"\r\n")) <= 998
    assert "A" * 3000 in read_raw(base64.urlsafe_b64encode(raw).decode()).get_content()


# The API


@pytest.fixture
async def broker(
    client: AsyncClient, org_a: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> dict[str, str]:
    """Org A owns the connected inbox and may send."""
    org_id = (await client.get("/api/auth/me", headers=org_a)).json()["org_id"]
    monkeypatch.setattr(settings, "gmail_send_enabled", True)
    monkeypatch.setattr(settings, "gmail_org_id", org_id)
    return org_a


async def add_load(client: AsyncClient, org: dict[str, str], **changes: Any) -> int:
    load = {
        "reference_number": "4521",
        "origin": "Dallas, TX",
        "destination": "Atlanta, GA",
        "pickup_date": "2027-01-15",
        "posted_rate": "1800",
        "max_rate": "2345.67",
        **changes,
    }
    response = await client.post("/api/loads", json=load, headers=org)
    assert response.status_code == 201
    return response.json()["id"]


async def add_carrier(client: AsyncClient, org: dict[str, str], number: int) -> int:
    carrier = {
        "name": f"Carrier {number}",
        "mc_number": str(number),
        "email": f"c{number}@x.example",
    }
    response = await client.post("/api/carriers", json=carrier, headers=org)
    return response.json()["id"]


async def opt_out(session: AsyncSession, carrier_id: int) -> None:
    await session.execute(
        update(Carrier).where(Carrier.id == carrier_id).values(opted_out_at=START)
    )
    await session.commit()


async def offers_of(session: AsyncSession, load_id: int) -> list[OutboundEmail]:
    query = select(OutboundEmail).where(OutboundEmail.load_id == load_id).order_by(OutboundEmail.id)
    return list((await session.scalars(query)).all())


async def test_offers_are_queued(
    client: AsyncClient, session: AsyncSession, broker: dict[str, str]
) -> None:
    load_id = await add_load(client, broker)
    first, second, stopped = [await add_carrier(client, broker, n) for n in (1, 2, 3)]
    await opt_out(session, stopped)
    url = f"/api/loads/{load_id}/offers"

    response = await client.post(
        url, json={"carrier_ids": [first, second, stopped, first]}, headers=broker
    )

    assert response.status_code == 201
    assert response.json() == {
        "queued": [first, second],
        "skipped": [{"carrier_id": stopped, "reason": "Opted out"}],
    }
    offers = await offers_of(session, load_id)
    assert [(offer.carrier_id, offer.to_email) for offer in offers] == [
        (first, "c1@x.example"),
        (second, "c2@x.example"),
    ]
    for offer in offers:
        assert (offer.kind, offer.status, offer.rate) == ("load_offer", "queued", Decimal(1800))
        assert (offer.inbound_email_id, offer.gmail_thread_id) == (None, None)
        assert offer.subject == "Load 4521: Dallas, TX to Atlanta, GA, pickup Jan 15"
        assert "Rate: $1,800" in offer.body
        # Never the max rate.
        for text in (offer.subject, offer.body):
            assert "2345" not in text and "2,345" not in text

    again = await client.post(url, json={"carrier_ids": [second]}, headers=broker)
    assert again.json() == {
        "queued": [],
        "skipped": [{"carrier_id": second, "reason": "Already offered"}],
    }

    listed = (await client.get(url, headers=broker)).json()
    assert listed["sending_enabled"] is True
    shown = [(o["carrier_name"], o["status"], o["rate"], o["error"]) for o in listed["offers"]]
    assert shown == [
        ("Carrier 1", "queued", "1800.00", None),
        ("Carrier 2", "queued", "1800.00", None),
    ]


@pytest.mark.parametrize("carrier_ids", [[], list(range(1, 102))])
async def test_wrong_number_of_carriers(
    client: AsyncClient, broker: dict[str, str], carrier_ids: list[int]
) -> None:
    load_id = await add_load(client, broker)

    response = await client.post(
        f"/api/loads/{load_id}/offers", json={"carrier_ids": carrier_ids}, headers=broker
    )

    assert response.status_code == 422


async def test_another_orgs_load_or_carrier_is_not_found(
    client: AsyncClient, session: AsyncSession, broker: dict[str, str], org_b: dict[str, str]
) -> None:
    load_id = await add_load(client, broker)
    carrier_id = await add_carrier(client, broker, 1)
    other_load = await add_load(client, org_b)
    other_carrier = await add_carrier(client, org_b, 1)

    for url, ids in [
        (f"/api/loads/{other_load}/offers", [carrier_id]),
        (f"/api/loads/{load_id}/offers", [carrier_id, other_carrier]),
        (f"/api/loads/{load_id}/offers", [999_999]),
    ]:
        response = await client.post(url, json={"carrier_ids": ids}, headers=broker)
        assert response.status_code == 404
    assert (await client.get(f"/api/loads/{other_load}/offers", headers=broker)).status_code == 404
    assert await offers_of(session, load_id) == []


async def test_org_b_cannot_see_or_send_org_a_offers(
    client: AsyncClient, broker: dict[str, str], org_b: dict[str, str]
) -> None:
    load_id = await add_load(client, broker)
    carrier_id = await add_carrier(client, broker, 1)
    await client.post(
        f"/api/loads/{load_id}/offers", json={"carrier_ids": [carrier_id]}, headers=broker
    )
    url = f"/api/loads/{load_id}/offers"

    assert (await client.get(url, headers=org_b)).status_code == 404
    sent = await client.post(url, json={"carrier_ids": [carrier_id]}, headers=org_b)
    assert sent.status_code == 404


async def test_load_that_is_not_open(client: AsyncClient, broker: dict[str, str]) -> None:
    load_id = await add_load(client, broker, status="covered")
    carrier_id = await add_carrier(client, broker, 1)

    response = await client.post(
        f"/api/loads/{load_id}/offers", json={"carrier_ids": [carrier_id]}, headers=broker
    )

    assert (response.status_code, response.json()) == (409, {"detail": "Load is not open"})


@pytest.mark.parametrize("change", [{"gmail_send_enabled": False}, {"gmail_org_id": 999_999}])
async def test_sending_off(
    client: AsyncClient,
    session: AsyncSession,
    broker: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    change: dict[str, Any],
) -> None:
    for name, value in change.items():
        monkeypatch.setattr(settings, name, value)
    load_id = await add_load(client, broker)
    carrier_id = await add_carrier(client, broker, 1)
    url = f"/api/loads/{load_id}/offers"

    response = await client.post(url, json={"carrier_ids": [carrier_id]}, headers=broker)

    assert (response.status_code, response.json()) == (409, {"detail": "Sending is off"})
    assert (await client.get(url, headers=broker)).json() == {
        "sending_enabled": False,
        "offers": [],
    }
    assert await offers_of(session, load_id) == []


async def test_deleting_the_load_deletes_its_offers(
    client: AsyncClient, session: AsyncSession, broker: dict[str, str]
) -> None:
    load_id = await add_load(client, broker)
    carrier_id = await add_carrier(client, broker, 1)
    await client.post(
        f"/api/loads/{load_id}/offers", json={"carrier_ids": [carrier_id]}, headers=broker
    )

    assert (await client.delete(f"/api/loads/{load_id}", headers=broker)).status_code == 204

    session.expunge_all()
    assert await offers_of(session, load_id) == []


async def test_broker_can_undo_an_opt_out(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    carrier_id = await add_carrier(client, org_a, 1)
    await opt_out(session, carrier_id)
    url = f"/api/carriers/{carrier_id}"
    assert (await client.get(url, headers=org_a)).json()["opted_out"] is True

    response = await client.patch(url, json={"opted_out": False}, headers=org_a)

    assert (response.status_code, response.json()["opted_out"]) == (200, False)
    session.expunge_all()
    assert (await session.get_one(Carrier, carrier_id)).opted_out_at is None


@pytest.mark.parametrize("value", [True, None])
async def test_only_a_carrier_can_opt_out(
    client: AsyncClient, org_a: dict[str, str], value: bool | None
) -> None:
    carrier_id = await add_carrier(client, org_a, 1)

    response = await client.patch(
        f"/api/carriers/{carrier_id}", json={"opted_out": value}, headers=org_a
    )

    assert response.status_code == 422


# The sender


async def add_offer(sessions: Sessions, org_id: int, **values: Any) -> int:
    """Commit an offer of load 4521 to the carrier of add_org."""
    async with sessions() as session:
        load = (await session.scalars(select(Load).where(Load.org_id == org_id))).one()
        carrier = (await session.scalars(select(Carrier).where(Carrier.org_id == org_id))).one()
        offer = OutboundEmail(
            org_id=org_id,
            kind="load_offer",
            load_id=load.id,
            carrier_id=carrier.id,
            rate=Decimal(1800),
            to_email=SENDER,
            subject=OFFER.subject,
            body=OFFER.body,
            **values,
        )
        session.add(offer)
        await session.commit()
        return offer.id


async def test_offer_is_sent_in_a_new_thread(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    offer_id = await add_offer(sessions, org_id)
    gmail = FakeGmailClient()

    assert await send_next(sessions, gmail, org_id) is True

    [(raw, thread_id)] = gmail.sent
    assert thread_id is None
    message = read_raw(raw)
    assert (message["To"], message["Subject"], message["In-Reply-To"]) == (
        SENDER,
        OFFER.subject,
        None,
    )
    async with sessions() as session:
        offer = await session.get_one(OutboundEmail, offer_id)
    assert (offer.status, offer.gmail_message_id, offer.gmail_thread_id) == (
        "sent",
        "sent-1",
        "new-thread-1",
    )


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ({"load_status": "covered"}, "Load is no longer open: it was not sent"),
        ({"opted_out_at": START}, "Carrier opted out: it was not sent"),
    ],
)
async def test_offer_is_checked_again_before_sending(
    sessions: Sessions, change: dict[str, Any], error: str
) -> None:
    org_id = await add_org(sessions)
    offer_id = await add_offer(sessions, org_id)
    async with sessions() as session:
        if "load_status" in change:
            statement = update(Load).values(status=change["load_status"])
            await session.execute(statement.where(Load.org_id == org_id))
        else:
            statement = update(Carrier).values(opted_out_at=change["opted_out_at"])
            await session.execute(statement.where(Carrier.org_id == org_id))
        await session.commit()
    gmail = FakeGmailClient()

    assert await send_next(sessions, gmail, org_id) is True

    assert gmail.send_attempts == 0
    async with sessions() as session:
        offer = await session.get_one(OutboundEmail, offer_id)
    assert (offer.status, offer.error) == ("failed", error)


# STOP


async def carrier_of(deal: Deal) -> Carrier:
    async with deal.sessions() as session:
        return await session.get_one(Carrier, await deal.carrier_id())


@pytest.mark.parametrize(
    "body",
    [
        "STOP",
        "stop",
        "Stop.",
        "STOP!!",
        "  Unsubscribe \n",
        "UNSUBSCRIBE",
        "Unsubscribe.",
        f"Stop{QUOTE}",
    ],
)
async def test_stop_opts_the_carrier_out_without_the_model(deal: Deal, body: str) -> None:
    email = await deal.receive(body, subject=REPLY_SUBJECT)  # No model answers are scripted.

    assert deal.requests == []
    assert result(email) == ("needs_review", None, None, None)
    assert email.review_reason == "Carrier asked to stop load offers"
    assert email.carrier_id == await deal.carrier_id()
    assert (await carrier_of(deal)).opted_out_at is not None


async def test_stop_in_a_sentence_is_not_an_opt_out(deal: Deal) -> None:
    email = await deal.receive(
        "please stop calling at night, 2,100 works",
        answer(2100, "counter", 1800),
        subject="Load 4521",
    )

    assert len(deal.requests) == 1
    assert result(email) == ("drafted", "counter", 2100, 1800)
    assert (await carrier_of(deal)).opted_out_at is None


async def test_stop_from_an_unclear_sender_changes_no_carrier(deal: Deal) -> None:
    unknown = await deal.receive("STOP", from_email="who@else.example")
    async with deal.sessions() as session:
        session.add(Carrier(org_id=deal.org_id, name="Same address", mc_number="2", email=SENDER))
        await session.commit()
    shared = await deal.receive("STOP")

    for email in (unknown, shared):
        assert (email.status, email.carrier_id) == ("needs_review", None)
    async with deal.sessions() as session:
        query = select(Carrier.opted_out_at).where(Carrier.org_id == deal.org_id)
        assert set(await session.scalars(query)) == {None}


# Negotiation from an offer


async def offer_to(deal: Deal, **values: Any) -> int:
    fields = {"status": "sent", "gmail_thread_id": "offer-thread", "sent_at": START}
    return await add_offer(deal.sessions, deal.org_id, **{**fields, **values})


def in_thread(**values: Any) -> dict[str, Any]:
    return {"gmail_thread_id": "offer-thread", "subject": REPLY_SUBJECT, **values}


async def test_price_in_the_offers_thread_gets_the_second_counter(
    auto: Deal, api: AsyncClient
) -> None:
    await offer_to(auto)

    email = await auto.receive(f"I need 2,300{QUOTE}", answer(2300, "counter", 1850), **in_thread())

    assert result(email) == ("auto_replied", "counter", 2300, 1850)
    assert email.load_id == await auto.load_id()
    prompt = auto.prompt()
    assert (prompt["body"], prompt["load_reference"]) == ("I need 2,300", "4521")
    assert prompt["earlier_messages"] == [{"from": "us", "text": OFFER.body}]
    detail = (await api.get(f"/api/emails/{email.id}")).json()
    assert detail["reply_number"] == 2
    shown = [(item["who"], item["text"], item["price"]) for item in detail["conversation"]]
    assert shown == [("us", OFFER.body, "1800.00")]
    await auto.deliver()
    [(_, thread_id)] = auto.gmail.sent
    assert thread_id == "offer-thread"


@pytest.mark.parametrize("posted_since", [None, Decimal(1900)])
async def test_yes_accepts_the_offers_rate(deal: Deal, posted_since: Decimal | None) -> None:
    await offer_to(deal)
    if posted_since is not None:  # The posted rate changed after the offer went out.
        await deal.change_load(posted_rate=posted_since)

    email = await deal.receive(f"Yes, I'll take it.{QUOTE}", answer(1800, "accept"), **in_thread())

    assert result(email) == ("drafted", "accept", 1800, None)


async def test_price_only_in_the_quoted_offer_is_never_used(deal: Deal) -> None:
    await offer_to(deal)

    email = await deal.receive(
        f"Need $2,300.{QUOTE}", answer(1800, "accept"), answer(1800, "accept"), **in_thread()
    )

    assert result(email) == ("needs_review", None, None, None)
    assert "offered_rate 1800.00 is not in the new text" in (email.review_reason or "")


async def test_a_question_goes_to_review(deal: Deal) -> None:
    await offer_to(deal)

    email = await deal.receive(
        f"Is it still available?{QUOTE}", answer(1800, "accept", confidence=0.5), **in_thread()
    )

    assert "If the carrier only asks a question, set confidence below 0.7." in " ".join(
        SYSTEM_PROMPT.split()
    )
    assert email.status == "needs_review"
    assert (email.review_reason or "").startswith("Low confidence")


async def test_offer_that_may_have_been_sent_counts_but_needs_a_broker(auto: Deal) -> None:
    await offer_to(
        auto,
        status="failed",
        error=f"TimeoutError: {MAYBE_SENT}",
        gmail_thread_id=None,
        sent_at=None,
        claimed_at=START,
    )

    email = await auto.receive("I need 2,300", answer(2300, "counter", 1850), subject="Load 4521")

    assert result(email) == ("drafted", "counter", 2300, 1850)


async def test_offer_gmail_rejected_is_ignored(deal: Deal) -> None:
    await offer_to(
        deal,
        status="failed",
        error="HTTP 400: Gmail rejected it",
        gmail_thread_id=None,
        sent_at=None,
    )

    email = await deal.receive("I need 2,300", answer(2300, "counter", 1800), subject="Load 4521")

    assert result(email) == ("drafted", "counter", 2300, 1800)
    assert "earlier_messages" not in deal.prompt()


async def test_another_orgs_offer_thread_is_never_used(deal: Deal, sessions: Sessions) -> None:
    other = Deal(sessions, await add_org(sessions, "B"))
    await offer_to(other)

    email = await deal.receive(
        "I need 2,300",
        answer(2300, "counter", 1800),
        answer(2300, "counter", 1800),
        gmail_thread_id="offer-thread",
        subject="Re: Load offer",
    )

    # Org A never offered anything: the email starts a conversation of its own.
    assert "earlier_messages" not in deal.prompt()
    assert (email.status, email.load_id) == ("needs_review", None)


# From the offer to a booked load


async def test_offer_to_booked_load(auto: Deal, api: AsyncClient) -> None:
    load = {
        "reference_number": "4600",
        "origin": "Dallas, TX",
        "destination": "Atlanta, GA",
        "pickup_date": "2027-01-15",
        "posted_rate": "1800",
        "max_rate": "2000",
    }
    load_id = (await api.post("/api/loads", json=load)).json()["id"]
    first = await auto.carrier_id()
    other = {"name": "Other", "mc_number": "2", "email": "other@carrier.example"}
    second = (await api.post("/api/carriers", json=other)).json()["id"]

    offered = await api.post(f"/api/loads/{load_id}/offers", json={"carrier_ids": [first, second]})
    assert offered.json() == {"queued": [first, second], "skipped": []}
    await auto.deliver()

    assert [thread for _, thread in auto.gmail.sent] == [None, None]
    listed = (await api.get(f"/api/loads/{load_id}/offers")).json()["offers"]
    assert [offer["status"] for offer in listed] == ["sent", "sent"]
    async with auto.sessions() as session:
        query = select(OutboundEmail.gmail_thread_id).where(
            OutboundEmail.load_id == load_id, OutboundEmail.carrier_id == first
        )
        thread_id = (await session.scalars(query)).one()
    assert thread_id is not None
    assert [offer["to_email"] for offer in listed] == [SENDER, "other@carrier.example"]
    offer_subject = "Load 4600: Dallas, TX to Atlanta, GA, pickup Jan 15"

    async def carrier_writes(number: int, text: str, script: Any) -> dict[str, Any]:
        raw = (
            f"From: Fast Freight <{SENDER}>\r\nMessage-ID: <m{number}@mail.example>\r\n"
            f"Subject: Re: {offer_subject}\r\n\r\n{text}\r\n\r\n"
            "On Mon, Jan 11, 2027 Summit wrote:\r\n> Rate: $1,800\r\n"
        )
        received = START + timedelta(minutes=number)
        auto.gmail.messages[f"m{number}"] = GmailMessage(
            id=f"m{number}",
            thread_id=thread_id,
            label_ids=("INBOX",),
            internal_date=str(int(received.timestamp() * 1000)),
            raw=base64.urlsafe_b64encode(raw.encode()).decode(),
        )
        assert await poll_once(auto.sessions, auto.gmail, auto.org_id) == 1
        assert await process_next_email(auto.sessions, FakeLlmClient([script])) is True
        await auto.deliver()
        [newest, *_] = (await api.get("/api/emails")).json()
        return newest

    counter = await carrier_writes(1, "2,300", answer(2300, "counter", 1850, load_reference="4600"))
    assert (counter["status"], counter["counter_rate"]) == ("auto_replied", "1850.00")
    agreed = await carrier_writes(
        2, "ok 1,850 works", answer(1850, "accept", load_reference="4600")
    )
    assert (agreed["status"], agreed["decision"], agreed["offered_rate"]) == (
        "drafted",
        "accept",
        "1850.00",
    )

    assert (await api.post(f"/api/emails/{agreed['id']}/approve", json={})).status_code == 200
    await auto.deliver()

    booked = (await api.get(f"/api/loads/{load_id}")).json()
    assert (booked["status"], booked["carrier_id"]) == ("covered", first)
    assert [thread for _, thread in auto.gmail.sent] == [None, None, thread_id, thread_id]
    replies = [read_raw(raw).get_content().strip() for raw, _ in auto.gmail.sent[2:]]
    assert replies == ["Thanks for your offer. We can do $1,850.", "Thanks, $1,850 works for us."]
