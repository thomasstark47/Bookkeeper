"""Database engine and session (SQLite or PostgreSQL)."""
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from core.config import settings


def sqlite_file_path(database_url: str) -> Path | None:
    """Return the database file path for a file-based SQLite URL, otherwise None."""
    url = make_url(database_url)
    if url.get_backend_name() != "sqlite":
        return None
    database = url.database or ""
    if database in ("", ":memory:") or url.query.get("mode") == "memory":
        return None
    return Path(database)


_sqlite_path = sqlite_file_path(settings.database_url)
if _sqlite_path is not None:
    _sqlite_path.parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass
