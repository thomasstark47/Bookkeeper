"""Tests for the handlers, with mocked Telegram objects and the in-memory SQLite database."""
import asyncio
from collections.abc import Iterator
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Message
from sqlalchemy.orm import Session

from bot.__main__ import set_commands
from bot.handlers import callbacks, reports, routers, start, text_entry
from bot.keyboards.callback_data import TxAction, TxCategory
from bot.keyboards.inline import tx_actions
from bot.services import transactions
from bot.services.parser import parse
from bot.services.reports import NO_AMOUNT
from bot.services.users import get_or_create_user
from bot.states.edit import EditTx
from core.db import Base, SessionLocal, engine
from core.models import Transaction, User
from core.seed import init_db


@pytest.fixture
def session() -> Iterator[Session]:
    Base.metadata.drop_all(engine)
    init_db()
    with SessionLocal() as s:
        yield s
    Base.metadata.drop_all(engine)


@pytest.fixture
def user(session: Session) -> User:
    return get_or_create_user(session, telegram_id=111, name="Aung")


@pytest.fixture
def other_user(session: Session) -> User:
    return get_or_create_user(session, telegram_id=222, name="Other")


@pytest.fixture
def state() -> FSMContext:
    return FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=111, user_id=111))


def run(coro):
    return asyncio.run(coro)


def make_message(text: str = "") -> MagicMock:
    message = MagicMock(spec=Message)
    message.text = text
    message.message_id = 10
    message.chat = MagicMock(id=111)
    message.answer = AsyncMock()
    message.edit_text = AsyncMock()
    message.edit_reply_markup = AsyncMock()
    message.bot = MagicMock()
    message.bot.edit_message_text = AsyncMock()
    return message


def make_callback(message: MagicMock | None = None) -> MagicMock:
    callback = MagicMock(spec=CallbackQuery)
    callback.message = message or make_message()
    callback.answer = AsyncMock()
    return callback


def add(session: Session, user: User, text: str) -> Transaction:
    entry = parse(text)
    assert entry is not None
    return transactions.add_from_parsed(session, entry, user, raw_text=text)


def reply_text(mock: AsyncMock) -> str:
    return mock.await_args.args[0]


def alerted(callback: MagicMock) -> bool:
    return callback.answer.await_args.kwargs.get("show_alert", False)


# --- router order -------------------------------------------------------------


def test_router_order_keeps_text_entry_last() -> None:
    assert routers[-1] is text_entry.router
    assert routers.index(start.router) < routers.index(callbacks.router) < routers.index(
        text_entry.router
    )


# --- text entry ---------------------------------------------------------------


def test_text_entry_saves_and_confirms(session: Session, user: User) -> None:
    message = make_message("grab 120 to office")
    run(text_entry.text_entry(message, session, user))

    tx = transactions.last_for_user(session, user)
    assert tx is not None and tx.amount == Decimal(120)
    message.answer.assert_awaited_once()
    assert reply_text(message.answer) == "✅ Grab — 120 THB · 🚗 Transport · Cash\n📝 to office"
    assert message.answer.await_args.kwargs["reply_markup"] == tx_actions(tx.id)


def test_text_entry_without_amount_shows_example(session: Session, user: User) -> None:
    message = make_message("hello there")
    run(text_entry.text_entry(message, session, user))
    assert reply_text(message.answer) == NO_AMOUNT
    assert transactions.last_for_user(session, user) is None


# --- delete -------------------------------------------------------------------


def test_delete_strikes_through_escaped_text(
    session: Session, user: User, state: FSMContext
) -> None:
    tx = add(session, user, "noodle 50")
    message = make_message("✅ Noodle — 50 THB · 🍜 Food · Cash\n📝 a<b>&c")
    callback = make_callback(message)

    run(callbacks.delete_tx(callback, TxAction(action="delete", tx_id=tx.id), session, user, state))

    assert transactions.get(session, tx.id, user) is None
    args, kwargs = message.edit_text.await_args
    assert args[0] == "<s>✅ Noodle — 50 THB · 🍜 Food · Cash\n📝 a&lt;b&gt;&amp;c</s>"
    assert kwargs["parse_mode"] == "HTML"
    assert kwargs["reply_markup"] is None
    assert not alerted(callback)


def test_delete_by_someone_else_is_refused(
    session: Session, user: User, other_user: User, state: FSMContext
) -> None:
    tx = add(session, user, "noodle 50")
    callback = make_callback()
    run(
        callbacks.delete_tx(
            callback, TxAction(action="delete", tx_id=tx.id), session, other_user, state
        )
    )
    assert alerted(callback)
    assert transactions.get(session, tx.id, user) is not None
    callback.message.edit_text.assert_not_awaited()


def test_button_on_inaccessible_message_alerts(session: Session, user: User, state) -> None:
    tx = add(session, user, "noodle 50")
    callback = make_callback()
    callback.message = MagicMock()  # not a Message: too old to edit
    run(callbacks.delete_tx(callback, TxAction(action="delete", tx_id=tx.id), session, user, state))
    assert alerted(callback)
    assert transactions.get(session, tx.id, user) is not None


# --- edit, pick, cancel -------------------------------------------------------


def test_edit_shows_picker_and_sets_state(
    session: Session, user: User, state: FSMContext
) -> None:
    tx = add(session, user, "noodle 50")
    message = make_message()
    callback = make_callback(message)

    run(callbacks.edit_tx(callback, TxAction(action="edit", tx_id=tx.id), session, user, state))

    assert run(state.get_state()) == EditTx.waiting_text
    assert run(state.get_data()) == {"tx_id": tx.id, "message_id": 10}
    markup = message.edit_reply_markup.await_args.kwargs["reply_markup"]
    texts = [b.text for row in markup.inline_keyboard for b in row]
    assert texts[0] == "🍜 Food"
    assert "💰 Income" not in texts  # only categories of the transaction's type
    assert texts[-1] == "✖️ Cancel"
    assert "noodle 60" in reply_text(message.answer)


def test_edit_by_someone_else_is_refused(
    session: Session, user: User, other_user: User, state: FSMContext
) -> None:
    tx = add(session, user, "noodle 50")
    callback = make_callback()
    run(callbacks.edit_tx(callback, TxAction(action="edit", tx_id=tx.id), session, other_user, state))
    assert alerted(callback)
    assert run(state.get_state()) is None


def test_pick_category_updates_and_restores_buttons(
    session: Session, user: User, state: FSMContext
) -> None:
    tx = add(session, user, "noodle 50")
    run(state.set_state(EditTx.waiting_text))
    run(state.set_data({"tx_id": tx.id, "message_id": 10}))
    health = next(c for c in transactions.active_categories(session) if c.name == "Health")
    message = make_message()
    callback = make_callback(message)

    run(
        callbacks.pick_category(
            callback, TxCategory(tx_id=tx.id, category_id=health.id), session, user, state
        )
    )

    assert tx.category is health
    args, kwargs = message.edit_text.await_args
    assert args[0] == "✅ Noodle — 50 THB · 💊 Health · Cash"
    assert kwargs["reply_markup"] == tx_actions(tx.id)
    assert run(state.get_state()) is None


def test_pick_unknown_category_alerts(session: Session, user: User, state: FSMContext) -> None:
    tx = add(session, user, "noodle 50")
    callback = make_callback()
    run(callbacks.pick_category(callback, TxCategory(tx_id=tx.id, category_id=999), session, user, state))
    assert alerted(callback)


def test_pick_category_by_someone_else_is_refused(
    session: Session, user: User, other_user: User, state: FSMContext
) -> None:
    tx = add(session, user, "noodle 50")
    food_id = tx.category_id
    health = next(c for c in transactions.active_categories(session) if c.name == "Health")
    callback = make_callback()
    run(
        callbacks.pick_category(
            callback, TxCategory(tx_id=tx.id, category_id=health.id), session, other_user, state
        )
    )
    assert alerted(callback)
    assert tx.category_id == food_id


def test_cancel_clears_state_and_restores_buttons(
    session: Session, user: User, state: FSMContext
) -> None:
    tx = add(session, user, "noodle 50")
    run(state.set_state(EditTx.waiting_text))
    run(state.set_data({"tx_id": tx.id, "message_id": 10}))
    message = make_message()
    callback = make_callback(message)

    run(callbacks.cancel_edit(callback, TxAction(action="cancel", tx_id=tx.id), session, user, state))

    assert run(state.get_state()) is None
    assert message.edit_reply_markup.await_args.kwargs["reply_markup"] == tx_actions(tx.id)


# --- corrected entry while editing ---------------------------------------------


def test_edit_text_entry_updates_transaction(
    session: Session, user: User, state: FSMContext
) -> None:
    tx = add(session, user, "noodle 50")
    run(state.set_state(EditTx.waiting_text))
    run(state.set_data({"tx_id": tx.id, "message_id": 10}))
    message = make_message("noodle 60 extra egg")

    run(callbacks.edit_text_entry(message, session, user, state))

    assert tx.amount == Decimal(60)
    assert tx.note == "extra egg"
    assert run(state.get_state()) is None
    edit_args, edit_kwargs = message.bot.edit_message_text.await_args
    assert edit_args[0] == "✅ Noodle — 60 THB · 🍜 Food · Cash\n📝 extra egg"
    assert edit_kwargs["message_id"] == 10
    assert edit_kwargs["reply_markup"] == tx_actions(tx.id)
    assert reply_text(message.answer).startswith("✏️ Updated\n✅ Noodle — 60 THB")


def test_edit_text_entry_without_amount_keeps_editing(
    session: Session, user: User, state: FSMContext
) -> None:
    tx = add(session, user, "noodle 50")
    run(state.set_state(EditTx.waiting_text))
    run(state.set_data({"tx_id": tx.id, "message_id": 10}))
    message = make_message("no number here")

    run(callbacks.edit_text_entry(message, session, user, state))

    assert tx.amount == Decimal(50)
    assert run(state.get_state()) == EditTx.waiting_text
    assert reply_text(message.answer).startswith(NO_AMOUNT)


def test_edit_text_entry_for_deleted_transaction(
    session: Session, user: User, state: FSMContext
) -> None:
    tx = add(session, user, "noodle 50")
    run(state.set_state(EditTx.waiting_text))
    run(state.set_data({"tx_id": tx.id, "message_id": 10}))
    transactions.delete(session, tx)
    message = make_message("noodle 60")

    run(callbacks.edit_text_entry(message, session, user, state))

    assert run(state.get_state()) is None
    assert reply_text(message.answer) == callbacks.NOT_AVAILABLE


# --- /today and /undo -----------------------------------------------------------


def test_today_shows_all_users(session: Session, user: User, other_user: User) -> None:
    add(session, user, "noodle 50")
    add(session, other_user, "taxi 100")
    message = make_message("/today")

    run(reports.today_cmd(message, session))

    text = reply_text(message.answer)
    assert text.startswith("📅 Today · ")
    assert "• Noodle — 50" in text
    assert "• Taxi — 100" in text
    assert "💸 Spent: 150 THB" in text


def test_today_with_no_entries(session: Session) -> None:
    message = make_message("/today")
    run(reports.today_cmd(message, session))
    assert reply_text(message.answer).endswith("No transactions.")


def test_undo_removes_senders_last_entry(
    session: Session, user: User, other_user: User, state: FSMContext
) -> None:
    first = add(session, user, "noodle 50")
    last = add(session, user, "coffee 45")
    theirs = add(session, other_user, "taxi 100")
    message = make_message("/undo")

    run(reports.undo_cmd(message, session, user, state))

    assert transactions.get(session, last.id, user) is None
    assert transactions.get(session, first.id, user) is not None
    assert transactions.get(session, theirs.id, other_user) is not None
    args, kwargs = message.answer.await_args
    assert args[0] == "↩️ Removed:\n<s>✅ Coffee — 45 THB · 🍜 Food · Cash</s>"
    assert kwargs["parse_mode"] == "HTML"


def test_undo_clears_edit_state_for_removed_entry(
    session: Session, user: User, state: FSMContext
) -> None:
    tx = add(session, user, "noodle 50")
    run(state.set_state(EditTx.waiting_text))
    run(state.set_data({"tx_id": tx.id, "message_id": 10}))
    run(reports.undo_cmd(make_message("/undo"), session, user, state))
    assert run(state.get_state()) is None


def test_undo_with_nothing(session: Session, user: User, state: FSMContext) -> None:
    message = make_message("/undo")
    run(reports.undo_cmd(message, session, user, state))
    assert reply_text(message.answer) == "Nothing to undo."


# --- /start, /help, command menu --------------------------------------------------


@pytest.mark.parametrize("handler", [start.start, start.help_cmd])
def test_start_and_help_show_usage(handler) -> None:
    message = make_message("/start")
    run(handler(message))
    text = reply_text(message.answer)
    for example in ("noodle 50", "grab 120 to office", "+30000 salary"):
        assert example in text
    for command in ("/today", "/undo", "/help"):
        assert command in text
    assert all(not ("฀" <= ch <= "๿" or "က" <= ch <= "႟") for ch in text)


def test_set_commands() -> None:
    bot = MagicMock()
    bot.set_my_commands = AsyncMock()
    run(set_commands(bot))
    commands = bot.set_my_commands.await_args.args[0]
    assert [(c.command, c.description) for c in commands] == [
        ("today", "Today's entries"),
        ("undo", "Remove your last entry"),
        ("help", "How to use the bot"),
    ]
