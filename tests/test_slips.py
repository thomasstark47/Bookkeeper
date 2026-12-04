"""Tests for bot.services.slips, using the in-memory SQLite database and generated slip images."""
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bot.services import slip_reader, slips, transactions
from bot.services.parser import parse
from bot.services.slips import (
    find_possible_duplicate,
    process_slip,
    save_slip_transaction,
)
from bot.services.users import get_or_create_user
from core.config import settings
from core.db import Base, SessionLocal, engine
from core.models import Transaction, User
from core.seed import init_db
from tests.slip_images import SLIP_PAYLOAD, qr_image, slip_image, text_image, to_bytes

# 13:00 on 4 Dec 2026 in Bangkok.
NOW = datetime(2026, 12, 4, 6, 0, tzinfo=UTC)

ENGLISH_LINES = [
    "Transfer successful",
    "04 Dec 2026 12:30",
    "To",
    "NOODLE SHOP",
    "Amount",
    "350.00 THB",
    "Fee 0.00 THB",
]
NO_AMOUNT_LINES = ["Transfer successful", "04 Dec 2026 12:30", "To", "NOODLE SHOP"]


class FakeOcr:
    """Stands in for slip_reader.run_ocr: returns ``lines`` and counts calls."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.calls = 0

    def __call__(self, image_bytes: bytes) -> list[str]:
        self.calls += 1
        return list(self.lines)


@pytest.fixture
def session() -> Iterator[Session]:
    """Fresh tables with the default categories seeded."""
    Base.metadata.drop_all(engine)
    init_db()
    with SessionLocal() as s:
        yield s
    Base.metadata.drop_all(engine)


@pytest.fixture
def user(session: Session) -> User:
    return get_or_create_user(session, telegram_id=111, name="Aung")


@pytest.fixture
def other_user(session: Session) -> User:
    return get_or_create_user(session, telegram_id=222, name="Other")


@pytest.fixture
def slips_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Save slip images in a temporary folder."""
    monkeypatch.setattr(settings, "slips_dir", str(tmp_path / "slips"))
    return tmp_path / "slips"


@pytest.fixture
def ocr(monkeypatch: pytest.MonkeyPatch) -> FakeOcr:
    """Turn OCR on and replace it with a FakeOcr."""
    fake = FakeOcr()
    monkeypatch.setattr(settings, "ocr_enabled", True)
    monkeypatch.setattr(slip_reader, "run_ocr", fake)
    return fake


def as_utc(value: datetime) -> datetime:
    """SQLite returns naive datetimes; they are stored in UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def saved_images(slips_dir: Path) -> list[Path]:
    return sorted(slips_dir.rglob("*.jpg")) if slips_dir.exists() else []


def tx_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Transaction))


def qr_slip() -> bytes:
    return to_bytes(qr_image(SLIP_PAYLOAD))


def plain_slip() -> bytes:
    return to_bytes(text_image(["slip without QR"]))


# --- process_slip: saved ---------------------------------------------------


def test_saves_expense_from_qr_slip(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr
) -> None:
    ocr.lines = ENGLISH_LINES

    result = process_slip(session, user, qr_slip(), caption=" lunch ", now=NOW)

    assert result.status == "saved"
    assert result.existing is None
    assert result.possible_duplicate is None
    assert result.slip_ref == SLIP_PAYLOAD
    assert result.fields.amount == Decimal("350.00")
    tx = session.get(Transaction, result.transaction.id)
    assert tx.user_id == user.id
    assert tx.type == "expense"
    assert tx.amount == Decimal("350.00")
    assert tx.payment_method == "bank"
    assert tx.source == "slip"
    assert tx.slip_ref == SLIP_PAYLOAD
    assert tx.image_path == result.image_path
    assert as_utc(tx.occurred_at) == datetime(2026, 12, 4, 5, 30, tzinfo=UTC)
    assert tx.date == date(2026, 12, 4)
    assert tx.description == "lunch"
    assert tx.receiver == "NOODLE SHOP"
    assert tx.note == ""
    assert tx.category is not None and tx.category.name == "Food"
    assert tx.raw_text == "\n".join(ENGLISH_LINES)


def test_image_saved_as_jpeg_under_year_and_month(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr
) -> None:
    ocr.lines = ENGLISH_LINES

    result = process_slip(session, user, qr_slip(), now=NOW)

    path = Path(result.image_path)
    assert path.parent == slips_dir / "2026" / "12"
    assert path.suffix == ".jpg" and len(path.stem) == 32
    assert path.read_bytes().startswith(slips.JPEG_MAGIC)
    assert saved_images(slips_dir) == [path]


def test_image_folder_uses_local_month(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr
) -> None:
    # 30 Nov 18:00 UTC is already 1 Dec in Bangkok.
    result = process_slip(session, user, plain_slip(), now=datetime(2026, 11, 30, 18, tzinfo=UTC))

    assert Path(result.image_path).parent == slips_dir / "2026" / "12"


def test_jpeg_bytes_are_saved_unchanged(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr
) -> None:
    jpeg = to_bytes(text_image(["slip"]), "JPEG")

    result = process_slip(session, user, jpeg, now=NOW)

    assert Path(result.image_path).read_bytes() == jpeg


def test_without_slip_time_uses_now_and_its_local_date(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr
) -> None:
    ocr.lines = ["Amount", "99.00 THB"]
    late = datetime(2026, 12, 4, 18, 30, tzinfo=UTC)  # 01:30 on 5 Dec in Bangkok

    result = process_slip(session, user, plain_slip(), now=late)

    tx = session.get(Transaction, result.transaction.id)
    assert as_utc(tx.occurred_at) == late
    assert tx.date == date(2026, 12, 5)
    assert tx.slip_ref is None


@pytest.mark.parametrize(
    ("caption", "lines", "description", "receiver", "category"),
    [
        ("coffee", ["Amount 60.00 THB"], "coffee", None, "Food"),
        (None, ["Amount 60.00 THB"], "Slip", None, "Other"),
        ("  ", ["Amount 60.00 THB"], "Slip", None, "Other"),
        (None, ["To", "GRAB TAXI", "Amount 60.00 THB"], "GRAB TAXI", "GRAB TAXI", "Transport"),
        ("rent", ["To", "Somchai", "Amount 60.00 THB"], "rent", "Somchai", "Bills"),
        # The receiver is often the shop owner, so the caption names the expense.
        ("noodle", ["ไปยัง", "นาย สมชาย ใจดี", "60.00 บาท"], "noodle", "นาย สมชาย ใจดี", "Food"),
    ],
)
def test_description_receiver_and_category(
    session: Session,
    user: User,
    slips_dir: Path,
    ocr: FakeOcr,
    caption: str | None,
    lines: list[str],
    description: str,
    receiver: str | None,
    category: str,
) -> None:
    ocr.lines = lines

    tx = process_slip(session, user, plain_slip(), caption=caption, now=NOW).transaction

    assert (tx.description, tx.receiver, tx.note, tx.category.name) == (
        description, receiver, "", category,
    )


# --- process_slip: duplicate -----------------------------------------------


def test_same_qr_twice_is_duplicate(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr
) -> None:
    ocr.lines = ENGLISH_LINES
    first = process_slip(session, user, qr_slip(), now=NOW)

    second = process_slip(session, user, qr_slip(), now=NOW + timedelta(hours=1))

    assert second.status == "duplicate"
    assert second.existing.id == first.transaction.id
    assert second.transaction is None
    assert second.image_path is None
    assert second.slip_ref == SLIP_PAYLOAD
    assert ocr.calls == 1, "OCR is skipped for a duplicate"
    assert tx_count(session) == 1
    assert len(saved_images(slips_dir)) == 1


def test_qr_saved_by_another_user_is_duplicate(
    session: Session, user: User, other_user: User, slips_dir: Path, ocr: FakeOcr
) -> None:
    ocr.lines = ENGLISH_LINES
    first = process_slip(session, other_user, qr_slip(), now=NOW)

    result = process_slip(session, user, qr_slip(), now=NOW)

    assert result.status == "duplicate"
    assert result.existing.id == first.transaction.id


def test_qr_saved_between_check_and_insert_is_duplicate(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr, monkeypatch: pytest.MonkeyPatch
) -> None:
    ocr.lines = ENGLISH_LINES
    first = process_slip(session, user, qr_slip(), now=NOW)
    real_lookup = transactions.get_by_slip_ref
    calls: list[str] = []

    def misses_once(session: Session, slip_ref: str) -> Transaction | None:
        calls.append(slip_ref)
        return None if len(calls) == 1 else real_lookup(session, slip_ref)

    monkeypatch.setattr(transactions, "get_by_slip_ref", misses_once)

    result = process_slip(session, user, qr_slip(), now=NOW)

    assert result.status == "duplicate"
    assert result.existing.id == first.transaction.id
    assert tx_count(session) == 1
    assert saved_images(slips_dir) == [Path(first.image_path)], "the extra image is removed"


def test_long_qr_text_is_stored_as_a_hash(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr
) -> None:
    ocr.lines = ENGLISH_LINES
    long_qr = to_bytes(qr_image("https://example.com/slip?ref=" + "0123456789ABCDEF" * 8))

    first = process_slip(session, user, long_qr, now=NOW)
    second = process_slip(session, user, long_qr, now=NOW)

    assert first.slip_ref.startswith("sha256:") and len(first.slip_ref) == 71
    assert first.transaction.slip_ref == first.slip_ref
    assert second.status == "duplicate"


def test_slip_ref_from_qr() -> None:
    assert slips.slip_ref_from_qr(None) is None
    assert slips.slip_ref_from_qr("") is None
    assert slips.slip_ref_from_qr("A" * 100) == "A" * 100
    assert slips.slip_ref_from_qr("A" * 101) != slips.slip_ref_from_qr("A" * 102)


# --- process_slip: needs_amount --------------------------------------------


def test_no_amount_needs_amount_and_can_be_saved_later(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr
) -> None:
    ocr.lines = NO_AMOUNT_LINES

    result = process_slip(session, user, qr_slip(), caption="lunch", now=NOW)

    assert result.status == "needs_amount"
    assert result.transaction is None and result.existing is None
    assert result.slip_ref == SLIP_PAYLOAD
    assert result.fields.receiver == "NOODLE SHOP"
    assert Path(result.image_path).is_file()
    assert tx_count(session) == 0

    tx = save_slip_transaction(
        session, user, Decimal("120.00"), result.fields, "lunch", result.slip_ref,
        result.image_path, now=NOW,
    )
    assert tx.amount == Decimal("120.00")
    assert tx.slip_ref == SLIP_PAYLOAD
    assert tx.image_path == result.image_path
    assert tx.description == "lunch" and tx.receiver == "NOODLE SHOP"
    assert as_utc(tx.occurred_at) == datetime(2026, 12, 4, 5, 30, tzinfo=UTC)


def test_ocr_disabled_skips_ocr(
    session: Session, user: User, slips_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ocr_enabled", False)

    def must_not_run(image_bytes: bytes) -> list[str]:
        raise AssertionError("OCR ran while OCR_ENABLED is false")

    monkeypatch.setattr(slip_reader, "run_ocr", must_not_run)

    result = process_slip(session, user, qr_slip(), now=NOW)

    assert result.status == "needs_amount"
    assert result.slip_ref == SLIP_PAYLOAD
    assert result.fields.raw_text == ""
    assert Path(result.image_path).is_file()


@pytest.mark.parametrize("data", [b"", b"not an image"])
def test_bytes_that_are_not_an_image_raise(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr, data: bytes
) -> None:
    with pytest.raises(ValueError, match="not an image"):
        process_slip(session, user, data, now=NOW)

    assert saved_images(slips_dir) == []
    assert ocr.calls == 0


# --- possible duplicates (slips without QR) --------------------------------


def _add_text_tx(session: Session, user: User, text: str, at: datetime) -> Transaction:
    entry = parse(text)
    assert entry is not None
    return transactions.add_from_parsed(session, entry, user, raw_text=text, now=at)


SLIP_TIME = datetime(2026, 12, 4, 5, 30, tzinfo=UTC)  # "04 Dec 2026 12:30" in Bangkok


@pytest.mark.parametrize(
    ("offset", "found"),
    [
        (timedelta(0), True),
        (timedelta(seconds=119), True),
        (timedelta(seconds=-119), True),
        (timedelta(minutes=2), True),
        (timedelta(seconds=121), False),
        (timedelta(minutes=-5), False),
    ],
)
def test_find_possible_duplicate_window(
    session: Session, user: User, offset: timedelta, found: bool
) -> None:
    existing = _add_text_tx(session, user, "noodle 350", SLIP_TIME + offset)

    match = find_possible_duplicate(session, user, Decimal("350.00"), SLIP_TIME)

    assert (match.id if match else None) == (existing.id if found else None)


def test_find_possible_duplicate_needs_same_user_and_amount(
    session: Session, user: User, other_user: User
) -> None:
    _add_text_tx(session, other_user, "noodle 350", SLIP_TIME)
    _add_text_tx(session, user, "noodle 351", SLIP_TIME)

    assert find_possible_duplicate(session, user, Decimal(350), SLIP_TIME) is None


def test_find_possible_duplicate_accepts_local_time(session: Session, user: User) -> None:
    existing = _add_text_tx(session, user, "noodle 350", SLIP_TIME)

    match = find_possible_duplicate(
        session, user, Decimal(350), SLIP_TIME.astimezone(settings.tz)
    )

    assert match is not None and match.id == existing.id


def test_slip_without_qr_warns_about_possible_duplicate(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr
) -> None:
    existing = _add_text_tx(session, user, "noodle 350", SLIP_TIME + timedelta(minutes=1))
    ocr.lines = ENGLISH_LINES

    result = process_slip(session, user, plain_slip(), now=NOW)

    assert result.status == "saved"
    assert result.possible_duplicate.id == existing.id
    assert result.transaction.id != existing.id
    assert tx_count(session) == 2


def test_slip_with_qr_does_not_warn(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr
) -> None:
    _add_text_tx(session, user, "noodle 350", SLIP_TIME)
    ocr.lines = ENGLISH_LINES

    result = process_slip(session, user, qr_slip(), now=NOW)

    assert result.status == "saved"
    assert result.possible_duplicate is None


def test_same_qr_less_slip_sent_twice_warns(
    session: Session, user: User, slips_dir: Path, ocr: FakeOcr
) -> None:
    ocr.lines = ENGLISH_LINES
    first = process_slip(session, user, plain_slip(), now=NOW)

    second = process_slip(session, user, plain_slip(), now=NOW)

    assert second.status == "saved"
    assert second.possible_duplicate.id == first.transaction.id


# --- end to end with real QR decoding and OCR ------------------------------


def test_real_ocr_on_generated_slip(
    session: Session, user: User, slips_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ocr_enabled", True)
    image = slip_image(ENGLISH_LINES, qr_data=SLIP_PAYLOAD)

    result = process_slip(session, user, to_bytes(image), caption="lunch", now=NOW)

    assert result.status == "saved"
    tx = result.transaction
    assert tx.amount == Decimal("350.00")
    assert tx.slip_ref == SLIP_PAYLOAD
    assert as_utc(tx.occurred_at) == SLIP_TIME
    assert tx.category.name == "Food"
