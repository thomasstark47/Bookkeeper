"""/start and /help commands."""
from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

router = Router()


@router.message(CommandStart())
async def start(message: Message):
    await message.answer(
        "Hi! Send me spending like: noodle 50\n"
        "Or send a slip image or a voice message."
    )


@router.message(Command("help"))
async def help_cmd(message: Message):
    await message.answer("Commands: /today /week /month /cash /export /undo")
