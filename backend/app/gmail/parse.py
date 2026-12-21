"""Turns a raw Gmail message into the fields LoadPilot stores. Pure functions: no network, no
database."""

import base64
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email import message_from_bytes
from email.errors import HeaderParseError
from email.header import decode_header
from email.message import Message
from email.utils import parseaddr
from html.parser import HTMLParser

from app.gmail.client import GmailMessage

MAX_BODY_LENGTH = 20_000
MAX_HTML_LENGTH = 1_000_000  # Far above any real email; keeps a huge one from using much CPU.

# no-reply@, noreply@, do-not-reply@, donotreply@, also inside a longer name: ups-noreply@.
NO_REPLY = re.compile(r"(^|[-_.+])(no|do[-_.]?not)[-_.]?reply($|[-_.+\d])", re.IGNORECASE)
AUTOMATIC_PRECEDENCE = {"bulk", "list", "junk"}


@dataclass(frozen=True)
class ParsedEmail:
    from_email: str
    subject: str
    body: str
    received_at: datetime
    message_id_header: str | None


def read_email(message: GmailMessage) -> Message:
    padding = "=" * (-len(message.raw) % 4)
    return message_from_bytes(base64.urlsafe_b64decode(message.raw + padding))


def parse_email(message: GmailMessage, email: Message) -> ParsedEmail:
    return ParsedEmail(
        from_email=sender_address(email),
        subject=" ".join(decoded(raw_header(email, "Subject")).split()),
        body=clean(body_text(email)).strip()[:MAX_BODY_LENGTH],
        received_at=datetime.fromtimestamp(int(message.internal_date) / 1000, UTC),
        message_id_header=raw_header(email, "Message-ID") or None,
    )


def skip_reason(message: GmailMessage, email: Message) -> str | None:
    """Say why a message is not a carrier's email, or None if it should be stored."""
    if "SENT" in message.label_ids:
        return "sent by the inbox itself"
    auto_submitted = raw_header(email, "Auto-Submitted").split(";")[0].strip().lower()
    if auto_submitted not in ("", "no"):
        return "automatic mail (Auto-Submitted)"
    if raw_header(email, "Precedence").lower() in AUTOMATIC_PRECEDENCE:
        return "automatic mail (Precedence)"
    if email.get("List-Unsubscribe") is not None:
        return "automatic mail (List-Unsubscribe)"
    if NO_REPLY.search(sender_address(email).rpartition("@")[0]):
        return "no-reply sender"
    return None


def clean(text: str) -> str:
    """Remove what Postgres cannot store: NUL characters and broken Unicode."""
    return text.replace("\x00", "").encode("utf-8", "replace").decode("utf-8")


# Headers


def raw_header(email: Message, name: str) -> str:
    """A header on one line, still encoded, or "" if it is missing."""
    for key, value in email.raw_items():
        if key.lower() == name.lower():
            # Bytes that are not ASCII are usually UTF-8.
            text = str(value).encode("utf-8", "surrogateescape").decode("utf-8", "replace")
            return " ".join(clean(text).split())
    return ""


def decoded(header: str) -> str:
    """Decode the =?charset?...?= parts of a header."""
    try:
        chunks = decode_header(header)
    except HeaderParseError:
        return header
    text = ""
    for chunk, charset in chunks:
        if isinstance(chunk, str):
            text += chunk
        elif charset is None:
            # How decode_header returns the plain text between encoded parts.
            text += chunk.decode("raw-unicode-escape", "replace")
        else:
            text += decode_bytes(chunk, charset)
    return clean(text)


def sender_address(email: Message) -> str:
    # The header is not decoded first: an encoded display name could contain a fake address.
    header = raw_header(email, "From")
    address = parseaddr(header)[1]
    if "@" not in address:
        # For example an unquoted comma in the name: Smith, John <john@carrier.example>
        match = re.search(r"<([^<>\s]+@[^<>\s]+)>$", header)
        if match is None:
            raise ValueError("no sender address")
        address = match.group(1)
    return address


# Body


def decode_bytes(data: bytes, charset: str | None) -> str:
    try:
        return data.decode(charset or "utf-8", "replace")
    except (LookupError, UnicodeError):  # A charset Python does not know.
        return data.decode("utf-8", "replace")


def body_text(part: Message) -> str:
    """The readable text of an email or of one part of it. Attachments give ""."""
    if part.get_content_disposition() == "attachment" or part.get_filename():
        return ""
    if part.get_content_maintype() == "multipart" and part.is_multipart():
        children = [child for child in part.get_payload() if isinstance(child, Message)]
        if part.get_content_type() == "multipart/alternative":
            # The same text in several formats: take one, plain text if there is any.
            children.sort(key=lambda child: child.get_content_type() != "text/plain")
            return next((text for text in map(body_text, children) if text.strip()), "")
        return "\n".join(text for text in map(body_text, children) if text.strip())
    if part.get_content_type() not in ("text/plain", "text/html"):
        return ""
    data = part.get_payload(decode=True)
    if not isinstance(data, bytes):
        return ""
    text = decode_bytes(data, part.get_content_charset()).replace("\r\n", "\n")
    return html_to_text(text) if part.get_content_type() == "text/html" else text


class TextExtractor(HTMLParser):
    HIDDEN = {"script", "style", "title"}
    NEW_LINE = {"br", "p", "div", "tr", "li", "ul", "ol", "table", "blockquote", "hr"} | {
        f"h{level}" for level in range(1, 7)
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.hidden_tag: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.HIDDEN:
            self.hidden_tag = tag
        elif tag in self.NEW_LINE:
            self.chunks.append("\n")
        elif tag in ("td", "th"):
            self.chunks.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == self.hidden_tag:
            self.hidden_tag = None
        elif tag in self.NEW_LINE and tag != "br":
            self.chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self.hidden_tag is None:
            # Line breaks in HTML source are only spaces.
            self.chunks.append(re.sub(r"\s+", " ", data))


def html_to_text(html: str) -> str:
    extractor = TextExtractor()
    extractor.feed(html[:MAX_HTML_LENGTH])
    extractor.close()
    lines = (" ".join(line.split()) for line in "".join(extractor.chunks).split("\n"))
    return "\n".join(line for line in lines if line)
