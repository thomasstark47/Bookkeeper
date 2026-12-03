"""Typed CallbackData classes for button presses."""
from aiogram.filters.callback_data import CallbackData


class TxAction(CallbackData, prefix="tx"):
    """A button acting on one transaction: "edit", "delete", or "cancel"."""

    action: str
    tx_id: int


class TxCategory(CallbackData, prefix="txc"):
    """A category picked for a transaction from the category picker."""

    tx_id: int
    category_id: int
