"""EngineFactory — thread-safe singleton engine creation from DatabaseSettings."""

import threading

from sqlalchemy import create_engine, StaticPool
from sqlalchemy.engine import Engine

from db_common.settings import DatabaseSettings


class EngineFactory:
    """Create and cache a SQLAlchemy :class:`~sqlalchemy.engine.Engine` from
    :class:`DatabaseSettings`.

    The engine is created on first call to :meth:`get_engine` and cached as a
    singleton (thread-safe).  Call :meth:`dispose` to release the engine and
    reset the singleton so the next ``get_engine()`` call creates a fresh one.
    """

    def __init__(self, settings: DatabaseSettings) -> None:
        self._settings = settings
        self._engine: Engine | None = None
        self._lock = threading.Lock()

    # -- Public API ----------------------------------------------------------

    def get_engine(self) -> Engine:
        """Return the cached engine, creating it on first call (thread-safe)."""
        if self._engine is None:
            with self._lock:
                # Double-checked locking
                if self._engine is None:
                    self._engine = self._create_engine()
        return self._engine

    def dispose(self) -> None:
        """Dispose the cached engine and reset the singleton."""
        with self._lock:
            if self._engine is not None:
                self._engine.dispose()
                self._engine = None

    # -- Internal ------------------------------------------------------------

    def _create_engine(self) -> Engine:
        """Build a new :class:`~sqlalchemy.engine.Engine` from the settings."""
        url = self._settings.get_url()
        kwargs: dict = {}

        if self._settings.driver == "sqlite":
            # SQLite in-memory needs StaticPool so the same connection is
            # shared across threads / sessions.
            kwargs["poolclass"] = StaticPool
            kwargs["connect_args"] = {"check_same_thread": False}
        else:
            kwargs["pool_size"] = self._settings.pool_size
            kwargs["max_overflow"] = self._settings.max_overflow
            kwargs["pool_recycle"] = self._settings.pool_recycle
            kwargs["pool_pre_ping"] = self._settings.pool_pre_ping

        return create_engine(url, **kwargs)
