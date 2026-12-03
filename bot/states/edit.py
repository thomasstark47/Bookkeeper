"""FSM states for editing a saved transaction."""
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup


class EditTx(StatesGroup):
    """Waiting for a corrected entry; the FSM data holds ``tx_id`` and ``message_id``."""

    waiting_text = State()


async def clear_if_editing(state: FSMContext, tx_id: int) -> None:
    """Leave the edit state if it is editing transaction ``tx_id``."""
    if await state.get_state() != EditTx.waiting_text:
        return
    if (await state.get_data()).get("tx_id") == tx_id:
        await state.clear()
