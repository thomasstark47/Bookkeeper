"""Service: transactions — create, change, and look up spending entries (no aiogram code here)."""
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from bot.services.categorizer import match_category
from bot.services.parser import ParsedEntry
from core.config import settings
from core.models import Category, Transaction, User

DESCRIPTION_MAX = 200
NOTE_MAX = 200
RECEIVER_MAX = 200
SOURCES = ("text", "voice", "slip")
PAYMENT_METHODS = ("cash", "bank")


def today() -> date:
    """Return today's date in the configured local timezone."""
    return datetime.now(settings.tz).date()


def active_categories(session: Session, type: str | None = None) -> list[Category]:
    """Return active categories, optionally only one type, by sort_order then name."""
    query = select(Category).where(Category.is_active.is_(True))
    if type is not None:
        query = query.where(Category.type == type)
    return list(session.scalars(query.order_by(Category.sort_order, Category.name)))


def get_category(session: Session, category_id: int) -> Category | None:
    """Return the active category with ``category_id``, or None."""
    return session.scalar(
        select(Category).where(Category.id == category_id, Category.is_active.is_(True))
    )


def _entry_type(entry: ParsedEntry) -> str:
    return "income" if entry.is_income else "expense"


def _categorize(session: Session, entry: ParsedEntry, raw_text: str) -> Category | None:
    tx_type = _entry_type(entry)
    return match_category(entry.item or raw_text, active_categories(session, tx_type), tx_type)


def _description(entry: ParsedEntry, category: Category | None) -> str:
    text = entry.item.strip() or (category.name if category else "")
    return text[:DESCRIPTION_MAX]


def add_from_parsed(
    session: Session,
    entry: ParsedEntry,
    user: User,
    raw_text: str,
    source: str = "text",
    payment_method: str = "cash",
    now: datetime | None = None,
) -> Transaction:
    """Save a parsed entry for ``user`` and return it.

    The category is chosen from the item by keyword. ``occurred_at`` is ``now``
    (default: the current UTC time) and ``date`` is its local date in
    settings.timezone. The new transaction is committed.
    """
    if source not in SOURCES:
        raise ValueError(f"unknown source: {source!r}")
    if payment_method not in PAYMENT_METHODS:
        raise ValueError(f"unknown payment method: {payment_method!r}")

    occurred_at = now or datetime.now(UTC)
    category = _categorize(session, entry, raw_text)
    tx = Transaction(
        user_id=user.id,
        category=category,
        type=_entry_type(entry),
        amount=entry.amount,
        description=_description(entry, category),
        note=entry.note[:NOTE_MAX],
        occurred_at=occurred_at,
        date=occurred_at.astimezone(settings.tz).date(),
        payment_method=payment_method,
        source=source,
        raw_text=raw_text,
    )
    session.add(tx)
    session.commit()
    return tx


def add_from_slip(
    session: Session,
    user: User,
    *,
    amount: Decimal,
    description: str,
    note: str,
    category_text: str,
    occurred_at: datetime,
    receiver: str | None,
    slip_ref: str | None,
    image_path: str | None,
    raw_text: str,
) -> Transaction:
    """Save a bank slip expense for ``user`` and return it.

    The expense category is chosen from ``category_text`` by keyword.
    ``occurred_at`` must be timezone-aware; it is stored in UTC and ``date`` is
    its local date in settings.timezone. The new transaction is committed. If
    ``slip_ref`` is already used, the commit raises IntegrityError and the
    caller must roll the session back.
    """
    category = match_category(category_text, active_categories(session, "expense"), "expense")
    occurred_utc = occurred_at.astimezone(UTC)
    tx = Transaction(
        user_id=user.id,
        category=category,
        type="expense",
        amount=amount,
        description=description[:DESCRIPTION_MAX],
        note=note[:NOTE_MAX],
        occurred_at=occurred_utc,
        date=occurred_utc.astimezone(settings.tz).date(),
        payment_method="bank",
        source="slip",
        raw_text=raw_text,
        receiver=receiver[:RECEIVER_MAX] if receiver else None,
        slip_ref=slip_ref,
        image_path=image_path,
    )
    session.add(tx)
    session.commit()
    return tx


def get_by_slip_ref(session: Session, slip_ref: str) -> Transaction | None:
    """Return the transaction saved from the slip with ``slip_ref`` (any user), or None."""
    return session.scalar(select(Transaction).where(Transaction.slip_ref == slip_ref))


def get(session: Session, tx_id: int, user: User) -> Transaction | None:
    """Return the transaction with ``tx_id`` if it belongs to ``user``, else None."""
    return session.scalar(
        select(Transaction).where(Transaction.id == tx_id, Transaction.user_id == user.id)
    )


def update_from_parsed(
    session: Session, tx: Transaction, entry: ParsedEntry, raw_text: str | None = None
) -> Transaction:
    """Replace the item, amount, note, and type of ``tx`` from a new parse.

    The category is chosen again from the new item; the date is kept. Committed.
    """
    raw = raw_text if raw_text is not None else tx.raw_text
    category = _categorize(session, entry, raw)
    tx.type = _entry_type(entry)
    tx.amount = entry.amount
    tx.category = category
    tx.description = _description(entry, category)
    tx.note = entry.note[:NOTE_MAX]
    tx.raw_text = raw
    session.commit()
    return tx


def set_category(session: Session, tx: Transaction, category: Category) -> Transaction:
    """Move ``tx`` to ``category``; its type follows the category's type. Committed."""
    tx.category = category
    tx.type = category.type
    session.commit()
    return tx


def delete(session: Session, tx: Transaction) -> None:
    """Delete ``tx``. Committed."""
    session.delete(tx)
    session.commit()


def last_for_user(session: Session, user: User) -> Transaction | None:
    """Return the most recently created transaction of ``user``, or None."""
    return session.scalar(
        select(Transaction)
        .where(Transaction.user_id == user.id)
        .order_by(Transaction.created_at.desc(), Transaction.id.desc())
        .limit(1)
    )


def list_by_date_range(
    session: Session, user: User | None, start: date, end: date
) -> list[Transaction]:
    """Return transactions with a local date from ``start`` to ``end``, inclusive.

    Only ``user``'s transactions, or every user's when ``user`` is None.
    """
    query = select(Transaction).where(Transaction.date >= start, Transaction.date <= end)
    if user is not None:
        query = query.where(Transaction.user_id == user.id)
    return list(
        session.scalars(query.order_by(Transaction.date, Transaction.occurred_at, Transaction.id))
    )
