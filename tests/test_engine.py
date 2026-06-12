"""T4: Tests for EngineFactory — thread-safe singleton engine creation from settings."""

import threading
from unittest.mock import patch

from sqlalchemy import StaticPool, text

from db_common.engine import EngineFactory
from db_common.settings import DatabaseSettings


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _sqlite_settings(**overrides) -> DatabaseSettings:
    """Create DatabaseSettings configured for SQLite in-memory."""
    defaults = {"driver": "sqlite"}
    defaults.update(overrides)
    return DatabaseSettings(**defaults)


def _postgresql_settings(**overrides) -> DatabaseSettings:
    """Create DatabaseSettings configured for a (fake) PostgreSQL connection."""
    defaults = {
        "driver": "postgresql+psycopg",
        "host": "localhost",
        "port": 5432,
        "username": "testuser",
        "password": "testpass",
        "database": "testdb",
    }
    defaults.update(overrides)
    return DatabaseSettings(**defaults)


# ===================================================================
# Test: creating an engine from SQLite settings
# ===================================================================


class TestEngineCreation:
    """EngineFactory creates a working engine from DatabaseSettings."""

    def test_create_sqlite_engine(self):
        factory = EngineFactory(_sqlite_settings())
        engine = factory.get_engine()
        assert engine is not None
        assert "sqlite" in str(engine.url)

    def test_sqlite_engine_is_functional(self):
        """The created engine can actually execute a query."""
        factory = EngineFactory(_sqlite_settings())
        engine = factory.get_engine()
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1"))
            assert result.scalar() == 1

    def test_create_with_postgresql_settings_passes_correct_url(self):
        """EngineFactory builds an engine with the correct PostgreSQL URL.

        We mock create_engine so we don't need the real psycopg driver installed.
        """
        settings = _postgresql_settings()
        factory = EngineFactory(settings)
        with patch("db_common.engine.create_engine") as mock_create:
            mock_create.return_value = object()  # any truthy object
            factory.get_engine()
            mock_create.assert_called_once()
            call_url = mock_create.call_args[0][0]
            assert "postgresql+psycopg" in str(call_url)


# ===================================================================
# Test: singleton behaviour
# ===================================================================


class TestSingletonBehaviour:
    """Calling get_engine() twice returns the same instance."""

    def test_same_engine_returned(self):
        factory = EngineFactory(_sqlite_settings())
        engine1 = factory.get_engine()
        engine2 = factory.get_engine()
        assert engine1 is engine2

    def test_multiple_calls_all_identical(self):
        factory = EngineFactory(_sqlite_settings())
        engines = [factory.get_engine() for _ in range(5)]
        assert all(e is engines[0] for e in engines)

    def test_thread_safe_singleton(self):
        """Singleton must be safe across concurrent threads."""
        factory = EngineFactory(_sqlite_settings())
        results: list[object] = []
        barrier = threading.Barrier(4)

        def get():
            barrier.wait()
            results.append(factory.get_engine())

        threads = [threading.Thread(target=get) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert all(e is results[0] for e in results)


# ===================================================================
# Test: dispose() clears the singleton
# ===================================================================


class TestDispose:
    """dispose() clears the cached engine so next get_engine() creates a new one."""

    def test_dispose_creates_new_engine(self):
        factory = EngineFactory(_sqlite_settings())
        engine1 = factory.get_engine()
        factory.dispose()
        engine2 = factory.get_engine()
        assert engine1 is not engine2

    def test_dispose_resets_internal_state(self):
        """After dispose(), the factory's internal engine reference is None."""
        factory = EngineFactory(_sqlite_settings())
        factory.get_engine()
        assert factory._engine is not None
        factory.dispose()
        assert factory._engine is None

    def test_dispose_idempotent(self):
        """Calling dispose() when no engine exists should not raise."""
        factory = EngineFactory(_sqlite_settings())
        factory.dispose()  # no engine created yet — should be a no-op
        assert factory._engine is None


# ===================================================================
# Test: pool configuration is applied
# ===================================================================


class TestPoolConfiguration:
    """Pool settings from DatabaseSettings are forwarded to the engine."""

    def test_sqlite_uses_static_pool(self):
        factory = EngineFactory(_sqlite_settings())
        engine = factory.get_engine()
        assert isinstance(engine.pool, StaticPool)

    def test_sqlite_connect_args(self):
        """SQLite engine should be created with check_same_thread=False."""
        factory = EngineFactory(_sqlite_settings())
        with patch("db_common.engine.create_engine") as mock_create:
            mock_create.return_value = object()
            factory.get_engine()
            _, kwargs = mock_create.call_args
            assert kwargs["connect_args"] == {"check_same_thread": False}

    def test_postgresql_pool_size_applied(self):
        """Pool settings are forwarded to create_engine for non-SQLite dialects.

        We mock create_engine because the real psycopg driver is not installed.
        """
        settings = _postgresql_settings(pool_size=3, max_overflow=7)
        factory = EngineFactory(settings)
        with patch("db_common.engine.create_engine") as mock_create:
            mock_create.return_value = object()
            factory.get_engine()
            _, kwargs = mock_create.call_args
            assert kwargs["pool_size"] == 3
            assert kwargs["max_overflow"] == 7

    def test_postgresql_default_pool_settings(self):
        """Default pool settings are forwarded for non-SQLite dialects."""
        settings = _postgresql_settings()
        factory = EngineFactory(settings)
        with patch("db_common.engine.create_engine") as mock_create:
            mock_create.return_value = object()
            factory.get_engine()
            _, kwargs = mock_create.call_args
            assert kwargs["pool_size"] == 5
            assert kwargs["max_overflow"] == 10
            assert kwargs["pool_recycle"] == 3600
            assert kwargs["pool_pre_ping"] is True

    def test_sqlite_no_pool_size_kwarg(self):
        """SQLite engine creation should NOT include pool_size/max_overflow kwargs."""
        factory = EngineFactory(_sqlite_settings())
        with patch("db_common.engine.create_engine") as mock_create:
            mock_create.return_value = object()
            factory.get_engine()
            _, kwargs = mock_create.call_args
            assert "pool_size" not in kwargs
            assert "max_overflow" not in kwargs
            assert kwargs["poolclass"] is StaticPool
