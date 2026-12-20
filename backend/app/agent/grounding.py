import re
from collections.abc import Collection
from decimal import Decimal

# How carriers write a per-mile rate: "$2.40/mile", "2.40 per mi", "rpm 2.40".
PER_MILE = re.compile(r"per\s+mi(?:le)?\b|/\s*mi(?:le)?\b|\brpm\b", re.IGNORECASE)
# How close, in characters on the same line, a per-mile marker must be to the amount.
PER_MILE_WINDOW = 20

# A number such as 1850, 1,850, $1,850 or $1,850.00 that is not part of a longer word or number.
AMOUNT = re.compile(r"(?<![\w.])(?<!\d,)\$?\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?(?!\w|[.,]\d)")


def amounts_in(text: str, ignore: Collection[str] = ()) -> set[Decimal]:
    """Every dollar amount written in the text, with or without $ and commas.

    A plain number (no $, comma or cents) that equals one of the references in ignore is a
    load number, not a price, so it is left out."""
    amounts = set()
    for match in AMOUNT.finditer(text):
        whole, cents = match.group(1), match.group(2) or ""
        plain = "$" not in match.group(0) and "," not in whole and not cents
        if plain and whole in ignore:
            continue
        amounts.add(value_of(match))
    return amounts


def stated_amounts(text: str) -> set[Decimal]:
    """The amounts written as money: with $ or a thousands comma, such as "$1,900" or "2,500".
    Plain numbers are left out, since in a reply they are usually dates, times or load numbers."""
    return {
        value_of(match)
        for match in AMOUNT.finditer(text)
        if "$" in match.group(0) or "," in match.group(1)
    }


def value_of(match: re.Match[str]) -> Decimal:
    return Decimal(match.group(1).replace(",", "") + (match.group(2) or ""))


def per_mile_rate(text: str, amount: Decimal) -> bool:
    """True if the amount is written as a per-mile rate: a marker such as "/mile" or "rpm"
    within PER_MILE_WINDOW characters of it, on the same line."""
    markers = list(PER_MILE.finditer(text))
    for match in AMOUNT.finditer(text):
        if value_of(match) != amount:
            continue
        for marker in markers:
            near = (
                marker.start() < match.end() + PER_MILE_WINDOW
                and marker.end() > match.start() - PER_MILE_WINDOW
            )
            between = text[min(match.start(), marker.start()) : max(match.end(), marker.end())]
            if near and "\n" not in between:
                return True
    return False


def mentions_reference(text: str, reference: str) -> bool:
    """True if the load reference appears in the text as a whole word, with or without #."""
    return bool(reference_spans(text, reference))


def reference_spans(text: str, reference: str) -> list[tuple[int, int]]:
    """Where the load reference appears in the text as a whole word, with or without #."""
    pattern = rf"(?<![\w#])#?{re.escape(reference)}(?!\w)"
    return [match.span() for match in re.finditer(pattern, text, flags=re.IGNORECASE)]
