"""The poller opens its own transactions, so these tests commit real rows to the test database.
The sessions fixture in conftest.py deletes them again. Nothing here calls Google."""

import asyncio
import base64
import json
import logging
import stat
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httplib2
import pytest
from conftest import SENDER, TIMEOUT, Sessions, add_org, cancel, fake_client
from google.auth.exceptions import RefreshError
from googleapiclient.errors import HttpError
from httpx import AsyncClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession

from app import main
from app.core.config import Settings, settings
from app.gmail.client import (
    SCOPES,
    FakeGmailClient,
    GmailApiClient,
    GmailLoginRequired,
    GmailMessage,
)
from app.gmail.login import save_token
from app.gmail.poller import poll_once, run_poller
from app.models import InboundEmail
from app.worker import process_next_email

RECEIVED = datetime(2027, 1, 10, 12, 0, tzinfo=UTC)


def message(
    message_id: str = "m1", sender: str = SENDER, header: str = "", labels: tuple[str, ...] = ()
) -> GmailMessage:
    raw = (
        f"From: Fast Freight <{sender}>\r\nSubject: Load offer\r\n"
        f"Message-ID: <{message_id}@mail.example>\r\n{header}\r\n"
        "We can do load 4521 for $1,900."
    )
    return GmailMessage(
        id=message_id,
        thread_id=f"thread-{message_id}",
        label_ids=("INBOX", *labels),
        internal_date=str(int(RECEIVED.timestamp() * 1000)),
        raw=base64.urlsafe_b64encode(raw.encode()).decode(),
    )


async def stored(sessions: Sessions, org_id: int) -> Sequence[InboundEmail]:
    async with sessions() as session:
        query = select(InboundEmail).where(InboundEmail.org_id == org_id).order_by(InboundEmail.id)
        return (await session.scalars(query)).all()


async def wait_for(condition: Callable[[], Awaitable[Any]]) -> None:
    async with asyncio.timeout(TIMEOUT):
        while not await condition():
            await asyncio.sleep(0.01)


# poll_once


async def test_new_message_becomes_a_pending_email(sessions: Sessions) -> None:
    org_id = await add_org(sessions, "A")
    other_org = await add_org(sessions, "B")

    assert await poll_once(sessions, FakeGmailClient([message()]), org_id) == 1

    [email] = await stored(sessions, org_id)
    assert email.status == "pending"
    assert email.from_email == SENDER
    assert email.subject == "Load offer"
    assert email.body == "We can do load 4521 for $1,900."
    assert email.received_at == RECEIVED
    assert email.gmail_message_id == "m1"
    assert email.gmail_thread_id == "thread-m1"
    assert email.message_id_header == "<m1@mail.example>"
    assert await stored(sessions, other_org) == []


async def test_polling_twice_stores_once(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    client = FakeGmailClient([message()])

    assert await poll_once(sessions, client, org_id) == 1
    assert await poll_once(sessions, client, org_id) == 0

    assert len(await stored(sessions, org_id)) == 1
    assert client.fetched == ["m1"]


async def test_two_pollers_at_the_same_time_store_once(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    both_fetched = asyncio.Barrier(2)

    class WaitingClient(FakeGmailClient):
        async def get_message(self, message_id: str) -> GmailMessage:
            # Both pollers have seen that the message is not stored before either stores it.
            await both_fetched.wait()
            return await super().get_message(message_id)

    async with asyncio.timeout(TIMEOUT):
        saved = await asyncio.gather(
            *(poll_once(sessions, WaitingClient([message()]), org_id) for _ in range(2))
        )

    assert sorted(saved) == [0, 1]
    assert len(await stored(sessions, org_id)) == 1


async def test_same_message_id_in_two_organizations(sessions: Sessions) -> None:
    for name in ("A", "B"):
        org_id = await add_org(sessions, name)
        assert await poll_once(sessions, FakeGmailClient([message()]), org_id) == 1
        assert [email.org_id for email in await stored(sessions, org_id)] == [org_id]


async def test_another_organization_cannot_see_the_email(
    client: AsyncClient,
    session: AsyncSession,
    org_a: dict[str, str],
    org_b: dict[str, str],
) -> None:
    org_id = (await client.get("/api/auth/me", headers=org_a)).json()["org_id"]

    def same_transaction() -> AsyncSession:
        return AsyncSession(
            session.bind, expire_on_commit=False, join_transaction_mode="create_savepoint"
        )

    assert await poll_once(same_transaction, FakeGmailClient([message()]), org_id) == 1

    [email] = (await client.get("/api/emails", headers=org_a)).json()
    assert (await client.get("/api/emails", headers=org_b)).json() == []
    assert (await client.get(f"/api/emails/{email['id']}", headers=org_b)).status_code == 404


@pytest.mark.parametrize(
    "skipped_message",
    [
        message(labels=("SENT",)),
        message(sender="no-reply@fastfreight.example"),
        message(header="Auto-Submitted: auto-replied\r\n"),
        message(header="Precedence: bulk\r\n"),
        message(header="List-Unsubscribe: <https://x.example>\r\n"),
    ],
    ids=["own", "no-reply", "auto-submitted", "precedence", "list-unsubscribe"],
)
async def test_skipped_message_is_not_stored_or_fetched_again(
    sessions: Sessions, skipped_message: GmailMessage
) -> None:
    org_id = await add_org(sessions)
    client = FakeGmailClient([skipped_message])
    skipped: set[str] = set()

    for _ in range(2):
        assert await poll_once(sessions, client, org_id, skipped) == 0

    assert await stored(sessions, org_id) == []
    assert client.fetched == ["m1"]

    client.messages.clear()  # The message left the two-day window: its id is forgotten.
    await poll_once(sessions, client, org_id, skipped)
    assert skipped == set()


async def test_carrier_reply_is_stored(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    reply = message(header="In-Reply-To: <1@broker.example>\r\nReferences: <1@broker.example>\r\n")

    assert await poll_once(sessions, FakeGmailClient([reply]), org_id) == 1


async def test_bad_messages_do_not_block_the_others(
    sessions: Sessions, caplog: pytest.LogCaptureFixture
) -> None:
    org_id = await add_org(sessions)
    unreadable = message("unreadable", sender="nobody")
    client = FakeGmailClient(
        [message("first"), unreadable, message("failing"), message("last")],
        errors={"failing": ConnectionError("secret text")},
    )
    skipped: set[str] = set()

    assert await poll_once(sessions, client, org_id, skipped) == 2

    emails = await stored(sessions, org_id)
    assert [email.gmail_message_id for email in emails] == ["first", "last"]
    assert "Gmail message failing failed (ConnectionError)" in caplog.text
    assert "Gmail message unreadable is unreadable (ValueError)" in caplog.text
    assert "secret text" not in caplog.text
    assert "$1,900" not in caplog.text

    # A failed download is tried again; an unreadable message is not.
    client.errors.clear()
    assert await poll_once(sessions, client, org_id, skipped) == 1
    assert client.fetched.count("failing") == 2
    assert client.fetched.count("unreadable") == 1


async def test_gmail_message_to_draft(sessions: Sessions) -> None:
    org_id = await add_org(sessions)

    await poll_once(sessions, FakeGmailClient([message()]), org_id)
    assert await process_next_email(sessions, fake_client()) is True

    [email] = await stored(sessions, org_id)
    assert email.status == "drafted"
    assert email.decision == "accept"


# run_poller


@pytest.mark.parametrize(
    ("error", "log"),
    [
        (GmailLoginRequired(), "run python -m app.gmail.login again"),
        (ConnectionError("secret text"), "Gmail poller error (ConnectionError)"),
    ],
)
async def test_gmail_error_does_not_end_the_poller(
    sessions: Sessions, caplog: pytest.LogCaptureFixture, error: Exception, log: str
) -> None:
    org_id = await add_org(sessions)

    class FailsOnce(FakeGmailClient):
        failed = False

        async def list_message_ids(self) -> list[str]:
            if not self.failed:
                self.failed = True
                raise error
            return await super().list_message_ids()

    task = asyncio.create_task(run_poller(sessions, FailsOnce([message()]), org_id, 0.01))
    try:
        await wait_for(lambda: stored(sessions, org_id))
    finally:
        await cancel(task)

    assert log in caplog.text
    assert "secret text" not in caplog.text


async def test_database_error_on_the_first_check_is_retried(
    sessions: Sessions, caplog: pytest.LogCaptureFixture
) -> None:
    org_id = await add_org(sessions)
    client = FakeGmailClient([message()])
    attempts = 0

    def unreliable_sessions() -> AsyncSession:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            assert client.fetched == []
            raise OperationalError("SELECT secret", {}, Exception("connection lost"))
        return sessions()

    task = asyncio.create_task(run_poller(unreliable_sessions, client, org_id, 0.01))
    try:
        await wait_for(lambda: stored(sessions, org_id))
    finally:
        await cancel(task)

    assert "Gmail poller error (OperationalError)" in caplog.text
    assert "secret" not in caplog.text


async def test_missing_organization_ends_the_poller(
    sessions: Sessions, caplog: pytest.LogCaptureFixture
) -> None:
    client = FakeGmailClient([message()])

    await asyncio.wait_for(run_poller(sessions, client, 0, 0.01), TIMEOUT)

    assert "no such organization exists: the Gmail poller is not running" in caplog.text
    assert client.fetched == []


# Starting with the API


@pytest.fixture
def poller_starts(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    """Replace the poller with one that only notes when it starts and stops."""
    events: list[str] = []

    async def fake_poller(*_: Any) -> None:
        events.append("started")
        try:
            await asyncio.Event().wait()
        finally:
            events.append("stopped")

    token_file = tmp_path / "gmail_token.json"
    token_file.write_text("{}")
    monkeypatch.setattr(main, "run_poller", fake_poller)
    monkeypatch.setattr(settings, "auto_process_emails", False)
    monkeypatch.setattr(settings, "gmail_poll_enabled", True)
    monkeypatch.setattr(settings, "gmail_org_id", 1)
    monkeypatch.setattr(settings, "gmail_token_file", token_file)
    return events


async def test_poller_runs_as_long_as_the_api(poller_starts: list[str]) -> None:
    async with main.lifespan(main.app):
        await asyncio.sleep(0)
        assert poller_starts == ["started"]

    assert poller_starts == ["started", "stopped"]


async def test_poller_is_off_by_default(
    poller_starts: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert Settings.model_fields["gmail_poll_enabled"].default is False
    monkeypatch.setattr(settings, "gmail_poll_enabled", False)

    async with main.lifespan(main.app):
        await asyncio.sleep(0)

    assert poller_starts == []


@pytest.mark.parametrize(
    ("setting", "value"),
    [("gmail_org_id", None), ("gmail_token_file", Path("/no/such/gmail_token.json"))],
)
async def test_api_starts_without_gmail_settings(
    poller_starts: list[str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    setting: str,
    value: Path | None,
) -> None:
    monkeypatch.setattr(settings, setting, value)

    with caplog.at_level(logging.WARNING):
        async with main.lifespan(main.app):
            await asyncio.sleep(0)

    assert poller_starts == []
    assert "the Gmail poller is not running" in caplog.text


async def test_api_keeps_running_without_the_organization(
    sessions: Sessions,
    poller_starts: list[str],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(main, "run_poller", run_poller)
    monkeypatch.setattr(main, "SessionLocal", sessions)
    monkeypatch.setattr(settings, "gmail_org_id", 0)

    async def warned() -> bool:
        return "no such organization exists" in caplog.text

    async with main.lifespan(main.app):
        await wait_for(warned)


# Settings, token file and the real client


def test_settings() -> None:
    loaded = Settings(gmail_org_id="", gmail_token_file="~/token.json")
    assert loaded.gmail_org_id is None
    assert loaded.gmail_token_file == Path.home() / "token.json"
    with pytest.raises(ValidationError, match="gmail_poll_seconds"):
        Settings(gmail_poll_seconds=0)


def test_token_file_is_private(tmp_path: Path) -> None:
    path = tmp_path / "new" / "gmail_token.json"
    save_token(path, "old")
    save_token(path, "new")

    assert path.read_text() == "new"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert list(path.parent.iterdir()) == [path]


class FakeService:
    """Stands in for Google's library: service.users().messages().list(...).execute()."""

    def __init__(self, pages: list[dict[str, Any]], error: Exception | None = None) -> None:
        self.pages = pages
        self.error = error
        self.page = 0
        self.query: dict[str, Any] = {}

    def users(self) -> "FakeService":
        return self

    messages = users

    def list(self, **query: Any) -> "FakeService":
        self.query = query
        return self

    def list_next(self, *_: Any) -> "FakeService | None":
        self.page += 1
        return self if self.page < len(self.pages) else None

    def execute(self) -> dict[str, Any]:
        if self.error is not None:
            raise self.error
        return self.pages[self.page]


async def test_real_client_follows_all_pages(monkeypatch: pytest.MonkeyPatch) -> None:
    service = FakeService(
        [{"messages": [{"id": "a"}, {"id": "b"}]}, {}, {"messages": [{"id": "c"}]}]
    )
    client = GmailApiClient(Path("unused"))
    monkeypatch.setattr(client, "_connect", lambda: service)

    assert await client.list_message_ids() == ["a", "b", "c"]
    assert service.query["q"] == "in:inbox newer_than:2d"


def http_error(status: int) -> HttpError:
    return HttpError(httplib2.Response({"status": status}), b"")


@pytest.mark.parametrize("error", [RefreshError("invalid_grant"), http_error(401)])
async def test_new_login_works_without_a_restart(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    services = iter([FakeService([], error), FakeService([{"messages": [{"id": "a"}]}])])
    client = GmailApiClient(Path("unused"))
    monkeypatch.setattr(client, "_connect", lambda: next(services))

    with pytest.raises(GmailLoginRequired):
        await client.list_message_ids()
    assert await client.list_message_ids() == ["a"]


@pytest.mark.parametrize("error", [RefreshError("try later", retryable=True), http_error(503)])
async def test_temporary_error_does_not_ask_for_a_login(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    client = GmailApiClient(Path("unused"))
    monkeypatch.setattr(client, "_connect", lambda: FakeService([], error))

    with pytest.raises(type(error)):
        await client.list_message_ids()


@pytest.mark.parametrize("content", [None, "not json", "{}"])
async def test_bad_token_file_needs_a_login(tmp_path: Path, content: str | None) -> None:
    path = tmp_path / "gmail_token.json"
    if content is not None:
        path.write_text(content)

    with pytest.raises(GmailLoginRequired):
        await GmailApiClient(path).list_message_ids()


def test_real_client_builds_without_the_network(tmp_path: Path) -> None:
    path = tmp_path / "gmail_token.json"
    token = {"refresh_token": "r", "client_id": "c", "client_secret": "s", "scopes": SCOPES}
    path.write_text(json.dumps(token))

    service = GmailApiClient(path)._connect()

    assert (
        service.users()
        .messages()
        .get(userId="me", id="m1", format="raw")
        .uri.endswith("/messages/m1?format=raw&alt=json")
    )
