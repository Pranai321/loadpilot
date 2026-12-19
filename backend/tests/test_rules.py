from decimal import Decimal

import pytest

from app.agent.rules import check_rate_rules
from app.models import Load


def make_load(max_rate: str = "2000.00", status: str = "open") -> Load:
    return Load(max_rate=Decimal(max_rate), status=status)


@pytest.mark.parametrize(
    ("offered_rate", "decision", "counter_rate"),
    [
        ("1.00", "accept", None),
        ("1999.99", "accept", None),
        ("2000.00", "accept", None),
        ("2000.01", "counter", "2000.00"),
        ("2199.99", "counter", "2000.00"),
        ("2200.00", "counter", "2000.00"),
        ("2200.01", "decline", None),
        ("9999.00", "decline", None),
    ],
)
def test_open_load_boundaries(offered_rate: str, decision: str, counter_rate: str | None) -> None:
    result = check_rate_rules(make_load(), Decimal(offered_rate))

    assert result.decision == decision
    assert result.counter_rate == (None if counter_rate is None else Decimal(counter_rate))


@pytest.mark.parametrize(
    ("offered_rate", "decision"),
    [("2041.10", "counter"), ("2041.11", "decline")],
)
def test_limit_with_a_fraction_of_a_cent(offered_rate: str, decision: str) -> None:
    """1855.55 * 1.10 is 2041.105, so 2041.10 is under the limit and 2041.11 is over it."""
    result = check_rate_rules(make_load(max_rate="1855.55"), Decimal(offered_rate))

    assert result.decision == decision


@pytest.mark.parametrize("status", ["covered", "delivered", "cancelled"])
def test_load_that_is_not_open_is_declined(status: str) -> None:
    result = check_rate_rules(make_load(status=status), Decimal("100.00"))

    assert result.decision == "decline"
    assert result.counter_rate is None
    assert result.reason == "load not available"


def test_counter_rate_is_the_max_rate() -> None:
    result = check_rate_rules(make_load(max_rate="1850.50"), Decimal("1900.00"))

    assert result.decision == "counter"
    assert result.counter_rate == Decimal("1850.50")
