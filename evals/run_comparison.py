"""Run the real AI agent on the sample emails with several OpenAI models and compare them.

From the repo root:
    backend/.venv/bin/python evals/run_comparison.py --models gpt-5.6-luna gpt-5.6-terra --runs 3

Add --dataset emails_hard.json for the harder emails, and --label to tell runs of the same day
apart (--label after gives 2026-12-20-luna-vs-terra-hard-after.md).

This calls the OpenAI API and costs money. It only uses the test database.
"""

import argparse
import asyncio
import html
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from scoring import MONTHLY_EMAILS, Outcome, ScoredRun, Summary, is_correct, summarize
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, create_async_engine

from app.agent.llm import LlmClient, OpenAiClient
from app.agent.runner import MAX_STEPS_PER_ATTEMPT, process_email
from app.core.config import settings
from app.models import Carrier, InboundEmail, LlmCall, Load, Organization

EVALS_DIR = Path(__file__).resolve().parent
BACKEND_DIR = EVALS_DIR.parent / "backend"
RESULTS_DIR = EVALS_DIR / "results"

# US dollars per 1M tokens: (input, output). Standard tier, checked on 2026-12-20.
# Source: https://developers.openai.com/api/docs/models/gpt-5.6-luna.md
PRICES = {
    "gpt-5.6-luna": (Decimal("0.20"), Decimal("1.20")),
    "gpt-5.6-terra": (Decimal("2.00"), Decimal("12.00")),
}

# Provider errors that every later run would hit too, so the comparison stops.
FATAL_ERRORS = {
    "AuthenticationError",
    "BadRequestError",
    "NotFoundError",
    "PermissionDeniedError",
}

NOTES = """\
## Notes

- A run is correct when status, decision and counter rate all match the expected outcome, and \
the offered rate too where one is expected. When needs_review is expected, only the status must \
match: a person decides those emails. A run with a provider error is always incorrect, because it \
ends in needs_review for the wrong reason.
- All models run with `reasoning_effort="none"`, as the agent does in production.
- Cost is an upper estimate: cached input tokens are cheaper, but the agent does not record them.
- Latency is the sum of a run's LLM calls, including any automatic retries by the OpenAI library.
- Emails without a usable offer lower the first-attempt valid rate for every model: the agent \
has no way to answer "no rate given", so it usually reaches review through two invalid attempts.

- The agent's guardrails apply to every run: a load reference is found with or without a prefix \
such as "LD-", an email that mentions several loads goes to review, and a load number never \
counts as a price, and an offer that looks per mile or is far below the posted rate goes to \
review.
"""


class ComparisonError(Exception):
    """The comparison cannot run or continue. The message is shown to the user."""


@dataclass(frozen=True)
class RunRow:
    """One email, one model, one run."""

    model: str
    run: int
    draft_reply: str | None
    review_reason: str | None
    llm_calls: int
    attempts: int
    score: ScoredRun

    def to_json(self) -> dict[str, Any]:
        return {
            "email_id": self.score.email_id,
            "model": self.model,
            "run": self.run,
            "correct": is_correct(self.score),
            "expected": {
                **outcome_json(self.score.expected),
                "offered_rate": self.score.expected_offered_rate,
            },
            **outcome_json(self.score.actual),
            "offered_rate": self.score.offered_rate,
            "draft_reply": self.draft_reply,
            "review_reason": self.review_reason,
            "llm_calls": self.llm_calls,
            "attempts": self.attempts,
            "first_attempt_valid": self.score.first_attempt_valid,
            "provider_error": self.score.provider_error,
            "latency_ms": self.score.latency_ms,
            "input_tokens": self.score.input_tokens,
            "output_tokens": self.score.output_tokens,
            "cost_usd": self.score.cost,
        }


def outcome_json(outcome: Outcome) -> dict[str, Any]:
    return {
        "status": outcome.status,
        "decision": outcome.decision,
        "counter_rate": outcome.counter_rate,
    }


def to_decimal(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


def parse_expected(expected: dict[str, Any]) -> Outcome:
    return Outcome(
        status=expected["status"],
        decision=expected["decision"],
        counter_rate=to_decimal(expected["counter_rate"]),
    )


def dataset_suffix(dataset: Path) -> str:
    """emails.json keeps the plain report name; emails_hard.json adds "-hard"."""
    name = dataset.stem.removeprefix("emails").strip("_-")
    return f"-{name}" if name else ""


def test_database_url() -> str:
    """Return the test database's URL. Refuse to touch the dev database."""
    url = settings.test_database_url
    if not url:
        raise ComparisonError("TEST_DATABASE_URL is missing from .env")
    if make_url(url).database == make_url(settings.database_url).database:
        raise ComparisonError("TEST_DATABASE_URL must not use the dev database")
    return url


def migrate(url: str) -> None:
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=BACKEND_DIR,
        env={**os.environ, "DATABASE_URL": url},
        check=True,
    )


async def add_seed(session: AsyncSession, seed: dict[str, Any]) -> int:
    """Add the organization with its carriers and loads. Return the organization's id."""
    organization = Organization(name=seed["organization"])
    session.add(organization)
    await session.flush()
    session.add_all(Carrier(org_id=organization.id, **carrier) for carrier in seed["carriers"])
    for load in seed["loads"]:
        values = {
            **load,
            "pickup_date": date.fromisoformat(load["pickup_date"]),
            "posted_rate": Decimal(load["posted_rate"]),
            "max_rate": Decimal(load["max_rate"]),
        }
        session.add(Load(org_id=organization.id, **values))
    await session.flush()
    return organization.id


async def run_once(
    engine: AsyncEngine, seed: dict[str, Any], sample: dict[str, Any], client: LlmClient, run: int
) -> RunRow:
    """Run the agent on a fresh copy of one email, then roll back everything it wrote."""
    async with engine.connect() as connection:
        transaction = await connection.begin()
        try:
            async with AsyncSession(
                connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
            ) as session:
                email = InboundEmail(
                    org_id=await add_seed(session, seed),
                    from_email=sample["from"],
                    subject=sample["subject"],
                    body=sample["body"],
                )
                session.add(email)
                await session.flush()
                await session.refresh(email)
                await process_email(session, email, client)
                await session.flush()
                await session.refresh(email)
                query = select(LlmCall).where(
                    LlmCall.org_id == email.org_id, LlmCall.email_id == email.id
                )
                calls = (await session.execute(query.order_by(LlmCall.id))).scalars().all()
                return build_row(sample, client.model, run, email, calls)
        finally:
            await transaction.rollback()


def build_row(
    sample: dict[str, Any], model: str, run: int, email: InboundEmail, calls: Sequence[LlmCall]
) -> RunRow:
    input_tokens = sum(call.input_tokens or 0 for call in calls)
    output_tokens = sum(call.output_tokens or 0 for call in calls)
    input_price, output_price = PRICES[model]
    # Using every step without reaching a decision means the agent never finished.
    out_of_steps = len(calls) == MAX_STEPS_PER_ATTEMPT and email.decision is None
    return RunRow(
        model=model,
        run=run,
        draft_reply=email.draft_reply,
        review_reason=email.review_reason,
        llm_calls=len(calls),
        attempts=max(call.attempt for call in calls),
        score=ScoredRun(
            email_id=sample["id"],
            expected=parse_expected(sample["expected"]),
            actual=Outcome(email.status, email.decision, email.counter_rate),
            provider_error=any(call.outcome == "error" for call in calls),
            first_attempt_valid=all(call.outcome == "valid" for call in calls) and not out_of_steps,
            latency_ms=sum(call.latency_ms for call in calls),
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=(input_tokens * input_price + output_tokens * output_price) / 1_000_000,
            offered_rate=email.offered_rate,
            expected_offered_rate=to_decimal(sample["expected"].get("offered_rate")),
        ),
    )


def stop_on_fatal_error(row: RunRow) -> None:
    for name in FATAL_ERRORS:
        if row.score.provider_error and f"({name})" in (row.review_reason or ""):
            raise ComparisonError(f"{row.model}: OpenAI refused the request ({name})")


async def compare(
    url: str,
    seed: dict[str, Any],
    emails: Sequence[dict[str, Any]],
    models: Sequence[str],
    runs: int,
    make_client: Callable[[str], LlmClient],
) -> list[RunRow]:
    """Run every email with every model. One at a time, so runs do not slow each other down."""
    clients = [make_client(model) for model in models]
    rows: list[RunRow] = []
    total = runs * len(emails) * len(clients)
    engine = create_async_engine(url)
    try:
        for run in range(1, runs + 1):
            for sample in emails:
                # Models take turns on each email, so slow periods affect them equally.
                for client in clients:
                    row = await run_once(engine, seed, sample, client, run)
                    stop_on_fatal_error(row)
                    rows.append(row)
                    mark = "ok" if is_correct(row.score) else "WRONG"
                    print(f"[{len(rows)}/{total}] {client.model} {sample['id']}: {mark}")
    finally:
        await engine.dispose()
    return rows


def table(header: Sequence[str], body: Sequence[Sequence[str]]) -> str:
    lines = [header, ["---"] * len(header), *body]
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def cell(text: str) -> str:
    """Make free text safe inside a Markdown table cell."""
    escaped = html.escape(text, quote=False).replace("\\", "\\\\")
    escaped = escaped.replace("|", "\\|").replace("$", "\\$")
    return "<br>".join(escaped.splitlines())


def describe(outcome: Outcome, offered_rate: Decimal | None = None) -> str:
    text = outcome.status
    if outcome.decision is not None:
        text += f", {outcome.decision}"
    if outcome.counter_rate is not None:
        text += f" {outcome.counter_rate:,.2f}"
    if offered_rate is not None:
        text += f" (offer {offered_rate:,.2f})"
    return text


def summary_table(summaries: dict[str, Summary]) -> str:
    rows: list[tuple[str, Callable[[Summary], str]]] = [
        ("Runs", lambda s: str(s.runs)),
        ("Accuracy", lambda s: f"{s.accuracy:.1%}"),
        ("Consistency", lambda s: f"{s.consistency:.1%}"),
        ("First-attempt valid", lambda s: f"{s.first_attempt_valid_rate:.1%}"),
        ("Provider errors", lambda s: str(s.provider_errors)),
        ("Median latency per email", lambda s: f"{s.median_latency_ms / 1000:.2f} s"),
        ("P95 latency per email", lambda s: f"{s.p95_latency_ms / 1000:.2f} s"),
        ("Average input tokens per email", lambda s: f"{s.avg_input_tokens:,.0f}"),
        ("Average output tokens per email", lambda s: f"{s.avg_output_tokens:,.0f}"),
        ("Average cost per email (USD)", lambda s: f"{s.avg_cost:.6f}"),
        (f"Cost for {MONTHLY_EMAILS:,} emails/month (USD)", lambda s: f"{s.monthly_cost:,.2f}"),
    ]
    body = [[label, *(show(summary) for summary in summaries.values())] for label, show in rows]
    return table(["Metric", *summaries], body)


def outcomes_cell(rows: Sequence[RunRow]) -> str:
    lines = []
    for row in rows:
        mark = "✅" if is_correct(row.score) else "❌"
        error = " (provider error)" if row.score.provider_error else ""
        lines.append(f"{mark} {describe(row.score.actual, row.score.offered_rate)}{error}")
    return "<br>".join(lines)


def draft_cell(row: RunRow) -> str:
    if row.draft_reply is not None:
        return cell(row.draft_reply)
    return f"_No draft: {cell(row.review_reason or 'no reason given')}_"


def email_table(
    emails: Sequence[dict[str, Any]], models: Sequence[str], rows: Sequence[RunRow]
) -> str:
    header = ["Email", "Expected"]
    header += [f"{model} outcomes" for model in models]
    header += [f"{model} draft (run 1)" for model in models]
    body = []
    for sample in emails:
        by_model = [
            [row for row in rows if row.model == model and row.score.email_id == sample["id"]]
            for model in models
        ]
        body.append(
            [
                sample["id"],
                describe(
                    parse_expected(sample["expected"]),
                    to_decimal(sample["expected"].get("offered_rate")),
                ),
                *(outcomes_cell(model_rows) for model_rows in by_model),
                *(draft_cell(model_rows[0]) for model_rows in by_model),
            ]
        )
    return table(header, body)


def notes_section(emails: Sequence[dict[str, Any]]) -> list[str]:
    notes = [f"- `{sample['id']}`: {sample['note']}" for sample in emails if sample.get("note")]
    if not notes:
        return []
    return ["## Notes on expected outcomes\n\n" + "\n".join(notes)]


def write_results(
    directory: Path,
    dataset: Path,
    label: str | None,
    emails: Sequence[dict[str, Any]],
    models: Sequence[str],
    runs: int,
    rows: Sequence[RunRow],
) -> tuple[str, Path]:
    """Write the report and the raw rows. Return the summary table and the report's path."""
    summaries = {
        model: summarize([row.score for row in rows if row.model == model]) for model in models
    }
    summary = summary_table(summaries)
    today = date.today().isoformat()
    names = "-vs-".join(model.rsplit("-", 1)[-1] for model in models)
    label_suffix = f"-{label}" if label else ""
    report = directory / f"{today}-{names}{dataset_suffix(dataset)}{label_suffix}.md"
    title = f"# Model comparison: {' vs '.join(models)} on {dataset.name}"
    sections = [
        f"{title} ({label})" if label else title,
        f"Date: {today}. {len(emails)} sample emails, {runs} run(s) per email and model.",
        f"## Summary\n\n{summary}",
        "## Per email\n\nOutcomes list every run in order. The drafts of the other runs are in "
        f"the .json file.\n\n{email_table(emails, models, rows)}",
        *notes_section(emails),
        NOTES,
    ]
    directory.mkdir(parents=True, exist_ok=True)
    report.write_text("\n\n".join(sections), encoding="utf-8")
    raw = json.dumps([row.to_json() for row in rows], indent=2, ensure_ascii=False, default=str)
    report.with_suffix(".json").write_text(raw + "\n", encoding="utf-8")
    return summary, report


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare OpenAI models on the sample emails.")
    parser.add_argument("--models", nargs="+", default=list(PRICES), metavar="MODEL")
    parser.add_argument("--runs", type=int, default=3, help="runs per email and model")
    parser.add_argument(
        "--dataset", default="emails.json", help="a file of sample emails in evals/"
    )
    parser.add_argument("--label", help='added to the report\'s name and title, e.g. "after"')
    arguments = parser.parse_args()
    if arguments.runs < 1:
        parser.error("--runs must be at least 1")
    if len(set(arguments.models)) != len(arguments.models):
        parser.error("--models must not repeat a model")
    unpriced = [model for model in arguments.models if model not in PRICES]
    if unpriced:
        parser.error(f"add a price to PRICES first for: {', '.join(unpriced)}")
    if arguments.label is not None and not re.fullmatch(r"[A-Za-z0-9_-]+", arguments.label):
        parser.error("--label may only use letters, digits, - and _")
    arguments.dataset = EVALS_DIR / arguments.dataset
    if not arguments.dataset.is_file():
        parser.error(f"no such dataset: {arguments.dataset}")
    return arguments


def main() -> None:
    arguments = parse_arguments()
    try:
        api_key = settings.openai_api_key
        if not api_key:
            raise ComparisonError("OPENAI_API_KEY is missing from .env")
        url = test_database_url()
        migrate(url)
        seed = json.loads((EVALS_DIR / "seed.json").read_text(encoding="utf-8"))
        emails = json.loads(arguments.dataset.read_text(encoding="utf-8"))
        rows = asyncio.run(
            compare(
                url,
                seed,
                emails,
                arguments.models,
                arguments.runs,
                lambda model: OpenAiClient(api_key, model),
            )
        )
    except ComparisonError as error:
        sys.exit(f"Error: {error}")
    summary, report = write_results(
        RESULTS_DIR,
        arguments.dataset,
        arguments.label,
        emails,
        arguments.models,
        arguments.runs,
        rows,
    )
    print(f"\n{summary}\n\nReport: {report}")


if __name__ == "__main__":
    main()
