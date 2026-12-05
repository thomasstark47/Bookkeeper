"""Bank slip photos and image files become expenses; asks for the amount when it can't be read."""
import asyncio
import logging
from datetime import UTC, datetime
from decimal import Decimal

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import Document, InlineKeyboardMarkup, Message, PhotoSize
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from bot.keyboards.inline import tx_actions
from bot.services import slips, transactions
from bot.services.parser import parse
from bot.services.reports import brief, confirmation
from bot.services.slip_reader import SlipFields
from bot.states.slip import SlipAmount
from core.models import Transaction, User

router = Router()
logger = logging.getLogger(__name__)

IMAGE_TYPES = {"image/jpeg", "image/png"}

READING = "🔍 Reading slip…"
ALREADY_RECORDED = "⚠️ This slip is already recorded"
ASK_AMOUNT = "🤔 I couldn't read the amount, please type it (e.g. 1250)"
AMOUNT_AGAIN = "🤔 Please type just the amount, e.g. 1250"
NOT_AN_IMAGE = "😕 I couldn't open that image. Please send a photo of the slip."
DOWNLOAD_FAILED = "😕 I couldn't download that file. Telegram lets bots download up to 20 MB."
SOMETHING_WRONG = "😕 Something went wrong while reading the slip, please try again."


def _possible_duplicate_line(tx: Transaction | None) -> str:
    return f"\n⚠️ Possible duplicate of {brief(tx)}" if tx is not None else ""


def _duplicate_text(existing: Transaction) -> str:
    return f"{ALREADY_RECORDED}\n{confirmation(existing)}"


def _own_actions(tx: Transaction, user: User) -> InlineKeyboardMarkup | None:
    """Edit/Delete buttons, only for the sender's own transaction."""
    return tx_actions(tx.id) if tx.user_id == user.id else None


async def _download(bot: Bot, file: PhotoSize | Document) -> bytes:
    buffer = await bot.download(file)
    return buffer.getvalue()


async def _handle_slip(
    message: Message,
    file: PhotoSize | Document,
    session: Session,
    user: User,
    state: FSMContext,
) -> None:
    """Show "Reading slip…", then edit it with the result, or with an error if anything fails."""
    status = await message.answer(READING)
    try:
        await _read_slip(message, status, file, session, user, state)
    except Exception:
        logger.exception("Reading a slip failed for user id=%s", user.id)
        session.rollback()  # a failed query leaves the session unusable until rolled back
        try:
            await status.edit_text(SOMETHING_WRONG)
        except TelegramAPIError:
            logger.warning("Could not show the slip error message", exc_info=True)


async def _read_slip(
    message: Message,
    status: Message,
    file: PhotoSize | Document,
    session: Session,
    user: User,
    state: FSMContext,
) -> None:
    """Download the image, process it, and edit ``status`` with the result."""
    try:
        image_bytes = await _download(message.bot, file)
    except TelegramBadRequest:
        await status.edit_text(DOWNLOAD_FAILED)
        return
    caption = message.caption
    try:
        # QR decoding and OCR block for up to a second; keep the bot responsive.
        result = await asyncio.to_thread(slips.process_slip, session, user, image_bytes, caption)
    except ValueError:
        await status.edit_text(NOT_AN_IMAGE)
        return

    if result.status == "saved":
        tx = result.transaction
        await status.edit_text(
            confirmation(tx) + _possible_duplicate_line(result.possible_duplicate),
            reply_markup=tx_actions(tx.id),
        )
    elif result.status == "duplicate":
        await status.edit_text(
            _duplicate_text(result.existing),
            reply_markup=_own_actions(result.existing, user),
        )
    else:
        fields = result.fields
        await state.set_state(SlipAmount.waiting)
        await state.set_data(
            {
                "image_path": result.image_path,
                "slip_ref": result.slip_ref,
                "caption": caption,
                "receiver": fields.receiver,
                "occurred_at": fields.occurred_at.isoformat() if fields.occurred_at else None,
                "raw_text": fields.raw_text,
            }
        )
        await status.edit_text(ASK_AMOUNT)


@router.message(F.photo)
async def photo_entry(message: Message, session: Session, user: User, state: FSMContext) -> None:
    """A photo: read the largest size as a slip."""
    await _handle_slip(message, message.photo[-1], session, user, state)


@router.message(F.document.mime_type.in_(IMAGE_TYPES))
async def image_document_entry(
    message: Message, session: Session, user: User, state: FSMContext
) -> None:
    """A JPEG or PNG sent as a file (uncompressed): read it as a slip."""
    await _handle_slip(message, message.document, session, user, state)


@router.message(SlipAmount.waiting, F.text, ~F.text.startswith("/"))
async def slip_amount_entry(
    message: Message, session: Session, user: User, state: FSMContext
) -> None:
    """Save the waiting slip with the typed amount ("1250", or "noodle 1250" to name it too)."""
    entry = parse(message.text)
    if entry is None or entry.amount <= Decimal(0):
        await message.answer(AMOUNT_AGAIN)
        return
    data = await state.get_data()
    await state.clear()

    occurred_at = datetime.fromisoformat(data["occurred_at"]) if data.get("occurred_at") else None
    fields = SlipFields(
        amount=entry.amount,
        occurred_at=occurred_at,
        receiver=data.get("receiver"),
        raw_text=data.get("raw_text") or "",
    )
    slip_ref = data.get("slip_ref")
    possible_duplicate = None
    if slip_ref is None:
        possible_duplicate = slips.find_possible_duplicate(
            session, user, entry.amount, occurred_at or datetime.now(UTC)
        )
    try:
        tx = slips.save_slip_transaction(
            session,
            user,
            entry.amount,
            fields,
            entry.item or data.get("caption"),
            slip_ref,
            data.get("image_path"),
        )
    except IntegrityError:
        existing = transactions.get_by_slip_ref(session, slip_ref) if slip_ref else None
        if existing is None:
            raise
        await message.answer(
            _duplicate_text(existing), reply_markup=_own_actions(existing, user)
        )
        return
    await message.answer(
        confirmation(tx) + _possible_duplicate_line(possible_duplicate),
        reply_markup=tx_actions(tx.id),
    )
