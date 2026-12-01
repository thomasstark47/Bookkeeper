"""Only allow the owner's Telegram user IDs to use the bot."""
from aiogram import BaseMiddleware

from core.config import settings


class AuthMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user = data.get("event_from_user")
        if user and settings.allowed_ids and user.id not in settings.allowed_ids:
            return  # ignore strangers
        return await handler(event, data)
