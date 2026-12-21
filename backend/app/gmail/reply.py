"""Decides who gets the reply to an email, and builds the reply that waits to be sent."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Carrier, InboundEmail, OutboundEmail


async def reply_address(session: AsyncSession, email: InboundEmail) -> str | None:
    """The address an approved reply is sent to, or None if it cannot be emailed.

    It is always a carrier's address stored for this org, never one written in the email: an
    email can name any address, for example in Reply-To.
    """
    if (
        not settings.gmail_send_enabled
        or email.org_id != settings.gmail_org_id
        or email.gmail_thread_id is None
    ):
        return None
    query = select(Carrier.email).where(Carrier.org_id == email.org_id)
    if email.carrier_id is not None:
        query = query.where(Carrier.id == email.carrier_id)
    else:
        query = query.where(func.lower(Carrier.email) == email.from_email.lower())
    # Two matches mean the address is shared, so the sender is unclear.
    addresses = (await session.scalars(query.limit(2))).all()
    return addresses[0] if len(addresses) == 1 else None


def reply_subject(subject: str) -> str:
    return subject if subject.lower().startswith("re:") else f"Re: {subject}"


async def queued_reply(session: AsyncSession, email: InboundEmail) -> OutboundEmail | None:
    """The row that makes the sender send this email's approved reply, or None."""
    to_email = await reply_address(session, email)
    if to_email is None or email.gmail_thread_id is None or email.draft_reply is None:
        return None
    return OutboundEmail(
        org_id=email.org_id,
        inbound_email_id=email.id,
        to_email=to_email,
        subject=reply_subject(email.subject),
        body=email.draft_reply,
        gmail_thread_id=email.gmail_thread_id,
        in_reply_to=email.message_id_header,
    )
