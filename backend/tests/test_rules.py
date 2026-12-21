from decimal import Decimal

import pytest

from app.agent.rules import NO_ANSWER, check_rate_rules
from app.models import Load


def make_load(
    max_rate: str = "2000.00", status: str = "open", posted_rate: str = "1800.00"
) -> Load:
    return Load(posted_rate=Decimal(posted_rate), max_rate=Decimal(max_rate), status=status)


@pytest.mark.parametrize(
    ("offered_rate", "decision", "counter_rate"),
    [
        ("1.00", "accept", None),
        ("1999.99", "accept", None),
        ("2000.00", "accept", None),
        ("2000.01", "counter", "1800.00"),
        ("2200.00", "counter", "1800.00"),
        ("2200.01", "counter", "1800.00"),
        ("6000.00", "counter", "1800.00"),
        ("9999.00", "counter", "1800.00"),
    ],
)
def test_open_load_boundaries(offered_rate: str, decision: str, counter_rate: str | None) -> None:
    result = check_rate_rules(make_load(), Decimal(offered_rate))

    assert result.decision == decision
    assert result.counter_rate == (None if counter_rate is None else Decimal(counter_rate))


@pytest.mark.parametrize("offered_rate", ["2000.01", "6000.00"])
def test_offer_above_max_is_first_countered_at_the_posted_rate(offered_rate: str) -> None:
    """Just above max and 3x max both get the posted rate, never a decline."""
    result = check_rate_rules(make_load(), Decimal(offered_rate))

    assert result.decision == "counter"
    assert result.counter_rate == Decimal("1800.00")
    assert result.reason == "the brokerage's answer to this offer"


@pytest.mark.parametrize("status", ["covered", "delivered", "cancelled"])
def test_load_that_is_not_open_is_declined(status: str) -> None:
    result = check_rate_rules(make_load(status=status), Decimal("100.00"))

    assert result.decision == "decline"
    assert result.counter_rate is None
    assert result.reason == "load not available"


def test_first_counter_keeps_the_cents_of_the_posted_rate() -> None:
    result = check_rate_rules(
        make_load(max_rate="1850.50", posted_rate="1850.50"), Decimal("1900.00")
    )

    assert result.decision == "counter"
    assert result.counter_rate == Decimal("1850.50")


# A negotiation


def counters(posted_rate: str, max_rate: str) -> list[str]:
    """Every counter that a carrier gets who never comes down."""
    load, sent = make_load(max_rate=max_rate, posted_rate=posted_rate), list[Decimal]()
    while (result := check_rate_rules(load, Decimal("9000"), sent)).counter_rate is not None:
        assert result.decision == "counter"
        assert load.posted_rate <= result.counter_rate <= load.max_rate
        assert not sent or result.counter_rate > sent[-1]
        sent.append(result.counter_rate)
    assert result == NO_ANSWER
    return [str(rate) for rate in sent]


@pytest.mark.parametrize(
    ("posted_rate", "max_rate", "steps"),
    [
        ("1800.00", "2000.00", ["1800.00", "1850.00", "1900.00", "1950.00", "2000.00"]),
        # 1,825, 1,875 and so on are rounded half up to the nearest $10.
        ("1800.00", "1900.00", ["1800.00", "1830.00", "1850.00", "1880.00", "1900.00"]),
        # Never below the posted rate or above the max, also after rounding.
        ("1803.00", "1997.00", ["1803.00", "1850.00", "1900.00", "1950.00", "1997.00"]),
        # Rounding gives 1,800 again, so the second counter is the max and the last one.
        ("1800.00", "1815.00", ["1800.00", "1815.00"]),
        ("1800.00", "1800.00", ["1800.00"]),
    ],
)
def test_counters_go_up_in_steps(posted_rate: str, max_rate: str, steps: list[str]) -> None:
    assert counters(posted_rate, max_rate) == steps


@pytest.mark.parametrize("max_rate", ["1850.00", "1840.00"])
def test_max_lowered_to_or_below_the_last_counter(max_rate: str) -> None:
    sent = [Decimal("1800"), Decimal("1850")]

    assert check_rate_rules(make_load(max_rate=max_rate), Decimal("2200"), sent) == NO_ANSWER


def test_max_lowered_but_still_above_the_last_counter() -> None:
    sent = [Decimal("1800"), Decimal("1850")]
    result = check_rate_rules(make_load(max_rate="1870.00"), Decimal("2200"), sent)

    # The third step is 1,840, which is not higher than 1,850.
    assert result.counter_rate == Decimal("1870.00")


def test_acceptable_offer_and_closed_load_ignore_the_earlier_counters() -> None:
    sent = [Decimal(rate) for rate in (1800, 1850, 1900, 1950, 2000)]

    assert check_rate_rules(make_load(), Decimal("2000"), sent).decision == "accept"
    assert (
        check_rate_rules(make_load(status="covered"), Decimal("2200"), sent).decision == "decline"
    )


@pytest.mark.parametrize("sent", [[], [1800], [1800, 1850, 1900, 1950], [2000]])
@pytest.mark.parametrize("offered_rate", ["1900", "2200"])
def test_reason_never_names_a_limit(sent: list[int], offered_rate: str) -> None:
    rates = [Decimal(rate) for rate in sent]
    reason = check_rate_rules(make_load(), Decimal(offered_rate), rates).reason

    assert not any(word in reason.lower() for word in ("max", "limit", "budget", "2000"))
