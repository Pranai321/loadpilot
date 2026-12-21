"""Background worker: runs the AI agent on every pending email, one at a time. It also sends
the counters that need no broker, if that is switched on."""

import asyncio
import logging
from collections.abc import Callable

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.auto_reply import send_counter
from app.agent.llm import LlmClient
from app.agent.runner import process_email
from app.models import InboundEmail

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], AsyncSession]


async def process_next_email(session_factory: SessionFactory, llm_client: LlmClient) -> bool:
    """Run the agent on the oldest pending email. Return False if there is none to take."""
    async with session_factory() as session:
        # The one query that is not limited to an org: the worker serves every brokerage.
        # Everything after it uses only the org_id of the email it found.
        # The row lock lasts until the commit; other workers skip the email instead of waiting.
        query = (
            select(InboundEmail)
            .where(InboundEmail.status == "pending")
            .order_by(InboundEmail.received_at, InboundEmail.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        email = (await session.execute(query)).scalar_one_or_none()
        if email is None:
            return False
        # Kept apart from the row, which cannot be read after a rollback.
        email_id, org_id = email.id, email.org_id
        try:
            await process_email(session, email, llm_client)
            # In the same transaction, so a counter is never stored as sent without its reply.
            await send_counter(session, email)
            # Inside the try: some bad data only fails here, when it is written.
            await session.commit()
            return True
        except Exception as error:
            # Only the type: the message can contain parts of the email.
            error_type = type(error).__name__
            await session.rollback()

    logger.error("Email %s failed with an unexpected error (%s)", email_id, error_type)
    await send_to_review(session_factory, email_id, org_id, error_type)
    return True


async def send_to_review(
    session_factory: SessionFactory, email_id: int, org_id: int, error_type: str
) -> None:
    """Take a failed email out of the queue, so it cannot block it or be retried forever."""
    async with session_factory() as session:
        await session.execute(
            update(InboundEmail)
            .where(
                InboundEmail.id == email_id,
                InboundEmail.org_id == org_id,
                # A person may have processed it since the rollback released the lock.
                InboundEmail.status == "pending",
            )
            .values(
                status="needs_review",
                review_reason=f"Unexpected error while processing ({error_type})",
            )
        )
        await session.commit()


async def run_worker(
    session_factory: SessionFactory, llm_client: LlmClient, poll_seconds: float
) -> None:
    """Process pending emails until cancelled. Cancelling rolls back the current email, so it
    stays pending."""
    while True:
        try:
            found_email = await process_next_email(session_factory, llm_client)
        except Exception as error:
            # Usually the database is unreachable. CancelledError is not an Exception.
            logger.error("Email worker error (%s); trying again", type(error).__name__)
            found_email = False
        if not found_email:
            await asyncio.sleep(poll_seconds)
