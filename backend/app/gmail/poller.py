"""Background poller: saves each new email of a Gmail inbox as a pending email. It only reads the
inbox; the worker processes what it saves."""

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.gmail.client import GmailClient, GmailLoginRequired, GmailMessage
from app.gmail.parse import ParsedEmail, parse_email, read_email, skip_reason
from app.models import InboundEmail, Organization
from app.worker import SessionFactory

logger = logging.getLogger(__name__)


async def poll_once(
    session_factory: SessionFactory,
    client: GmailClient,
    org_id: int,
    skipped: set[str] | None = None,
) -> int:
    """Save the inbox's new messages as pending emails of this organization. Return how many.

    `skipped` remembers, between polls, the ids of messages that will never be stored.
    """
    if skipped is None:
        skipped = set()
    message_ids = await client.list_message_ids()
    skipped.intersection_update(message_ids)  # Forget messages that are no longer listed.
    known = skipped | await stored_ids(session_factory, org_id, message_ids)

    saved = 0
    # Gmail lists the newest first. Save the oldest first.
    for message_id in reversed(message_ids):
        if message_id in known:
            continue
        try:
            message = await client.get_message(message_id)
            email = await read_or_skip(message, skipped)
            if email is not None:
                saved += await save(session_factory, org_id, message, email)
        except GmailLoginRequired:
            raise  # Every other message would fail too.
        except Exception as error:
            # Only the type: the message can contain parts of the email. Tried again next poll.
            logger.error("Gmail message %s failed (%s)", message_id, type(error).__name__)
    return saved


async def stored_ids(
    session_factory: SessionFactory, org_id: int, message_ids: list[str]
) -> set[str]:
    async with session_factory() as session:
        query = select(InboundEmail.gmail_message_id).where(
            InboundEmail.org_id == org_id, InboundEmail.gmail_message_id.in_(message_ids)
        )
        return {stored for stored in await session.scalars(query) if stored is not None}


def read_message(message: GmailMessage) -> ParsedEmail | str:
    """Return the email, or the reason to skip it."""
    email = read_email(message)
    return skip_reason(message, email) or parse_email(message, email)


async def read_or_skip(message: GmailMessage, skipped: set[str]) -> ParsedEmail | None:
    """Parse a message. One that is skipped or unreadable is remembered: fetching it again would
    give the same result."""
    try:
        # In a thread: parsing a large message would hold up the API's requests.
        result = await asyncio.to_thread(read_message, message)
    except Exception as error:
        skipped.add(message.id)
        logger.error("Gmail message %s is unreadable (%s)", message.id, type(error).__name__)
        return None
    if isinstance(result, str):
        skipped.add(message.id)
        # A warning, so it is visible with the default logging settings.
        logger.warning("Gmail message %s skipped: %s", message.id, result)
        return None
    return result


async def save(
    session_factory: SessionFactory, org_id: int, message: GmailMessage, email: ParsedEmail
) -> int:
    """Insert the email unless another poller already did. Return the number of new rows."""
    statement = (
        insert(InboundEmail)
        .values(
            org_id=org_id,
            from_email=email.from_email,
            subject=email.subject,
            body=email.body,
            received_at=email.received_at,
            gmail_message_id=message.id,
            gmail_thread_id=message.thread_id,
            message_id_header=email.message_id_header,
        )
        .on_conflict_do_nothing(index_elements=["org_id", "gmail_message_id"])
        .returning(InboundEmail.id)
    )
    async with session_factory() as session:
        new_id = await session.scalar(statement)
        await session.commit()
    return 0 if new_id is None else 1


async def organization_exists(session_factory: SessionFactory, org_id: int) -> bool:
    async with session_factory() as session:
        query = select(Organization.id).where(Organization.id == org_id)
        return await session.scalar(query) is not None


async def run_poller(
    session_factory: SessionFactory, client: GmailClient, org_id: int, poll_seconds: float
) -> None:
    """Poll the inbox until cancelled. Stops by itself only if the organization does not exist."""
    organization_checked = False
    skipped: set[str] = set()
    while True:
        try:
            if not organization_checked:
                if not await organization_exists(session_factory, org_id):
                    logger.warning(
                        "GMAIL_ORG_ID is %s, but no such organization exists: "
                        "the Gmail poller is not running",
                        org_id,
                    )
                    return
                organization_checked = True
            await poll_once(session_factory, client, org_id, skipped)
        except GmailLoginRequired:
            logger.error(
                "The Gmail login is missing, expired or revoked: "
                "run python -m app.gmail.login again from backend/"
            )
        except Exception as error:
            # Usually Google or the database is unreachable. CancelledError is not an Exception.
            logger.error("Gmail poller error (%s); trying again", type(error).__name__)
        await asyncio.sleep(poll_seconds)
