"""Tests for bot.services.transactions, using the in-memory SQLite database."""
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from bot.services import transactions
from bot.services.parser import parse
from bot.services.users import get_or_create_user
from core.config import settings
from core.db import Base, SessionLocal, engine
from core.models import Category, Transaction, User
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


@pytest.fixture
def other_user(session: Session) -> User:
    return get_or_create_user(session, telegram_id=222, name="Other")


def _add(session: Session, user: User, text: str, **kwargs) -> Transaction:
    entry = parse(text)
    assert entry is not None
    return transactions.add_from_parsed(session, entry, user, raw_text=text, **kwargs)


def _category(session: Session, name: str) -> Category:
    return session.scalars(select(Category).where(Category.name == name)).one()


def test_today_uses_configured_timezone() -> None:
    assert transactions.today() == datetime.now(settings.tz).date()


def test_active_categories_ordered_and_filtered(session: Session) -> None:
    _category(session, "Shopping").is_active = False
    session.commit()

    names = [c.name for c in transactions.active_categories(session)]
    assert names == ["Food", "Transport", "Bills", "Health", "Entertainment", "Other", "Income"]
    assert [c.name for c in transactions.active_categories(session, "income")] == ["Income"]
    assert "Income" not in [c.name for c in transactions.active_categories(session, "expense")]


def test_add_from_parsed_saves_all_fields(session: Session, user: User) -> None:
    tx = _add(session, user, "grab 120 to office")

    saved = session.get(Transaction, tx.id)
    assert saved is not None
    assert saved.user_id == user.id
    assert saved.category is not None and saved.category.name == "Transport"
    assert saved.type == "expense"
    assert saved.amount == Decimal("120.00")
    assert isinstance(saved.amount, Decimal)
    assert saved.description == "grab"
    assert saved.note == "to office"
    assert saved.raw_text == "grab 120 to office"
    assert saved.source == "text"
    assert saved.payment_method == "cash"
    assert saved.date == transactions.today()
    assert saved.occurred_at is not None
    assert saved.created_at is not None


def test_add_from_parsed_is_committed(session: Session, user: User) -> None:
    tx = _add(session, user, "noodle 50")
    with SessionLocal() as other:
        assert other.get(Transaction, tx.id) is not None


def test_add_from_parsed_uses_local_date(session: Session, user: User) -> None:
    # 18:30 UTC on 2 Dec is 01:30 on 3 Dec in Bangkok (UTC+7).
    now = datetime(2026, 12, 2, 18, 30, tzinfo=UTC)
    tx = _add(session, user, "noodle 50", now=now)
    assert tx.occurred_at == now
    assert tx.date == date(2026, 12, 3)


def test_add_from_parsed_multi_word_item(session: Session, user: User) -> None:
    tx = _add(session, user, "chicken rice 50 baht")
    assert tx.category is not None and tx.category.name == "Food"
    assert tx.description == "chicken rice"
    assert tx.amount == Decimal(50)


def test_add_from_parsed_income(session: Session, user: User) -> None:
    tx = _add(session, user, "+30000 salary", payment_method="bank")
    assert tx.type == "income"
    assert tx.category is not None and tx.category.name == "Income"
    assert tx.payment_method == "bank"


def test_add_from_parsed_unknown_item_goes_to_other(session: Session, user: User) -> None:
    tx = _add(session, user, "zzz 10")
    assert tx.category is not None and tx.category.name == "Other"


def test_add_from_parsed_source_and_validation(session: Session, user: User) -> None:
    assert _add(session, user, "noodle 50", source="voice").source == "voice"
    with pytest.raises(ValueError, match="source"):
        _add(session, user, "noodle 50", source="fax")
    with pytest.raises(ValueError, match="payment method"):
        _add(session, user, "noodle 50", payment_method="card")


def test_get_is_scoped_to_user(session: Session, user: User, other_user: User) -> None:
    tx = _add(session, user, "noodle 50")
    assert transactions.get(session, tx.id, user) is tx
    assert transactions.get(session, tx.id, other_user) is None
    assert transactions.get(session, 9999, user) is None


def test_update_from_parsed_recategorizes_and_keeps_date(session: Session, user: User) -> None:
    now = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    tx = _add(session, user, "noodle 50", now=now)

    entry = parse("taxi 80 airport")
    assert entry is not None
    transactions.update_from_parsed(session, tx, entry, raw_text="taxi 80 airport")

    with SessionLocal() as other:
        saved = other.get(Transaction, tx.id)
        assert saved is not None
        assert saved.description == "taxi"
        assert saved.amount == Decimal(80)
        assert saved.note == "airport"
        assert saved.raw_text == "taxi 80 airport"
        assert saved.category is not None and saved.category.name == "Transport"
        assert saved.date == date(2026, 12, 1)


def test_update_from_parsed_can_switch_to_income(session: Session, user: User) -> None:
    tx = _add(session, user, "noodle 50")
    entry = parse("+500 bonus")
    assert entry is not None
    transactions.update_from_parsed(session, tx, entry)
    assert tx.type == "income"
    assert tx.category is not None and tx.category.name == "Income"
    assert tx.raw_text == "noodle 50"  # kept when no new raw text is given


def test_set_category_changes_category_and_type(session: Session, user: User) -> None:
    tx = _add(session, user, "noodle 50")
    transactions.set_category(session, tx, _category(session, "Health"))
    assert tx.category is not None and tx.category.name == "Health"
    assert tx.type == "expense"

    transactions.set_category(session, tx, _category(session, "Income"))
    assert tx.type == "income"


def test_delete(session: Session, user: User) -> None:
    tx = _add(session, user, "noodle 50")
    tx_id = tx.id
    transactions.delete(session, tx)
    with SessionLocal() as other:
        assert other.get(Transaction, tx_id) is None


def test_last_for_user(session: Session, user: User, other_user: User) -> None:
    assert transactions.last_for_user(session, user) is None
    _add(session, user, "noodle 50")
    second = _add(session, user, "coffee 45")
    _add(session, other_user, "taxi 100")
    assert transactions.last_for_user(session, user) is second


def test_list_by_date_range_inclusive_and_scoped(
    session: Session, user: User, other_user: User
) -> None:
    base = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)  # 10:00 local
    for day in range(4):  # 1–4 Dec
        _add(session, user, f"noodle {50 + day}", now=base + timedelta(days=day))
    _add(session, other_user, "taxi 100", now=base + timedelta(days=1))

    result = transactions.list_by_date_range(session, user, date(2026, 12, 2), date(2026, 12, 3))
    assert [t.amount for t in result] == [Decimal(51), Decimal(52)]
    assert all(t.user_id == user.id for t in result)
    assert transactions.list_by_date_range(session, user, date(2026, 12, 5), date(2026, 12, 9)) == []


def test_list_by_date_range_all_users(session: Session, user: User, other_user: User) -> None:
    now = datetime(2026, 12, 1, 3, 0, tzinfo=UTC)
    _add(session, user, "noodle 50", now=now)
    _add(session, other_user, "taxi 100", now=now)
    result = transactions.list_by_date_range(session, None, date(2026, 12, 1), date(2026, 12, 1))
    assert sorted(t.amount for t in result) == [Decimal(50), Decimal(100)]


def test_get_category_only_active(session: Session) -> None:
    food = _category(session, "Food")
    assert transactions.get_category(session, food.id) is food
    food.is_active = False
    session.commit()
    assert transactions.get_category(session, food.id) is None
    assert transactions.get_category(session, 9999) is None
