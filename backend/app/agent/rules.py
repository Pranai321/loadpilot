from dataclasses import dataclass
from decimal import Decimal

from app.models import Load
from app.schemas.email import Decision

# A counter offer is made when the offer is at most 10% above the load's max_rate.
COUNTER_LIMIT = Decimal("1.10")


@dataclass(frozen=True)
class RateDecision:
    decision: Decision
    counter_rate: Decimal | None
    reason: str


def check_rate_rules(load: Load, offered_rate: Decimal) -> RateDecision:
    """The brokerage's rate rules. Plain Python, so the LLM can never change a decision."""
    if load.status != "open":
        return RateDecision("decline", None, "load not available")
    if offered_rate <= load.max_rate:
        return RateDecision("accept", None, "offer is within the brokerage's limit")
    if offered_rate <= load.max_rate * COUNTER_LIMIT:
        return RateDecision("counter", load.max_rate, "offer is slightly above the limit")
    return RateDecision("decline", None, "offer is too far above the limit")
