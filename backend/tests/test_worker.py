"""The worker opens its own transactions, so these tests commit real rows to the test database.
The sessions fixture deletes them again."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import main, worker
from app.agent.llm import FakeLlmClient, LlmResponse, Message, ToolCall, ToolDefinition
from app.agent.runner import process_email
from app.core.config import Settings, settings
from app.models import Carrier, InboundEmail, LlmCall, Load, Organization
from app.worker import process_next_email, run_worker

ORG_PREFIX = "Worker test "
SENDER = "dispatch@fastfreight.example"
NOW = datetime(2027, 1, 10, 12, 0, tzinfo=UTC)
TIMEOUT = 5  # Seconds. A test that would hang fails instead.

Sessions = async_sessionmaker[AsyncSession]


@pytest.fixture
async def sessions(migrated_database_url: str) -> AsyncIterator[Sessions]:
    """Sessions that really commit. Each one uses its own database connection."""
    engine = create_async_engine(migrated_database_url)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def delete_test_orgs() -> None:
        async with factory() as session:
            # Everything an organization owns is deleted with it.
            await session.execute(
                delete(Organization).where(Organization.name.startswith(ORG_PREFIX))
            )
            await session.commit()

    await delete_test_orgs()  # Left over if an earlier run was killed.
    try:
        yield factory
    finally:
        await delete_test_orgs()
        await engine.dispose()


async def add_org(sessions: Sessions, name: str = "A") -> int:
    """Commit an organization with load 4521 and the carrier who sends the emails."""
    async with sessions() as session:
        organization = Organization(name=ORG_PREFIX + name)
        session.add(organization)
        await session.flush()
        session.add_all(
            [
                Load(
                    org_id=organization.id,
                    reference_number="4521",
                    origin="Dallas, TX",
                    destination="Atlanta, GA",
                    pickup_date=date(2027, 1, 15),
                    posted_rate=Decimal("1800.00"),
                    max_rate=Decimal("2000.00"),
                ),
                Carrier(
                    org_id=organization.id, name=f"Carrier {name}", mc_number="1", email=SENDER
                ),
            ]
        )
        await session.commit()
        return organization.id


async def add_email(
    sessions: Sessions, org_id: int, minutes: int = 0, status: str = "pending"
) -> int:
    """Commit an email received `minutes` after NOW."""
    async with sessions() as session:
        email = InboundEmail(
            org_id=org_id,
            from_email=SENDER,
            subject="Load offer",
            body="We can do load 4521 for $1,900.",
            received_at=NOW + timedelta(minutes=minutes),
            status=status,
        )
        session.add(email)
        await session.commit()
        return email.id


async def get_email(sessions: Sessions, email_id: int) -> InboundEmail:
    async with sessions() as session:
        return await session.get_one(InboundEmail, email_id)


async def llm_calls(sessions: Sessions, email_id: int) -> Sequence[LlmCall]:
    async with sessions() as session:
        query = select(LlmCall).where(LlmCall.email_id == email_id)
        return (await session.execute(query)).scalars().all()


def accept_draft() -> LlmResponse:
    arguments = {
        "load_reference": "4521",
        "offered_rate": 1900,
        "decision": "accept",
        "counter_rate": None,
        "reply_text": "Thanks, $1,900 works for us.",
        "confidence": 0.9,
    }
    call = ToolCall(id="call_1", name="draft_reply", arguments=json.dumps(arguments))
    return LlmResponse((call,), None, 300, 40, "fake", "fake-model")


def fake_client(drafts: int = 1) -> FakeLlmClient:
    return FakeLlmClient([accept_draft() for _ in range(drafts)])


class HangingLlmClient(FakeLlmClient):
    """Never answers, so a test can act while an email is being processed."""

    def __init__(self) -> None:
        super().__init__([])
        self.called = asyncio.Event()

    async def complete(
        self, messages: Sequence[Message], tools: Sequence[ToolDefinition]
    ) -> LlmResponse:
        self.called.set()
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


async def cancel(task: asyncio.Task[None]) -> None:
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, TIMEOUT)


async def wait_for_status(sessions: Sessions, email_id: int, status: str) -> None:
    async with asyncio.timeout(TIMEOUT):
        while (await get_email(sessions, email_id)).status != status:
            await asyncio.sleep(0.01)


# process_next_email


async def test_pending_email_becomes_drafted(sessions: Sessions) -> None:
    email_id = await add_email(sessions, await add_org(sessions))

    assert await process_next_email(sessions, fake_client()) is True

    email = await get_email(sessions, email_id)
    assert email.status == "drafted"
    assert email.decision == "accept"
    assert email.draft_reply == "Thanks, $1,900 works for us."
    assert [call.outcome for call in await llm_calls(sessions, email_id)] == ["valid"]


async def test_no_pending_email_returns_false(sessions: Sessions) -> None:
    client = fake_client()

    assert await process_next_email(sessions, client) is False

    assert client.requests == []


async def test_oldest_email_goes_first(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    newest = await add_email(sessions, org_id, minutes=2)
    oldest = await add_email(sessions, org_id, minutes=0)
    same_time = await add_email(sessions, org_id, minutes=0)

    for email_id in (oldest, same_time, newest):
        assert (await get_email(sessions, email_id)).status == "pending"
        assert await process_next_email(sessions, fake_client()) is True
        assert (await get_email(sessions, email_id)).status == "drafted"


async def test_emails_that_are_not_pending_are_untouched(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    statuses = ("drafted", "needs_review", "approved", "rejected")
    ids = {status: await add_email(sessions, org_id, status=status) for status in statuses}
    client = fake_client()

    assert await process_next_email(sessions, client) is False

    assert client.requests == []
    for status, email_id in ids.items():
        email = await get_email(sessions, email_id)
        assert (email.status, email.draft_reply) == (status, None)


async def test_each_brokerage_gets_only_its_own_load_and_carrier(sessions: Sessions) -> None:
    """Both have a load 4521 and a carrier with the sender's address."""
    email_ids = {}
    for name in ("A", "B"):
        org_id = await add_org(sessions, name)
        email_ids[org_id] = await add_email(sessions, org_id)

    client = fake_client(drafts=2)
    assert await process_next_email(sessions, client) is True
    assert await process_next_email(sessions, client) is True

    for org_id, email_id in email_ids.items():
        email = await get_email(sessions, email_id)
        assert email.status == "drafted"
        async with sessions() as session:
            assert (await session.get_one(Load, email.load_id)).org_id == org_id
            assert (await session.get_one(Carrier, email.carrier_id)).org_id == org_id
        assert [call.org_id for call in await llm_calls(sessions, email_id)] == [org_id]


async def test_another_brokerages_load_is_not_found(sessions: Sessions) -> None:
    await add_org(sessions, "A")
    org_b = await add_org(sessions, "B")
    async with sessions() as session:
        await session.execute(delete(Load).where(Load.org_id == org_b))
        await session.commit()
    email_id = await add_email(sessions, org_b)

    assert await process_next_email(sessions, fake_client()) is True

    email = await get_email(sessions, email_id)
    assert email.status == "needs_review"
    assert email.review_reason == "Load 4521 was not found for this brokerage"
    assert email.load_id is None


async def test_unexpected_error_needs_review_and_does_not_block_the_queue(
    sessions: Sessions, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    org_id = await add_org(sessions)
    bad = await add_email(sessions, org_id, minutes=0)
    good = await add_email(sessions, org_id, minutes=1)

    async def fail_on_bad(session: AsyncSession, email: InboundEmail, client: Any) -> None:
        if email.id == bad:
            email.draft_reply = "half-finished"
            raise ValueError(f"cannot read: {email.body}")
        await process_email(session, email, client)

    monkeypatch.setattr(worker, "process_email", fail_on_bad)
    client = fake_client()

    assert await process_next_email(sessions, client) is True
    assert await process_next_email(sessions, client) is True
    assert await process_next_email(sessions, client) is False

    failed = await get_email(sessions, bad)
    assert failed.status == "needs_review"
    assert failed.review_reason == "Unexpected error while processing (ValueError)"
    assert failed.draft_reply is None
    assert (await get_email(sessions, good)).status == "drafted"
    assert "ValueError" in caplog.text
    assert "$1,900" not in caplog.text


async def test_error_that_appears_at_commit_needs_review(
    sessions: Sessions, monkeypatch: pytest.MonkeyPatch
) -> None:
    email_id = await add_email(sessions, await add_org(sessions))

    async def store_bad_data(session: AsyncSession, email: InboundEmail, client: Any) -> None:
        email.decision = "not a decision"  # The database refuses it when it is written.

    monkeypatch.setattr(worker, "process_email", store_bad_data)

    assert await process_next_email(sessions, fake_client()) is True
    assert await process_next_email(sessions, fake_client()) is False

    email = await get_email(sessions, email_id)
    assert email.status == "needs_review"
    assert email.review_reason == "Unexpected error while processing (IntegrityError)"


async def test_failed_email_that_is_no_longer_pending_is_left_alone(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    email_id = await add_email(sessions, org_id, status="drafted")

    await worker.send_to_review(sessions, email_id, org_id, "ValueError")

    email = await get_email(sessions, email_id)
    assert (email.status, email.review_reason) == ("drafted", None)


async def test_email_locked_by_another_connection_is_skipped(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    older = await add_email(sessions, org_id, minutes=0)
    newer = await add_email(sessions, org_id, minutes=1)
    worker_pids = []

    def worker_session() -> AsyncSession:
        """A normal session that also notes which connection the worker uses."""
        session = sessions()
        original = session.commit

        async def commit() -> None:
            worker_pids.append(await session.scalar(text("SELECT pg_backend_pid()")))
            await original()

        session.commit = commit  # type: ignore[method-assign]
        return session

    async with sessions() as other:
        lock = select(InboundEmail).where(InboundEmail.id == older).with_for_update()
        await other.execute(lock)
        other_pid = await other.scalar(text("SELECT pg_backend_pid()"))

        # Without SKIP LOCKED these calls would wait for the lock until the timeout.
        async with asyncio.timeout(TIMEOUT):
            assert await process_next_email(worker_session, fake_client()) is True
            assert await process_next_email(worker_session, fake_client()) is False
        assert (await get_email(sessions, older)).status == "pending"
        assert (await get_email(sessions, newer)).status == "drafted"
        assert len(worker_pids) == 1
        assert worker_pids[0] != other_pid

        await other.rollback()

    assert await process_next_email(sessions, fake_client()) is True
    assert (await get_email(sessions, older)).status == "drafted"


# run_worker


async def test_worker_processes_waiting_and_new_emails(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    waiting = [await add_email(sessions, org_id, minutes=minute) for minute in range(2)]
    task = asyncio.create_task(run_worker(sessions, fake_client(drafts=3), 0.01))
    try:
        for email_id in waiting:
            await wait_for_status(sessions, email_id, "drafted")
        await wait_for_status(sessions, await add_email(sessions, org_id, minutes=5), "drafted")
    finally:
        await cancel(task)


async def test_cancelling_leaves_the_email_pending(sessions: Sessions) -> None:
    email_id = await add_email(sessions, await add_org(sessions))
    client = HangingLlmClient()
    task = asyncio.create_task(run_worker(sessions, client, 0.01))
    await asyncio.wait_for(client.called.wait(), TIMEOUT)

    await cancel(task)

    email = await get_email(sessions, email_id)
    assert (email.status, email.review_reason) == ("pending", None)
    assert await llm_calls(sessions, email_id) == []
    # The lock is gone too: the next worker can take the email at once.
    assert await process_next_email(sessions, fake_client()) is True


async def test_database_error_does_not_end_the_worker(
    sessions: Sessions, caplog: pytest.LogCaptureFixture
) -> None:
    email_id = await add_email(sessions, await add_org(sessions))
    attempts = 0

    def unreliable_sessions() -> AsyncSession:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OperationalError("SELECT secret", {}, Exception("connection lost"))
        return sessions()

    task = asyncio.create_task(run_worker(unreliable_sessions, fake_client(), 0.01))
    try:
        await wait_for_status(sessions, email_id, "drafted")
    finally:
        await cancel(task)

    assert "Email worker error (OperationalError)" in caplog.text
    assert "secret" not in caplog.text


# Starting with the API


@pytest.fixture
def worker_starts(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace the worker with one that only notes when it starts and stops."""
    events: list[str] = []

    async def fake_worker(*_: Any) -> None:
        events.append("started")
        try:
            await asyncio.Event().wait()
        finally:
            events.append("stopped")

    monkeypatch.setattr(main, "run_worker", fake_worker)
    monkeypatch.setattr(settings, "auto_process_emails", True)
    monkeypatch.setattr(settings, "openai_api_key", "sk-test")
    monkeypatch.setattr(settings, "openai_model", "some-model")
    return events


async def test_worker_runs_as_long_as_the_api(worker_starts: list[str]) -> None:
    async with main.lifespan(main.app):
        await asyncio.sleep(0)
        assert worker_starts == ["started"]

    assert worker_starts == ["started", "stopped"]


async def test_worker_is_off_by_default(
    worker_starts: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert Settings.model_fields["auto_process_emails"].default is False
    monkeypatch.setattr(settings, "auto_process_emails", False)

    async with main.lifespan(main.app):
        await asyncio.sleep(0)

    assert worker_starts == []


@pytest.mark.parametrize("missing", ["openai_api_key", "openai_model"])
async def test_api_starts_without_openai_settings(
    worker_starts: list[str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    missing: str,
) -> None:
    monkeypatch.setattr(settings, missing, None)

    with caplog.at_level(logging.WARNING):
        async with main.lifespan(main.app):
            await asyncio.sleep(0)

    assert worker_starts == []
    assert "the email worker is not running" in caplog.text


@pytest.mark.parametrize("seconds", [0, -1])
def test_poll_seconds_must_be_positive(seconds: float) -> None:
    with pytest.raises(ValidationError, match="worker_poll_seconds"):
        Settings(worker_poll_seconds=seconds)
