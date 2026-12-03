"""Edit/Delete buttons, the category picker, and the corrected-entry reply while editing."""
from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from sqlalchemy.orm import Session

from bot.keyboards.callback_data import TxAction, TxCategory
from bot.keyboards.inline import category_picker, tx_actions
from bot.services import transactions
from bot.services.parser import parse
from bot.services.reports import NO_AMOUNT, confirmation, strikethrough_html
from bot.states.edit import EditTx, clear_if_editing
from core.models import Transaction, User

router = Router()

NOT_AVAILABLE = "⛔ This entry was deleted or belongs to someone else."
TOO_OLD = "This message is too old to change."
EDIT_PROMPT = "✏️ Pick a category above, or send the corrected entry, e.g. noodle 60"


async def _owned_tx(
    callback: CallbackQuery, session: Session, user: User, tx_id: int
) -> tuple[Transaction, Message] | None:
    """Return the sender's transaction and the button message, or alert and return None."""
    if not isinstance(callback.message, Message):
        await callback.answer(TOO_OLD, show_alert=True)
        return None
    tx = transactions.get(session, tx_id, user)
    if tx is None:
        await callback.answer(NOT_AVAILABLE, show_alert=True)
        return None
    return tx, callback.message


async def _edit(
    message: Message, text: str, reply_markup: InlineKeyboardMarkup | None = None, **kwargs
) -> None:
    """Edit a message, ignoring Telegram's "message is not modified" error."""
    try:
        await message.edit_text(text, reply_markup=reply_markup, **kwargs)
    except TelegramBadRequest as exc:
        if "not modified" not in str(exc):
            raise


@router.callback_query(TxAction.filter(F.action == "delete"))
async def delete_tx(
    callback: CallbackQuery,
    callback_data: TxAction,
    session: Session,
    user: User,
    state: FSMContext,
) -> None:
    """Delete the transaction and strike through its message."""
    found = await _owned_tx(callback, session, user, callback_data.tx_id)
    if found is None:
        return
    tx, message = found
    shown = message.text or confirmation(tx)
    transactions.delete(session, tx)
    await clear_if_editing(state, callback_data.tx_id)
    await _edit(message, strikethrough_html(shown), parse_mode="HTML")
    await callback.answer("🗑 Deleted")


@router.callback_query(TxAction.filter(F.action == "edit"))
async def edit_tx(
    callback: CallbackQuery,
    callback_data: TxAction,
    session: Session,
    user: User,
    state: FSMContext,
) -> None:
    """Show the category picker and wait for a corrected entry."""
    found = await _owned_tx(callback, session, user, callback_data.tx_id)
    if found is None:
        return
    tx, message = found
    await state.set_state(EditTx.waiting_text)
    await state.set_data({"tx_id": tx.id, "message_id": message.message_id})
    categories = transactions.active_categories(session, tx.type)
    await message.edit_reply_markup(reply_markup=category_picker(tx.id, categories))
    await callback.answer()
    await message.answer(EDIT_PROMPT)


@router.callback_query(TxCategory.filter())
async def pick_category(
    callback: CallbackQuery,
    callback_data: TxCategory,
    session: Session,
    user: User,
    state: FSMContext,
) -> None:
    """Move the transaction to the picked category and restore the Edit/Delete buttons."""
    found = await _owned_tx(callback, session, user, callback_data.tx_id)
    if found is None:
        return
    tx, message = found
    category = transactions.get_category(session, callback_data.category_id)
    if category is None:
        await callback.answer("That category is no longer available.", show_alert=True)
        return
    transactions.set_category(session, tx, category)
    await clear_if_editing(state, tx.id)
    await _edit(message, confirmation(tx), reply_markup=tx_actions(tx.id))
    await callback.answer("Category updated")


@router.callback_query(TxAction.filter(F.action == "cancel"))
async def cancel_edit(
    callback: CallbackQuery,
    callback_data: TxAction,
    session: Session,
    user: User,
    state: FSMContext,
) -> None:
    """Stop editing and restore the Edit/Delete buttons."""
    found = await _owned_tx(callback, session, user, callback_data.tx_id)
    if found is None:
        return
    tx, message = found
    await clear_if_editing(state, tx.id)
    await message.edit_reply_markup(reply_markup=tx_actions(tx.id))
    await callback.answer("Cancelled")


@router.message(EditTx.waiting_text, F.text, ~F.text.startswith("/"))
async def edit_text_entry(
    message: Message, session: Session, user: User, state: FSMContext
) -> None:
    """Re-parse the corrected entry and update the transaction being edited."""
    data = await state.get_data()
    tx = transactions.get(session, data.get("tx_id", 0), user)
    if tx is None:
        await state.clear()
        await message.answer(NOT_AVAILABLE)
        return
    entry = parse(message.text)
    if entry is None:
        await message.answer(f"{NO_AMOUNT}\nOr tap ✖️ Cancel to stop editing.")
        return
    transactions.update_from_parsed(session, tx, entry, raw_text=message.text)
    await state.clear()
    if message_id := data.get("message_id"):
        try:
            await message.bot.edit_message_text(
                confirmation(tx),
                chat_id=message.chat.id,
                message_id=message_id,
                reply_markup=tx_actions(tx.id),
            )
        except TelegramBadRequest:
            pass  # the original message is too old or unchanged; the reply below still shows it
    await message.answer(f"✏️ Updated\n{confirmation(tx)}")
