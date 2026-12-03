"""Catch-all handler: plain text like "noodle 50" becomes a transaction. Must be the last router."""
from aiogram import F, Router
from aiogram.types import Message
from sqlalchemy.orm import Session

from bot.keyboards.inline import tx_actions
from bot.services import transactions
from bot.services.parser import parse
from bot.services.reports import NO_AMOUNT, confirmation
from core.models import User

router = Router()


@router.message(F.text, ~F.text.startswith("/"))
async def text_entry(message: Message, session: Session, user: User) -> None:
    """Parse the text, save it, and reply with the confirmation and Edit/Delete buttons."""
    entry = parse(message.text)
    if entry is None:
        await message.answer(NO_AMOUNT)
        return
    tx = transactions.add_from_parsed(session, entry, user, raw_text=message.text)
    await message.answer(confirmation(tx), reply_markup=tx_actions(tx.id))
