"""Creates the Bot and Dispatcher."""
from aiogram import Bot, Dispatcher

from core.config import settings

bot = Bot(token=settings.bot_token)
dp = Dispatcher()
