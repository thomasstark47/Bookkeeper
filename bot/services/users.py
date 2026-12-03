"""Service: users — get or create the User row for a Telegram account (no aiogram code here)."""
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.models import User

NAME_MAX_LENGTH = 100


def get_or_create_user(session: Session, telegram_id: int, name: str | None = None) -> User:
    """Return the User for ``telegram_id``, creating it or updating its name as needed.

    The name is trimmed to fit the column and only overwritten when a non-empty
    new value differs from the stored one. Changes are committed.
    """
    name = (name or "").strip()[:NAME_MAX_LENGTH] or None

    user = session.scalar(select(User).where(User.telegram_id == telegram_id))
    if user is None:
        user = User(telegram_id=telegram_id, name=name)
        session.add(user)
        try:
            session.commit()
        except IntegrityError:
            # Another update created the same user first; use that row.
            session.rollback()
            user = session.scalars(select(User).where(User.telegram_id == telegram_id)).one()
        else:
            return user

    if name is not None and user.name != name:
        user.name = name
        session.commit()
    return user
