"""Scoring for the model comparison. Pure functions: no database, network or model calls."""

import math
import statistics
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

MONTHLY_EMAILS = 10_000


@dataclass(frozen=True)
class Outcome:
    """What is compared. Two outcomes are the same when all three fields match."""

    status: str
    decision: str | None
    counter_rate: Decimal | None


@dataclass(frozen=True)
class ScoredRun:
    """The parts of one agent run that scoring needs."""

    email_id: str
    expected: Outcome
    actual: Outcome
    provider_error: bool
    first_attempt_valid: bool
    latency_ms: int
    input_tokens: int
    output_tokens: int
    cost: Decimal
    offered_rate: Decimal | None = None
    # Checked only when set: for emails where a misread offer gives the same decision.
    expected_offered_rate: Decimal | None = None


@dataclass(frozen=True)
class Summary:
    runs: int
    accuracy: float
    consistency: float
    first_attempt_valid_rate: float
    provider_errors: int
    median_latency_ms: float
    p95_latency_ms: int
    avg_input_tokens: float
    avg_output_tokens: float
    avg_cost: Decimal
    monthly_cost: Decimal


def is_correct(run: ScoredRun) -> bool:
    """Whether the run reached the expected outcome."""
    # A provider error also ends in needs_review, so it must never pass as a right answer.
    if run.provider_error:
        return False
    # A person decides every email in review, so reaching review is what counts. A low-confidence
    # draft is in review too, but still carries the rules' decision.
    if run.expected.status == "needs_review":
        return run.actual.status == "needs_review"
    if run.expected_offered_rate is not None and run.offered_rate != run.expected_offered_rate:
        return False
    return run.actual == run.expected


def percentile(values: Sequence[int], percent: int) -> int:
    """Nearest-rank percentile: always one of the measured values."""
    rank = math.ceil(len(values) * percent / 100)
    return sorted(values)[max(rank, 1) - 1]


def summarize(runs: Sequence[ScoredRun]) -> Summary:
    """Score all runs of one model."""
    if not runs:
        raise ValueError("there are no runs to score")
    count = len(runs)
    outcomes: dict[str, set[Outcome]] = defaultdict(set)
    for run in runs:
        outcomes[run.email_id].add(run.actual)
    latencies = [run.latency_ms for run in runs]
    avg_cost = sum((run.cost for run in runs), Decimal(0)) / count
    return Summary(
        runs=count,
        accuracy=sum(is_correct(run) for run in runs) / count,
        consistency=sum(len(seen) == 1 for seen in outcomes.values()) / len(outcomes),
        first_attempt_valid_rate=sum(run.first_attempt_valid for run in runs) / count,
        provider_errors=sum(run.provider_error for run in runs),
        median_latency_ms=statistics.median(latencies),
        p95_latency_ms=percentile(latencies, 95),
        avg_input_tokens=sum(run.input_tokens for run in runs) / count,
        avg_output_tokens=sum(run.output_tokens for run in runs) / count,
        avg_cost=avg_cost,
        monthly_cost=avg_cost * MONTHLY_EMAILS,
    )
