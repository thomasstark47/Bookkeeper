"""Inline keyboards: Edit/Delete buttons, category picker."""
from collections.abc import Iterable

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.keyboards.callback_data import TxAction, TxCategory
from core.models import Category


def tx_actions(tx_id: int) -> InlineKeyboardMarkup:
    """Return the ✏️ Edit / 🗑 Delete row shown under a saved transaction."""
    builder = InlineKeyboardBuilder()
    builder.button(text="✏️ Edit", callback_data=TxAction(action="edit", tx_id=tx_id))
    builder.button(text="🗑 Delete", callback_data=TxAction(action="delete", tx_id=tx_id))
    builder.adjust(2)
    return builder.as_markup()


def category_picker(tx_id: int, categories: Iterable[Category]) -> InlineKeyboardMarkup:
    """Return the categories in 2 columns, with a ✖️ Cancel button on its own row."""
    builder = InlineKeyboardBuilder()
    for category in categories:
        builder.button(
            text=f"{category.emoji} {category.name}".strip(),
            callback_data=TxCategory(tx_id=tx_id, category_id=category.id),
        )
    builder.adjust(2)
    builder.row(
        InlineKeyboardButton(
            text="✖️ Cancel", callback_data=TxAction(action="cancel", tx_id=tx_id).pack()
        )
    )
    return builder.as_markup()
