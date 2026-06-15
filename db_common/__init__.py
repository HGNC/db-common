"""db-common: Shared database infrastructure library for SQLAlchemy-based ORMs."""

from db_common.base import DeclarativeBase, TimestampMixin
from db_common.engine import EngineFactory
from db_common.exceptions import (
    ConfigurationError,
    ConnectionError,
    DatabaseError,
    ReadOnlySessionError,
    SessionError,
)
from db_common.health import health_check
from db_common.session import SessionFactory
from db_common.settings import DatabaseDriver, DatabaseSettings

__all__ = [
    "DatabaseSettings",
    "DatabaseDriver",
    "EngineFactory",
    "SessionFactory",
    "DeclarativeBase",
    "TimestampMixin",
    "DatabaseError",
    "ConfigurationError",
    "ConnectionError",
    "SessionError",
    "ReadOnlySessionError",
    "health_check",
]
