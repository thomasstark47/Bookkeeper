"""Service: slip_reader — reads the QR code and text of a bank slip image (no aiogram code here).

OpenCV, NumPy and RapidOCR are imported inside the functions, so the bot starts
without them when OCR_ENABLED is false. ``extract_slip_fields`` is pure text
parsing and needs none of them.
"""
from __future__ import annotations

import functools
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from core.config import settings

if TYPE_CHECKING:
    import numpy as np
    from rapidocr_onnxruntime import RapidOCR

# Thai bank slip QR codes are small next to the whole slip, so a 2x upscale
# gives the detector enough pixels per module. Nearest-neighbour keeps module
# edges sharp; slips are usually app screenshots, and cubic blurs 1px modules.
UPSCALE_FACTOR = 2


def _decode_image(image_bytes: bytes) -> np.ndarray | None:
    """Return the BGR image in ``image_bytes``, or None if the bytes are not an image."""
    import cv2
    import numpy as np

    if not image_bytes:
        return None
    return cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)


def _candidates(image: np.ndarray) -> Iterator[np.ndarray]:
    """Yield the images to try, in order: original, grayscale, 2x grayscale upscale.

    Each one is built only if the previous one did not decode.
    """
    import cv2

    yield image
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    yield gray
    yield cv2.resize(
        gray, None, fx=UPSCALE_FACTOR, fy=UPSCALE_FACTOR, interpolation=cv2.INTER_NEAREST
    )


def decode_qr(image_bytes: bytes) -> str | None:
    """Return the stripped text of the first QR code found in an image, or None.

    ``image_bytes`` is an encoded image such as a JPEG or PNG. The original image
    is tried first, then grayscale, then a 2x upscale. Returns None when the bytes
    are not an image, no QR code is found, or the QR code holds no text.
    """
    import cv2

    image = _decode_image(image_bytes)
    if image is None:
        return None

    detector = cv2.QRCodeDetector()
    for candidate in _candidates(image):
        try:
            text, _points, _straight = detector.detectAndDecode(candidate)
        except cv2.error:
            continue
        if text and text.strip():
            return text.strip()
    return None


# --- OCR ---------------------------------------------------------------------


@functools.cache
def _ocr_engine() -> RapidOCR:
    """Return the shared RapidOCR engine, creating it on first use."""
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def run_ocr(image_bytes: bytes) -> list[str]:
    """Return the text lines RapidOCR reads in an image, top to bottom.

    Lines are stripped and empty ones dropped. Returns an empty list when the
    bytes are not an image or no text is found. This blocks for a fraction of
    a second, so async callers should run it in a thread.
    """
    image = _decode_image(image_bytes)
    if image is None:
        return []
    result, _elapsed = _ocr_engine()(image)
    if not result:
        return []
    return [text.strip() for _box, text, _score in result if text and text.strip()]


# --- Slip fields -------------------------------------------------------------


@dataclass(frozen=True)
class SlipFields:
    """What could be read from a slip's OCR text; a field is None when not found."""

    amount: Decimal | None
    occurred_at: datetime | None
    receiver: str | None
    raw_text: str


_BURMESE_DIGITS = str.maketrans("၀၁၂၃၄၅၆၇၈၉", "0123456789")

# Words that mark the line holding the transfer amount (matched case-insensitively).
_AMOUNT_LABELS = ("amount", "จำนวน", "บาท", "thb", "ငွေပမာဏ", "ကျပ်")
# A line with one of these is a fee line, never the transfer amount.
_FEE_LABELS = ("fee", "ค่าธรรมเนียม", "ค่าบริการ")

# A money-formatted number: two decimals ("50.00", "1250.00") or thousands
# commas ("1,250", "1,250.00"). It must not touch other digits, so account and
# reference numbers are not amounts.
_MONEY = re.compile(
    r"(?<![\d.,])"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\d+\.\d{2})"
    r"(?!\d|[.,]\d)"
)

_EN_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
# Thai month abbreviations as printed on slips ("ธ.ค."); OCR may drop the dots.
_TH_MONTHS = {
    "ม.ค.": 1, "ก.พ.": 2, "มี.ค.": 3, "เม.ย.": 4, "พ.ค.": 5, "มิ.ย.": 6,
    "ก.ค.": 7, "ส.ค.": 8, "ก.ย.": 9, "ต.ค.": 10, "พ.ย.": 11, "ธ.ค.": 12,
}
_TH_MONTH_BY_KEY = {abbr.replace(".", ""): month for abbr, month in _TH_MONTHS.items()}
_TH_MONTH_ALT = "|".join(
    r"\.?".join(map(re.escape, key)) + r"\.?"
    for key in sorted(_TH_MONTH_BY_KEY, key=len, reverse=True)
)
_EN_MONTH_ALT = "|".join(_EN_MONTHS)
# A four-digit year must look like one (19xx, 20xx, or Buddhist-era 25xx). OCR often
# drops the space before the time ("03Dec202617:40:41"), so a time may follow it directly.
_YEAR4 = r"(?:19|20|25)\d{2}(?:(?=\d{1,2}:\d{2})|(?![\d/]))"
_YEAR = rf"(?P<year>{_YEAR4}|\d{{2}}(?![\d/]))"

# "04 Dec 2026", "4-December-26", "04Dec2026", "03Dec202617:40:41"
_DATE_EN_DAY_FIRST = re.compile(
    rf"(?<!\d)(?P<day>\d{{1,2}})[\s\-]*(?P<month>{_EN_MONTH_ALT})[a-z]*\.?[\s\-,]*{_YEAR}",
    re.IGNORECASE,
)
# "Dec 4, 2026"
_DATE_EN_MONTH_FIRST = re.compile(
    rf"(?<![a-z])(?P<month>{_EN_MONTH_ALT})[a-z]*\.?\s*(?P<day>\d{{1,2}}),?\s*(?P<year>{_YEAR4})",
    re.IGNORECASE,
)
# "4 ธ.ค. 69", "04 ธ.ค. 2569"
_DATE_TH = re.compile(rf"(?<!\d)(?P<day>\d{{1,2}})\s*(?P<month>{_TH_MONTH_ALT})\s*{_YEAR}")
# "04/12/2026", "04-12-2569" (day first)
_DATE_NUMERIC = re.compile(rf"(?<![\d/])(?P<day>\d{{1,2}})[/-](?P<month>\d{{1,2}})[/-]{_YEAR}")
_TIME_BODY = r"(?P<h>[01]?\d|2[0-3]):(?P<m>[0-5]\d)(?::(?P<s>[0-5]\d))?(?!\d)"
_TIME = re.compile(rf"(?<!\d){_TIME_BODY}")
# A time right after the date, even with no space between them.
_TIME_AFTER_DATE = re.compile(rf"[\s,\-]*(?:at\s*)?{_TIME_BODY}", re.IGNORECASE)

# "To", "ไปยัง" or "ถึง" at the start of a line, optionally followed by the receiver.
_RECEIVER_LABEL = re.compile(r"^(?:to(?![a-z])|ไปยัง|ถึง)\s*[:：]?\s*(?P<rest>.*)$", re.IGNORECASE)


def _contains(line: str, words: Iterable[str]) -> bool:
    lowered = line.lower()
    return any(word in lowered for word in words)


def _money(line: str) -> list[tuple[Decimal, bool]]:
    """Return each money-formatted number in ``line`` with whether it has two decimals."""
    return [
        (Decimal(m["num"].replace(",", "")), "." in m["num"]) for m in _MONEY.finditer(line)
    ]


def _find_amount(lines: list[str]) -> Decimal | None:
    """Return the transfer amount, or None.

    First choice: a non-zero two-decimal number on a line with an amount label,
    else on the line after it, else the line before it. Fallback: the largest
    non-zero money-formatted number anywhere, two-decimal numbers first. Fee
    lines are skipped throughout.
    """
    for i, line in enumerate(lines):
        if _contains(line, _FEE_LABELS) or not _contains(line, _AMOUNT_LABELS):
            continue
        for j in (i, i + 1, i - 1):
            if 0 <= j < len(lines) and not _contains(lines[j], _FEE_LABELS):
                found = [value for value, decimals in _money(lines[j]) if decimals and value > 0]
                if found:
                    return found[0]
    found = [
        (decimals, value)
        for line in lines
        if not _contains(line, _FEE_LABELS)
        for value, decimals in _money(line)
        if value > 0
    ]
    return max(found)[1] if found else None


def _year(text: str, thai_month: bool) -> int:
    """Turn a slip year into a CE year.

    Buddhist-era years (25xx) lose 543. A two-digit year is Buddhist era after a
    Thai month or when 50 or more ("69" → 2569 → 2026), otherwise 20xx.
    """
    year = int(text)
    if len(text) == 2:
        year += 2500 if thai_month or year >= 50 else 2000
    if year >= 2400:
        year -= 543
    return year


def _match_date(line: str) -> tuple[re.Match[str], int, int, int] | None:
    """Return the first date in ``line`` as (match, year, month, day), or None."""
    for pattern in (_DATE_TH, _DATE_EN_DAY_FIRST, _DATE_EN_MONTH_FIRST, _DATE_NUMERIC):
        m = pattern.search(line)
        if m is None:
            continue
        if pattern is _DATE_TH:
            month = _TH_MONTH_BY_KEY[m["month"].replace(".", "")]
        elif pattern is _DATE_NUMERIC:
            month = int(m["month"])
        else:
            month = _EN_MONTHS[m["month"][:3].lower()]
        return m, _year(m["year"], pattern is _DATE_TH), month, int(m["day"])
    return None


def _find_datetime(lines: list[str]) -> datetime | None:
    """Return the slip's date and time in the local timezone, or None.

    The time is looked for after the date on the same line, then on the next
    line, then the previous one; with no time the date is taken at midnight.
    """
    for i, line in enumerate(lines):
        found = _match_date(line)
        if found is None:
            continue
        m, year, month, day = found
        time = (
            _TIME_AFTER_DATE.match(line, m.end())
            or _TIME.search(line, m.end())
            or _TIME.search(line)
        )
        for j in (i + 1, i - 1):
            if time is None and 0 <= j < len(lines) and _match_date(lines[j]) is None:
                time = _TIME.search(lines[j])
        hour, minute, second = (
            (int(time["h"]), int(time["m"]), int(time["s"] or 0)) if time else (0, 0, 0)
        )
        try:
            return datetime(year, month, day, hour, minute, second, tzinfo=settings.tz)
        except ValueError:
            continue
    return None


def _find_receiver(lines: list[str]) -> str | None:
    """Return the text after a "To"/"ไปยัง"/"ถึง" label, or the line after a bare label."""
    for i, line in enumerate(lines):
        m = _RECEIVER_LABEL.match(line)
        if m is None:
            continue
        if m["rest"].strip():
            return m["rest"].strip()
        if i + 1 < len(lines):
            return lines[i + 1]
    return None


def extract_slip_fields(lines: Iterable[str]) -> SlipFields:
    """Read the amount, date/time and receiver from a slip's OCR lines.

    Burmese digits (၀-၉) are turned into 0-9 first. ``occurred_at`` is in the
    configured timezone; ``raw_text`` is the cleaned lines joined by newlines.
    """
    cleaned = [line.translate(_BURMESE_DIGITS).strip() for line in lines]
    cleaned = [line for line in cleaned if line]
    return SlipFields(
        amount=_find_amount(cleaned),
        occurred_at=_find_datetime(cleaned),
        receiver=_find_receiver(cleaned),
        raw_text="\n".join(cleaned),
    )
