import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import settings
from app.core.db import get_session
from app.main import app

BACKEND_DIR = Path(__file__).resolve().parents[1]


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
