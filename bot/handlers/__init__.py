"""Collects all routers. Order matters: commands first, plain text last."""
from bot.handlers import start, reports, cash, callbacks, photo_entry, voice_entry, text_entry

routers = [
    start.router,
    reports.router,
    cash.router,
    callbacks.router,
    photo_entry.router,
    voice_entry.router,
    text_entry.router,
]
