from dataclasses import dataclass
from decimal import Decimal

from app.models import Load
from app.schemas.email import Decision


@dataclass(frozen=True)
class RateDecision:
    decision: Decision
    counter_rate: Decimal | None
    reason: str


def check_rate_rules(load: Load, offered_rate: Decimal) -> RateDecision:
    """The brokerage's rate rules. Plain Python, so the LLM can never change a decision.

    A load that is not open is declined. An offer at or below max_rate is accepted. Every
    offer above max_rate, however high, gets a counter at max_rate.
    """
    if load.status != "open":
        return RateDecision("decline", None, "load not available")
    if offered_rate <= load.max_rate:
        return RateDecision("accept", None, "offer is within the brokerage's limit")
    return RateDecision("counter", load.max_rate, "offer is above the limit; counter at our max")
