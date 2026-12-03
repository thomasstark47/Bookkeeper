"""Tests for bot.services.users.get_or_create_user."""
from collections.abc import Iterator

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bot.services.users import NAME_MAX_LENGTH, get_or_create_user
from core.db import Base, SessionLocal, engine
from core.models import User


@pytest.fixture
def session() -> Iterator[Session]:
    """Yield a session on fresh tables in the in-memory database."""
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        yield s
    Base.metadata.drop_all(engine)


def _user_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(User))


def test_creates_user_when_missing(session: Session) -> None:
    user = get_or_create_user(session, telegram_id=111, name="Aung")
    assert user.id is not None
    assert (user.telegram_id, user.name) == (111, "Aung")
    assert user.created_at is not None
    assert _user_count(session) == 1


def test_new_user_is_committed(session: Session) -> None:
    get_or_create_user(session, telegram_id=111, name="Aung")
    with SessionLocal() as other:
        assert other.scalar(select(User.name).where(User.telegram_id == 111)) == "Aung"


def test_returns_existing_user(session: Session) -> None:
    first = get_or_create_user(session, telegram_id=111, name="Aung")
    second = get_or_create_user(session, telegram_id=111, name="Aung")
    assert second.id == first.id
    assert _user_count(session) == 1


def test_updates_name_when_changed(session: Session) -> None:
    first = get_or_create_user(session, telegram_id=111, name="Aung")
    second = get_or_create_user(session, telegram_id=111, name="Aung Aung")
    assert second.id == first.id
    with SessionLocal() as other:
        assert other.scalar(select(User.name).where(User.telegram_id == 111)) == "Aung Aung"


@pytest.mark.parametrize("missing", [None, "", "   "])
def test_keeps_name_when_new_name_missing(session: Session, missing: str | None) -> None:
    get_or_create_user(session, telegram_id=111, name="Aung")
    user = get_or_create_user(session, telegram_id=111, name=missing)
    assert user.name == "Aung"


def test_creates_user_without_name(session: Session) -> None:
    user = get_or_create_user(session, telegram_id=111)
    assert user.name is None


def test_trims_and_truncates_name(session: Session) -> None:
    user = get_or_create_user(session, telegram_id=111, name="  " + "x" * 150 + "  ")
    assert user.name == "x" * NAME_MAX_LENGTH


def test_supports_large_telegram_ids(session: Session) -> None:
    big_id = 9_876_543_210
    user = get_or_create_user(session, telegram_id=big_id, name="Big")
    assert get_or_create_user(session, telegram_id=big_id).id == user.id


def test_separate_users_per_telegram_id(session: Session) -> None:
    a = get_or_create_user(session, telegram_id=111, name="A")
    b = get_or_create_user(session, telegram_id=222, name="B")
    assert a.id != b.id
    assert _user_count(session) == 2


def test_uses_existing_row_after_concurrent_insert(session: Session) -> None:
    """If another session inserts the same telegram_id first, return that row."""
    with SessionLocal() as other:
        other.add(User(telegram_id=111, name="First"))
        other.commit()
    # Hide the row from the first lookup so the insert path runs and hits the unique key.
    real_scalar = session.scalar
    calls = {"n": 0}

    def scalar_once_none(*args, **kwargs):
        calls["n"] += 1
        return None if calls["n"] == 1 else real_scalar(*args, **kwargs)

    session.scalar = scalar_once_none  # type: ignore[method-assign]
    user = get_or_create_user(session, telegram_id=111, name="First")
    assert user.name == "First"
    assert _user_count(session) == 1
