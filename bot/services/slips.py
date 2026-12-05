"""Service: slips — turns a bank slip image into an expense (no aiogram code here).

``process_slip`` blocks on image decoding and OCR, so async callers should run
it in a thread.
"""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bot.services import slip_reader, transactions
from bot.services.slip_reader import SlipFields
from core.config import settings
from core.models import Transaction, User

SlipStatus = Literal["saved", "duplicate", "needs_amount"]

DEFAULT_DESCRIPTION = "Slip"
# Two slips for the same amount this close together are probably the same transfer.
DUPLICATE_WINDOW = timedelta(minutes=2)
# Length of Transaction.slip_ref; longer QR texts are stored as a hash.
SLIP_REF_MAX = 100
JPEG_MAGIC = b"\xff\xd8\xff"


@dataclass(frozen=True)
class SlipResult:
    """The outcome of processing one slip image.

    - "saved": ``transaction`` is the new expense. ``possible_duplicate`` is an
      earlier transaction of the same user and amount within two minutes, when
      the slip had no QR code to tell them apart; it is only a warning.
    - "duplicate": ``existing`` is the transaction already saved from this QR
      code. Nothing is saved, not even the image, and OCR is skipped.
    - "needs_amount": no amount was found. The image is saved; once the user
      gives the amount, pass ``slip_ref`` and ``image_path`` to
      ``save_slip_transaction``.
    """

    status: SlipStatus
    transaction: Transaction | None
    existing: Transaction | None
    fields: SlipFields
    image_path: str | None
    slip_ref: str | None = None
    possible_duplicate: Transaction | None = None


def slip_ref_from_qr(qr_text: str | None) -> str | None:
    """Return the slip_ref stored for a QR code: its text, or a hash if it is too long."""
    if not qr_text:
        return None
    if len(qr_text) <= SLIP_REF_MAX:
        return qr_text
    return "sha256:" + hashlib.sha256(qr_text.encode()).hexdigest()


def _as_jpeg(image_bytes: bytes) -> bytes:
    """Return ``image_bytes`` as JPEG, re-encoding other formats.

    Raises ValueError when the bytes are not an image.
    """
    if image_bytes.startswith(JPEG_MAGIC):
        return image_bytes
    import cv2
    import numpy as np

    image = (
        cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image_bytes
        else None
    )
    if image is None:
        raise ValueError("slip is not an image")
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 95])
    if not ok:
        raise ValueError("slip image could not be saved as JPEG")
    return encoded.tobytes()


def save_image(jpeg_bytes: bytes, now: datetime) -> str:
    """Write a JPEG to SLIPS_DIR/YYYY/MM/<uuid>.jpg (local month of ``now``) and return its path."""
    local = now.astimezone(settings.tz)
    folder = Path(settings.slips_dir) / f"{local:%Y}" / f"{local:%m}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}.jpg"
    path.write_bytes(jpeg_bytes)
    return str(path)


def find_possible_duplicate(
    session: Session, user: User, amount: Decimal, occurred_at: datetime
) -> Transaction | None:
    """Return ``user``'s latest transaction of ``amount`` within two minutes of ``occurred_at``.

    ``occurred_at`` must be timezone-aware. Used for slips without a QR code,
    which have no slip_ref to compare.
    """
    at = occurred_at.astimezone(UTC)
    return session.scalar(
        select(Transaction)
        .where(
            Transaction.user_id == user.id,
            Transaction.amount == amount,
            Transaction.occurred_at >= at - DUPLICATE_WINDOW,
            Transaction.occurred_at <= at + DUPLICATE_WINDOW,
        )
        .order_by(Transaction.occurred_at.desc(), Transaction.id.desc())
        .limit(1)
    )


def save_slip_transaction(
    session: Session,
    user: User,
    amount: Decimal,
    fields: SlipFields,
    caption: str | None,
    slip_ref: str | None,
    image_path: str | None,
    now: datetime | None = None,
) -> Transaction:
    """Save the expense for a slip and return it. Committed.

    The description is the caption, else the receiver, else "Slip"; the
    caption comes first because the receiver is often the shop owner's
    personal name. The receiver is stored in its own column. The category is
    matched from the caption and receiver. ``occurred_at`` is the slip's time, or ``now``
    (default: the current UTC time). Raises IntegrityError if ``slip_ref`` is
    already used; the session is rolled back first.
    """
    caption = (caption or "").strip()
    receiver = (fields.receiver or "").strip()
    try:
        return transactions.add_from_slip(
            session,
            user,
            amount=amount,
            description=caption or receiver or DEFAULT_DESCRIPTION,
            note="",
            category_text=f"{caption} {receiver}".strip(),
            occurred_at=fields.occurred_at or now or datetime.now(UTC),
            receiver=receiver or None,
            slip_ref=slip_ref,
            image_path=image_path,
            raw_text=fields.raw_text,
        )
    except IntegrityError:
        session.rollback()
        raise


def process_slip(
    session: Session,
    user: User,
    image_bytes: bytes,
    caption: str | None = None,
    now: datetime | None = None,
) -> SlipResult:
    """Read a bank slip image and save it as an expense when possible.

    The QR code is decoded first; if a transaction already has that slip_ref
    the result is "duplicate". Otherwise OCR runs when settings.ocr_enabled is
    true, the image is saved under SLIPS_DIR, and the expense is saved when an
    amount was found ("saved"), else "needs_amount". Raises ValueError when
    the bytes are not an image.
    """
    now = now or datetime.now(UTC)
    jpeg = _as_jpeg(image_bytes)
    slip_ref = slip_ref_from_qr(slip_reader.decode_qr(image_bytes))

    if slip_ref is not None:
        existing = transactions.get_by_slip_ref(session, slip_ref)
        if existing is not None:
            return _duplicate(existing, slip_ref)

    lines = slip_reader.run_ocr(image_bytes) if settings.ocr_enabled else []
    fields = slip_reader.extract_slip_fields(lines)
    image_path = save_image(jpeg, now)

    if fields.amount is None:
        return SlipResult("needs_amount", None, None, fields, image_path, slip_ref)

    possible_duplicate = None
    if slip_ref is None:
        possible_duplicate = find_possible_duplicate(
            session, user, fields.amount, fields.occurred_at or now
        )
    try:
        tx = save_slip_transaction(
            session, user, fields.amount, fields, caption, slip_ref, image_path, now
        )
    except IntegrityError:
        # The same slip was saved between the check above and this insert.
        Path(image_path).unlink(missing_ok=True)
        existing = transactions.get_by_slip_ref(session, slip_ref) if slip_ref else None
        if existing is None:
            raise
        return _duplicate(existing, slip_ref)
    return SlipResult(
        "saved", tx, None, fields, image_path, slip_ref, possible_duplicate=possible_duplicate
    )


def _duplicate(existing: Transaction, slip_ref: str | None) -> SlipResult:
    return SlipResult(
        "duplicate", None, existing, slip_reader.extract_slip_fields([]), None, slip_ref
    )
