"""FSM state for a slip whose amount could not be read."""
from aiogram.fsm.state import State, StatesGroup


class SlipAmount(StatesGroup):
    """Waiting for the user to type a slip's amount.

    The FSM data holds ``image_path``, ``slip_ref``, ``caption``, ``receiver``,
    ``occurred_at`` (ISO 8601 or None) and ``raw_text``, all JSON-safe.
    """

    waiting = State()
