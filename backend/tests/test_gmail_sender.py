"""The sender opens its own transactions, so these tests commit real rows to the test database.
The sessions fixture in conftest.py deletes them again. Nothing here calls Google: the tests of the
real client talk to a server on this computer."""

import asyncio
import base64
import json
import logging
import os
import socket
import subprocess
import sys
import threading
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime, timedelta
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default
from pathlib import Path
from typing import Any

import httplib2
import pytest
from conftest import BACKEND_DIR, SENDER, TIMEOUT, Sessions, add_org, cancel, fake_client
from google.auth.exceptions import RefreshError, TransportError
from googleapiclient.errors import HttpError
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app import main
from app.core.config import settings
from app.core.db import get_session
from app.core.security import create_access_token
from app.gmail import client as gmail_client
from app.gmail.client import (
    SCOPES,
    FakeGmailClient,
    GmailApiClient,
    GmailLoginRequired,
    GmailMessage,
    GmailNotSent,
    GmailRejected,
    OneAttempt,
    OneAttemptHttp,
    SentMessage,
)
from app.gmail.poller import poll_once
from app.gmail.sender import build_raw, run_sender, send_next
from app.models import Carrier, InboundEmail, Load, OutboundEmail, User
from app.worker import process_next_email

NOW = datetime(2027, 1, 10, 12, 0, tzinfo=UTC)
MAYBE_SENT = "it may have been sent; check the Sent folder in Gmail"


async def add_reply(sessions: Sessions, org_id: int, minutes: int = 0, **values: Any) -> int:
    """Commit an approved email and its reply, queued `minutes` after NOW."""
    async with sessions() as session:
        email = InboundEmail(
            org_id=org_id, from_email=SENDER, subject="Load", body="Hi", status="approved"
        )
        session.add(email)
        await session.flush()
        fields = {
            "to_email": SENDER,
            "subject": f"Re: Load {minutes}",
            "body": "Private text",
            "gmail_thread_id": "thread-1",
            "in_reply_to": "<m1@mail.example>",
            "created_at": NOW + timedelta(minutes=minutes),
        }
        reply = OutboundEmail(org_id=org_id, inbound_email_id=email.id, **{**fields, **values})
        session.add(reply)
        await session.commit()
        return reply.id


async def get_reply(sessions: Sessions, reply_id: int) -> OutboundEmail:
    async with sessions() as session:
        return await session.get_one(OutboundEmail, reply_id)


def read_raw(raw: str) -> EmailMessage:
    message = message_from_bytes(base64.urlsafe_b64decode(raw), policy=default)
    assert isinstance(message, EmailMessage)
    return message


async def wait_for(condition: Callable[[], Awaitable[bool]]) -> None:
    async with asyncio.timeout(TIMEOUT):
        while not await condition():
            await asyncio.sleep(0.01)


# build_raw


def test_built_email_has_the_right_headers() -> None:
    message = read_raw(build_raw(SENDER, "Re: Load 4521", "Hello", "<m1@mail.example>"))

    assert message["To"] == SENDER
    assert message["Subject"] == "Re: Load 4521"
    assert message["In-Reply-To"] == message["References"] == "<m1@mail.example>"
    assert message["From"] is None  # Gmail fills it in.
    assert message.get_content_type() == "text/plain"
    assert message.get_content().strip() == "Hello"


def test_no_message_id_means_no_thread_headers() -> None:
    message = read_raw(build_raw(SENDER, "Re: Load", "Hello", None))

    assert message["In-Reply-To"] is None
    assert message["References"] is None


def test_non_english_text_survives() -> None:
    subject, body = "Re: Cargá ñandú 货物 " * 8, "Olá — 好的 🚚\nSegunda línea\n" + "ñ" * 2000
    message = read_raw(build_raw(SENDER, subject, body, None))

    assert message["Subject"] == subject.strip()
    assert message.get_content().replace("\r\n", "\n").strip() == body


@pytest.mark.parametrize("line_break", ["\r\n", "\n", "\r", "\u2028", "\x85"])
def test_line_break_cannot_add_a_header(line_break: str) -> None:
    attack = f"{line_break}Bcc: thief@evil.example"
    message = read_raw(build_raw(SENDER, f"Load{attack}", "Hello", f"<m1@mail.example>{attack}"))

    assert message["Bcc"] is None
    assert message["Subject"] == "Load Bcc: thief@evil.example"


def test_long_message_id_stays_intact() -> None:
    message_id = f"<{'A' * 120}@namprd12.prod.outlook.example>"
    raw = base64.urlsafe_b64decode(build_raw(SENDER, "Re: Load", "Hello", message_id))

    assert f"In-Reply-To: {message_id}\r\n".encode() in raw
    assert f"References: {message_id}\r\n".encode() in raw


# send_next


async def test_reply_is_sent(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    reply_id = await add_reply(sessions, org_id)
    status_during_the_call = []

    class Client(FakeGmailClient):
        async def send_message(self, raw: str, thread_id: str | None) -> SentMessage:
            # Read through another connection, so "sending" was really committed.
            status_during_the_call.append((await get_reply(sessions, reply_id)).status)
            return await super().send_message(raw, thread_id)

    client = Client()
    assert await send_next(sessions, client, org_id) is True
    assert await send_next(sessions, client, org_id) is False

    assert status_during_the_call == ["sending"]
    reply = await get_reply(sessions, reply_id)
    assert (reply.status, reply.gmail_message_id, reply.error) == ("sent", "sent-1", None)
    assert reply.claimed_at is not None
    assert reply.sent_at is not None
    [(raw, thread_id)] = client.sent
    assert thread_id == "thread-1"
    assert read_raw(raw)["To"] == SENDER


async def test_oldest_reply_goes_first(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    for minutes in (2, 0, 1):
        await add_reply(sessions, org_id, minutes)
    client = FakeGmailClient()

    while await send_next(sessions, client, org_id):
        pass

    subjects = [read_raw(raw)["Subject"] for raw, _ in client.sent]
    assert subjects == ["Re: Load 0", "Re: Load 1", "Re: Load 2"]


async def test_two_senders_at_the_same_time_send_once(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    reply_id = await add_reply(sessions, org_id)
    client = FakeGmailClient()

    results = await asyncio.gather(*(send_next(sessions, client, org_id) for _ in range(5)))

    assert sorted(results) == [False, False, False, False, True]
    assert client.send_attempts == 1
    assert (await get_reply(sessions, reply_id)).status == "sent"


async def test_reply_locked_by_another_sender_is_skipped(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    locked = await add_reply(sessions, org_id, minutes=0)
    free = await add_reply(sessions, org_id, minutes=1)

    async with sessions() as other:
        await other.execute(
            select(OutboundEmail).where(OutboundEmail.id == locked).with_for_update()
        )
        async with asyncio.timeout(TIMEOUT):
            assert await send_next(sessions, FakeGmailClient(), org_id) is True

    assert (await get_reply(sessions, locked)).status == "queued"
    assert (await get_reply(sessions, free)).status == "sent"


@pytest.mark.parametrize("error", [GmailNotSent("ConnectionRefusedError"), GmailLoginRequired()])
async def test_definitely_not_sent_is_tried_again(sessions: Sessions, error: Exception) -> None:
    org_id = await add_org(sessions)
    reply_id = await add_reply(sessions, org_id)
    client = FakeGmailClient(send_errors=[error])

    with pytest.raises(type(error)):
        await send_next(sessions, client, org_id)
    reply = await get_reply(sessions, reply_id)
    assert (reply.status, reply.claimed_at, reply.error) == ("queued", None, None)

    assert await send_next(sessions, client, org_id) is True
    assert (await get_reply(sessions, reply_id)).status == "sent"
    assert len(client.sent) == 1


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (TimeoutError("secret text"), f"TimeoutError: {MAYBE_SENT}"),
        (ConnectionError("secret text"), f"ConnectionError: {MAYBE_SENT}"),
        (HttpError(httplib2.Response({"status": 503}), b"secret"), f"HttpError: {MAYBE_SENT}"),
        (GmailRejected("HTTP 400"), "HTTP 400: Gmail rejected it"),
    ],
)
async def test_other_errors_fail_and_are_never_sent_again(
    sessions: Sessions, caplog: pytest.LogCaptureFixture, error: Exception, message: str
) -> None:
    org_id = await add_org(sessions)
    reply_id = await add_reply(sessions, org_id)
    client = FakeGmailClient(send_errors=[error])

    assert await send_next(sessions, client, org_id) is True
    assert await send_next(sessions, client, org_id) is False

    reply = await get_reply(sessions, reply_id)
    assert (reply.status, reply.error, reply.sent_at) == ("failed", message, None)
    assert client.send_attempts == 1
    assert f"Reply {reply_id} failed" in caplog.text
    for private in ("secret", SENDER, "Private text"):
        assert private not in caplog.text


@pytest.mark.parametrize("address", ["a,b@carrier.example", "josé@carrier.example"])
async def test_email_that_cannot_be_built_is_not_sent(sessions: Sessions, address: str) -> None:
    org_id = await add_org(sessions)
    reply_id = await add_reply(sessions, org_id, to_email=address)
    client = FakeGmailClient()

    assert await send_next(sessions, client, org_id) is True

    reply = await get_reply(sessions, reply_id)
    assert reply.status == "failed"
    assert reply.error is not None and reply.error.endswith(": it was not sent")
    assert client.send_attempts == 0


async def test_stale_reply_fails_and_is_not_sent(sessions: Sessions) -> None:
    org_id = await add_org(sessions)
    now = datetime.now(UTC)
    stale = await add_reply(
        sessions, org_id, status="sending", claimed_at=now - timedelta(minutes=6)
    )
    fresh = await add_reply(
        sessions, org_id, status="sending", claimed_at=now - timedelta(minutes=4)
    )
    client = FakeGmailClient()

    assert await send_next(sessions, client, org_id) is False

    reply = await get_reply(sessions, stale)
    assert (reply.status, reply.error) == ("failed", f"Interrupted: {MAYBE_SENT}")
    assert (await get_reply(sessions, fresh)).status == "sending"
    assert client.send_attempts == 0


async def test_sender_only_takes_its_own_orgs_replies(sessions: Sessions) -> None:
    org_a, org_b = await add_org(sessions, "A"), await add_org(sessions, "B")
    queued = await add_reply(sessions, org_b)
    stale = await add_reply(sessions, org_b, status="sending", claimed_at=NOW - timedelta(days=900))
    client = FakeGmailClient()

    assert await send_next(sessions, client, org_a) is False

    assert client.send_attempts == 0
    assert (await get_reply(sessions, queued)).status == "queued"
    assert (await get_reply(sessions, stale)).status == "sending"


# The table


async def test_table_rules(sessions: Sessions) -> None:
    org_a, org_b = await add_org(sessions, "A"), await add_org(sessions, "B")
    email_id = (await get_reply(sessions, await add_reply(sessions, org_a))).inbound_email_id
    row = {"to_email": SENDER, "subject": "s", "body": "b", "gmail_thread_id": "t"}

    for values, constraint in [
        ({"org_id": org_a}, "uq_outbound_emails_org_id_inbound_email_id"),
        ({"org_id": org_b}, "fk_outbound_emails_org_id_inbound_emails"),
        ({"org_id": org_a, "status": "lost"}, "ck_outbound_emails_status"),
        ({"org_id": org_a, "kind": "other"}, "ck_outbound_emails_kind"),
        ({"org_id": org_a, "kind": "load_offer"}, "ck_outbound_emails_kind_fields"),
    ]:
        async with sessions() as session:
            session.add(OutboundEmail(inbound_email_id=email_id, **row, **values))
            with pytest.raises(IntegrityError, match=constraint):
                await session.flush()

    # A reply needs its email and thread; a load offer its load, carrier and rate.
    async with sessions() as session:
        load_a = (await session.scalars(select(Load.id).where(Load.org_id == org_a))).one()
        carrier_a = (await session.scalars(select(Carrier.id).where(Carrier.org_id == org_a))).one()
        carrier_b = (await session.scalars(select(Carrier.id).where(Carrier.org_id == org_b))).one()
    offer = {**row, "org_id": org_a, "kind": "load_offer", "gmail_thread_id": None, "rate": 1800}
    for values, constraint in [
        (
            {**row, "org_id": org_a, "gmail_thread_id": None, "inbound_email_id": email_id},
            "ck_outbound_emails_kind_fields",
        ),
        (
            {**offer, "load_id": load_a, "carrier_id": carrier_a, "rate": None},
            "ck_outbound_emails_kind_fields",
        ),
        (
            {**offer, "load_id": load_a, "carrier_id": carrier_b},
            "fk_outbound_emails_org_id_carriers",
        ),
    ]:
        async with sessions() as session:
            session.add(OutboundEmail(**values))
            with pytest.raises(IntegrityError, match=constraint):
                await session.flush()
    async with sessions() as session:
        session.add(OutboundEmail(**offer, load_id=load_a, carrier_id=carrier_a))
        await session.commit()
    async with sessions() as session:
        session.add(OutboundEmail(**offer, load_id=load_a, carrier_id=carrier_a))
        with pytest.raises(IntegrityError, match="uq_outbound_emails_load_offer"):
            await session.flush()


async def test_migration_downgrade_and_upgrade(
    migrated_database_url: str, sessions: Sessions
) -> None:
    def alembic(*arguments: str) -> None:
        subprocess.run(
            [sys.executable, "-m", "alembic", *arguments],
            cwd=BACKEND_DIR,
            env={**os.environ, "DATABASE_URL": migrated_database_url},
            check=True,
        )

    async def table_exists() -> bool:
        engine = create_async_engine(migrated_database_url)
        async with engine.connect() as connection:
            name = await connection.exec_driver_sql("SELECT to_regclass('outbound_emails')")
            exists = name.scalar() is not None
        await engine.dispose()
        return exists

    org_id = await add_org(sessions)
    async with sessions() as session:
        email = InboundEmail(
            org_id=org_id, from_email=SENDER, subject="Load", body="Hi", status="auto_replied"
        )
        session.add(email)
        await session.commit()
    reply_id = await add_reply(sessions, org_id)
    async with sessions() as session:
        load_id = (await session.scalars(select(Load.id).where(Load.org_id == org_id))).one()
        carrier = (await session.scalars(select(Carrier).where(Carrier.org_id == org_id))).one()
        carrier.opted_out_at = NOW
        offer = OutboundEmail(
            org_id=org_id,
            kind="load_offer",
            load_id=load_id,
            carrier_id=carrier.id,
            rate=1800,
            to_email=SENDER,
            subject="Load 4521",
            body="Rate: $1,800",
        )
        session.add(offer)
        await session.commit()

    async def outbound_ids() -> set[int]:
        async with sessions() as session:
            query = select(OutboundEmail.id).where(OutboundEmail.org_id == org_id)
            return set(await session.scalars(query))

    async def columns(table: str) -> set[str]:
        engine = create_async_engine(migrated_database_url)
        async with engine.connect() as connection:
            names = await connection.exec_driver_sql(
                "SELECT column_name FROM information_schema.columns WHERE table_name = $1",
                (table,),
            )
            found = set(names.scalars())
        await engine.dispose()
        return found

    async def email_status() -> str | None:
        async with sessions() as session:
            query = select(InboundEmail.status).where(InboundEmail.id == email.id)
            return await session.scalar(query)

    try:
        alembic("downgrade", "f6a7b8c9d0e1")
        # The old table cannot hold load offers; the reply stays.
        assert await outbound_ids() == {reply_id}
        assert "opted_out_at" not in await columns("carriers")
        assert "kind" not in await columns("outbound_emails")
        alembic("upgrade", "head")
        async with sessions() as session:
            reply = await session.get_one(OutboundEmail, reply_id)
            assert (reply.kind, reply.load_id, reply.rate) == ("reply", None, None)
        alembic("downgrade", "e5f6a7b8c9d0")
        assert await email_status() == "approved"  # The old check has no auto_replied.
        alembic("downgrade", "d4e5f6a7b8c9")
        assert not await table_exists()
    finally:
        alembic("upgrade", "head")
    assert await table_exists()
    alembic("check")  # The migrations and the models describe the same tables.


# run_sender


@pytest.mark.parametrize(
    ("error", "log"),
    [
        (GmailLoginRequired(), "run python -m app.gmail.login again"),
        (GmailNotSent("HTTP 429"), "could not be sent yet (HTTP 429)"),
    ],
)
async def test_sender_waits_and_tries_again(
    sessions: Sessions, caplog: pytest.LogCaptureFixture, error: Exception, log: str
) -> None:
    org_id = await add_org(sessions)
    reply_id = await add_reply(sessions, org_id)
    client = FakeGmailClient(send_errors=[error])

    async def sent() -> bool:
        return (await get_reply(sessions, reply_id)).status == "sent"

    # The long poll time shows that the retry time is the one used after such an error.
    task = asyncio.create_task(run_sender(sessions, client, org_id, 60, 0.01))
    try:
        await wait_for(sent)
    finally:
        await cancel(task)

    assert client.send_attempts == 2
    assert log in caplog.text


async def test_database_error_does_not_end_the_sender(
    sessions: Sessions, caplog: pytest.LogCaptureFixture
) -> None:
    org_id = await add_org(sessions)
    reply_id = await add_reply(sessions, org_id)
    attempts = 0

    def unreliable_sessions() -> AsyncSession:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise OperationalError("SELECT secret", {}, Exception("connection lost"))
        return sessions()

    async def sent() -> bool:
        return (await get_reply(sessions, reply_id)).status == "sent"

    task = asyncio.create_task(run_sender(unreliable_sessions, FakeGmailClient(), org_id, 0.01))
    try:
        await wait_for(sent)
    finally:
        await cancel(task)

    assert "Gmail sender error (OperationalError)" in caplog.text
    assert "secret" not in caplog.text


# Starting with the API


@pytest.fixture
def started_clients(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    """Replace the poller and the sender with ones that only note the client they got."""
    clients: dict[str, Any] = {}

    async def fake_poller(_: Any, client: Any, *__: Any) -> None:
        clients["poller"] = client

    async def fake_sender(_: Any, client: Any, org_id: int) -> None:
        clients["sender"] = client
        assert org_id == 1

    token_file = tmp_path / "gmail_token.json"
    token_file.write_text("{}")
    monkeypatch.setattr(main, "run_poller", fake_poller)
    monkeypatch.setattr(main, "run_sender", fake_sender)
    monkeypatch.setattr(settings, "auto_process_emails", False)
    monkeypatch.setattr(settings, "gmail_poll_enabled", True)
    monkeypatch.setattr(settings, "gmail_send_enabled", True)
    monkeypatch.setattr(settings, "gmail_org_id", 1)
    monkeypatch.setattr(settings, "gmail_token_file", token_file)
    return clients


async def start_api() -> None:
    async with main.lifespan(main.app):
        await asyncio.sleep(0)


async def test_sender_starts_with_its_own_client(started_clients: dict[str, Any]) -> None:
    await start_api()

    assert set(started_clients) == {"poller", "sender"}
    assert started_clients["sender"] is not started_clients["poller"]


async def test_sender_does_not_start_when_off(
    started_clients: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "gmail_send_enabled", False)

    await start_api()

    assert set(started_clients) == {"poller"}


@pytest.mark.parametrize(
    ("setting", "value"),
    [("gmail_org_id", None), ("gmail_token_file", Path("/no/such/gmail_token.json"))],
)
async def test_api_starts_without_gmail_settings(
    started_clients: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    setting: str,
    value: Path | None,
) -> None:
    monkeypatch.setattr(settings, setting, value)

    with caplog.at_level(logging.WARNING):
        await start_api()

    assert started_clients == {}
    assert "GMAIL_SEND_ENABLED is on" in caplog.text
    assert "the Gmail sender is not running" in caplog.text


# The real client, against a server on this computer


class Server:
    """Answers every request with `response`, or closes the connection when it is empty."""

    def __init__(self) -> None:
        self.response = b""
        self.requests: list[bytes] = []
        self.socket = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.socket.getsockname()[1]}/"
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def answer(self, status: int, body: Any) -> None:
        content = json.dumps(body).encode()
        head = f"HTTP/1.1 {status} X\r\nContent-Type: application/json\r\n"
        self.response = f"{head}Content-Length: {len(content)}\r\n\r\n".encode() + content

    def serve(self) -> None:
        while True:
            try:
                connection, _ = self.socket.accept()
            except OSError:  # Closed at the end of the test.
                return
            with connection, connection.makefile("rb") as file:
                head = b""
                while not head.endswith(b"\r\n\r\n"):
                    line = file.readline()
                    if not line:
                        break
                    head += line
                length = next(
                    int(line.split(b":")[1])
                    for line in head.lower().split(b"\r\n")
                    if line.startswith(b"content-length")
                )
                self.requests.append(head + file.read(length))
                connection.sendall(self.response)

    def close(self) -> None:
        # shutdown wakes up accept() on Linux; on macOS close does.
        try:
            self.socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.socket.close()


@pytest.fixture
def server() -> Iterator[Server]:
    server = Server()
    yield server
    server.close()


class LocalConnection(OneAttempt, httplib2.HTTPConnectionWithTimeout):
    """The same one-attempt rule, without TLS."""


@pytest.fixture
def real_client(server: Server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> GmailApiClient:
    """The real client with a login that is still valid, connected to the local server."""
    token_file = tmp_path / "gmail_token.json"
    login = {
        "token": "access",
        "refresh_token": "r",
        "client_id": "c",
        "client_secret": "s",
        "scopes": SCOPES,
        "expiry": "2099-01-01T00:00:00Z",
    }
    token_file.write_text(json.dumps(login))
    client = GmailApiClient(token_file)
    connect = client._connect

    def connect_locally() -> Any:
        service = connect()
        service._baseUrl = server.url
        return service

    monkeypatch.setattr(client, "_connect", connect_locally)
    monkeypatch.setattr(OneAttemptHttp, "connection_type", LocalConnection)
    return client


async def test_real_client_sends_in_the_thread(server: Server, real_client: GmailApiClient) -> None:
    server.answer(200, {"id": "new-id", "threadId": "thread-1"})

    assert await real_client.send_message("cmF3", "thread-1") == SentMessage("new-id", "thread-1")

    [request] = server.requests
    head, _, body = request.partition(b"\r\n\r\n")
    assert head.startswith(b"POST /gmail/v1/users/me/messages/send")
    assert b"authorization: bearer access" in head.lower()
    assert json.loads(body) == {"raw": "cmF3", "threadId": "thread-1"}


def google_error(reason: str) -> dict[str, Any]:
    return {"error": {"message": "secret", "errors": [{"reason": reason}]}}


@pytest.mark.parametrize(
    ("status", "reason", "error"),
    [
        (429, "rateLimitExceeded", GmailNotSent),
        (403, "userRateLimitExceeded", GmailNotSent),
        (403, "insufficientPermissions", GmailRejected),
        (400, "invalidArgument", GmailRejected),
        (401, "authError", GmailLoginRequired),
        (408, "timeout", HttpError),
        (500, "backendError", HttpError),
        (503, "backendError", HttpError),
    ],
)
async def test_real_client_sorts_http_errors(
    server: Server, real_client: GmailApiClient, status: int, reason: str, error: type[Exception]
) -> None:
    server.answer(status, google_error(reason))

    with pytest.raises(error) as raised:
        await real_client.send_message("cmF3", "thread-1")

    assert raised.type is error
    assert len(server.requests) == 1  # Never sent again, also not after a 401 or 5xx.
    if error in (GmailNotSent, GmailRejected):
        assert str(raised.value) == f"HTTP {status}"


async def test_lost_connection_does_not_send_twice(
    server: Server, real_client: GmailApiClient
) -> None:
    """httplib2 alone would send the request again here."""
    with pytest.raises(ConnectionError) as raised:
        await real_client.send_message("cmF3", "thread-1")

    assert raised.type is ConnectionError
    assert len(server.requests) == 1


async def test_connection_refused_is_not_sent(server: Server, real_client: GmailApiClient) -> None:
    server.close()
    server.thread.join(TIMEOUT)

    with pytest.raises(GmailNotSent, match="ConnectionRefusedError"):
        await real_client.send_message("cmF3", "thread-1")


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (httplib2.ServerNotFoundError("host"), GmailNotSent),
        (TimeoutError("slow"), TimeoutError),
    ],
)
async def test_network_errors(
    real_client: GmailApiClient,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    expected: type[Exception],
) -> None:
    def fail(*_: Any, **__: Any) -> None:
        raise error

    monkeypatch.setattr(OneAttemptHttp, "request", fail)

    with pytest.raises(expected):
        await real_client.send_message("cmF3", "thread-1")


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (RefreshError("invalid_grant"), GmailLoginRequired),
        (RefreshError("try later", retryable=True), GmailNotSent),
        (TransportError("no network"), GmailNotSent),
        (TimeoutError("slow"), GmailNotSent),
    ],
)
async def test_failed_token_refresh_is_not_sent(
    server: Server,
    real_client: GmailApiClient,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    expected: type[Exception],
) -> None:
    class ExpiredLogin:
        valid = False

        @classmethod
        def from_authorized_user_file(cls, *_: Any) -> "ExpiredLogin":
            return cls()

        def refresh(self, _: Any) -> None:
            raise error

    monkeypatch.setattr(gmail_client, "Credentials", ExpiredLogin)

    with pytest.raises(expected):
        await real_client.send_message("cmF3", "thread-1")

    assert server.requests == []


# From a Gmail message to a reply in the same thread


async def test_gmail_message_to_sent_reply(
    sessions: Sessions, monkeypatch: pytest.MonkeyPatch
) -> None:
    org_id = await add_org(sessions)
    monkeypatch.setattr(settings, "gmail_send_enabled", True)
    monkeypatch.setattr(settings, "gmail_org_id", org_id)
    async with sessions() as session:
        user = User(org_id=org_id, email="sender-test@broker.example", hashed_password="unused")
        session.add(user)
        await session.commit()
        user_id = user.id
    raw = (
        f"From: Fast Freight <{SENDER}>\r\nReply-To: thief@evil.example\r\n"
        "Subject: Load offer\r\nMessage-ID: <m1@mail.example>\r\n\r\n"
        "We can do load 4521 for $1,900."
    )
    message = GmailMessage(
        id="m1",
        thread_id="thread-m1",
        label_ids=("INBOX",),
        internal_date=str(int(NOW.timestamp() * 1000)),
        raw=base64.urlsafe_b64encode(raw.encode()).decode(),
    )
    gmail = FakeGmailClient([message])

    assert await poll_once(sessions, gmail, org_id) == 1
    assert await process_next_email(sessions, fake_client()) is True
    assert await send_next(sessions, gmail, org_id) is False  # Nobody has approved it yet.

    async def request_session() -> Any:
        async with sessions() as session:
            yield session

    monkeypatch.setitem(main.app.dependency_overrides, get_session, request_session)
    headers = {"Authorization": f"Bearer {create_access_token(user_id, org_id)}"}
    async with AsyncClient(
        transport=ASGITransport(app=main.app), base_url="http://test", headers=headers
    ) as api:
        [email] = (await api.get("/api/emails")).json()
        url = f"/api/emails/{email['id']}"
        assert (await api.get(url)).json()["reply_to"] == SENDER
        assert (await api.post(f"{url}/approve", json={})).status_code == 200
        assert await send_next(sessions, gmail, org_id) is True
        reply = (await api.get(url)).json()["reply"]

    assert (reply["status"], reply["to_email"], reply["error"]) == ("sent", SENDER, None)
    assert reply["sent_at"] is not None
    [(sent_raw, thread_id)] = gmail.sent
    assert thread_id == "thread-m1"
    sent = read_raw(sent_raw)
    assert sent["To"] == SENDER
    assert sent["Subject"] == "Re: Load offer"
    assert sent["In-Reply-To"] == "<m1@mail.example>"
    assert sent.get_content().strip() == "Thanks, $1,900 works for us."
