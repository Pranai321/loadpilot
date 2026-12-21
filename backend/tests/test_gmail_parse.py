import base64
from datetime import UTC, datetime
from email.message import EmailMessage

import pytest

from app.gmail.client import GmailMessage
from app.gmail.parse import MAX_BODY_LENGTH, ParsedEmail, parse_email, read_email, skip_reason

SENDER = "dispatch@fastfreight.example"


def gmail(raw: bytes, labels: tuple[str, ...] = ("INBOX",)) -> GmailMessage:
    # Gmail leaves out the "=" padding.
    encoded = base64.urlsafe_b64encode(raw).decode().rstrip("=")
    return GmailMessage("m1", "t1", labels, "1799582400500", encoded)


def parse(raw: bytes) -> ParsedEmail:
    message = gmail(raw)
    return parse_email(message, read_email(message))


def plain(body: bytes, headers: str = "Subject: Load 4521\r\n") -> bytes:
    return f"From: {SENDER}\r\n{headers}\r\n".encode() + body


def test_plain_email() -> None:
    raw = (
        b"From: Fast Freight <dispatch@fastfreight.example>\r\n"
        b"Subject: Load 4521\r\nMessage-ID: <abc@fastfreight.example>\r\n\r\n"
        b"We can do $1,900.\r\n\r\n> On Monday you wrote:\r\n> Is it taken?\r\n"
    )

    assert parse(raw) == ParsedEmail(
        from_email=SENDER,
        subject="Load 4521",
        body="We can do $1,900.\n\n> On Monday you wrote:\n> Is it taken?",
        received_at=datetime.fromtimestamp(1799582400.5, UTC),
        message_id_header="<abc@fastfreight.example>",
    )


def test_html_only() -> None:
    html = (
        b"<html><head><title>T</title><style>p {color: red}</style></head><body>"
        b"<p>We can do\n load <b>4521</b></p><div>for $1,900 &amp; no less.<br>Thanks</div>"
        b"<script>alert(1)</script></body></html>"
    )
    raw = plain(html, "Content-Type: text/html; charset=utf-8\r\n")

    assert parse(raw).body == "We can do load 4521\nfor $1,900 & no less.\nThanks"


def nested(plain_text: str) -> bytes:
    """mixed(alternative(plain, related(html, image)), attached text file, attached email)"""
    email = EmailMessage()
    email["From"] = SENDER
    email.set_content(plain_text)
    email.add_alternative("<p>The HTML version</p>", subtype="html")
    email.get_payload()[1].add_related(b"image", "image", "png", cid="<logo>")
    email.add_attachment("The attached file", filename="terms.txt")
    attached = EmailMessage()
    attached.set_content("The attached email")
    email.add_attachment(attached)
    return email.as_bytes()


def test_nested_multipart_prefers_plain_text_and_ignores_attachments() -> None:
    assert parse(nested("The plain version")).body == "The plain version"


def test_blank_plain_text_falls_back_to_html() -> None:
    assert parse(nested(" ")).body == "The HTML version"


@pytest.mark.parametrize("charset", ["windows-1252", "utf-16", "shift_jis"])
def test_charsets(charset: str) -> None:
    text = "運賃 $1,900" if charset == "shift_jis" else "Rate – €1,900 “firm”"
    body = base64.b64encode(text.encode(charset))
    headers = (
        f"Content-Type: text/plain; charset={charset}\r\nContent-Transfer-Encoding: base64\r\n"
    )

    assert parse(plain(body, headers)).body == text


def test_unknown_charset_and_broken_bytes_do_not_fail() -> None:
    raw = plain("Café ".encode() + b"\xff", "Content-Type: text/plain; charset=no-such\r\n")

    assert parse(raw).body == "Café \ufffd"


@pytest.mark.parametrize(
    ("header", "subject"),
    [
        ("=?utf-8?b?TG9hZCA0NTIxIOKAkyAkMSw5MDA=?=", "Load 4521 – $1,900"),
        ("Re: =?iso-8859-1?q?caf=E9?= load", "Re: café load"),
        ("Load 4521\r\n for Monday", "Load 4521 for Monday"),
        ("Café 4521", "Café 4521"),
        ("=?no-such?q?abc?=", "abc"),
        ("=?utf-8?q?a=00b?=", "ab"),
    ],
)
def test_subjects(header: str, subject: str) -> None:
    assert parse(plain(b"Hi", f"Subject: {header}\r\n")).subject == subject


def test_missing_subject_and_message_id() -> None:
    email = parse(plain(b"Hi", ""))

    assert email.subject == ""
    assert email.message_id_header is None


def test_nul_is_removed() -> None:
    assert parse(plain(b"$1,\x00900")).body == "$1,900"


def test_long_body_is_cut() -> None:
    assert parse(plain(b"a" * (MAX_BODY_LENGTH + 1))).body == "a" * 20_000


@pytest.mark.parametrize(
    "header",
    [
        SENDER,
        f'"Freight, Fast" <{SENDER}>',
        f"Freight, Fast <{SENDER}>",
        # An encoded name that contains an address must not replace the real one.
        f"=?utf-8?q?=3Cboss=40other=2Eexample=3E?= <{SENDER}>",
    ],
)
def test_sender_address(header: str) -> None:
    assert parse(f"From: {header}\r\n\r\nHi".encode()).from_email == SENDER


@pytest.mark.parametrize("raw", [b"Subject: x\r\n\r\nHi", b"From: nobody\r\n\r\nHi"])
def test_missing_sender_is_an_error(raw: bytes) -> None:
    with pytest.raises(ValueError, match="no sender address"):
        parse(raw)


def reason(sender: str = SENDER, header: str = "", labels: tuple[str, ...] = ("INBOX",)) -> str:
    message = gmail(f"From: {sender}\r\n{header}\r\n\r\nHi".encode(), labels)
    return skip_reason(message, read_email(message)) or ""


def test_own_message_is_skipped() -> None:
    assert reason(labels=("INBOX", "SENT")) == "sent by the inbox itself"


@pytest.mark.parametrize(
    "name", ["no-reply", "noreply", "No_Reply", "do-not-reply", "donotreply", "ups-noreply"]
)
def test_no_reply_sender_is_skipped(name: str) -> None:
    assert reason(f"Alerts <{name}@x.example>") == "no-reply sender"


@pytest.mark.parametrize(
    "header",
    [
        "Auto-Submitted: auto-replied",
        "Auto-Submitted: Auto-Generated; type=x",
        "Precedence: bulk",
        "Precedence: List",
        "Precedence: junk",
        "List-Unsubscribe: <https://x.example/u>",
    ],
)
def test_automatic_mail_is_skipped(header: str) -> None:
    assert reason(header=header).startswith("automatic mail")


@pytest.mark.parametrize(
    ("sender", "header"),
    [
        (SENDER, "Subject: Re: Load 4521\r\nIn-Reply-To: <1@x>\r\nReferences: <1@x>"),
        (SENDER, "Auto-Submitted: no"),
        (SENDER, "Precedence: first-class"),
        ("casino-replyteam@x.example", ""),
        ("reply@noreply.example", ""),
    ],
)
def test_normal_email_is_not_skipped(sender: str, header: str) -> None:
    assert reason(sender, header) == ""
