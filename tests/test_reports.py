"""Tests for bot.services.reports, using the in-memory SQLite database."""
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from bot.services import transactions
from bot.services.parser import parse
from bot.services.reports import brief, confirmation, day_summary, money
from bot.services.users import get_or_create_user
from core.db import Base, SessionLocal, engine
from core.models import Transaction, User
from core.seed import init_db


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


def _add(session: Session, user: User, text: str, **kwargs) -> Transaction:
    entry = parse(text)
    assert entry is not None
    return transactions.add_from_parsed(session, entry, user, raw_text=text, **kwargs)


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (Decimal(50), "50"),
        (Decimal("50.00"), "50"),
        (Decimal("45.5"), "45.50"),
        (Decimal("45.50"), "45.50"),
        (Decimal(1200), "1,200"),
        (Decimal("1200.75"), "1,200.75"),
        (Decimal(30000), "30,000"),
        (Decimal(1234567), "1,234,567"),
        (Decimal("0.5"), "0.50"),
    ],
)
def test_money(amount: Decimal, expected: str) -> None:
    assert money(amount) == expected


def test_confirmation(session: Session, user: User) -> None:
    tx = _add(session, user, "noodle 50")
    assert confirmation(tx) == "✅ Noodle — 50 THB · 🍜 Food · Cash"


def _slip(session: Session, user: User, description: str, receiver: str | None) -> Transaction:
    return transactions.add_from_slip(
        session,
        user,
        amount=Decimal("350.00"),
        description=description,
        note="",
        category_text=description,
        occurred_at=datetime(2026, 12, 4, 5, 30, tzinfo=UTC),
        receiver=receiver,
        slip_ref=None,
        image_path=None,
        raw_text="",
    )


def test_confirmation_shows_bank_and_receiver(session: Session, user: User) -> None:
    tx = _slip(session, user, "lunch", "NOODLE SHOP")
    assert confirmation(tx) == "✅ Lunch — 350 THB · 🍜 Food · Bank → NOODLE SHOP"


@pytest.mark.parametrize("receiver", [None, "", "noodle shop"])
def test_confirmation_without_extra_receiver(
    session: Session, user: User, receiver: str | None
) -> None:
    tx = _slip(session, user, "NOODLE SHOP", receiver)
    assert confirmation(tx) == "✅ NOODLE SHOP — 350 THB · 🍜 Food · Bank"


def test_brief(session: Session, user: User) -> None:
    assert brief(_slip(session, user, "lunch", None)) == "Lunch — 350 THB on 4 Dec"


def test_confirmation_with_note_on_second_line(session: Session, user: User) -> None:
    tx = _add(session, user, "grab 120 to office", payment_method="bank")
    assert confirmation(tx) == "✅ Grab — 120 THB · 🚗 Transport · Bank\n📝 to office"


def test_confirmation_keeps_rest_of_description(session: Session, user: User) -> None:
    tx = _add(session, user, "7-eleven 85")
    assert confirmation(tx).startswith("✅ 7-eleven — 85 THB")
    tx = _add(session, user, "coffee 45.50")
    assert confirmation(tx) == "✅ Coffee — 45.50 THB · 🍜 Food · Cash"


def test_confirmation_income(session: Session, user: User) -> None:
    tx = _add(session, user, "+30000 salary", payment_method="bank")
    assert confirmation(tx) == "✅ Salary — 30,000 THB · 💰 Income · Bank"


def test_confirmation_without_category(session: Session, user: User) -> None:
    tx = _add(session, user, "noodle 50")
    tx.category = None
    assert confirmation(tx) == "✅ Noodle — 50 THB · ❓ No category · Cash"


def test_day_summary_groups_and_totals(session: Session, user: User) -> None:
    txs = [
        _add(session, user, "noodle 50"),
        _add(session, user, "coffee 60"),
        _add(session, user, "grab 120 to office"),
        _add(session, user, "+30000 salary"),
        _add(session, user, "rent 1,200"),
    ]
    expected = [
        "📅 Today",
        "",
        "🧾 Bills — 1,200 THB",
        "  • Rent — 1,200",
        "🚗 Transport — 120 THB",
        "  • Grab — 120 (to office)",
        "🍜 Food — 110 THB",
        "  • Noodle — 50",
        "  • Coffee — 60",
        "💰 Income — 30,000 THB",
        "  • Salary — 30,000",
        "",
        "💸 Spent: 1,430 THB",
        "💰 Income: 30,000 THB",
    ]
    assert day_summary(txs, "📅 Today").splitlines() == expected


def test_day_summary_from_database_query(session: Session, user: User) -> None:
    _add(session, user, "noodle 50")
    _add(session, user, "coffee 45.50")
    today = transactions.today()
    with SessionLocal() as other:
        txs = transactions.list_by_date_range(other, user, today, today)
    text = day_summary(txs, "Today")
    assert "🍜 Food — 95.50 THB" in text
    assert text.endswith("💸 Spent: 95.50 THB\n💰 Income: 0 THB")


def test_day_summary_empty() -> None:
    assert day_summary([], "📅 Today") == "📅 Today\n\nNo transactions."
