"""Tests for bot.handlers.photo_entry, with mocked Telegram objects and the in-memory SQLite database."""
import asyncio
import io
import logging
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Document, Message, PhotoSize
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from bot.handlers import photo_entry, routers, text_entry
from bot.keyboards.inline import tx_actions
from bot.services import slip_reader, slips, transactions
from bot.services.reports import confirmation
from bot.services.slip_reader import SlipFields
from bot.services.slips import SlipResult
from bot.services.users import get_or_create_user
from bot.states.slip import SlipAmount
from core.config import settings
from core.db import Base, SessionLocal, engine
from core.models import Transaction, User
from core.seed import init_db
from tests.slip_images import SLIP_PAYLOAD, text_image, to_bytes

SLIP_TIME = datetime(2026, 12, 4, 5, 30, tzinfo=UTC)  # 12:30 in Bangkok
EMPTY_FIELDS = SlipFields(None, None, None, "")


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


def make_message(
    *, text: str | None = None, caption: str | None = None, image: bytes = b"image"
) -> MagicMock:
    """A mocked incoming message; ``answer`` returns a status message with ``edit_text``."""
    message = MagicMock(spec=Message)
    message.text = text
    message.caption = caption
    message.status = MagicMock(spec=Message)
    message.status.edit_text = AsyncMock()
    message.answer = AsyncMock(return_value=message.status)
    message.bot = MagicMock()
    message.bot.download = AsyncMock(return_value=io.BytesIO(image))
    message.photo = [MagicMock(spec=PhotoSize, name=f"size{i}") for i in range(3)]
    message.document = MagicMock(spec=Document, mime_type="image/png")
    return message


def add_slip_tx(
    session: Session,
    user: User,
    description: str = "lunch",
    receiver: str | None = "NOODLE SHOP",
    slip_ref: str | None = None,
) -> Transaction:
    return transactions.add_from_slip(
        session,
        user,
        amount=Decimal("350.00"),
        description=description,
        note="",
        category_text=description,
        occurred_at=SLIP_TIME,
        receiver=receiver,
        slip_ref=slip_ref,
        image_path=None,
        raw_text="",
    )


class FakeProcessSlip:
    """Stands in for slips.process_slip: records the call and returns ``result`` (or raises it)."""

    def __init__(self, result: SlipResult | Exception) -> None:
        self.result = result
        self.calls: list[tuple[Any, ...]] = []

    def __call__(self, session: Session, user: User, image_bytes: bytes, caption: str | None):
        self.calls.append((session, user, image_bytes, caption))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture
def fake_process(monkeypatch: pytest.MonkeyPatch) -> Callable[[SlipResult | Exception], FakeProcessSlip]:
    def install(result: SlipResult | Exception) -> FakeProcessSlip:
        fake = FakeProcessSlip(result)
        monkeypatch.setattr(slips, "process_slip", fake)
        return fake

    return install


async def run_inline(func: Callable, /, *args: Any, **kwargs: Any) -> Any:
    """Replaces asyncio.to_thread: the in-memory test database exists only in this thread."""
    return func(*args, **kwargs)


def status_edit(message: MagicMock) -> tuple[str, Any]:
    """Return the text and reply_markup the "Reading slip…" message was edited to."""
    args, kwargs = message.status.edit_text.await_args
    return args[0], kwargs.get("reply_markup")


# --- router order ----------------------------------------------------------


def test_photo_router_comes_before_text_entry() -> None:
    assert routers.index(photo_entry.router) < routers.index(text_entry.router)


# --- photos and image documents --------------------------------------------


def test_photo_saved(
    session: Session, user: User, state: FSMContext, fake_process: Callable
) -> None:
    tx = add_slip_tx(session, user)
    fake = fake_process(SlipResult("saved", tx, None, EMPTY_FIELDS, "data/slips/x.jpg"))
    message = make_message(caption="lunch", image=b"jpeg bytes")

    run(photo_entry.photo_entry(message, session, user, state))

    message.answer.assert_awaited_once_with(photo_entry.READING)
    message.bot.download.assert_awaited_once_with(message.photo[-1])
    assert fake.calls == [(session, user, b"jpeg bytes", "lunch")]
    text, markup = status_edit(message)
    assert text == "✅ Lunch — 350 THB · 🍜 Food · Bank → NOODLE SHOP"
    assert markup == tx_actions(tx.id)
    assert await_state(state) is None


def test_photo_saved_with_possible_duplicate_warning(
    session: Session, user: User, state: FSMContext, fake_process: Callable
) -> None:
    earlier = add_slip_tx(session, user, description="noodle", receiver=None)
    tx = add_slip_tx(session, user)
    fake_process(
        SlipResult("saved", tx, None, EMPTY_FIELDS, "p.jpg", possible_duplicate=earlier)
    )
    message = make_message()

    run(photo_entry.photo_entry(message, session, user, state))

    text, _ = status_edit(message)
    assert text == (
        "✅ Lunch — 350 THB · 🍜 Food · Bank → NOODLE SHOP\n"
        "⚠️ Possible duplicate of Noodle — 350 THB on 4 Dec"
    )


def test_image_document_is_read_as_slip(
    session: Session, user: User, state: FSMContext, fake_process: Callable
) -> None:
    tx = add_slip_tx(session, user)
    fake_process(SlipResult("saved", tx, None, EMPTY_FIELDS, "p.jpg"))
    message = make_message(caption=None)

    run(photo_entry.image_document_entry(message, session, user, state))

    message.bot.download.assert_awaited_once_with(message.document)
    assert status_edit(message)[1] == tx_actions(tx.id)


def test_image_types() -> None:
    assert photo_entry.IMAGE_TYPES == {"image/jpeg", "image/png"}


def test_duplicate_shows_original(
    session: Session, user: User, state: FSMContext, fake_process: Callable
) -> None:
    existing = add_slip_tx(session, user, slip_ref=SLIP_PAYLOAD)
    fake_process(SlipResult("duplicate", None, existing, EMPTY_FIELDS, None, SLIP_PAYLOAD))
    message = make_message()

    run(photo_entry.photo_entry(message, session, user, state))

    text, markup = status_edit(message)
    assert text == f"⚠️ This slip is already recorded\n{confirmation(existing)}"
    assert markup == tx_actions(existing.id)


def test_duplicate_of_another_users_slip_has_no_buttons(
    session: Session, user: User, other_user: User, state: FSMContext, fake_process: Callable
) -> None:
    existing = add_slip_tx(session, other_user, slip_ref=SLIP_PAYLOAD)
    fake_process(SlipResult("duplicate", None, existing, EMPTY_FIELDS, None, SLIP_PAYLOAD))
    message = make_message()

    run(photo_entry.photo_entry(message, session, user, state))

    text, markup = status_edit(message)
    assert text.startswith(photo_entry.ALREADY_RECORDED)
    assert markup is None


def test_needs_amount_asks_and_waits(
    session: Session, user: User, state: FSMContext, fake_process: Callable
) -> None:
    fields = SlipFields(None, SLIP_TIME, "NOODLE SHOP", "To\nNOODLE SHOP")
    fake_process(SlipResult("needs_amount", None, None, fields, "data/slips/a.jpg", SLIP_PAYLOAD))
    message = make_message(caption="lunch")

    run(photo_entry.photo_entry(message, session, user, state))

    assert status_edit(message) == (photo_entry.ASK_AMOUNT, None)
    assert run(state.get_state()) == SlipAmount.waiting.state
    assert run(state.get_data()) == {
        "image_path": "data/slips/a.jpg",
        "slip_ref": SLIP_PAYLOAD,
        "caption": "lunch",
        "receiver": "NOODLE SHOP",
        "occurred_at": "2026-12-04T05:30:00+00:00",
        "raw_text": "To\nNOODLE SHOP",
    }


def test_not_an_image(
    session: Session, user: User, state: FSMContext, fake_process: Callable
) -> None:
    fake_process(ValueError("slip is not an image"))
    message = make_message()

    run(photo_entry.image_document_entry(message, session, user, state))

    assert status_edit(message) == (photo_entry.NOT_AN_IMAGE, None)


def test_download_failure(
    session: Session, user: User, state: FSMContext, fake_process: Callable
) -> None:
    fake = fake_process(AssertionError("process_slip must not run"))
    message = make_message()
    message.bot.download.side_effect = TelegramBadRequest(
        method=MagicMock(), message="file is too big"
    )

    run(photo_entry.image_document_entry(message, session, user, state))

    assert status_edit(message) == (photo_entry.DOWNLOAD_FAILED, None)
    assert fake.calls == []


def test_unexpected_error_is_reported_and_session_recovers(
    session: Session,
    user: User,
    state: FSMContext,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken_query(session: Session, *args: Any) -> SlipResult:
        # Like a database missing a new column: the query fails mid-transaction.
        session.execute(text("SELECT no_such_column FROM transactions"))
        raise AssertionError("unreachable")

    monkeypatch.setattr(asyncio, "to_thread", run_inline)
    monkeypatch.setattr(slips, "process_slip", broken_query)
    message = make_message()

    with caplog.at_level(logging.ERROR, logger=photo_entry.__name__):
        run(photo_entry.photo_entry(message, session, user, state))

    assert status_edit(message) == (photo_entry.SOMETHING_WRONG, None)
    assert "Reading a slip failed" in caplog.text
    assert isinstance(caplog.records[-1].exc_info[1], SQLAlchemyError)
    assert await_state(state) is None
    # The session was rolled back, so the next update can use it.
    assert transactions.last_for_user(session, user) is None


def test_error_message_that_cannot_be_shown_is_only_logged(
    session: Session,
    user: User,
    state: FSMContext,
    fake_process: Callable,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_process(RuntimeError("boom"))
    message = make_message()
    message.status.edit_text.side_effect = TelegramBadRequest(
        method=MagicMock(), message="message to edit not found"
    )

    with caplog.at_level(logging.WARNING, logger=photo_entry.__name__):
        run(photo_entry.photo_entry(message, session, user, state))

    assert "Reading a slip failed" in caplog.text
    assert "Could not show the slip error message" in caplog.text


# --- typing the amount -----------------------------------------------------


def await_state(state: FSMContext) -> str | None:
    return run(state.get_state())


def wait_for_amount(state: FSMContext, **data: Any) -> None:
    run(state.set_state(SlipAmount.waiting))
    run(
        state.set_data(
            {
                "image_path": "data/slips/a.jpg",
                "slip_ref": SLIP_PAYLOAD,
                "caption": "lunch",
                "receiver": "NOODLE SHOP",
                "occurred_at": SLIP_TIME.isoformat(),
                "raw_text": "To\nNOODLE SHOP",
            }
            | data
        )
    )


def test_typed_amount_saves_waiting_slip(session: Session, user: User, state: FSMContext) -> None:
    wait_for_amount(state)
    message = make_message(text="1,250")

    run(photo_entry.slip_amount_entry(message, session, user, state))

    tx = transactions.last_for_user(session, user)
    assert tx.amount == Decimal("1250.00")
    assert (tx.description, tx.receiver, tx.slip_ref) == ("lunch", "NOODLE SHOP", SLIP_PAYLOAD)
    assert (tx.image_path, tx.source, tx.payment_method) == ("data/slips/a.jpg", "slip", "bank")
    assert tx.date == SLIP_TIME.astimezone(settings.tz).date()
    assert tx.raw_text == "To\nNOODLE SHOP"
    args, kwargs = message.answer.await_args
    assert args[0] == "✅ Lunch — 1,250 THB · 🍜 Food · Bank → NOODLE SHOP"
    assert kwargs["reply_markup"] == tx_actions(tx.id)
    assert await_state(state) is None


def test_typed_item_and_amount_names_the_slip(
    session: Session, user: User, state: FSMContext
) -> None:
    wait_for_amount(state, caption=None, receiver="MR SOMCHAI J.")

    run(photo_entry.slip_amount_entry(make_message(text="noodle 60"), session, user, state))

    tx = transactions.last_for_user(session, user)
    assert (tx.description, tx.amount, tx.category.name) == ("noodle", Decimal(60), "Food")


@pytest.mark.parametrize("text", ["abc", "0", "lunch"])
def test_typed_text_without_amount_asks_again(
    session: Session, user: User, state: FSMContext, text: str
) -> None:
    wait_for_amount(state)
    message = make_message(text=text)

    run(photo_entry.slip_amount_entry(message, session, user, state))

    message.answer.assert_awaited_once_with(photo_entry.AMOUNT_AGAIN)
    assert await_state(state) == SlipAmount.waiting.state
    assert transactions.last_for_user(session, user) is None


def test_typed_amount_for_already_recorded_slip(
    session: Session, user: User, state: FSMContext
) -> None:
    existing = add_slip_tx(session, user, slip_ref=SLIP_PAYLOAD)
    wait_for_amount(state)
    message = make_message(text="350")

    run(photo_entry.slip_amount_entry(message, session, user, state))

    args, kwargs = message.answer.await_args
    assert args[0] == f"{photo_entry.ALREADY_RECORDED}\n{confirmation(existing)}"
    assert kwargs["reply_markup"] == tx_actions(existing.id)
    assert await_state(state) is None


def test_typed_amount_warns_about_possible_duplicate(
    session: Session, user: User, state: FSMContext
) -> None:
    earlier = add_slip_tx(session, user, description="noodle", receiver=None)
    wait_for_amount(state, slip_ref=None)
    message = make_message(text="350")

    run(photo_entry.slip_amount_entry(message, session, user, state))

    assert message.answer.await_args.args[0].endswith(
        "\n⚠️ Possible duplicate of Noodle — 350 THB on 4 Dec"
    )
    assert transactions.last_for_user(session, user).id != earlier.id


# --- end to end with the real process_slip ---------------------------------


def test_photo_then_typed_amount_end_to_end(
    session: Session,
    user: User,
    state: FSMContext,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asyncio, "to_thread", run_inline)
    monkeypatch.setattr(settings, "slips_dir", str(tmp_path))
    monkeypatch.setattr(settings, "ocr_enabled", True)
    monkeypatch.setattr(slip_reader, "run_ocr", lambda image_bytes: ["To", "NOODLE SHOP"])
    photo = make_message(caption="lunch", image=to_bytes(text_image(["slip"]), "JPEG"))

    run(photo_entry.photo_entry(photo, session, user, state))

    assert status_edit(photo) == (photo_entry.ASK_AMOUNT, None)
    image_path = run(state.get_data())["image_path"]
    assert Path(image_path).is_file()

    reply = make_message(text="350")
    run(photo_entry.slip_amount_entry(reply, session, user, state))

    tx = transactions.last_for_user(session, user)
    assert (tx.amount, tx.description, tx.receiver) == (Decimal(350), "lunch", "NOODLE SHOP")
    assert tx.image_path == image_path
    assert reply.answer.await_args.args[0] == "✅ Lunch — 350 THB · 🍜 Food · Bank → NOODLE SHOP"
