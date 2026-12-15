from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import settings
from app.core.db import get_session
from app.main import app


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as test_client:
        yield test_client
    app.dependency_overrides.clear()


async def test_health_returns_200_when_database_is_up(client: AsyncClient) -> None:
    assert settings.test_database_url, "TEST_DATABASE_URL is missing from .env"
    engine = create_async_engine(settings.test_database_url)

    async def get_test_session() -> AsyncIterator[AsyncSession]:
        async with AsyncSession(engine) as session:
            yield session

    app.dependency_overrides[get_session] = get_test_session
    response = await client.get("/api/health")
    await engine.dispose()

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_health_returns_503_when_session_raises(client: AsyncClient) -> None:
    class BrokenSession:
        async def execute(self, statement: object) -> None:
            raise ConnectionRefusedError("database is down")

    app.dependency_overrides[get_session] = lambda: BrokenSession()
    response = await client.get("/api/health")

    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "unreachable"}
