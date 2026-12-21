import base64

import pytest

from app.agent.quotes import new_text, split_quotes
from app.gmail.client import GmailMessage
from app.gmail.parse import parse_email, read_email

OLD = "We can do $1,800."


@pytest.mark.parametrize(
    "quote",
    [
        f"On Mon, Jan 4, 2027 at 3:15 PM Summit <ops@summit.example> wrote:\n\n> {OLD}\n> Thanks",
        f"On Mon, Jan 4, 2027 at 3:15 PM Summit Freight <\nops@summit.example> wrote:\n\n> {OLD}",
        f"On Jan 4, 2027, at 3:15 PM, Summit <ops@summit.example> wrote:\n\n{OLD}",
        f"-----Original Message-----\nFrom: Summit\nSent: Monday\n\n{OLD}",
        f"From: Summit <ops@summit.example>\nSent: Monday, January 4, 2027 3:15 PM\n"
        f"To: Fast Freight\nSubject: RE: Load 4521\n\n{OLD}",
        f"________________________________\n"
        f"From: Summit\nDate: Monday\nTo: Fast\nSubject: Re\n{OLD}",
        f"*From:* Summit\n*Sent:* Monday\n*To:* Fast\n*Subject:* RE: Load\n\n{OLD}",
        f"> {OLD}",
    ],
    ids=["gmail", "gmail-wrapped", "iphone", "original", "outlook", "outlook-line", "bold", "bare"],
)
def test_quote_is_removed(quote: str) -> None:
    text = "Can't do that.\nNeed $2,200."

    split = split_quotes(f"{text}\n\n{quote}")

    assert split.new == text
    assert OLD in split.quoted


def test_answer_below_the_quote_is_kept() -> None:
    body = f"On Mon, Jan 4, 2027 Summit wrote:\n\n> {OLD}\n>\n> Thanks\n\nOK, that works."

    assert new_text(body) == "OK, that works."


def test_answers_between_quoted_lines_are_kept() -> None:
    body = f"Hi\nOn Mon, Summit wrote:\n> {OLD}\nNeed $2,200.\n> Pickup Friday?\nYes."

    assert new_text(body) == "Hi\nNeed $2,200.\nYes."


@pytest.mark.parametrize(
    "body",
    [
        "We can do load 4521 for $1,900.",
        "On Friday we can pick up.\nNeed $2,200.",
        "From: Dallas\nTo: Atlanta\n$2,200",
        "On our side $2,200.\nThanks",
    ],
)
def test_email_without_quotes_is_unchanged(body: str) -> None:
    assert new_text(body) == body


def test_text_right_above_the_marker_is_kept() -> None:
    body = f"On our side we need $2,200.\nOn Mon, Jan 4, 2027 Summit wrote:\n> {OLD}"

    assert new_text(body) == "On our side we need $2,200."


def test_only_a_quote_leaves_nothing() -> None:
    assert new_text(f"\n\nOn Mon, Summit wrote:\n> {OLD}") == ""


@pytest.mark.parametrize(
    "html",
    [
        "<div>Need $2,200.</div><br><div class='gmail_quote'><div>On Mon, Jan 4, 2027 at 3:15 PM "
        "Summit &lt;<a href='mailto:o@s.example'>o@s.example</a>&gt; wrote:<br></div>"
        f"<blockquote><div>{OLD}</div></blockquote></div>",
        "<p>Need $2,200.</p><hr><div><p><b>From:</b> Summit<br><b>Sent:</b> Monday<br>"
        f"<b>To:</b> Fast<br><b>Subject:</b> RE: Load</p></div><p>{OLD}</p>",
    ],
    ids=["gmail", "outlook"],
)
def test_html_only_reply(html: str) -> None:
    raw = f"From: a@b.example\r\nSubject: Re\r\nContent-Type: text/html\r\n\r\n{html}"
    message = GmailMessage("m", "t", (), "0", base64.urlsafe_b64encode(raw.encode()).decode())

    assert new_text(parse_email(message, read_email(message)).body) == "Need $2,200."
