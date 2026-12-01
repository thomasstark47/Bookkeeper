"""Entry point. Run with: python -m bot"""
import asyncio
import logging

from bot.loader import bot, dp
from bot.handlers import routers
from bot.middlewares.auth import AuthMiddleware


async def main():
    logging.basicConfig(level=logging.INFO)
    dp.update.outer_middleware(AuthMiddleware())
    for router in routers:
        dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
