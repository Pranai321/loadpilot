from dataclasses import replace
from decimal import Decimal

import pytest
from scoring import Outcome, ScoredRun, is_correct, percentile, summarize

COUNTER = Outcome("drafted", "counter", Decimal("2000.00"))
REVIEW = Outcome("needs_review", None, None)

RUN = ScoredRun(
    email_id="a",
    expected=COUNTER,
    actual=COUNTER,
    provider_error=False,
    first_attempt_valid=True,
    latency_ms=1000,
    input_tokens=100,
    output_tokens=10,
    cost=Decimal("0.001"),
)


def test_run_is_correct_when_the_whole_outcome_matches() -> None:
    assert is_correct(RUN)
    assert is_correct(replace(RUN, actual=replace(COUNTER, counter_rate=Decimal("2000"))))


@pytest.mark.parametrize(
    "actual",
    [
        replace(COUNTER, status="needs_review"),
        replace(COUNTER, decision="accept"),
        replace(COUNTER, counter_rate=Decimal("1999.99")),
        replace(COUNTER, counter_rate=None),
    ],
)
def test_run_is_incorrect_when_any_field_differs(actual: Outcome) -> None:
    assert not is_correct(replace(RUN, actual=actual))


def test_provider_error_is_incorrect_even_when_review_was_expected() -> None:
    review = replace(RUN, expected=REVIEW, actual=REVIEW)
    assert is_correct(review)
    assert not is_correct(replace(review, provider_error=True))


def test_expected_review_only_needs_the_status() -> None:
    review = replace(RUN, expected=REVIEW)
    low_confidence = Outcome("needs_review", "accept", None)
    assert is_correct(replace(review, actual=low_confidence))
    assert not is_correct(replace(review, actual=Outcome("drafted", "accept", None)))


def test_offered_rate_is_checked_only_when_expected() -> None:
    assert is_correct(replace(RUN, offered_rate=Decimal("1900.00")))
    checked = replace(RUN, expected_offered_rate=Decimal("1950"))
    assert is_correct(replace(checked, offered_rate=Decimal("1950.00")))
    assert not is_correct(replace(checked, offered_rate=Decimal("1900.00")))
    assert not is_correct(checked)


def test_percentile_uses_the_nearest_rank() -> None:
    assert percentile(list(range(100, 0, -1)), 95) == 95
    assert percentile([30, 10, 20], 95) == 30
    assert percentile([7], 95) == 7


def test_summarize() -> None:
    runs = [
        RUN,
        replace(RUN, latency_ms=3000, input_tokens=300, output_tokens=30, cost=Decimal("0.003")),
        # Email b: one right answer and one provider error. The outcomes differ.
        replace(RUN, email_id="b", latency_ms=2000, first_attempt_valid=False),
        replace(
            RUN,
            email_id="b",
            actual=REVIEW,
            provider_error=True,
            first_attempt_valid=False,
            latency_ms=6000,
            input_tokens=0,
            output_tokens=0,
            cost=Decimal(0),
        ),
    ]

    summary = summarize(runs)

    assert summary.runs == 4
    assert summary.accuracy == 0.75
    assert summary.consistency == 0.5
    assert summary.first_attempt_valid_rate == 0.5
    assert summary.provider_errors == 1
    assert summary.median_latency_ms == 2500
    assert summary.p95_latency_ms == 6000
    assert summary.avg_input_tokens == 125
    assert summary.avg_output_tokens == 12.5
    assert summary.avg_cost == Decimal("0.00125")
    assert summary.monthly_cost == Decimal("12.5")


def test_summarize_needs_at_least_one_run() -> None:
    with pytest.raises(ValueError, match="no runs"):
        summarize([])
