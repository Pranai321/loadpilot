import logging
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import auth, carriers, emails, loads
from app.core.db import get_session

logger = logging.getLogger(__name__)

app = FastAPI(title="LoadPilot API")
app.include_router(auth.router)
app.include_router(carriers.router)
app.include_router(loads.router)
app.include_router(emails.router)


@app.get("/api/health")
async def health(session: Annotated[AsyncSession, Depends(get_session)]) -> JSONResponse:
    try:
        await session.execute(text("SELECT 1"))
    except Exception as error:
        logger.warning("Health check failed: %s", type(error).__name__)
        return JSONResponse(status_code=503, content={"status": "error", "database": "unreachable"})
    return JSONResponse(content={"status": "ok", "database": "ok"})
