from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import InboundEmail

EMAIL = {
    "from_email": "dispatch@fastfreight.example",
    "subject": "Load 4521",
    "body": "We can do it for $1900.",
}
DRAFT = "Thanks, we accept $1900 for load 4521."
AGENT_REASON = "Low confidence"


async def me(client: AsyncClient, org: dict[str, str]) -> dict[str, Any]:
    return (await client.get("/api/auth/me", headers=org)).json()


async def add_email(
    client: AsyncClient,
    session: AsyncSession,
    org: dict[str, str],
    status: str,
    draft_reply: str | None = DRAFT,
    review_reason: str | None = None,
) -> int:
    """Store an email as the agent would have left it and return its id."""
    email = InboundEmail(
        org_id=(await me(client, org))["org_id"],
        **EMAIL,
        status=status,
        draft_reply=draft_reply,
        review_reason=review_reason,
    )
    session.add(email)
    await session.commit()
    session.expunge_all()  # forget loaded rows, so requests read the database
    return email.id


def assert_reviewed_now(body: dict[str, Any], user_id: int) -> None:
    assert body["reviewed_by_user_id"] == user_id
    reviewed_at = datetime.fromisoformat(body["reviewed_at"])
    assert datetime.now(UTC) - reviewed_at < timedelta(minutes=1)


async def test_approve_drafted_email(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    email_id = await add_email(client, session, org_a, "drafted")

    response = await client.post(f"/api/emails/{email_id}/approve", json={}, headers=org_a)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "approved"
    assert body["draft_reply"] == DRAFT
    assert body["rejection_reason"] is None
    assert_reviewed_now(body, (await me(client, org_a))["id"])
    saved = await client.get(f"/api/emails/{email_id}", headers=org_a)
    assert saved.json() == body


async def test_approve_with_edited_reply(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    email_id = await add_email(client, session, org_a, "drafted")

    response = await client.post(
        f"/api/emails/{email_id}/approve",
        json={"reply_text": "  We accept $1900, thanks.  "},
        headers=org_a,
    )

    assert response.status_code == 200
    assert response.json()["status"] == "approved"
    assert response.json()["draft_reply"] == "We accept $1900, thanks."


async def test_approve_blank_reply_text_keeps_draft(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    email_id = await add_email(client, session, org_a, "drafted")

    response = await client.post(
        f"/api/emails/{email_id}/approve", json={"reply_text": "   "}, headers=org_a
    )

    assert response.status_code == 200
    assert response.json()["draft_reply"] == DRAFT


async def test_approve_needs_review_email_with_reply_text(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    email_id = await add_email(
        client, session, org_a, "needs_review", draft_reply=None, review_reason=AGENT_REASON
    )

    response = await client.post(
        f"/api/emails/{email_id}/approve", json={"reply_text": "We can do $1850."}, headers=org_a
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "approved"
    assert body["draft_reply"] == "We can do $1850."
    assert body["review_reason"] == AGENT_REASON
    assert_reviewed_now(body, (await me(client, org_a))["id"])


@pytest.mark.parametrize("body", [{}, {"reply_text": None}, {"reply_text": "  "}])
async def test_approve_needs_review_without_draft_or_reply_is_422(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], body: dict[str, Any]
) -> None:
    email_id = await add_email(client, session, org_a, "needs_review", draft_reply=None)

    response = await client.post(f"/api/emails/{email_id}/approve", json=body, headers=org_a)

    assert response.status_code == 422
    saved = (await client.get(f"/api/emails/{email_id}", headers=org_a)).json()
    assert saved["status"] == "needs_review"
    assert saved["reviewed_by_user_id"] is None
    assert saved["reviewed_at"] is None


async def test_reject_with_reason_keeps_agent_review_reason(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    email_id = await add_email(client, session, org_a, "needs_review", review_reason=AGENT_REASON)

    response = await client.post(
        f"/api/emails/{email_id}/reject", json={"reason": "  Rate too high  "}, headers=org_a
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "rejected"
    assert body["rejection_reason"] == "Rate too high"
    assert body["review_reason"] == AGENT_REASON
    assert body["draft_reply"] == DRAFT
    assert_reviewed_now(body, (await me(client, org_a))["id"])
    saved = await client.get(f"/api/emails/{email_id}", headers=org_a)
    assert saved.json() == body


async def test_reject_drafted_email(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str]
) -> None:
    email_id = await add_email(client, session, org_a, "drafted")

    response = await client.post(
        f"/api/emails/{email_id}/reject", json={"reason": "Wrong load"}, headers=org_a
    )

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"
    assert response.json()["review_reason"] is None


@pytest.mark.parametrize("body", [{}, {"reason": ""}, {"reason": "   "}, {"reason": None}])
async def test_reject_without_reason_is_422(
    client: AsyncClient, session: AsyncSession, org_a: dict[str, str], body: dict[str, Any]
) -> None:
    email_id = await add_email(client, session, org_a, "drafted")

    response = await client.post(f"/api/emails/{email_id}/reject", json=body, headers=org_a)

    assert response.status_code == 422
    saved = (await client.get(f"/api/emails/{email_id}", headers=org_a)).json()
    assert saved["status"] == "drafted"


@pytest.mark.parametrize("status", ["pending", "approved", "rejected"])
@pytest.mark.parametrize(
    ("action", "body"),
    [("approve", {"reply_text": "We accept."}), ("reject", {"reason": "No"})],
)
async def test_review_of_email_not_awaiting_review_is_409(
    client: AsyncClient,
    session: AsyncSession,
    org_a: dict[str, str],
    status: str,
    action: str,
    body: dict[str, Any],
) -> None:
    email_id = await add_email(client, session, org_a, status)
    before = (await client.get(f"/api/emails/{email_id}", headers=org_a)).json()

    response = await client.post(f"/api/emails/{email_id}/{action}", json=body, headers=org_a)

    assert response.status_code == 409
    assert response.json() == {"detail": "Email is not awaiting review"}
    after = await client.get(f"/api/emails/{email_id}", headers=org_a)
    assert after.json() == before


@pytest.mark.parametrize(
    ("action", "body"),
    [("approve", {"reply_text": "We accept."}), ("reject", {"reason": "No"})],
)
async def test_org_cannot_review_another_orgs_email(
    client: AsyncClient,
    session: AsyncSession,
    org_a: dict[str, str],
    org_b: dict[str, str],
    action: str,
    body: dict[str, Any],
) -> None:
    email_id = await add_email(client, session, org_b, "drafted")
    before = (await client.get(f"/api/emails/{email_id}", headers=org_b)).json()

    response = await client.post(f"/api/emails/{email_id}/{action}", json=body, headers=org_a)

    assert response.status_code == 404
    assert response.json() == {"detail": "Email not found"}
    after = await client.get(f"/api/emails/{email_id}", headers=org_b)
    assert after.json() == before


@pytest.mark.parametrize(
    ("action", "body"),
    [("approve", {"reply_text": "We accept."}), ("reject", {"reason": "No"})],
)
async def test_review_of_missing_email_is_404(
    client: AsyncClient, org_a: dict[str, str], action: str, body: dict[str, Any]
) -> None:
    response = await client.post(f"/api/emails/999999/{action}", json=body, headers=org_a)

    assert response.status_code == 404


@pytest.mark.parametrize(
    ("action", "body"),
    [("approve", {"reply_text": "We accept."}), ("reject", {"reason": "No"})],
)
async def test_review_without_token_is_401(
    client: AsyncClient,
    session: AsyncSession,
    org_a: dict[str, str],
    action: str,
    body: dict[str, Any],
) -> None:
    email_id = await add_email(client, session, org_a, "drafted")

    response = await client.post(f"/api/emails/{email_id}/{action}", json=body)

    assert response.status_code == 401
    saved = (await client.get(f"/api/emails/{email_id}", headers=org_a)).json()
    assert saved["status"] == "drafted"


def preflight_headers(origin: str) -> dict[str, str]:
    return {
        "Origin": origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Authorization, Content-Type",
    }


async def test_cors_preflight_from_frontend_is_allowed(client: AsyncClient) -> None:
    response = await client.options(
        "/api/emails", headers=preflight_headers("http://localhost:3000")
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert "access-control-allow-credentials" not in response.headers


async def test_cors_preflight_from_other_origin_is_refused(client: AsyncClient) -> None:
    response = await client.options(
        "/api/emails", headers=preflight_headers("https://evil.example")
    )

    assert "access-control-allow-origin" not in response.headers
