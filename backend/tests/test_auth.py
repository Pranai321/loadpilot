import base64
import json

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import create_access_token
from app.models import Organization, User

EMAIL = "dana@acme.example"
PASSWORD = "correct-horse"


async def sign_up(client: AsyncClient, email: str = EMAIL, **extra: object) -> Response:
    body = {"organization_name": "Acme Brokerage", "email": email, "password": PASSWORD, **extra}
    return await client.post("/api/auth/signup", json=body)


async def log_in(client: AsyncClient, email: str = EMAIL, password: str = PASSWORD) -> Response:
    return await client.post("/api/auth/login", data={"username": email, "password": password})


async def get_me(client: AsyncClient, token: str) -> Response:
    return await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})


async def get_user(session: AsyncSession, email: str = EMAIL) -> User:
    result = await session.execute(select(User).where(User.email == email))
    return result.scalar_one()


def assert_credentials_error(response: Response) -> None:
    assert response.status_code == 401
    assert response.json() == {"detail": "Could not validate credentials"}
    assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_signup_returns_a_token(client: AsyncClient, session: AsyncSession) -> None:
    response = await sign_up(client, email="  Dana@Acme.example ")

    assert response.status_code == 201
    assert response.json()["access_token"]
    assert response.json()["token_type"] == "bearer"
    user = await get_user(session)
    assert user.hashed_password.startswith("$argon2")


@pytest.mark.parametrize(
    "invalid",
    [{"email": "not-an-email"}, {"password": "short"}, {"organization_name": "  "}],
)
async def test_signup_rejects_invalid_input(client: AsyncClient, invalid: dict[str, str]) -> None:
    response = await sign_up(client, **invalid)

    assert response.status_code == 422


async def test_signup_ignores_org_id_in_the_body(
    client: AsyncClient, session: AsyncSession
) -> None:
    await sign_up(client)
    first_user = await get_user(session)

    response = await sign_up(client, email="eve@other.example", org_id=first_user.org_id)

    assert response.status_code == 201
    second_user = await get_user(session, "eve@other.example")
    assert second_user.org_id != first_user.org_id


async def test_duplicate_email_returns_409_and_creates_nothing(
    client: AsyncClient, session: AsyncSession
) -> None:
    await sign_up(client)
    count_organizations = select(func.count()).select_from(Organization)
    before = await session.scalar(count_organizations)

    response = await sign_up(client, email="DANA@acme.example")

    assert response.status_code == 409
    assert await session.scalar(count_organizations) == before


async def test_login_returns_a_working_token(client: AsyncClient) -> None:
    await sign_up(client)

    response = await log_in(client, email=" Dana@Acme.example ")

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    me = await get_me(client, response.json()["access_token"])
    assert me.status_code == 200


async def test_login_failures_look_the_same(client: AsyncClient) -> None:
    await sign_up(client)

    wrong_password = await log_in(client, password="wrong-password")
    unknown_email = await log_in(client, email="nobody@acme.example")

    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


async def test_me_returns_the_right_user_and_org(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = (await sign_up(client)).json()["access_token"]
    await sign_up(client, email="eve@other.example")
    user = await get_user(session)

    response = await get_me(client, token)

    assert response.status_code == 200
    assert response.json() == {"id": user.id, "email": EMAIL, "org_id": user.org_id}


async def test_me_without_a_token_returns_401(client: AsyncClient) -> None:
    assert_credentials_error(await client.get("/api/auth/me"))


async def test_me_with_a_tampered_token_returns_401(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = (await sign_up(client)).json()["access_token"]
    await sign_up(client, email="eve@other.example")
    other_user = await get_user(session, "eve@other.example")
    header, payload, signature = token.split(".")
    padding = "=" * (-len(payload) % 4)
    claims = json.loads(base64.urlsafe_b64decode(payload + padding))
    claims.update(sub=str(other_user.id), org_id=other_user.org_id)
    new_payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")

    assert_credentials_error(await get_me(client, f"{header}.{new_payload}.{signature}"))


async def test_me_with_an_expired_token_returns_401(
    client: AsyncClient, session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await sign_up(client)
    user = await get_user(session)
    monkeypatch.setattr(settings, "access_token_expire_minutes", -1)

    token = create_access_token(user.id, user.org_id)

    assert_credentials_error(await get_me(client, token))


async def test_me_with_another_orgs_id_in_the_token_returns_401(
    client: AsyncClient, session: AsyncSession
) -> None:
    await sign_up(client)
    await sign_up(client, email="eve@other.example")
    user = await get_user(session)
    other_user = await get_user(session, "eve@other.example")

    token = create_access_token(user.id, other_user.org_id)

    assert_credentials_error(await get_me(client, token))


async def test_me_for_a_deleted_user_returns_401(
    client: AsyncClient, session: AsyncSession
) -> None:
    token = (await sign_up(client)).json()["access_token"]
    await session.execute(delete(User).where(User.email == EMAIL))
    await session.commit()

    assert_credentials_error(await get_me(client, token))
