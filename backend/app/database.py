"""SQLite engine, session factory, and connection pragmas."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import build_database_url, resolve_database_path

# Create ./data/database (or the DATABASE_PATH parent) before the engine exists.
DATABASE_PATH = resolve_database_path()
DATABASE_URL = build_database_url(DATABASE_PATH)

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
)


@event.listens_for(engine, "connect")
def set_sqlite_pragmas(dbapi_connection, connection_record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def database_health() -> dict[str, str | int]:
    """Check connectivity and confirm foreign keys and WAL mode are active."""
    with engine.connect() as connection:
        foreign_keys = connection.execute(text("PRAGMA foreign_keys")).scalar()
        journal_mode = connection.execute(text("PRAGMA journal_mode")).scalar()
        connection.execute(text("SELECT 1"))
    return {
        "status": "ok",
        "foreign_keys": int(foreign_keys),
        "journal_mode": str(journal_mode).lower(),
    }
