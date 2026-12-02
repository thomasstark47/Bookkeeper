"""Collects all routers. Order matters: commands first, plain text last."""
from bot.handlers import (
    callbacks,
    cash,
    photo_entry,
    reports,
    start,
    text_entry,
    voice_entry,
)

routers = [
    start.router,
    reports.router,
    cash.router,
    callbacks.router,
    photo_entry.router,
    voice_entry.router,
    text_entry.router,
]
