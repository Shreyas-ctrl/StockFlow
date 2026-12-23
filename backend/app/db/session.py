"""Database engine and session management.

The engine is created lazily from configuration. Tests build their own engine and
session factory pointing at a dedicated PostgreSQL test database.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def make_engine(database_url: str, *, echo: bool = False) -> Engine:
    """Create a PostgreSQL engine with sane pooling and connection health checks."""
    return create_engine(
        database_url,
        echo=echo,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        future=True,
    )


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        class_=Session,
    )


_settings = get_settings()
engine: Engine = make_engine(_settings.database_url)
SessionLocal = make_session_factory(engine)


def get_session() -> Iterator[Session]:
    """FastAPI dependency: yield a session and always close it."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency that owns the transaction boundary.

    The request runs in one transaction: it commits when the handler returns and
    rolls back if an exception escapes. This keeps services free of commit calls.
    """
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
