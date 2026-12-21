"""The email that offers a new load to a carrier. A fixed text, never written by AI, and it never
states the load's max rate: the function does not even get it. Standard library only."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

# Not strftime("%b"): that depends on the server's locale.
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
STOP_LINE = "Reply STOP to stop receiving load offers."


@dataclass(frozen=True)
class LoadOfferEmail:
    subject: str
    body: str


def one_line(text: str) -> str:
    """A value on one line, so it cannot add a header or a line of its own."""
    return " ".join(text.split())


def short_date(day: date) -> str:
    return f"{MONTHS[day.month - 1]} {day.day}"


def dollars(rate: Decimal) -> str:
    """$1,800, or $1,800.50 when there are cents."""
    return f"${rate:,.2f}".removesuffix(".00")


def load_offer_email(
    reference: str, origin: str, destination: str, pickup_date: date, posted_rate: Decimal
) -> LoadOfferEmail:
    reference, origin, destination = one_line(reference), one_line(origin), one_line(destination)
    pickup = short_date(pickup_date)
    subject = f"Load {reference}: {origin} to {destination}, pickup {pickup}"
    body = "\n".join(
        [
            "Hello,",
            "",
            "We have a load for you:",
            "",
            f"Load: {reference}",
            f"Origin: {origin}",
            f"Destination: {destination}",
            f"Pickup: {pickup}",
            f"Rate: {dollars(posted_rate)}",
            "",
            "If you can take it, please reply with your rate.",
            "",
            "Thank you",
            "",
            STOP_LINE,
        ]
    )
    return LoadOfferEmail(subject, body)
