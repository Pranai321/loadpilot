from decimal import Decimal

import pytest

from app.agent.grounding import (
    amounts_in,
    has_unreadable_price,
    mentions_reference,
    per_mile_rate,
    prices_in,
    reveals_limit,
)
from app.agent.tools import normalize_reference


@pytest.mark.parametrize(
    ("text", "amounts"),
    [
        ("We can do $1,850", {"1850"}),
        ("We can do 1850", {"1850"}),
        ("We can do $1,850.00.", {"1850"}),
        ("$ 2,100.5 all in", {"2100.5"}),
        ("Posted $1,800, we want $1,950.", {"1800", "1950"}),
        ("($2,150)", {"2150"}),
        ("US$1900/mile", {"1900"}),
        ("1.85k", set()),
        ("1.850", set()),
        ("1,85", set()),
        ("12,3456", set()),
        ("no numbers here", set()),
    ],
)
def test_amounts_in(text: str, amounts: set[str]) -> None:
    assert amounts_in(text) == {Decimal(amount) for amount in amounts}


@pytest.mark.parametrize(
    ("text", "reference", "found"),
    [
        ("Load 4521 for $1,900", "4521", True),
        ("Load #4521 for $1,900", "4521", True),
        ("About load 4521.", "4521", True),
        ("ld-4521 please", "LD-4521", True),
        ("Load 14521", "4521", False),
        ("Load 45210", "4521", False),
        ("Load ##4521", "4521", False),
        ("No load number", "4521", False),
    ],
)
def test_mentions_reference(text: str, reference: str, found: bool) -> None:
    assert mentions_reference(text, reference) is found


@pytest.mark.parametrize(
    ("text", "ignore", "amounts"),
    [
        ("Is 4521 still available?", {"4521"}, set()),
        ("4521 for $1,900", {"4521"}, {"1900"}),
        ("Load #4521 for 1900", {"4521"}, {"1900"}),
        ("LD-4521 for 1900", {"LD-4521", "4521"}, {"1900"}),
        ("Load 1850 for $1,850", {"1850"}, {"1850"}),
        ("Load 1850 for 1,850", {"1850"}, {"1850"}),
        ("Load 1850 for 1850", {"1850"}, set()),
        ("Load 1850 for 1850.00", {"1850"}, {"1850"}),
        ("Load 4521, rate 4521", set(), {"4521"}),
    ],
)
def test_amounts_in_ignores_load_numbers(text: str, ignore: set[str], amounts: set[str]) -> None:
    assert amounts_in(text, ignore=ignore) == {Decimal(amount) for amount in amounts}


@pytest.mark.parametrize(
    ("reference", "normalized"),
    [
        ("LD-4521", "4521"),
        ("ld4521", "4521"),
        ("LD 4521", "4521"),
        ("Load 4521", "4521"),
        ("Load #4521", "4521"),
        ("load no. 4521", "4521"),
        ("Load number: 4521", "4521"),
        ("No. 4521", "4521"),
        ("#4521", "4521"),
        ("4521", None),
        ("LDN7", None),
        ("LD-", None),
        ("Loader 4521", None),
    ],
)
def test_normalize_reference(reference: str, normalized: str | None) -> None:
    assert normalize_reference(reference) == normalized


@pytest.mark.parametrize(
    ("text", "amount", "per_mile"),
    [
        ("We can run 4521 at $2.40/mile, 850 miles.", "2.40", True),
        # Within the window, so flagged too: a false alarm goes to review, never to a draft.
        ("We can run 4521 at $2.40/mile, 850 miles.", "850", True),
        ("2.40 per mile", "2.40", True),
        ("2.40 Per Mi all in", "2.40", True),
        ("$2.40 /mi", "2.40", True),
        ("RPM 2.40", "2.40", True),
        ("$1,900 is about 2.40 rpm", "1900", True),
        ("$1,900 flat, about 2.40/mile", "1900", True),
        ("$1,900 flat for the whole trip, about 2.40/mile", "1900", False),
        ("$1,900\n/mile", "1900", False),
        ("$1,900, 850 miles", "1900", False),
        ("$1,900 for the rpms", "1900", False),
    ],
)
def test_per_mile_rate(text: str, amount: str, per_mile: bool) -> None:
    assert per_mile_rate(text, Decimal(amount)) is per_mile


@pytest.mark.parametrize(
    ("text", "prices"),
    [
        ("OK, $1,900 works", {"1900"}),
        ("need 2100", {"2100"}),
        ("need 2100, truck is empty", {"2100"}),
        ("need 2100 truck is empty", {"2100"}),
        ("2,100 and not 1,850.00", {"2100", "1850"}),
        ("$850 miles", {"850"}),
        ("US$2,100", {"2100"}),
        ("we may 2,100", {"2100"}),
        ("MC 2100", {"2100"}),
        ("on Jan 15 2050 works", {"2050"}),
        ("2100 'all in'", {"2100"}),
        # Unknown numbers count, so that nothing is assumed about the email.
        ("truck 5310", {"5310"}),
        # Certainly not prices:
        ("Yes, load 4521 works, #4521", set()),
        ("Pickup 1/15, 01/15/2027 or 2027-01-15", set()),
        ("Jan 15, Jan. 15th, 2027, 15 January 2027, May 3", set()),
        ("at 14:00, 3:30 pm, 8am or 8 a.m.", set()),
        ("Call (555) 123-4567, 555-123-4567 or +1 555.123.4567 or 5551234567", set()),
        ("MC 123456, MC#123456, MC123456, DOT 1234567, US DOT: 1234567", set()),
        ("850 miles, 42,000 lbs, 42k lbs, 53 ft, 53' trailer, 100%", set()),
        ("2 trucks and 3 days", set()),
    ],
)
def test_prices_in(text: str, prices: set[str]) -> None:
    assert prices_in(text, {"4521"}) == {Decimal(price) for price in prices}
    assert not has_unreadable_price(text)


@pytest.mark.parametrize(
    "text",
    [
        "need 2.1k",
        "2k works",
        "twenty-one hundred",
        "two thousand",
        "1900usd",
        "1.900",
        "$1,85",
        "2 grand",
    ],
)
def test_unreadable_price(text: str) -> None:
    assert has_unreadable_price(text)


@pytest.mark.parametrize(
    "text",
    [
        "$2,000 is our max.",
        "$2,000 is the maximum",
        "That is our limit.",
        "We are at our ceiling",
        "This is over budget; $1,900",
        "Best and final: $1,900",
        "$1,900 is the best we can do",
        "The most I can pay is $1,900",
        "the highest rate we\u2019ll pay",
        "We can\u2019t go any higher than $1,900",
        "We cannot pay more.",
        "$1,900 is our best rate",
        "This is our final offer",
        "We can go up to $2,000",
        "No more than $1,900",
    ],
)
def test_reveals_limit(text: str) -> None:
    assert reveals_limit(text)


@pytest.mark.parametrize(
    "text",
    [
        "Thanks for $2,150. We can do $1,800.",
        "We can do $1,850 for load 4521. Does that work for you? All the best, Summit",
        "Thanks, $1,900 works for us. Best regards",
        "Sorry, this load is no longer available.",
    ],
)
def test_normal_replies_reveal_nothing(text: str) -> None:
    assert not reveals_limit(text)
