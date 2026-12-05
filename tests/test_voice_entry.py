"""Tests for bot.handlers.voice_entry, with mocked Telegram objects, a fake transcriber and the in-memory SQLite database."""
import asyncio
import io
import logging
from collections.abc import Iterator
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import Audio, Message, Voice
from sqlalchemy import select
from sqlalchemy.orm import Session

from bot.handlers import photo_entry, routers, text_entry, voice_entry
from bot.keyboards.inline import tx_actions
from bot.services import speech
from bot.services.users import get_or_create_user
from core.config import settings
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


@pytest.fixture(autouse=True)
def voice_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "voice_enabled", True)
    monkeypatch.setattr(settings, "max_voice_seconds", 30)


@pytest.fixture
def transcribe(monkeypatch: pytest.MonkeyPatch) -> AsyncMock:
    """Replace speech.transcribe_async; set ``return_value`` or ``side_effect`` per test."""
    fake = AsyncMock(return_value="noodle fifty")
    monkeypatch.setattr(speech, "transcribe_async", fake)
    return fake


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def make_message(*, duration: int = 3, audio: bytes = b"ogg bytes") -> MagicMock:
    """A mocked incoming voice message; ``answer`` returns a status message with ``edit_text``."""
    message = MagicMock(spec=Message)
    message.status = MagicMock(spec=Message)
    message.status.edit_text = AsyncMock()
    message.answer = AsyncMock(return_value=message.status)
    message.bot = MagicMock()
    message.bot.download = AsyncMock(return_value=io.BytesIO(audio))
    message.voice = MagicMock(spec=Voice, duration=duration)
    message.audio = MagicMock(spec=Audio, duration=duration)
    return message


def status_edit(message: MagicMock) -> tuple[str, Any]:
    """Return the text and reply_markup the "Listening…" message was edited to."""
    args, kwargs = message.status.edit_text.await_args
    return args[0], kwargs.get("reply_markup")


def saved(session: Session) -> list[Transaction]:
    return list(session.scalars(select(Transaction)))


# --- router order ----------------------------------------------------------


def test_voice_router_comes_after_photo_and_before_text_entry() -> None:
    assert (
        routers.index(photo_entry.router)
        < routers.index(voice_entry.router)
        < routers.index(text_entry.router)
    )


# --- saving ----------------------------------------------------------------


def test_voice_saved_as_cash_voice_entry(
    session: Session, user: User, transcribe: AsyncMock
) -> None:
    message = make_message(audio=b"opus")

    run(voice_entry.voice_entry(message, session, user))

    message.answer.assert_awaited_once_with(voice_entry.LISTENING)
    message.bot.download.assert_awaited_once_with(message.voice)
    transcribe.assert_awaited_once_with(b"opus")
    [tx] = saved(session)
    assert (tx.amount, tx.description, tx.source, tx.payment_method, tx.raw_text) == (
        Decimal(50), "noodle", "voice", "cash", "noodle fifty"
    )
    text, markup = status_edit(message)
    assert text == "🎤 I heard: “noodle fifty”\n✅ Noodle — 50 THB · 🍜 Food · Cash"
    assert markup == tx_actions(tx.id)


def test_spoken_number_with_note_and_decimals(
    session: Session, user: User, transcribe: AsyncMock
) -> None:
    transcribe.return_value = "Grab one hundred twenty point five to office."

    run(voice_entry.voice_entry(make_message(), session, user))

    [tx] = saved(session)
    assert tx.amount == Decimal("120.50")
    assert tx.description == "Grab"
    assert tx.note == "to office."
    assert tx.raw_text == "Grab one hundred twenty point five to office."


def test_whisper_digits_are_used_as_they_are(
    session: Session, user: User, transcribe: AsyncMock
) -> None:
    transcribe.return_value = "Rent 2500"

    run(voice_entry.voice_entry(make_message(), session, user))

    assert saved(session)[0].amount == Decimal(2500)


def test_audio_file_is_transcribed(session: Session, user: User, transcribe: AsyncMock) -> None:
    message = make_message()

    run(voice_entry.audio_entry(message, session, user))

    message.bot.download.assert_awaited_once_with(message.audio)
    assert len(saved(session)) == 1


# --- nothing to save -------------------------------------------------------


def test_no_amount_asks_to_type_it(session: Session, user: User, transcribe: AsyncMock) -> None:
    transcribe.return_value = "buy some noodles"
    message = make_message()

    run(voice_entry.voice_entry(message, session, user))

    assert saved(session) == []
    text, markup = status_edit(message)
    assert text == (
        "🎤 I heard: “buy some noodles” — I couldn't find an amount,"
        " please type it (e.g. noodle 50)"
    )
    assert markup is None


def test_silence_says_nothing_was_heard(
    session: Session, user: User, transcribe: AsyncMock
) -> None:
    transcribe.return_value = ""
    message = make_message()

    run(voice_entry.voice_entry(message, session, user))

    assert saved(session) == []
    assert status_edit(message)[0] == voice_entry.NOTHING_HEARD


def test_voice_off_replies_without_downloading(
    session: Session, user: User, transcribe: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "voice_enabled", False)
    message = make_message()

    run(voice_entry.voice_entry(message, session, user))

    message.answer.assert_awaited_once_with(voice_entry.VOICE_OFF)
    message.bot.download.assert_not_awaited()
    transcribe.assert_not_awaited()


def test_too_long_is_rejected_without_downloading(
    session: Session, user: User, transcribe: AsyncMock
) -> None:
    message = make_message(duration=31)

    run(voice_entry.voice_entry(message, session, user))

    message.answer.assert_awaited_once()
    text = message.answer.await_args.args[0]
    assert "under 30 seconds" in text
    message.bot.download.assert_not_awaited()
    transcribe.assert_not_awaited()


def test_exactly_the_limit_is_accepted(session: Session, user: User, transcribe: AsyncMock) -> None:
    run(voice_entry.voice_entry(make_message(duration=30), session, user))

    assert len(saved(session)) == 1


# --- errors ----------------------------------------------------------------


def test_download_failure(session: Session, user: User, transcribe: AsyncMock) -> None:
    message = make_message()
    message.bot.download.side_effect = TelegramBadRequest(MagicMock(), "file is too big")

    run(voice_entry.voice_entry(message, session, user))

    assert status_edit(message)[0] == voice_entry.DOWNLOAD_FAILED
    transcribe.assert_not_awaited()


def test_transcription_error_is_logged_and_reported(
    session: Session, user: User, transcribe: AsyncMock, caplog: pytest.LogCaptureFixture
) -> None:
    transcribe.side_effect = RuntimeError("not audio")
    message = make_message()

    with caplog.at_level(logging.ERROR, logger=voice_entry.__name__):
        run(voice_entry.voice_entry(message, session, user))

    assert status_edit(message)[0] == voice_entry.SOMETHING_WRONG
    assert "Transcribing a voice message failed" in caplog.text
    assert saved(session) == []
