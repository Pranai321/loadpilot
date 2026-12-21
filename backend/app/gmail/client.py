"""Reads messages from one Gmail inbox, and sends replies from it."""

import asyncio
import http.client
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import google_auth_httplib2
import httplib2
from google.auth.exceptions import RefreshError
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# gmail.send is for replies, approved by a broker or automatic counters, and for load offers.
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]
INBOX_QUERY = "in:inbox newer_than:2d"
PAGE_SIZE = 500  # The most Gmail allows.
RATE_LIMIT_REASONS = {"rateLimitExceeded", "userRateLimitExceeded"}
TIMEOUT = 20  # Seconds for one network operation. Stopping the API can wait this long.
# Part of the error of an email that Google may have sent.
MAYBE_SENT = "it may have been sent; check the Sent folder in Gmail"


class GmailLoginRequired(Exception):
    """The saved login is missing, expired or revoked. Only a new login fixes it."""


class GmailNotSent(Exception):
    """The email was definitely not sent, so trying again is safe. The message is only the cause's
    type or HTTP status."""


class GmailRejected(Exception):
    """Gmail refused the email, so trying again would not help. The message is only the HTTP
    status."""


class OneAttempt:
    """Makes a lost connection an error. Without it, httplib2 sends a request again when the server
    closes the connection without an answer, and the carrier could get the same email twice."""

    def getresponse(self) -> Any:
        try:
            return super().getresponse()  # type: ignore[misc]
        except http.client.HTTPException:
            raise ConnectionError("no answer") from None


class OneAttemptConnection(OneAttempt, httplib2.HTTPSConnectionWithTimeout):
    pass


class OneAttemptHttp(httplib2.Http):
    connection_type: type = OneAttemptConnection

    def request(self, *args: Any, **kwargs: Any) -> Any:
        return super().request(*args, **{**kwargs, "connection_type": self.connection_type})


@dataclass(frozen=True)
class GmailMessage:
    """One message as Gmail returns it in the "raw" format."""

    id: str
    thread_id: str
    label_ids: tuple[str, ...]
    internal_date: str  # When Gmail received it, in milliseconds since 1970.
    raw: str  # The whole email, base64url encoded.


@dataclass(frozen=True)
class SentMessage:
    id: str
    thread_id: str


class GmailClient(Protocol):
    async def list_message_ids(self) -> list[str]: ...

    async def get_message(self, message_id: str) -> GmailMessage: ...

    async def send_message(self, raw: str, thread_id: str | None) -> SentMessage:
        """Send an email in a thread, or in a new one if thread_id is None, and return the ids Gmail
        gave it. GmailLoginRequired and GmailNotSent
        mean it was definitely not sent, GmailRejected that Gmail refused it. After any other
        error, it may have been sent."""
        ...


class GmailApiClient:
    """The real client. Google's library is blocking, so every call runs in a thread. Make one
    call at a time: the library's connection is not thread-safe."""

    def __init__(self, token_file: Path) -> None:
        self.token_file = token_file
        self._service: Any = None
        self._credentials: Any = None

    async def list_message_ids(self) -> list[str]:
        return await asyncio.to_thread(self._with_login, self._list_message_ids)

    async def get_message(self, message_id: str) -> GmailMessage:
        return await asyncio.to_thread(self._with_login, self._get_message, message_id)

    async def send_message(self, raw: str, thread_id: str | None) -> SentMessage:
        return await asyncio.to_thread(self._with_login, self._send_message, raw, thread_id)

    def _connect(self) -> Any:
        """Read the token file. The access token is later refreshed in memory only."""
        try:
            credentials = Credentials.from_authorized_user_file(str(self.token_file), SCOPES)
        except (FileNotFoundError, ValueError):
            # "from None": the original error could show parts of the file.
            raise GmailLoginRequired from None
        self._credentials = credentials
        authorized = google_auth_httplib2.AuthorizedHttp(
            credentials, http=httplib2.Http(timeout=TIMEOUT)
        )
        return build("gmail", "v1", http=authorized, cache_discovery=False)

    def _with_login(self, call: Any, *args: str) -> Any:
        """Make a call. After a login error, the next call reads the token file again, so a new
        login works without restarting the API."""
        try:
            if self._service is None:
                self._service = self._connect()
            return call(self._service, *args)
        except RefreshError as error:
            if error.retryable:
                raise
            self._service = None
            raise GmailLoginRequired from None
        except HttpError as error:
            if error.resp.status != 401:
                raise
            self._service = None
            raise GmailLoginRequired from None

    @staticmethod
    def _list_message_ids(service: Any) -> list[str]:
        messages = service.users().messages()
        request = messages.list(userId="me", q=INBOX_QUERY, maxResults=PAGE_SIZE)
        ids: list[str] = []
        while request is not None:
            page = request.execute()
            ids += [message["id"] for message in page.get("messages", [])]
            request = messages.list_next(request, page)
        return ids

    @staticmethod
    def _get_message(service: Any, message_id: str) -> GmailMessage:
        data = service.users().messages().get(userId="me", id=message_id, format="raw").execute()
        return GmailMessage(
            id=data["id"],
            thread_id=data["threadId"],
            label_ids=tuple(data.get("labelIds", [])),
            internal_date=data["internalDate"],
            raw=data["raw"],
        )

    def _refresh_access_token(self) -> None:
        """A step of its own before sending: an error here means nothing was sent."""
        if self._credentials.valid:
            return
        try:
            self._credentials.refresh(google_auth_httplib2.Request(httplib2.Http(timeout=TIMEOUT)))
        except Exception as error:
            if isinstance(error, RefreshError) and not error.retryable:
                raise  # _with_login asks for a new login.
            raise GmailNotSent(type(error).__name__) from None

    def _send_message(self, service: Any, raw: str, thread_id: str | None) -> SentMessage:
        self._refresh_access_token()
        body = {"raw": raw} if thread_id is None else {"raw": raw, "threadId": thread_id}
        request = service.users().messages().send(userId="me", body=body)
        self._credentials.apply(request.headers)
        try:
            # A new connection each time: Google may have closed an old one, and that would look
            # like an email that may have been sent.
            sent = request.execute(http=OneAttemptHttp(timeout=TIMEOUT), num_retries=0)
        except (httplib2.ServerNotFoundError, ConnectionRefusedError) as error:
            raise GmailNotSent(type(error).__name__) from None
        except HttpError as error:
            status = error.resp.status
            if status == 429 or (status == 403 and is_rate_limit(error)):
                raise GmailNotSent(f"HTTP {status}") from None
            # 401 is left to _with_login. 408 is a timeout, so it is not a clear answer.
            if 400 <= status < 500 and status not in (401, 408):
                raise GmailRejected(f"HTTP {status}") from None
            raise
        return SentMessage(id=sent["id"], thread_id=sent["threadId"])


def is_rate_limit(error: HttpError) -> bool:
    try:
        reasons = {item["reason"] for item in json.loads(error.content)["error"]["errors"]}
    except (ValueError, KeyError, TypeError):
        return False
    return bool(reasons & RATE_LIMIT_REASONS)


class FakeGmailClient:
    """An inbox in memory, for tests. An id in `errors` raises that error when it is fetched. Each
    attempt to send uses up one of `send_errors`; when none are left, sending works."""

    def __init__(
        self,
        messages: Sequence[GmailMessage] = (),
        errors: dict[str, Exception] | None = None,
        send_errors: Sequence[Exception] = (),
    ) -> None:
        self.messages = {message.id: message for message in messages}
        self.errors = errors or {}
        self.fetched: list[str] = []
        self.send_errors = list(send_errors)
        self.send_attempts = 0
        self.sent: list[tuple[str, str | None]] = []  # (raw, thread_id)

    async def list_message_ids(self) -> list[str]:
        # Newest first, like Gmail.
        return [*self.messages][::-1]

    async def get_message(self, message_id: str) -> GmailMessage:
        self.fetched.append(message_id)
        if message_id in self.errors:
            raise self.errors[message_id]
        return self.messages[message_id]

    async def send_message(self, raw: str, thread_id: str | None) -> SentMessage:
        self.send_attempts += 1
        if self.send_errors:
            raise self.send_errors.pop(0)
        self.sent.append((raw, thread_id))
        # Without a thread, Gmail starts a new one.
        return SentMessage(f"sent-{len(self.sent)}", thread_id or f"new-thread-{len(self.sent)}")
