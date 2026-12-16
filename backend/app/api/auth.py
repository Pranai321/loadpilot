from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.core.security import (
    CurrentUser,
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.models import Organization, User
from app.schemas.auth import MeResponse, SignupRequest, TokenResponse

router = APIRouter(prefix="/api/auth", tags=["auth"])

# Checked when the email is unknown, so both login failures take the same time.
DUMMY_HASH = hash_password("not-a-real-password")


@router.post("/signup", status_code=status.HTTP_201_CREATED)
async def signup(
    data: SignupRequest, session: Annotated[AsyncSession, Depends(get_session)]
) -> TokenResponse:
    # Argon2 is slow on purpose; a worker thread keeps other requests moving.
    hashed_password = await run_in_threadpool(hash_password, data.password)

    try:
        organization = Organization(name=data.organization_name)
        session.add(organization)
        await session.flush()
        user = User(org_id=organization.id, email=data.email, hashed_password=hashed_password)
        session.add(user)
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email is already registered"
        ) from error

    return TokenResponse(access_token=create_access_token(user.id, user.org_id))


@router.post("/login")
async def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> TokenResponse:
    email = form.username.strip().lower()
    result = await session.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    stored_hash = user.hashed_password if user else DUMMY_HASH
    password_ok = await run_in_threadpool(verify_password, form.password, stored_hash)
    if user is None or not password_ok:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return TokenResponse(access_token=create_access_token(user.id, user.org_id))


@router.get("/me")
async def me(current_user: Annotated[CurrentUser, Depends(get_current_user)]) -> MeResponse:
    return MeResponse(id=current_user.id, email=current_user.email, org_id=current_user.org_id)
