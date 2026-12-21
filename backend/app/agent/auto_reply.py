"""Sends a counter without a broker, when nothing about it is in doubt. Accepts and declines
always wait for a broker."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import grounding, rules
from app.agent.conversation import (
    Conversation,
    SeveralLoads,
    find_conversation,
    newer_email_id,
)
from app.agent.tools import AgentTools, reference_forms
from app.core.config import settings
from app.gmail.reply import queued_reply
from app.models import InboundEmail, Load


async def send_counter(session: AsyncSession, email: InboundEmail) -> None:
    """Queue the reply of a counter that the agent just drafted. If any check fails, the email
    stays "drafted" for a broker. The caller commits."""
    if (
        not settings.auto_send_counters
        or email.status != "drafted"
        or email.decision != "counter"
        or email.offered_rate is None
    ):
        return
    # Until the commit, no broker can change or book the load, and no other worker can send a
    # counter for it. What follows sees everything that was committed before.
    # key_share: storing the email already took a weak lock on the load, in every worker. A full
    # lock would make two workers wait for each other.
    query = select(Load).where(Load.org_id == email.org_id, Load.id == email.load_id)
    locked = query.with_for_update(key_share=True).execution_options(populate_existing=True)
    load = (await session.scalars(locked)).one()
    reply = await queued_reply(session, email)
    if reply is None or await newer_email_id(session, email) is not None:
        return

    try:
        conversation = await find_conversation(session, email, AgentTools(session, email))
    except SeveralLoads:  # A load was added since the agent read the email.
        return
    counters = conversation.counters if conversation else []
    rates = rules.check_rate_rules(load, email.offered_rate, counters)
    if (rates.decision, rates.counter_rate) != ("counter", email.counter_rate):
        return
    if (
        not states_only_the_counter(email, load)
        or not is_clear_offer(email, load, conversation)
        or (conversation is not None and not is_settled(conversation))
    ):
        return

    session.add(reply)
    email.status = "auto_replied"


def states_only_the_counter(email: InboundEmail, load: Load) -> bool:
    text = email.draft_reply or ""
    prices = grounding.prices_in(text, reference_forms({load.reference_number}))
    return prices == {email.counter_rate} and not grounding.has_unreadable_price(text)


def is_clear_offer(email: InboundEmail, load: Load, conversation: Conversation | None) -> bool:
    """True if the email states a new offer and no other price that we could simply accept."""
    if conversation is None:
        text = f"{email.subject}\n{email.body}"
        prices = grounding.prices_in(text, reference_forms({load.reference_number}))
    else:
        text, prices = conversation.price_text, conversation.new_prices
    if email.offered_rate not in prices or grounding.has_unreadable_price(text):
        return False
    acceptable = {price for price in prices if price <= load.max_rate}
    if not acceptable:
        return True
    # "1,850 is too low, need 2,100" is clear: they name our last counter and one new price. In
    # "we said 2,200, but OK, 1,850" the higher price is not new, so they may be agreeing.
    return (
        conversation is not None
        and acceptable == set(conversation.counters[-1:])
        and prices - acceptable == {email.offered_rate}
        and not conversation.was_mentioned_before(email.offered_rate)
    )


def is_settled(conversation: Conversation) -> bool:
    """True if the carrier got all our earlier replies and our offer, with the prices that the code
    set."""
    offer = conversation.offer
    return (
        not conversation.price_edited
        and (offer is None or offer.status == "sent")
        and all(
            email.reply is not None and email.reply.status == "sent"
            for email in conversation.answered
        )
    )
