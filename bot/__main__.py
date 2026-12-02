"""Entry point. Run with: python -m bot"""
import asyncio
import logging

from aiogram import Bot
from aiogram.types import BotCommand

from bot.handlers import routers
from bot.handlers.start import COMMANDS
from bot.loader import bot, dp
from bot.middlewares.auth import AuthMiddleware
from bot.middlewares.db import DbSessionMiddleware
from bot.middlewares.user import UserMiddleware
from core.seed import init_db


async def set_commands(bot: Bot) -> None:
    """Set the command menu shown next to the message box."""
    await bot.set_my_commands(
        [BotCommand(command=name, description=description) for name, description in COMMANDS]
    )


async def main():
    logging.basicConfig(level=logging.INFO)
    init_db()
    dp.update.outer_middleware(AuthMiddleware())
    dp.update.middleware(DbSessionMiddleware())
    dp.update.middleware(UserMiddleware())
    for router in routers:
        dp.include_router(router)
    await set_commands(bot)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
