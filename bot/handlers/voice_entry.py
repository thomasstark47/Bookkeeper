"""Voice messages and audio files become expenses: "noodle fifty" is heard, turned into "noodle 50" and saved."""
import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import Audio, Message, Voice
from sqlalchemy.orm import Session

from bot.keyboards.inline import tx_actions
from bot.services import speech, transactions
from bot.services.number_words import words_to_digits
from bot.services.parser import parse
from bot.services.reports import confirmation
from core.config import settings
from core.models import User

router = Router()
logger = logging.getLogger(__name__)

LISTENING = "🎧 Listening…"
VOICE_OFF = "🔇 Voice input is turned off. Please type it instead, e.g. noodle 50"
DOWNLOAD_FAILED = "😕 I couldn't download that audio. Telegram lets bots download up to 20 MB."
NOTHING_HEARD = "🎤 I couldn't hear anything. Please try again, or type it (e.g. noodle 50)"
SOMETHING_WRONG = "😕 Something went wrong while listening. Please try again, or type it (e.g. noodle 50)"


def too_long_text() -> str:
    return (
        f"⏱️ That's a bit long. Please keep voice messages under {settings.max_voice_seconds}"
        " seconds, e.g. “noodle fifty”."
    )


def heard_text(transcription: str) -> str:
    return f"🎤 I heard: “{transcription}”"


def no_amount_text(transcription: str) -> str:
    return f"{heard_text(transcription)} — I couldn't find an amount, please type it (e.g. noodle 50)"


async def _download(bot: Bot, file: Voice | Audio) -> bytes:
    buffer = await bot.download(file)
    return buffer.getvalue()


async def _handle_audio(message: Message, file: Voice | Audio, session: Session, user: User) -> None:
    """Check the flag and length, show "Listening…", then edit it with the result or an error."""
    if not settings.voice_enabled:
        await message.answer(VOICE_OFF)
        return
    if (file.duration or 0) > settings.max_voice_seconds:
        await message.answer(too_long_text())
        return

    status = await message.answer(LISTENING)
    try:
        await _listen(message, status, file, session, user)
    except Exception:
        logger.exception("Transcribing a voice message failed for user id=%s", user.id)
        session.rollback()  # a failed query leaves the session unusable until rolled back
        try:
            await status.edit_text(SOMETHING_WRONG)
        except TelegramAPIError:
            logger.warning("Could not show the voice error message", exc_info=True)


async def _listen(
    message: Message, status: Message, file: Voice | Audio, session: Session, user: User
) -> None:
    """Download and transcribe the audio, save the entry, and edit ``status`` with the result."""
    try:
        audio_bytes = await _download(message.bot, file)
    except TelegramBadRequest:
        await status.edit_text(DOWNLOAD_FAILED)
        return

    transcription = await speech.transcribe_async(audio_bytes)
    if not transcription:
        await status.edit_text(NOTHING_HEARD)
        return

    entry = parse(words_to_digits(transcription))
    if entry is None:
        await status.edit_text(no_amount_text(transcription))
        return
    tx = transactions.add_from_parsed(
        session, entry, user, raw_text=transcription, source="voice", payment_method="cash"
    )
    await status.edit_text(
        f"{heard_text(transcription)}\n{confirmation(tx)}", reply_markup=tx_actions(tx.id)
    )


@router.message(F.voice)
async def voice_entry(message: Message, session: Session, user: User) -> None:
    """A voice message recorded in Telegram."""
    await _handle_audio(message, message.voice, session, user)


@router.message(F.audio)
async def audio_entry(message: Message, session: Session, user: User) -> None:
    """An audio file, such as an .mp3 or .m4a recording."""
    await _handle_audio(message, message.audio, session, user)
