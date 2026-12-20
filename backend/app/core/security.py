from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_session
from app.models import User

password_hasher = PasswordHash((Argon2Hasher(),))

# auto_error=False: a missing token reaches get_current_user, so every 401 looks the same.
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    """The logged-in user's identity, passed to endpoints. Frozen so it cannot be changed."""

    id: int
    org_id: int
    email: str


def hash_password(password: str) -> str:
    """Hash a plain-text password with Argon2, so the real password is never stored."""
    return password_hasher.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    """Return True if the plain-text password matches the stored hash. Used at login."""
    return password_hasher.verify(password, hashed_password)


def create_access_token(user_id: int, org_id: int) -> str:
    """Create a signed JWT holding the user's id and org_id.

    The token expires after settings.access_token_expire_minutes.
    """
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)
    payload = {"sub": str(user_id), "org_id": org_id, "exp": expires_at}
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


async def get_current_user(
    token: Annotated[str | None, Depends(oauth2_scheme)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CurrentUser:
    """Return the logged-in user. This is the only place org_id comes from.

    Checks the JWT's signature, expiry and required fields, then loads the user
    from the database. Raises the same 401 if the token is missing or invalid,
    the user no longer exists, or the token's org_id does not match the user's.
    """
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if token is None:
        raise credentials_error

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "org_id", "exp"]},
        )
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, ValueError) as error:
        raise credentials_error from error

    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or user.org_id != payload["org_id"]:
        raise credentials_error
    return CurrentUser(id=user.id, org_id=user.org_id, email=user.email)
