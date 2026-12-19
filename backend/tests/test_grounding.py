from decimal import Decimal

import pytest

from app.agent.grounding import amounts_in, mentions_reference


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
