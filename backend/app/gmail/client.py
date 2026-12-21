"""Reads messages from one Gmail inbox."""

import asyncio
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

# gmail.send is only for replying, which is not built yet. Nothing in this module sends.
SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.send",
]
INBOX_QUERY = "in:inbox newer_than:2d"
PAGE_SIZE = 500  # The most Gmail allows.
TIMEOUT = 20  # Seconds for one network operation. Stopping the API can wait this long.


class GmailLoginRequired(Exception):
    """The saved login is missing, expired or revoked. Only a new login fixes it."""


@dataclass(frozen=True)
class GmailMessage:
    """One message as Gmail returns it in the "raw" format."""

    id: str
    thread_id: str
    label_ids: tuple[str, ...]
    internal_date: str  # When Gmail received it, in milliseconds since 1970.
    raw: str  # The whole email, base64url encoded.


class GmailClient(Protocol):
    async def list_message_ids(self) -> list[str]: ...

    async def get_message(self, message_id: str) -> GmailMessage: ...


class GmailApiClient:
    """The real client. Google's library is blocking, so every call runs in a thread. Make one
    call at a time: the library's connection is not thread-safe."""

    def __init__(self, token_file: Path) -> None:
        self.token_file = token_file
        self._service: Any = None

    async def list_message_ids(self) -> list[str]:
        return await asyncio.to_thread(self._with_login, self._list_message_ids)

    async def get_message(self, message_id: str) -> GmailMessage:
        return await asyncio.to_thread(self._with_login, self._get_message, message_id)

    def _connect(self) -> Any:
        """Read the token file. The access token is later refreshed in memory only."""
        try:
            credentials = Credentials.from_authorized_user_file(str(self.token_file), SCOPES)
        except (FileNotFoundError, ValueError):
            # "from None": the original error could show parts of the file.
            raise GmailLoginRequired from None
        http = google_auth_httplib2.AuthorizedHttp(credentials, http=httplib2.Http(timeout=TIMEOUT))
        return build("gmail", "v1", http=http, cache_discovery=False)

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


class FakeGmailClient:
    """An inbox in memory, for tests. An id in `errors` raises that error when it is fetched."""

    def __init__(
        self, messages: Sequence[GmailMessage], errors: dict[str, Exception] | None = None
    ) -> None:
        self.messages = {message.id: message for message in messages}
        self.errors = errors or {}
        self.fetched: list[str] = []

    async def list_message_ids(self) -> list[str]:
        # Newest first, like Gmail.
        return [*self.messages][::-1]

    async def get_message(self, message_id: str) -> GmailMessage:
        self.fetched.append(message_id)
        if message_id in self.errors:
            raise self.errors[message_id]
        return self.messages[message_id]
