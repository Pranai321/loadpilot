import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm import get_llm_client
from app.api import auth, carriers, dashboard, emails, loads, offers
from app.core.config import settings
from app.core.db import SessionLocal, get_session
from app.gmail.client import GmailApiClient
from app.gmail.poller import run_poller
from app.gmail.sender import run_sender
from app.worker import run_worker

logger = logging.getLogger(__name__)


def start_worker() -> asyncio.Task[None] | None:
    """Start the email worker if it is switched on and OpenAI is configured."""
    if not settings.auto_process_emails:
        return None
    try:
        llm_client = get_llm_client()
    except HTTPException:
        logger.warning(
            "AUTO_PROCESS_EMAILS is on, but OPENAI_API_KEY or OPENAI_MODEL is missing: "
            "the email worker is not running"
        )
        return None
    return asyncio.create_task(run_worker(SessionLocal, llm_client, settings.worker_poll_seconds))


def gmail_org_id(setting: str, task: str) -> int | None:
    """The brokerage that owns the inbox, or None with a warning if Gmail is not configured."""
    if settings.gmail_org_id is None:
        logger.warning("%s is on, but GMAIL_ORG_ID is missing: %s is not running", setting, task)
        return None
    if not settings.gmail_token_file.is_file():
        logger.warning(
            "%s is on, but the token file is missing: %s is not running. "
            "Run python -m app.gmail.login from backend/, then restart the API",
            setting,
            task,
        )
        return None
    return settings.gmail_org_id


def start_poller() -> asyncio.Task[None] | None:
    """Start the Gmail poller if it is switched on and configured. The poller itself checks that
    the organization exists, so an unreachable database only delays it."""
    if not settings.gmail_poll_enabled:
        return None
    org_id = gmail_org_id("GMAIL_POLL_ENABLED", "the Gmail poller")
    if org_id is None:
        return None
    client = GmailApiClient(settings.gmail_token_file)
    return asyncio.create_task(
        run_poller(SessionLocal, client, org_id, settings.gmail_poll_seconds)
    )


def start_sender() -> asyncio.Task[None] | None:
    """Start the Gmail sender if it is switched on and configured."""
    if not settings.gmail_send_enabled:
        return None
    org_id = gmail_org_id("GMAIL_SEND_ENABLED", "the Gmail sender")
    if org_id is None:
        return None
    # Not the poller's client: its connection is not thread-safe.
    client = GmailApiClient(settings.gmail_token_file)
    return asyncio.create_task(run_sender(SessionLocal, client, org_id))


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Run the email worker, the Gmail poller and the Gmail sender for as long as the API runs."""
    started = (start_worker(), start_poller(), start_sender())
    tasks = [task for task in started if task is not None]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        # Waits for all of them, also when one ended early or failed.
        await asyncio.gather(*tasks, return_exceptions=True)


app = FastAPI(title="LoadPilot API", lifespan=lifespan)
# The frontend sends a bearer token, not cookies, so credentials stay off.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(auth.router)
app.include_router(carriers.router)
app.include_router(loads.router)
app.include_router(offers.router)
app.include_router(emails.router)
app.include_router(dashboard.router)


@app.get("/api/health")
async def health(session: Annotated[AsyncSession, Depends(get_session)]) -> JSONResponse:
    try:
        await session.execute(text("SELECT 1"))
    except Exception as error:
        logger.warning("Health check failed: %s", type(error).__name__)
        return JSONResponse(status_code=503, content={"status": "error", "database": "unreachable"})
    return JSONResponse(content={"status": "ok", "database": "ok"})
