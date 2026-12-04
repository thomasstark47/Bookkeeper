"""Tests for bot.services.slip_reader.extract_slip_fields, using hand-written OCR lines (no images)."""
from datetime import datetime
from decimal import Decimal

import pytest

from bot.services.slip_reader import SlipFields, extract_slip_fields
from core.config import settings


def local(*args: int) -> datetime:
    """Return a datetime in the configured timezone."""
    return datetime(*args, tzinfo=settings.tz)


THAI_SLIP = [
    "โอนเงินสำเร็จ",
    "4 ธ.ค. 69 12:30 น.",
    "นาย สมชาย ใจดี",
    "ธ.กสิกรไทย",
    "xxx-x-x1234-x",
    "ไปยัง",
    "ร้านก๋วยเตี๋ยว ป้าแดง",
    "ธ.ไทยพาณิชย์",
    "xxx-x-x5678-x",
    "เลขที่รายการ:",
    "016338123456ABC1234",
    "จำนวน:",
    "1,250.00 บาท",
    "ค่าธรรมเนียม:",
    "0.00 บาท",
]

ENGLISH_SLIP = [
    "Transfer successful",
    "04 Dec 2026, 18:45:10",
    "From",
    "MR SOMCHAI J.",
    "Kasikorn Bank",
    "xxx-x-x1234-x",
    "To",
    "NOODLE SHOP",
    "SCB",
    "xxx-x-x5678-x",
    "Transaction ID",
    "2026120418451234",
    "Amount",
    "350.00 THB",
]

# RapidOCR output for a Krungsri slip (names and numbers changed): spaces dropped,
# the date glued to the time, and no "To" label.
KRUNGSRI_SLIP = [
    "Fund TransferSuccessful",
    "krungsri",
    "03Dec202617:40:41",
    "MUFG",
    "SOMCHAIJAIDEE",
    "XXX-1-12345-X",
    "品",
    "NOODLESHOP",
    "XXX-XXX-6789",
    "Amount",
    "20.00THB",
    "Fee",
    "0.00THB",
    "Ref No.",
    "KSA00000001234567890",
    "ScanFor",
    "Verification",
]

NO_AMOUNT_SLIP = [
    "Transfer successful",
    "04/12/2569 08:00",
    "To",
    "Somchai",
    "Ref 2026120408001234",
]


def test_thai_slip() -> None:
    fields = extract_slip_fields(THAI_SLIP)

    assert fields.amount == Decimal("1250.00")
    assert fields.occurred_at == local(2026, 12, 4, 12, 30)
    assert fields.receiver == "ร้านก๋วยเตี๋ยว ป้าแดง"
    assert fields.raw_text == "\n".join(THAI_SLIP)


def test_english_slip() -> None:
    assert extract_slip_fields(ENGLISH_SLIP) == SlipFields(
        amount=Decimal("350.00"),
        occurred_at=local(2026, 12, 4, 18, 45, 10),
        receiver="NOODLE SHOP",
        raw_text="\n".join(ENGLISH_SLIP),
    )


def test_krungsri_slip_with_glued_ocr_text() -> None:
    fields = extract_slip_fields(KRUNGSRI_SLIP)

    assert fields.amount == Decimal("20.00")
    assert fields.occurred_at == local(2026, 12, 3, 17, 40, 41)
    assert fields.receiver is None


@pytest.mark.parametrize(
    "lines",
    [
        ["Payment complete", "Fee 0.00 THB", "Amount 99.50 THB", "Dec 4, 2026 09:05"],
        ["Payment complete", "Amount", "99.50", "Fee", "0.00"],
        ["Payment complete", "0.00 THB", "99.50 THB"],
        ["Payment complete", "Fee", "0.00", "Amount", "99.50"],
    ],
)
def test_zero_fee_is_not_the_amount(lines: list[str]) -> None:
    assert extract_slip_fields(lines).amount == Decimal("99.50")


def test_slip_with_no_amount() -> None:
    fields = extract_slip_fields(NO_AMOUNT_SLIP)

    assert fields.amount is None
    assert fields.occurred_at == local(2026, 12, 4, 8, 0)
    assert fields.receiver == "Somchai"


def test_burmese_digits_are_converted() -> None:
    fields = extract_slip_fields(
        ["ငွေလွှဲပြီးပါပြီ", "ငွေပမာဏ", "-၅၀,၀၀၀.၀၀ ကျပ်", "၀၄/၁၂/၂၀၂၆ ၁၄:၃၀:၀၀"]
    )

    assert fields.amount == Decimal("50000.00")
    assert fields.occurred_at == local(2026, 12, 4, 14, 30)
    assert "50,000.00" in fields.raw_text


def test_without_labels_the_largest_money_number_wins() -> None:
    lines = ["Payment", "Coffee 45.00", "Cake 1,120.00", "Ref 1234567", "Points 2,000x"]
    assert extract_slip_fields(lines).amount == Decimal("1120.00")


def test_without_two_decimal_numbers_the_largest_comma_number_wins() -> None:
    assert extract_slip_fields(["Paid", "1,500 Ks", "Bonus 12,000"]).amount == Decimal(12000)


def test_labelled_amount_beats_a_larger_number() -> None:
    lines = ["Balance 10,000.00", "Amount 50.00 THB"]
    assert extract_slip_fields(lines).amount == Decimal("50.00")


def test_reference_and_account_numbers_are_not_amounts() -> None:
    lines = ["Ref 2026120412300000123", "xxx-x-x1234-x", "04/12/2026", "12:30"]
    assert extract_slip_fields(lines).amount is None


@pytest.mark.parametrize(
    ("line", "expected"),
    [
        ("04/12/2569 12:30", local(2026, 12, 4, 12, 30)),
        ("04/12/2026 12:30", local(2026, 12, 4, 12, 30)),
        ("04-12-26 12:30", local(2026, 12, 4, 12, 30)),
        ("04/12/69 12:30", local(2026, 12, 4, 12, 30)),
        ("4 ธ.ค. 2569 - 12:30", local(2026, 12, 4, 12, 30)),
        ("4 ธค 69 12:30", local(2026, 12, 4, 12, 30)),
        ("15 มี.ค. 69 07:05", local(2026, 3, 15, 7, 5)),
        ("4 December 2026 at 12:30 PM", local(2026, 12, 4, 12, 30)),
        ("04Dec2026 12:30:59", local(2026, 12, 4, 12, 30, 59)),
        ("Dec 4, 2026 12:30", local(2026, 12, 4, 12, 30)),
        ("12:30 04/12/2026", local(2026, 12, 4, 12, 30)),
        # OCR often drops the space between the date and the time.
        ("03Dec202617:40:41", local(2026, 12, 3, 17, 40, 41)),
        ("04/12/202612:30", local(2026, 12, 4, 12, 30)),
        ("04/12/256912:30", local(2026, 12, 4, 12, 30)),
        ("Dec 4, 202612:30", local(2026, 12, 4, 12, 30)),
        ("4 ธ.ค. 256912:30 น.", local(2026, 12, 4, 12, 30)),
    ],
)
def test_date_formats(line: str, expected: datetime) -> None:
    assert extract_slip_fields(["Slip", line]).occurred_at == expected


def test_time_on_the_next_line() -> None:
    lines = ["Date", "04/12/2026", "13:15:00"]
    assert extract_slip_fields(lines).occurred_at == local(2026, 12, 4, 13, 15)


def test_date_without_time_is_midnight() -> None:
    assert extract_slip_fields(["04/12/2026"]).occurred_at == local(2026, 12, 4)


def test_impossible_date_is_none() -> None:
    assert extract_slip_fields(["31/02/2026 10:00"]).occurred_at is None


@pytest.mark.parametrize("line", ["Dec202617:40:41", "Dec 20 2617", "04/12/3026"])
def test_implausible_year_is_not_a_date(line: str) -> None:
    assert extract_slip_fields([line]).occurred_at is None


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        (["To: NOODLE SHOP"], "NOODLE SHOP"),
        (["ถึง", "นาย ใจดี"], "นาย ใจดี"),
        (["ไปยัง:", "", "ร้านกาแฟ"], "ร้านกาแฟ"),
        (["Total 50.00", "Today", "To"], None),
        (["From", "Somchai"], None),
    ],
)
def test_receiver(lines: list[str], expected: str | None) -> None:
    assert extract_slip_fields(lines).receiver == expected


def test_no_lines() -> None:
    assert extract_slip_fields([]) == SlipFields(None, None, None, "")
