import asyncio
import json
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.agent.llm import FakeLlmClient, LlmResponse, ToolCall
from app.core.config import settings
from app.core.db import get_session
from app.main import app
from app.models import Carrier, Load, Organization

BACKEND_DIR = Path(__file__).resolve().parents[1]
ORG_PREFIX = "Worker test "
SENDER = "dispatch@fastfreight.example"
TIMEOUT = 5  # Seconds. A test that would hang fails instead.

Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture(autouse=True)
def gmail_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never contact Google from a test, even if .env switches the poller or the sender on. Counters
    wait for a broker unless a test switches automatic ones on."""
    monkeypatch.setattr(settings, "gmail_poll_enabled", False)
    monkeypatch.setattr(settings, "gmail_send_enabled", False)
    monkeypatch.setattr(settings, "auto_send_counters", False)


@pytest.fixture(scope="session")
def migrated_database_url() -> str:
    """Migrate the test database and return its URL. Refuse to touch the dev database."""
    url = settings.test_database_url
    assert url, "TEST_DATABASE_URL is missing from .env"
    assert make_url(url).database != make_url(settings.database_url).database, (
        "TEST_DATABASE_URL must not use the dev database"
    )

    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env={**os.environ, "DATABASE_URL": url},
        check=True,
    )
    return url


@pytest.fixture
async def session(migrated_database_url: str) -> AsyncIterator[AsyncSession]:
    """Give a test a session whose changes are all undone afterwards."""
    engine = create_async_engine(migrated_database_url)
    async with engine.connect() as connection:
        transaction = await connection.begin()
        async with AsyncSession(
            connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
        ) as test_session:
            yield test_session
        await transaction.rollback()
    await engine.dispose()


@pytest.fixture
async def client(session: AsyncSession) -> AsyncIterator[AsyncClient]:
    """Give a test an HTTP client whose requests use the rolled-back test session."""
    app.dependency_overrides[get_session] = lambda: session
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as test_client:
        yield test_client
    app.dependency_overrides.clear()


async def sign_up_org(client: AsyncClient, name: str, email: str) -> dict[str, str]:
    """Create an organization and return the headers that log its user in."""
    body = {"organization_name": name, "email": email, "password": "correct-horse"}
    response = await client.post("/api/auth/signup", json=body)
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
async def org_a(client: AsyncClient) -> dict[str, str]:
    return await sign_up_org(client, "Org A", "ana@org-a.example")


@pytest.fixture
async def org_b(client: AsyncClient) -> dict[str, str]:
    return await sign_up_org(client, "Org B", "ben@org-b.example")


@pytest.fixture
async def sessions(migrated_database_url: str) -> AsyncIterator[Sessions]:
    """Sessions that really commit. Each one uses its own database connection."""
    engine = create_async_engine(migrated_database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def delete_test_orgs() -> None:
        async with factory() as session:
            # Everything an organization owns is deleted with it.
            await session.execute(
                delete(Organization).where(Organization.name.startswith(ORG_PREFIX))
            )
            await session.commit()

    await delete_test_orgs()  # Left over if an earlier run was killed.
    try:
        yield factory
    finally:
        await delete_test_orgs()
        await engine.dispose()


async def add_org(sessions: Sessions, name: str = "A") -> int:
    """Commit an organization with load 4521 and the carrier who sends the emails."""
    async with sessions() as session:
        organization = Organization(name=ORG_PREFIX + name)
        session.add(organization)
        await session.flush()
        session.add_all(
            [
                Load(
                    org_id=organization.id,
                    reference_number="4521",
                    origin="Dallas, TX",
                    destination="Atlanta, GA",
                    pickup_date=date(2027, 1, 15),
                    posted_rate=Decimal("1800.00"),
                    max_rate=Decimal("2000.00"),
                ),
                Carrier(
                    org_id=organization.id, name=f"Carrier {name}", mc_number="1", email=SENDER
                ),
            ]
        )
        await session.commit()
        return organization.id


def accept_draft() -> LlmResponse:
    arguments = {
        "load_reference": "4521",
        "offered_rate": 1900,
        "decision": "accept",
        "counter_rate": None,
        "reply_text": "Thanks, $1,900 works for us.",
        "confidence": 0.9,
    }
    call = ToolCall(id="call_1", name="draft_reply", arguments=json.dumps(arguments))
    return LlmResponse((call,), None, 300, 40, "fake", "fake-model")


def fake_client(drafts: int = 1) -> FakeLlmClient:
    return FakeLlmClient([accept_draft() for _ in range(drafts)])


async def cancel(task: asyncio.Task[None]) -> None:
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, TIMEOUT)
