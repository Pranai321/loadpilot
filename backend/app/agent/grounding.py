import re
from decimal import Decimal

# A number such as 1850, 1,850, $1,850 or $1,850.00 that is not part of a longer word or number.
AMOUNT = re.compile(r"(?<![\w.])(?<!\d,)\$?\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?(?!\w|[.,]\d)")


def amounts_in(text: str) -> set[Decimal]:
    """Every dollar amount written in the text, with or without $ and commas."""
    return {Decimal(whole.replace(",", "") + cents) for whole, cents in AMOUNT.findall(text)}


def mentions_reference(text: str, reference: str) -> bool:
    """True if the load reference appears in the text as a whole word, with or without #."""
    pattern = rf"(?<![\w#])#?{re.escape(reference)}(?!\w)"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None
