import re
from collections.abc import Collection
from decimal import Decimal

# How carriers write a per-mile rate: "$2.40/mile", "2.40 per mi", "rpm 2.40".
PER_MILE = re.compile(r"per\s+mi(?:le)?\b|/\s*mi(?:le)?\b|\brpm\b", re.IGNORECASE)
# How close, in characters on the same line, a per-mile marker must be to the amount.
PER_MILE_WINDOW = 20

# A number such as 1850, 1,850, $1,850 or $1,850.00 that is not part of a longer word or number.
AMOUNT = re.compile(r"(?<![\w.])(?<!\d,)\$?\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?(?!\w|[.,]\d)")

MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
)
# Only these years: 2050 after a date is more likely a price.
YEAR = r"(?:,?\s*202[4-9])?"
END = r"(?!\w|[.,]\d)"
# A number after $ is always money, and one after a digit, comma or dot is part of another number.
START = r"(?<![\w$.,])(?<!\$\s)"
# The numbers in a carrier's email that are certainly not prices. Any other number may be one.
NOT_A_PRICE = re.compile(
    "|".join(
        (
            # Dates: 1/15, 01/15/2027, 2027-01-15, Jan 15th, 15 January 2027
            rf"{START}\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?(?![\w/])",
            rf"{START}\d{{4}}-\d{{2}}-\d{{2}}(?!\w)",
            rf"\b{MONTH}\s*\d{{1,2}}(?:st|nd|rd|th)?{YEAR}{END}",
            rf"{START}\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{MONTH}{YEAR}{END}",
            # Times: 14:00, 3:30 pm, 8am
            rf"{START}\d{{1,2}}:\d{{2}}(?:\s*[ap]\.?m\b\.?)?(?!\w)",
            rf"{START}\d{{1,2}}\s*[ap]\.?m\b\.?",
            # Phone numbers: (555) 123-4567, +1 555.123.4567, 5551234567
            rf"{START}(?:\+?1[-.\s]?)?\(?\d{{3}}\)?[-.\s]\s?\d{{3}}[-.\s]\d{{4}}(?!\w)",
            rf"{START}\+?\d{{10,11}}(?!\w)",
            # MC and DOT numbers. A shorter one could be a price.
            r"\b(?:mc|(?:us\s?)?dot)\s*(?:number|no\.?)?\s*[#:-]?\s*\d{5,8}(?!\w)",
            # Measures: 850 miles, 42,000 lbs, 42k lbs, 53'
            rf"{START}(?:\d{{1,3}}(?:,\d{{3}})+|\d+)(?:\.\d+)?k?[ \t]?-?"
            r"(?:miles?|mi|lbs?|pounds?|kg|tons?|hours?|hrs?|ft|feet|foot|inch(?:es)?)\b",
            rf"{START}(?:\d{{1,2}}['\u2019](?!\w)|\d+%)",
            # Small counts. "need 2100 truck is empty" is a price, so at most two digits.
            rf"{START}\d{{1,2}}\s+(?:days?|minutes?|pallets?|skids?|stops?|trucks?|drivers?"
            r"|trailers?|years?)\b",
        )
    ),
    re.IGNORECASE,
)
# Money in a form that AMOUNT does not read: 2.1k, 1900usd, 1.900, $2.1M, twenty-one hundred.
UNREADABLE_PRICE = re.compile(
    r"\d\s?k\b|\d\s?(?:grand)\b|\d(?:usd|dollars?|bucks)\b|(?<![\d.,])\d{1,3}\.\d{3}(?!\d)"
    r"|\b(?:hundred|thousand|grand)\b",
    re.IGNORECASE,
)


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


def prices_in(text: str, load_numbers: Collection[str] = ()) -> set[Decimal]:
    """Every number that may be a price: all of them except load numbers, dates, times, phone and
    MC numbers, and measures. Stricter than amounts_in, for text that nobody checks by hand."""
    return amounts_in(NOT_A_PRICE.sub(" ; ", text), ignore=load_numbers)


def has_unreadable_price(text: str) -> bool:
    """True if the text states money in a form that prices_in misses, such as "2.1k"."""
    text = NOT_A_PRICE.sub(" ; ", text)
    readable = {match.start(1) for match in AMOUNT.finditer(text)}
    unread_dollar = any(match.start(1) not in readable for match in re.finditer(r"\$\s*(\d)", text))
    return unread_dollar or UNREADABLE_PRICE.search(text) is not None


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


# Ways to say that a price is the highest one we would pay.
LIMIT_TALK = re.compile(
    r"\bmax(?:imum|ed)?\b|\blimit(?:s|ed)?\b|\bceilings?\b|\bbudget(?:s|ed)?\b|\bcap(?:ped)?\b"
    r"|\bbest (?:and|&) final\b|\bfinal (?:offer|price|rate|number)\b"
    r"|\b(?:our|my) best\b|\bbest (?:rate|price|offer|number)\b"
    r"|\b(?:best|most|highest|top)\b[^.\n]{0,20}\b(?:we|i)(?:'ll|'re|'ve|\s+(?:can|could|will|are|am))"
    r"|\btop (?:rate|price|dollar)\b|\bas (?:high|much) as\b|\bup to \$?\s?\d"
    r"|\bno (?:higher|more) than\b"
    r"|\b(?:can't|cannot|can not|couldn't|unable to|not able to|won't)\s+(?:\w+\s+){0,2}"
    r"(?:higher|more|above|over|beyond)\b",
    re.IGNORECASE,
)


def reveals_limit(text: str) -> bool:
    """True if the text suggests that a price is our maximum, limit or final offer."""
    return LIMIT_TALK.search(text.replace("\u2019", "'")) is not None
