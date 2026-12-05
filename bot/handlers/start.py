"""/start and /help commands, plus the command list used for the bot menu."""
from aiogram import Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

router = Router()

COMMANDS: list[tuple[str, str]] = [
    ("today", "Today's entries"),
    ("undo", "Remove your last entry"),
    ("help", "How to use the bot"),
]

USAGE = "\n".join(
    [
        "👋 Send what you spent and how much, for example:",
        "• noodle 50",
        "• grab 120 to office",
        "• +30000 salary  (a + means income)",
        "• or send a photo of a bank slip",
        "",
        "Tap ✏️ Edit or 🗑 Delete under an entry to fix it.",
        "",
        "Commands:",
        *(f"/{name} — {description}" for name, description in COMMANDS),
    ]
)


@router.message(CommandStart())
async def start(message: Message) -> None:
    """Show usage examples and the commands."""
    await message.answer(USAGE)


@router.message(Command("help"))
async def help_cmd(message: Message) -> None:
    """Show usage examples and the commands."""
    await message.answer(USAGE)
