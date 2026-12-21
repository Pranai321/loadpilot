from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.models import Load
from app.schemas.email import MAX_REPLIES, Decision


@dataclass(frozen=True)
class RateDecision:
    # None means that the code has no answer: a person must handle the offer.
    decision: Decision | None
    counter_rate: Decimal | None
    # Shown to the model, so it never says that a price is our max or limit.
    reason: str


NO_ANSWER = RateDecision(None, None, "a person must answer this offer")


def check_rate_rules(
    load: Load, offered_rate: Decimal, earlier_counters: Sequence[Decimal] = ()
) -> RateDecision:
    """The brokerage's rate rules. Plain Python, so the LLM can never change a decision.

    A load that is not open is declined. An offer at or below max_rate is accepted. An offer above
    it gets the next counter. `earlier_counters` are the ones this carrier already got for this
    load, oldest first.
    """
    if load.status != "open":
        return RateDecision("decline", None, "load not available")
    if offered_rate <= load.max_rate:
        return RateDecision("accept", None, "the offer works for the brokerage")
    counter_rate = next_counter(load, earlier_counters)
    if counter_rate is None:
        return NO_ANSWER
    return RateDecision("counter", counter_rate, "the brokerage's answer to this offer")


def next_counter(load: Load, earlier_counters: Sequence[Decimal]) -> Decimal | None:
    """Five equal steps from posted_rate to max_rate, each one higher than the last counter. None
    when no counter is left."""
    last = earlier_counters[-1] if earlier_counters else None
    if len(earlier_counters) >= MAX_REPLIES or (last is not None and last >= load.max_rate):
        return None
    step = (load.max_rate - load.posted_rate) * len(earlier_counters) / (MAX_REPLIES - 1)
    rounded = ((load.posted_rate + step) / 10).quantize(Decimal(1), ROUND_HALF_UP) * 10
    counter = min(max(rounded, load.posted_rate), load.max_rate)
    if last is not None and counter <= last:
        counter = load.max_rate
    return counter.quantize(Decimal("0.01"))
