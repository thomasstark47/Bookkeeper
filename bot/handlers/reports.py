"""/today and /undo commands."""
from aiogram import Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.orm import Session

from bot.services import transactions
from bot.services.reports import confirmation, day_summary, strikethrough_html
from bot.states.edit import clear_if_editing
from core.models import User

router = Router()

MAX_MESSAGE = 4096  # Telegram's limit for one message


@router.message(Command("today"))
async def today_cmd(message: Message, session: Session) -> None:
    """Show every user's entries for today's local date, grouped by category."""
    day = transactions.today()
    txs = transactions.list_by_date_range(session, None, day, day)
    text = day_summary(txs, f"📅 Today · {day.day} {day:%b %Y}")
    if len(text) > MAX_MESSAGE:
        text = text[: MAX_MESSAGE - 2] + "\n…"
    await message.answer(text)


@router.message(Command("undo"))
async def undo_cmd(message: Message, session: Session, user: User, state: FSMContext) -> None:
    """Delete the sender's most recent transaction and show what was removed."""
    tx = transactions.last_for_user(session, user)
    if tx is None:
        await message.answer("Nothing to undo.")
        return
    removed = confirmation(tx)
    tx_id = tx.id
    transactions.delete(session, tx)
    await clear_if_editing(state, tx_id)
    await message.answer(f"↩️ Removed:\n{strikethrough_html(removed)}", parse_mode="HTML")
