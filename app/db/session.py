from functools import lru_cache
from typing import Generator

from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.errors import ConfigurationError


@lru_cache
def get_engine() -> Engine:
    """Create the PostgreSQL engine on first use, without logging SQL values."""
    database_url = get_settings().database_url
    if database_url is None or not database_url.get_secret_value().strip():
        raise ConfigurationError("Database service is not configured")

    try:
        return create_engine(
            database_url.get_secret_value(),
            pool_pre_ping=True,
            hide_parameters=True,
        )
    except ArgumentError as exc:
        raise ConfigurationError("Database configuration is invalid") from exc


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    """Return the cached SQLAlchemy session factory."""
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session and always close it after the request."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
