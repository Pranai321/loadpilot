"""The earlier emails of one carrier about one load, and what they mean for a new reply. A load
offer that we sent to the carrier is the first message, and its rate is our first counter."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from functools import cached_property
from typing import Literal

from sqlalchemy import ColumnElement, and_, func, or_, select, tuple_, union
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agent import grounding
from app.agent.quotes import new_text, split_quotes
from app.agent.tools import AgentTools, reference_forms
from app.gmail.client import MAYBE_SENT
from app.models import Carrier, InboundEmail, Load, OutboundEmail

# A reply that went out: approved by a broker, or a counter sent automatically.
REPLIED_STATUSES = ("approved", "auto_replied")
SUBJECT_PREFIX = re.compile(r"^(?:\s*(?:re|fwd?)\s*:)+", re.IGNORECASE)


class SeveralLoads(Exception):
    """It is unclear which load a reply is about. The message is the review reason."""


@dataclass(frozen=True)
class ConversationMessage:
    who: Literal["carrier", "us"]
    text: str
    price: Decimal | None
    time: datetime


def was_answered(email: InboundEmail) -> bool:
    return email.status in REPLIED_STATUSES and email.draft_reply is not None


def offer_time(offer: OutboundEmail) -> datetime:
    """When the carrier got the offer. An offer that may have been sent has no sent_at."""
    return offer.sent_at or offer.claimed_at or offer.created_at


def counters_sent(
    earlier: Iterable[InboundEmail], offer: OutboundEmail | None = None
) -> list[Decimal]:
    """The counters the carrier already got, oldest first. Our load offer is the first step."""
    counters = [
        (email.received_at, email.counter_rate)
        for email in earlier
        if email.status in REPLIED_STATUSES
        and email.decision == "counter"
        and email.counter_rate is not None
    ]
    if offer is not None and offer.rate is not None:
        counters.append((offer_time(offer), offer.rate))
        counters.sort(key=lambda counter: counter[0])  # Stable: equal times keep their order.
    return [rate for _, rate in counters]


def code_set_price(email: InboundEmail) -> Decimal | None:
    """The price that our reply to this email should state."""
    if email.decision == "counter":
        return email.counter_rate
    return email.offered_rate if email.decision == "accept" else None


def price_was_edited(email: InboundEmail, load_numbers: set[str]) -> bool:
    """True if our reply states a price that the code did not set, or not the one it did set."""
    text = email.draft_reply or ""
    prices = grounding.prices_in(text, load_numbers)
    allowed = {email.offered_rate, email.counter_rate} if email.decision is not None else set()
    missing = email.decision == "counter" and email.counter_rate not in prices
    return missing or not prices <= allowed or grounding.has_unreadable_price(text)


@dataclass(frozen=True)
class Conversation:
    """A carrier's new email about a load that they wrote about before."""

    email: InboundEmail
    carrier: Carrier
    load: Load
    earlier: Sequence[InboundEmail]  # The same carrier and load, oldest first.
    # Answered emails of this thread without a load, for example after an AI failure. A broker
    # may have named a price in the reply.
    unplaced: Sequence[InboundEmail]
    # Our offer of this load to the carrier, if they got it or may have. The code set its rate.
    offer: OutboundEmail | None = None

    @cached_property
    def new_text(self) -> str:
        return new_text(self.email.body)

    @cached_property
    def price_text(self) -> str:
        """Where a new price can be. A subject that only repeats an earlier one is not new."""

        def topic(subject: str) -> str:
            return SUBJECT_PREFIX.sub("", subject).strip().lower()

        subjects = [email.subject for email in (*self.earlier, *self.unplaced)]
        if self.offer is not None:
            subjects.append(self.offer.subject)
        if topic(self.email.subject) in {topic(subject) for subject in subjects}:
            return self.new_text
        return f"{self.email.subject}\n{self.new_text}"

    @cached_property
    def load_numbers(self) -> set[str]:
        return reference_forms({self.load.reference_number})

    @cached_property
    def new_prices(self) -> set[Decimal]:
        return grounding.prices_in(self.price_text, self.load_numbers)

    @cached_property
    def counters(self) -> list[Decimal]:
        return counters_sent(self.earlier, self.offer)

    @cached_property
    def answered(self) -> list[InboundEmail]:
        return [email for email in (*self.earlier, *self.unplaced) if was_answered(email)]

    @cached_property
    def price_edited(self) -> bool:
        return any(price_was_edited(email, self.load_numbers) for email in self.answered)

    @cached_property
    def possible_offers(self) -> set[Decimal]:
        """The offered rates that the new email can mean. Without a price in it, that is our last
        counter ("yes, that works") or the carrier's last offer ("that's too low")."""
        if self.new_prices or self.price_edited:
            return self.new_prices
        offers = [email.offered_rate for email in self.earlier if email.offered_rate is not None]
        return {*self.counters[-1:], *offers[-1:]}

    def was_mentioned_before(self, price: Decimal) -> bool:
        """True if the price is anywhere in the earlier messages, also when only quoted."""
        texts = [split_quotes(self.email.body).quoted]
        if self.offer is not None:
            if price == self.offer.rate:
                return True
            texts += [self.offer.subject, self.offer.body]
        for email in (*self.earlier, *self.unplaced):
            if price in (email.offered_rate, email.counter_rate):
                return True
            texts += [email.subject, email.body, email.draft_reply or ""]
        return any(price in grounding.amounts_in(text) for text in texts)


async def find_conversation(
    session: AsyncSession, email: InboundEmail, tools: AgentTools
) -> Conversation | None:
    """The conversation that a new email continues, or None if it starts one."""
    carriers = await tools.carriers_for_sender()
    if len(carriers) != 1:
        return None
    carrier = carriers[0]
    mentioned = await tools.loads_mentioned(f"{email.subject}\n{new_text(email.body)}")
    thread_loads = await loads_of_thread(session, email, carrier.id)
    if mentioned:
        query = select(Load).where(
            Load.org_id == email.org_id, Load.reference_number.in_(mentioned)
        )
        loads = list((await session.scalars(query)).all())
    else:
        loads = thread_loads

    if len(loads) > 1:
        for load in loads:
            if (
                thread_loads
                or await earlier_emails(session, email, carrier.id, load.id)
                or await load_offer(session, email, carrier.id, load.id)
            ):
                names = ", ".join(sorted(load.reference_number for load in loads))
                about = "Email mentions" if mentioned else "The email thread is about"
                raise SeveralLoads(f"{about} several loads ({names}); handle them by hand")
        return None
    if not loads:
        return None
    earlier = await earlier_emails(session, email, carrier.id, loads[0].id)
    unplaced = await unplaced_replies(session, email, carrier.id)
    offer = await load_offer(session, email, carrier.id, loads[0].id)
    if not earlier and not unplaced and offer is None:
        return None
    return Conversation(email, carrier, loads[0], earlier, unplaced, offer)


async def loads_of_thread(
    session: AsyncSession, email: InboundEmail, carrier_id: int
) -> list[Load]:
    if email.gmail_thread_id is None:
        return []
    inbound = select(InboundEmail.load_id).where(
        InboundEmail.org_id == email.org_id,
        InboundEmail.carrier_id == carrier_id,
        InboundEmail.gmail_thread_id == email.gmail_thread_id,
        received_before(email),
    )
    # The thread that a load offer to this carrier started.
    offered = select(OutboundEmail.load_id).where(
        OutboundEmail.org_id == email.org_id,
        OutboundEmail.kind == "load_offer",
        OutboundEmail.carrier_id == carrier_id,
        OutboundEmail.gmail_thread_id == email.gmail_thread_id,
    )
    load_ids = union(inbound, offered).subquery()
    query = select(Load).where(Load.org_id == email.org_id, Load.id.in_(select(load_ids)))
    return list((await session.scalars(query)).all())


async def load_offer(
    session: AsyncSession, email: InboundEmail, carrier_id: int, load_id: int
) -> OutboundEmail | None:
    """Our offer of the load to the carrier, if the email can be about it: it is in the offer's
    thread, or the carrier got the offer before writing. An offer that Gmail clearly did not send is
    left out; one that may have been sent is kept, so nothing is sent without a broker."""
    reached = or_(
        OutboundEmail.status == "sent",
        and_(OutboundEmail.status == "failed", OutboundEmail.error.contains(MAYBE_SENT)),
    )
    sent_at = func.coalesce(OutboundEmail.sent_at, OutboundEmail.claimed_at)
    answers = sent_at < email.received_at
    if email.gmail_thread_id is not None:
        answers = or_(answers, OutboundEmail.gmail_thread_id == email.gmail_thread_id)
    query = select(OutboundEmail).where(
        OutboundEmail.org_id == email.org_id,
        OutboundEmail.kind == "load_offer",
        OutboundEmail.carrier_id == carrier_id,
        OutboundEmail.load_id == load_id,
        reached,
        answers,
    )
    return await session.scalar(query.execution_options(populate_existing=True))


def received_before(email: InboundEmail) -> ColumnElement[bool]:
    return tuple_(InboundEmail.received_at, InboundEmail.id) < tuple_(email.received_at, email.id)


async def earlier_emails(
    session: AsyncSession, email: InboundEmail, carrier_id: int, load_id: int
) -> Sequence[InboundEmail]:
    """This carrier's earlier emails about this load, oldest first, each with our reply."""
    query = (
        select(InboundEmail)
        .where(
            InboundEmail.org_id == email.org_id,
            InboundEmail.carrier_id == carrier_id,
            InboundEmail.load_id == load_id,
            received_before(email),
        )
        .order_by(InboundEmail.received_at, InboundEmail.id)
        .options(selectinload(InboundEmail.reply))
        # Read again what another worker or a broker changed meanwhile.
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(query)).all()


async def unplaced_replies(
    session: AsyncSession, email: InboundEmail, carrier_id: int
) -> Sequence[InboundEmail]:
    """Answered earlier emails of this carrier in this thread that have no load."""
    if email.gmail_thread_id is None:
        return []
    query = (
        select(InboundEmail)
        .where(
            InboundEmail.org_id == email.org_id,
            InboundEmail.gmail_thread_id == email.gmail_thread_id,
            from_same_carrier(email, carrier_id),
            InboundEmail.load_id.is_(None),
            InboundEmail.status.in_(REPLIED_STATUSES),
            received_before(email),
        )
        .order_by(InboundEmail.received_at, InboundEmail.id)
        .options(selectinload(InboundEmail.reply))
        .execution_options(populate_existing=True)
    )
    return (await session.scalars(query)).all()


def from_same_carrier(email: InboundEmail, carrier_id: int | None) -> ColumnElement[bool]:
    """An email that is not processed yet has no carrier, only the sender's address."""
    same_sender = func.lower(InboundEmail.from_email) == email.from_email.lower()
    if carrier_id is None:
        return same_sender
    return or_(InboundEmail.carrier_id == carrier_id, same_sender)


async def newer_email_id(session: AsyncSession, email: InboundEmail) -> int | None:
    """The newest later email of the same carrier about this load or in this thread."""
    same_conversation = []
    if email.carrier_id is not None and email.load_id is not None:
        same_conversation.append(
            and_(InboundEmail.carrier_id == email.carrier_id, InboundEmail.load_id == email.load_id)
        )
    if email.gmail_thread_id is not None:
        same_conversation.append(
            and_(
                InboundEmail.gmail_thread_id == email.gmail_thread_id,
                from_same_carrier(email, email.carrier_id),
            )
        )
    if not same_conversation:
        return None
    query = (
        select(InboundEmail.id)
        .where(
            InboundEmail.org_id == email.org_id,
            tuple_(InboundEmail.received_at, InboundEmail.id) > tuple_(email.received_at, email.id),
            or_(*same_conversation),
        )
        .order_by(InboundEmail.received_at.desc(), InboundEmail.id.desc())
        .limit(1)
    )
    return await session.scalar(query)


def messages_of(
    earlier: Iterable[InboundEmail], offer: OutboundEmail | None = None
) -> list[ConversationMessage]:
    """What the carrier wrote, our load offer and our replies that went out, oldest first."""
    messages = []
    for email in earlier:
        text = new_text(email.body) or email.body
        messages.append(ConversationMessage("carrier", text, email.offered_rate, email.received_at))
        if was_answered(email):
            price = code_set_price(email)
            if price not in grounding.amounts_in(email.draft_reply or ""):
                price = None  # A broker wrote something else.
            sent_at = email.reply.sent_at or email.reply.created_at if email.reply else None
            time = sent_at or email.reviewed_at or email.received_at
            messages.append(ConversationMessage("us", email.draft_reply or "", price, time))
    if offer is not None:
        time = offer_time(offer)
        place = next((i for i, message in enumerate(messages) if message.time > time), None)
        message = ConversationMessage("us", offer.body, offer.rate, time)
        messages.insert(len(messages) if place is None else place, message)
    return messages
