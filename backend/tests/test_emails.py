from datetime import UTC, datetime
from decimal import Decimal

import pytest
from httpx import AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Carrier, InboundEmail, LlmCall

EMAIL = {
    "from_email": "dispatch@fastfreight.example",
    "subject": "Load 4521",
    "body": "We can do it for $1900.",
}
NO_RESULTS = {
    "carrier_id": None,
    "load_id": None,
    "offered_rate": None,
    "decision": None,
    "counter_rate": None,
    "draft_reply": None,
    "review_reason": None,
    "llm_calls": [],
    "reply_to": None,
    "reply": None,
    "conversation": [],
    "reply_number": None,
    "max_replies": 5,
    "newer_email_id": None,
}


async def post_email(client: AsyncClient, org: dict[str, str], **changes: object) -> Response:
    return await client.post("/api/emails", json={**EMAIL, **changes}, headers=org)


async def get_org_id(client: AsyncClient, org: dict[str, str]) -> int:
    return (await client.get("/api/auth/me", headers=org)).json()["org_id"]


async def test_create_email(client: AsyncClient, org_a: dict[str, str]) -> None:
    response = await post_email(client, org_a)

    assert response.status_code == 201
    email = response.json()
    assert email.pop("id") > 0
    assert email.pop("received_at")
    assert email == {
        **EMAIL,
        "status": "pending",
        "reviewed_by_user_id": None,
        "reviewed_at": None,
        "rejection_reason": None,
        "carrier_id": None,
        "load_id": None,
        "offered_rate": None,
        "decision": None,
        "counter_rate": None,
    }


async def test_sender_cannot_set_status_or_agent_results(
    client: AsyncClient, org_a: dict[str, str]
) -> None:
    created = await post_email(client, org_a, status="approved", decision="accept")

    response = await client.get(f"/api/emails/{created.json()['id']}", headers=org_a)

    assert response.json()["status"] == "pending"
    assert response.json()["decision"] is None


async def test_get_new_email_has_no_results(client: AsyncClient, org_a: dict[str, str]) -> None:
    email = (await post_email(client, org_a)).json()

    response = await client.get(f"/api/emails/{email['id']}", headers=org_a)

    assert response.status_code == 200
    assert response.json() == {**email, **NO_RESULTS, "new_text": EMAIL["body"]}


async def test_detail_separates_new_text_from_quotes(
    client: AsyncClient, org_a: dict[str, str]
) -> None:
    body = "Need $2,200.\n\nOn Mon, Jan 4, 2027 Summit wrote:\n\n> We can do $1,800."
    email = (await post_email(client, org_a, body=body)).json()

    response = await client.get(f"/api/emails/{email['id']}", headers=org_a)

    assert response.json()["new_text"] == "Need $2,200."
    assert response.json()["body"] == body


async def test_get_email_returns_results_and_llm_calls(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    org_id = await get_org_id(client, org_a)
    carrier = Carrier(org_id=org_id, name="Fast Freight", mc_number="123456", email="a@b.example")
    session.add(carrier)
    await session.flush()
    email = InboundEmail(
        org_id=org_id,
        **EMAIL,
        status="needs_review",
        carrier_id=carrier.id,
        offered_rate=Decimal("1900.00"),
        decision="counter",
        counter_rate=Decimal("1850.50"),
        draft_reply="Can you do $1850.50?",
        review_reason="Low confidence",
    )
    other_email = InboundEmail(org_id=org_id, **EMAIL)
    session.add_all([email, other_email])
    await session.flush()
    call = {"org_id": org_id, "provider": "openai", "model": "test-model", "latency_ms": 900}
    session.add(
        LlmCall(**call, email_id=email.id, attempt=1, outcome="error", error_message="Timed out")
    )
    await session.flush()
    session.add_all(
        [
            LlmCall(
                **call,
                email_id=email.id,
                attempt=2,
                outcome="valid",
                input_tokens=500,
                output_tokens=80,
            ),
            LlmCall(**call, email_id=other_email.id, attempt=1, outcome="valid"),
        ]
    )
    await session.commit()
    session.expunge_all()  # forget loaded rows, so the request reads the database

    response = await client.get(f"/api/emails/{email.id}", headers=org_a)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "needs_review"
    assert body["carrier_id"] == carrier.id
    assert body["load_id"] is None
    assert body["offered_rate"] == "1900.00"
    assert body["decision"] == "counter"
    assert body["counter_rate"] == "1850.50"
    assert body["draft_reply"] == "Can you do $1850.50?"
    assert body["review_reason"] == "Low confidence"
    first, second = body["llm_calls"]
    assert first.pop("id") < second.pop("id")
    assert first.pop("created_at") and second.pop("created_at")
    shared = {"provider": "openai", "model": "test-model", "latency_ms": 900}
    assert first == {
        **shared,
        "attempt": 1,
        "input_tokens": None,
        "output_tokens": None,
        "outcome": "error",
        "error_message": "Timed out",
    }
    assert second == {
        **shared,
        "attempt": 2,
        "input_tokens": 500,
        "output_tokens": 80,
        "outcome": "valid",
        "error_message": None,
    }


async def test_list_emails_newest_first_with_filter_and_paging(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    org_id = await get_org_id(client, org_a)
    # Saved out of order: the two from day 2 can only be ordered by id.
    for subject, day, status in (
        ("day 2, first", 2, "pending"),
        ("day 3", 3, "needs_review"),
        ("day 1", 1, "pending"),
        ("day 2, second", 2, "needs_review"),
    ):
        received_at = datetime(2026, 1, day, tzinfo=UTC)
        values = {**EMAIL, "subject": subject, "status": status, "received_at": received_at}
        session.add(InboundEmail(org_id=org_id, **values))
        await session.flush()
    await session.commit()

    async def list_subjects(query: str) -> list[str]:
        response = await client.get(f"/api/emails?{query}", headers=org_a)
        return [email["subject"] for email in response.json()]

    assert await list_subjects("") == ["day 3", "day 2, second", "day 2, first", "day 1"]
    assert await list_subjects("status=pending") == ["day 2, first", "day 1"]
    assert await list_subjects("status=approved") == []
    assert await list_subjects("limit=2&offset=1") == ["day 2, second", "day 2, first"]
    assert await list_subjects("status=needs_review&limit=1&offset=1") == ["day 2, second"]


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", "status=lost"])
async def test_list_emails_rejects_bad_filters(
    client: AsyncClient, org_a: dict[str, str], query: str
) -> None:
    response = await client.get(f"/api/emails?{query}", headers=org_a)

    assert response.status_code == 422


async def test_list_emails_shows_only_own_rows(
    client: AsyncClient, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    email_b = (await post_email(client, org_b)).json()

    for query in ("", "?status=pending"):
        assert (await client.get(f"/api/emails{query}", headers=org_a)).json() == []
        assert (await client.get(f"/api/emails{query}", headers=org_b)).json() == [email_b]


async def test_other_orgs_email_returns_404(
    client: AsyncClient, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    email_b = (await post_email(client, org_b)).json()
    url = f"/api/emails/{email_b['id']}"

    response = await client.get(url, headers=org_a)

    assert response.status_code == 404
    assert response.json() == {"detail": "Email not found"}
    assert (await client.get(url, headers=org_b)).status_code == 200


async def test_org_id_in_the_body_is_ignored(
    client: AsyncClient, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    created = await post_email(client, org_a, org_id=await get_org_id(client, org_b))

    assert created.status_code == 201
    assert (await client.get("/api/emails", headers=org_a)).json() == [created.json()]
    assert (await client.get("/api/emails", headers=org_b)).json() == []


async def test_empty_subject_is_allowed(client: AsyncClient, org_a: dict[str, str]) -> None:
    response = await post_email(client, org_a, subject="")

    assert response.status_code == 201
    assert response.json()["subject"] == ""


@pytest.mark.parametrize(
    "invalid",
    [
        {"from_email": "not-an-email"},
        {"from_email": "a\x00@b.example"},
        {"subject": None},
        {"subject": "Load\x004521"},
        {"body": " "},
        {"body": "We can\x00do it"},
    ],
)
async def test_invalid_email_returns_422(
    client: AsyncClient, org_a: dict[str, str], invalid: dict[str, object]
) -> None:
    response = await post_email(client, org_a, **invalid)

    assert response.status_code == 422
    assert (await client.get("/api/emails", headers=org_a)).json() == []


@pytest.mark.parametrize(
    ("method", "url"),
    [("POST", "/api/emails"), ("GET", "/api/emails"), ("GET", "/api/emails/1")],
)
async def test_emails_without_a_token_return_401(
    client: AsyncClient, method: str, url: str
) -> None:
    body = EMAIL if method == "POST" else None

    response = await client.request(method, url, json=body)

    assert response.status_code == 401


async def test_list_emails_filters_by_load_and_carrier(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], org_b: dict[str, str]
) -> None:
    org_id = await get_org_id(client, org_a)
    load = {
        "origin": "Dallas, TX",
        "destination": "Atlanta, GA",
        "pickup_date": "2026-01-15",
        "posted_rate": "1850.00",
        "max_rate": "2100.00",
    }
    load_1 = (
        await client.post("/api/loads", json={**load, "reference_number": "1"}, headers=org_a)
    ).json()["id"]
    load_2 = (
        await client.post("/api/loads", json={**load, "reference_number": "2"}, headers=org_a)
    ).json()["id"]
    carrier = Carrier(org_id=org_id, name="Fast", mc_number="1", email="d@fast.example")
    session.add(carrier)
    await session.commit()
    emails = [
        InboundEmail(org_id=org_id, **EMAIL, load_id=load_1, carrier_id=carrier.id),
        InboundEmail(org_id=org_id, **EMAIL, load_id=load_1, status="drafted"),
        InboundEmail(org_id=org_id, **EMAIL, load_id=load_2, carrier_id=carrier.id),
        InboundEmail(org_id=org_id, **EMAIL),
    ]
    session.add_all(emails)
    await session.commit()
    ids = [email.id for email in emails]

    async def list_ids(query: str, org: dict[str, str] = org_a) -> set[int]:
        response = await client.get(f"/api/emails?{query}", headers=org)
        assert response.status_code == 200
        return {email["id"] for email in response.json()}

    assert await list_ids(f"load_id={load_1}") == {ids[0], ids[1]}
    assert await list_ids(f"carrier_id={carrier.id}") == {ids[0], ids[2]}
    assert await list_ids(f"load_id={load_1}&carrier_id={carrier.id}") == {ids[0]}
    assert await list_ids(f"load_id={load_1}&status=drafted") == {ids[1]}
    assert await list_ids(f"load_id={load_1}", org_b) == set()
    assert await list_ids(f"carrier_id={carrier.id}", org_b) == set()


@pytest.mark.parametrize("query", ["load_id=0", "carrier_id=0", "load_id=abc"])
async def test_list_emails_rejects_bad_id_filters(
    client: AsyncClient, org_a: dict[str, str], query: str
) -> None:
    response = await client.get(f"/api/emails?{query}", headers=org_a)

    assert response.status_code == 422


async def test_list_emails_returns_agent_results(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    org_id = await get_org_id(client, org_a)
    load = {
        "reference_number": "4521",
        "origin": "Dallas, TX",
        "destination": "Atlanta, GA",
        "pickup_date": "2026-01-15",
        "posted_rate": "1850.00",
        "max_rate": "2100.00",
    }
    load_id = (await client.post("/api/loads", json=load, headers=org_a)).json()["id"]
    carrier = Carrier(org_id=org_id, name="Fast", mc_number="1", email="d@fast.example")
    session.add(carrier)
    await session.commit()
    email = InboundEmail(
        org_id=org_id,
        **EMAIL,
        status="drafted",
        load_id=load_id,
        carrier_id=carrier.id,
        offered_rate=Decimal("1900.5"),
        decision="counter",
        counter_rate=Decimal("2000"),
        draft_reply="We can do $2000.",
    )
    session.add(email)
    await session.commit()
    carrier_id = carrier.id
    session.expunge_all()  # forget loaded rows, so the request reads the database

    listed = (await client.get("/api/emails", headers=org_a)).json()

    assert len(listed) == 1
    assert listed[0]["load_id"] == load_id
    assert listed[0]["carrier_id"] == carrier_id
    assert listed[0]["offered_rate"] == "1900.50"
    assert listed[0]["decision"] == "counter"
    assert listed[0]["counter_rate"] == "2000.00"
    assert "draft_reply" not in listed[0]
    assert "llm_calls" not in listed[0]
