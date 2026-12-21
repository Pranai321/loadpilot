"""Background sender: sends the queued replies and load offers, one at a time.

An email is never sent twice. When it is unclear whether Google sent it, it becomes "failed" and a
person checks the Sent folder.
"""

import asyncio
import base64
import logging
from datetime import timedelta
from email.headerregistry import Address
from email.message import EmailMessage
from email.policy import SMTP
from typing import Any

from sqlalchemy import func, select, update

from app.gmail.client import (
    MAYBE_SENT,
    GmailClient,
    GmailLoginRequired,
    GmailNotSent,
    GmailRejected,
)
from app.models import Carrier, Load, OutboundEmail
from app.worker import SessionFactory

logger = logging.getLogger(__name__)

POLL_SECONDS = 2.0
RETRY_SECONDS = 30.0  # After an error that a new attempt right away would not fix.
STALE_AFTER = timedelta(minutes=5)  # Far longer than one send can take.

# 998 is the longest line email allows. The default of 78 would encode a long Message-ID, and the
# reply could then lose its thread.
EMAIL_POLICY = SMTP.clone(max_line_length=998)


def one_line(text: str) -> str:
    """A line break in a header value could add another header."""
    return " ".join(text.split())


def build_raw(to_email: str, subject: str, body: str, in_reply_to: str | None) -> str:
    """Build the email in Gmail's "raw" format. Gmail fills in From."""
    message = EmailMessage(policy=EMAIL_POLICY)
    # Address refuses text that is not exactly one address, such as "a,b@carrier.example".
    message["To"] = Address(addr_spec=one_line(to_email))
    message["Subject"] = one_line(subject)
    if in_reply_to:
        message["In-Reply-To"] = one_line(in_reply_to)
        message["References"] = one_line(in_reply_to)
    message.set_content(body)
    return base64.urlsafe_b64encode(message.as_bytes()).decode()


async def send_next(session_factory: SessionFactory, client: GmailClient, org_id: int) -> bool:
    """Send this org's oldest queued reply. Return False if there is none.

    When the reply was definitely not sent, it is queued again and the error is raised, so the
    loop can wait before the next attempt.
    """
    await fail_stale(session_factory, org_id)
    reply = await claim(session_factory, org_id)
    if reply is None:
        return False

    if reply.kind == "load_offer":
        # It may have waited in the queue: the load or the carrier may have changed since.
        reason = await offer_obstacle(session_factory, reply)
        if reason is not None:
            await fail(session_factory, reply, reason, "it was not sent")
            return True

    try:
        raw = build_raw(reply.to_email, reply.subject, reply.body, reply.in_reply_to)
    except Exception as error:
        await fail(session_factory, reply, type(error).__name__, "it was not sent")
        return True

    try:
        sent = await client.send_message(raw, reply.gmail_thread_id)
    except (GmailLoginRequired, GmailNotSent):
        await record(session_factory, reply, status="queued", claimed_at=None)
        raise
    except GmailRejected as error:
        await fail(session_factory, reply, str(error), "Gmail rejected it")
    except Exception as error:
        await fail(session_factory, reply, type(error).__name__, MAYBE_SENT)
    else:
        await record(
            session_factory,
            reply,
            status="sent",
            sent_at=func.now(),
            gmail_message_id=sent.id,
            # A load offer started a new thread; the carrier's answer will come in it.
            gmail_thread_id=reply.gmail_thread_id or sent.thread_id,
            error=None,
        )
    return True


async def offer_obstacle(session_factory: SessionFactory, offer: OutboundEmail) -> str | None:
    """Why a load offer must not be sent now, or None."""
    async with session_factory() as session:
        query = (
            select(Load.status, Carrier.opted_out_at)
            .join(Carrier, (Carrier.org_id == Load.org_id) & (Carrier.id == offer.carrier_id))
            .where(Load.org_id == offer.org_id, Load.id == offer.load_id)
        )
        row = (await session.execute(query)).one_or_none()
    if row is None:  # Deleted meanwhile; the offer is deleted with it.
        return "Load or carrier deleted"
    if row.status != "open":
        return "Load is no longer open"
    if row.opted_out_at is not None:
        return "Carrier opted out"
    return None


async def fail_stale(session_factory: SessionFactory, org_id: int) -> None:
    """Give up on replies whose sender stopped halfway: Google may have sent them."""
    async with session_factory() as session:
        failed = await session.scalars(
            update(OutboundEmail)
            .where(
                OutboundEmail.org_id == org_id,
                OutboundEmail.status == "sending",
                OutboundEmail.claimed_at < func.now() - STALE_AFTER,
            )
            .values(status="failed", error=f"Interrupted: {MAYBE_SENT}")
            .returning(OutboundEmail.id)
        )
        reply_ids = failed.all()
        await session.commit()
    for reply_id in reply_ids:
        logger.error("Reply %s failed (Interrupted)", reply_id)


async def claim(session_factory: SessionFactory, org_id: int) -> OutboundEmail | None:
    """Mark the oldest queued reply as "sending". The commit comes before the call to Google, so
    no other sender can take the reply, also not after a crash."""
    async with session_factory() as session:
        query = (
            select(OutboundEmail)
            .where(OutboundEmail.org_id == org_id, OutboundEmail.status == "queued")
            .order_by(OutboundEmail.created_at, OutboundEmail.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        reply = (await session.execute(query)).scalar_one_or_none()
        if reply is None:
            return None
        reply.status = "sending"
        reply.claimed_at = func.now()
        await session.commit()
        return reply


async def fail(
    session_factory: SessionFactory, reply: OutboundEmail, error_type: str, explanation: str
) -> None:
    logger.error("Reply %s failed (%s)", reply.id, error_type)
    await record(session_factory, reply, status="failed", error=f"{error_type}: {explanation}")


async def record(session_factory: SessionFactory, reply: OutboundEmail, **values: Any) -> None:
    """Store what happened to a claimed reply."""
    statement = update(OutboundEmail).where(
        OutboundEmail.id == reply.id, OutboundEmail.org_id == reply.org_id
    )
    if values["status"] != "sent":
        # A reply that already became "failed" as stale is never queued again.
        statement = statement.where(OutboundEmail.status == "sending")
    async with session_factory() as session:
        await session.execute(statement.values(**values))
        await session.commit()


async def run_sender(
    session_factory: SessionFactory,
    client: GmailClient,
    org_id: int,
    poll_seconds: float = POLL_SECONDS,
    retry_seconds: float = RETRY_SECONDS,
) -> None:
    """Send queued replies until cancelled."""
    while True:
        wait = poll_seconds
        try:
            if await send_next(session_factory, client, org_id):
                continue
        except GmailLoginRequired:
            logger.error(
                "The Gmail login is missing, expired or revoked, so replies are not sent: "
                "run python -m app.gmail.login again from backend/"
            )
            wait = retry_seconds
        except GmailNotSent as error:
            logger.error("A reply could not be sent yet (%s); trying again", error)
            wait = retry_seconds
        except Exception as error:
            # Usually the database is unreachable. CancelledError is not an Exception.
            logger.error("Gmail sender error (%s); trying again", type(error).__name__)
        await asyncio.sleep(wait)
