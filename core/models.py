"""Database tables: User, Category, and Transaction (database-neutral SQLAlchemy 2 models)."""
from __future__ import annotations

from datetime import UTC, datetime
from datetime import date as date_type
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.db import Base


def utcnow() -> datetime:
    """Return the current time as a timezone-aware UTC datetime."""
    return datetime.now(UTC)


class User(Base):
    """A Telegram user allowed to record spending."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )

    transactions: Mapped[list[Transaction]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} telegram_id={self.telegram_id} name={self.name!r}>"


class Category(Base):
    """An expense or income category with English matching keywords."""

    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint("type IN ('expense', 'income')", name="ck_categories_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    emoji: Mapped[str] = mapped_column(String(8), nullable=False, default="")
    type: Mapped[str] = mapped_column(String(10), nullable=False)
    keywords: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    transactions: Mapped[list[Transaction]] = relationship(back_populates="category")

    @property
    def keyword_list(self) -> list[str]:
        """Return the comma-separated keywords as lowercase, stripped, non-empty strings."""
        return [k.strip().lower() for k in (self.keywords or "").split(",") if k.strip()]

    def __repr__(self) -> str:
        return f"<Category id={self.id} name={self.name!r} type={self.type!r}>"


class Transaction(Base):
    """A single spending or income entry recorded by a user."""

    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("type IN ('expense', 'income')", name="ck_transactions_type"),
        CheckConstraint("amount > 0", name="ck_transactions_amount_positive"),
        CheckConstraint(
            "payment_method IN ('cash', 'bank')", name="ck_transactions_payment_method"
        ),
        CheckConstraint("source IN ('text', 'voice', 'slip')", name="ck_transactions_source"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    type: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2, asdecimal=True), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    # Who was paid, as read from a bank slip.
    receiver: Mapped[str | None] = mapped_column(String(200), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Local spending date in settings.timezone; reports group by this.
    date: Mapped[date_type] = mapped_column(Date, nullable=False, index=True)
    payment_method: Mapped[str] = mapped_column(String(10), nullable=False, default="cash")
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="text")
    raw_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    slip_ref: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    image_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    user: Mapped[User] = relationship(back_populates="transactions")
    category: Mapped[Category | None] = relationship(
        back_populates="transactions", lazy="joined"
    )

    def __repr__(self) -> str:
        return (
            f"<Transaction id={self.id} type={self.type!r} amount={self.amount} "
            f"description={self.description!r} date={self.date}>"
        )
