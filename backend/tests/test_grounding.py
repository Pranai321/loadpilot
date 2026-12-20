from decimal import Decimal

import pytest

from app.agent.grounding import amounts_in, mentions_reference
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
