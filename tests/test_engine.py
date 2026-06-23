"""T4: Tests for EngineFactory — thread-safe singleton engine creation from settings."""

import threading
from unittest.mock import Mock, patch

from sqlalchemy import StaticPool, text

from db_common.engine import EngineFactory, _set_connection_charset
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


def _mysql_settings(**overrides) -> DatabaseSettings:
    """Create DatabaseSettings configured for a (fake) MySQL connection."""
    defaults = {
        "driver": "mysql+pymysql",
        "host": "localhost",
        "port": 3306,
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


# ===================================================================
# Test: MySQL charset enforcement (SET NAMES on connect)
# ===================================================================


class TestCharsetEnforcement:
    """EngineFactory enforces `SET NAMES <charset>` on MySQL connect events.

    PostgreSQL and SQLite register no connect listener — the charset field is
    simply ignored for them.
    """

    # -- (a) the module-level helper issues the right statement -------------

    def test_set_connection_charset_runs_set_names(self):
        conn = Mock()
        _set_connection_charset(conn, "utf8mb4")
        conn.cursor.assert_called_once()
        cursor = conn.cursor.return_value
        cursor.execute.assert_called_once_with("SET NAMES utf8mb4")
        cursor.close.assert_called_once()

    def test_set_connection_charset_without_collation_no_collate(self):
        conn = Mock()
        _set_connection_charset(conn, "utf8mb4")
        executed = conn.cursor.return_value.execute.call_args[0][0]
        assert "COLLATE" not in executed

    # -- (b) collation is appended as ` COLLATE <collation>` ----------------

    def test_set_connection_charset_with_collation(self):
        conn = Mock()
        _set_connection_charset(conn, "utf8mb4", collation="utf8mb4_unicode_ci")
        cursor = conn.cursor.return_value
        cursor.execute.assert_called_once_with("SET NAMES utf8mb4 COLLATE utf8mb4_unicode_ci")
        cursor.close.assert_called_once()

    # -- (c) a MySQL EngineFactory registers a `connect` listener -----------

    def test_mysql_factory_registers_connect_listener(self):
        sentinel = object()
        settings = _mysql_settings()
        factory = EngineFactory(settings)
        with patch("db_common.engine.create_engine", return_value=sentinel) as mock_create, \
             patch("db_common.engine.event") as mock_event:
            factory.get_engine()
            mock_create.assert_called_once()
            # A `connect` listener was registered against the created engine.
            connect_calls = [
                call for call in mock_event.listens_for.call_args_list
                if len(call.args) >= 2 and call.args[1] == "connect"
            ]
            assert len(connect_calls) == 1
            assert connect_calls[0].args[0] is sentinel

    def test_mysql_factory_listener_calls_set_names_with_settings_charset(self):
        """The registered connect handler enforces the configured charset/collation."""
        sentinel = object()
        settings = _mysql_settings(charset="latin1", collation="latin1_swedish_ci")
        factory = EngineFactory(settings)
        with patch("db_common.engine.create_engine", return_value=sentinel), \
             patch("db_common.engine.event") as mock_event:
            factory.get_engine()
            # event.listens_for(...) is used as a decorator — the handler is the
            # single positional return value passed back to the decorator call.
            decorator = mock_event.listens_for.return_value
            assert decorator.call_count == 1
            handler = decorator.call_args[0][0]

            fake_dbapi_conn = Mock()
            handler(fake_dbapi_conn, Mock())
            fake_dbapi_conn.cursor.return_value.execute.assert_called_once_with(
                "SET NAMES latin1 COLLATE latin1_swedish_ci"
            )

    # -- (d) PostgreSQL and SQLite register NO `connect` listener -----------

    def test_postgresql_factory_registers_no_connect_listener(self):
        settings = _postgresql_settings()
        factory = EngineFactory(settings)
        with patch("db_common.engine.create_engine", return_value=object()), \
             patch("db_common.engine.event") as mock_event:
            factory.get_engine()
            connect_calls = [
                call for call in mock_event.listens_for.call_args_list
                if len(call.args) >= 2 and call.args[1] == "connect"
            ]
            assert connect_calls == []

    def test_sqlite_factory_registers_no_connect_listener(self):
        factory = EngineFactory(_sqlite_settings())
        with patch("db_common.engine.create_engine", return_value=object()), \
             patch("db_common.engine.event") as mock_event:
            factory.get_engine()
            connect_calls = [
                call for call in mock_event.listens_for.call_args_list
                if len(call.args) >= 2 and call.args[1] == "connect"
            ]
            assert connect_calls == []
