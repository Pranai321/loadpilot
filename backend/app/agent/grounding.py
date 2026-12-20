import re
from collections.abc import Collection
from decimal import Decimal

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
        amounts.add(Decimal(whole.replace(",", "") + cents))
    return amounts


def mentions_reference(text: str, reference: str) -> bool:
    """True if the load reference appears in the text as a whole word, with or without #."""
    pattern = rf"(?<![\w#])#?{re.escape(reference)}(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None
