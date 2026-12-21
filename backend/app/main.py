import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm import get_llm_client
from app.api import auth, carriers, dashboard, emails, loads
from app.core.config import settings
from app.core.db import SessionLocal, get_session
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


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Run the email worker for as long as the API runs."""
    worker = start_worker()
    try:
        yield
    finally:
        if worker is not None:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker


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
