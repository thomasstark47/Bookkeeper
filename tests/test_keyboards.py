"""Tests for the callback data classes and inline keyboards (no Telegram calls)."""
from bot.keyboards.callback_data import TxAction, TxCategory
from bot.keyboards.inline import category_picker, tx_actions
from core.models import Category


def _cat(id_: int, name: str, emoji: str) -> Category:
    return Category(id=id_, name=name, emoji=emoji, type="expense")


def test_callback_data_round_trip() -> None:
    packed = TxAction(action="edit", tx_id=42).pack()
    assert TxAction.unpack(packed) == TxAction(action="edit", tx_id=42)
    packed = TxCategory(tx_id=42, category_id=7).pack()
    assert TxCategory.unpack(packed) == TxCategory(tx_id=42, category_id=7)
    assert len(packed.encode()) <= 64  # Telegram's callback_data limit


def test_tx_actions() -> None:
    rows = tx_actions(5).inline_keyboard
    assert [[b.text for b in row] for row in rows] == [["✏️ Edit", "🗑 Delete"]]
    assert rows[0][0].callback_data == TxAction(action="edit", tx_id=5).pack()
    assert rows[0][1].callback_data == TxAction(action="delete", tx_id=5).pack()


def test_category_picker_two_columns_and_cancel() -> None:
    cats = [_cat(1, "Food", "🍜"), _cat(2, "Transport", "🚗"), _cat(3, "Bills", "🧾")]
    rows = category_picker(9, cats).inline_keyboard
    assert [[b.text for b in row] for row in rows] == [
        ["🍜 Food", "🚗 Transport"],
        ["🧾 Bills"],
        ["✖️ Cancel"],
    ]
    assert rows[0][1].callback_data == TxCategory(tx_id=9, category_id=2).pack()
    assert rows[2][0].callback_data == TxAction(action="cancel", tx_id=9).pack()


def test_category_picker_without_emoji() -> None:
    rows = category_picker(1, [_cat(1, "Plain", "")]).inline_keyboard
    assert rows[0][0].text == "Plain"
