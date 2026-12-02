"""Tests for init_db(), default category seeding, and related settings helpers."""
from collections.abc import Iterator
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from core.config import settings
from core.db import Base, SessionLocal, engine, sqlite_file_path
from core.models import Category
from core.seed import DEFAULT_CATEGORIES, init_db


@pytest.fixture(autouse=True)
def clean_db() -> Iterator[None]:
    """Start and end every test with no tables in the in-memory database."""
    Base.metadata.drop_all(engine)
    yield
    Base.metadata.drop_all(engine)


def _categories() -> list[Category]:
    with SessionLocal() as session:
        return list(session.scalars(select(Category).order_by(Category.sort_order)))


def test_uses_in_memory_sqlite() -> None:
    assert engine.url.get_backend_name() == "sqlite"
    assert engine.url.database == ":memory:"


def test_init_db_seeds_default_categories() -> None:
    init_db()
    cats = _categories()
    assert [(c.name, c.emoji, c.type) for c in cats] == [
        ("Food", "🍜", "expense"),
        ("Transport", "🚗", "expense"),
        ("Shopping", "🛍", "expense"),
        ("Bills", "🧾", "expense"),
        ("Health", "💊", "expense"),
        ("Entertainment", "🎬", "expense"),
        ("Other", "📦", "expense"),
        ("Income", "💰", "income"),
    ]
    assert [c.sort_order for c in cats] == list(range(1, len(DEFAULT_CATEGORIES) + 1))
    assert all(c.is_active for c in cats)


def test_every_category_has_burmese_and_english_keywords() -> None:
    init_db()
    for cat in _categories():
        words = cat.keyword_list
        assert any(w.isascii() for w in words), cat.name
        assert any(any("\u0e00" <= ch <= "\u0e7f" for ch in w) for w in words), cat.name


def test_init_db_is_idempotent() -> None:
    init_db()
    init_db()
    with SessionLocal() as session:
        count = session.scalar(select(func.count()).select_from(Category))
    assert count == len(DEFAULT_CATEGORIES)


def test_init_db_does_not_seed_when_categories_exist() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        session.add(Category(name="Custom", type="expense"))
        session.commit()
    init_db()
    assert [c.name for c in _categories()] == ["Custom"]


def test_settings_tz_is_zoneinfo() -> None:
    assert settings.tz == ZoneInfo("Asia/Bangkok")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("sqlite:///:memory:", None),
        ("sqlite://", None),
        ("sqlite:///file:mem?mode=memory&uri=true", None),
        ("postgresql+psycopg://u:p@localhost:5432/finance", None),
        ("sqlite:///data/finance.db", "data/finance.db"),
    ],
)
def test_sqlite_file_path(url: str, expected: str | None) -> None:
    result = sqlite_file_path(url)
    assert (str(result) if result else None) == expected
