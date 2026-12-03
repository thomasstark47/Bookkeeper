"""Gives each handler a database session."""
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from core.db import SessionLocal


class DbSessionMiddleware(BaseMiddleware):
    """Open one SessionLocal per update and pass it to handlers as ``session``."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        with SessionLocal() as session:
            data["session"] = session
            return await handler(event, data)
