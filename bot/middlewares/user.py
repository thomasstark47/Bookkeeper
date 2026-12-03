"""Loads (or creates) the database User for the Telegram account sending the update."""
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from aiogram.types import User as TelegramUser

from bot.services import users


class UserMiddleware(BaseMiddleware):
    """Get or create the User row by telegram_id and pass it to handlers as ``user``.

    Must run after DbSessionMiddleware, which provides ``session``.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user: TelegramUser | None = data.get("event_from_user")
        if tg_user is not None:
            data["user"] = users.get_or_create_user(
                data["session"], telegram_id=tg_user.id, name=tg_user.full_name
            )
        return await handler(event, data)
