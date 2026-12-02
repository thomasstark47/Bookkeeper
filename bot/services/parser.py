"""Service: parser — turns free text like "noodle 50" into a ParsedEntry (no aiogram code here)."""
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

# Largest amount that fits Numeric(12, 2): 10 digits before the decimal point.
MAX_AMOUNT = Decimal("9999999999.99")

# A standalone number: optional "+" (income) and "฿", then digits with optional
# thousands commas and up to 2 decimals. It must not touch ASCII letters, digits,
# or hyphens, so "7-eleven" and "abc123" are not amounts.
_NUMBER = re.compile(
    r"(?<![A-Za-z0-9_.,+\-])"
    r"(?P<plus>\+)?"
    r"฿?"
    r"(?P<num>[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,2})?|[0-9]+(?:\.[0-9]{1,2})?)"
    r"(?![A-Za-z0-9_\-]|[.,][0-9])"
)
# Currency words written right after (or before) the amount, which are not part of the item.
_LEADING_CURRENCY = re.compile(r"^\s*(?:baht|thb|฿)(?![A-Za-z])", re.IGNORECASE)
_TRAILING_CURRENCY = re.compile(r"(?<![A-Za-z])(?:baht|thb|฿)\s*$", re.IGNORECASE)
_EDGE_CHARS = " \t\n-:,"


@dataclass(frozen=True)
class ParsedEntry:
    """One spending or income entry read from a message."""

    item: str
    amount: Decimal
    note: str = ""
    is_income: bool = False


def _clean(text: str) -> str:
    """Collapse whitespace and trim separator characters from both ends."""
    return " ".join(text.split()).strip(_EDGE_CHARS)


def parse(text: str | None) -> ParsedEntry | None:
    """Parse a message into a ParsedEntry, or return None if it has no usable amount.

    The largest standalone number is the amount. Text before it is the item and
    text after it is the note; when the amount comes first, the text after it is
    the item instead. A leading "+" marks income. Messages that are empty, start
    with "/", or whose amount is zero or too large return None.
    """
    if not text or not text.strip() or text.strip().startswith("/"):
        return None

    best: tuple[Decimal, re.Match[str]] | None = None
    for match in _NUMBER.finditer(text):
        try:
            value = Decimal(match["num"].replace(",", ""))
        except InvalidOperation:
            continue
        if best is None or value > best[0]:
            best = (value, match)

    if best is None:
        return None
    amount, match = best
    if amount <= 0 or amount > MAX_AMOUNT:
        return None

    before = _clean(_TRAILING_CURRENCY.sub("", text[: match.start()]))
    after = _clean(_LEADING_CURRENCY.sub("", text[match.end() :]))
    if before:
        item, note = before, after
    else:
        item, note = after, ""

    return ParsedEntry(
        item=item,
        amount=amount,
        note=note,
        is_income=match["plus"] is not None,
    )
