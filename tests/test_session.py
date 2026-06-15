"""T5: Tests for SessionFactory — read-write and read-only session context managers."""

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from db_common.engine import EngineFactory
from db_common.exceptions import ReadOnlySessionError
from db_common.session import SessionFactory
from db_common.settings import DatabaseSettings


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _sqlite_settings(**overrides) -> DatabaseSettings:
    """Create DatabaseSettings configured for SQLite in-memory."""
    defaults = {"driver": "sqlite"}
    defaults.update(overrides)
    return DatabaseSettings(**defaults)


def _make_factory() -> EngineFactory:
    """Create an EngineFactory with SQLite in-memory settings."""
    return EngineFactory(_sqlite_settings())


# ===================================================================
# Test: get_session() yields a session and commits on success
# ===================================================================


class TestGetSession:
    """get_session() is a context manager that yields a session and commits."""

    def test_yields_session(self):
        """get_session() yields an active SQLAlchemy Session."""
        factory = _make_factory()
        sf = SessionFactory(factory)
        with sf.get_session() as session:
            assert isinstance(session, Session)

    def test_commit_on_success(self):
        """Session commits automatically when the context block exits normally."""
        factory = _make_factory()
        sf = SessionFactory(factory)

        # Create a table inside the session
        with sf.get_session() as session:
            session.execute(
                text("CREATE TABLE test_commit (id INTEGER PRIMARY KEY, val TEXT)")
            )
            session.execute(text("INSERT INTO test_commit (id, val) VALUES (1, 'hello')"))

        # If committed, a new session should see the data
        with sf.get_session() as session:
            result = session.execute(text("SELECT val FROM test_commit WHERE id = 1"))
            assert result.scalar() == "hello"

    def test_session_is_closed_after_context(self):
        """After the context exits, the session releases its connection."""
        factory = _make_factory()
        sf = SessionFactory(factory)
        with sf.get_session() as session:
            pass
        assert not session.in_transaction()


# ===================================================================
# Test: rollback on exception
# ===================================================================


class TestRollbackOnException:
    """get_session() rolls back when an exception occurs inside the block."""

    def test_rollback_on_exception(self):
        factory = _make_factory()
        sf = SessionFactory(factory)

        # Create the table first
        with sf.get_session() as session:
            session.execute(
                text("CREATE TABLE test_rollback (id INTEGER PRIMARY KEY, val TEXT)")
            )

        # Insert in a failing session — simulate an error
        try:
            with sf.get_session() as session:
                session.execute(text("INSERT INTO test_rollback (id, val) VALUES (1, 'bad')"))
                raise RuntimeError("simulated error")
        except RuntimeError:
            pass  # expected

        # Data should NOT be visible
        with sf.get_session() as session:
            result = session.execute(text("SELECT COUNT(*) FROM test_rollback"))
            assert result.scalar() == 0

    def test_exception_propagates(self):
        """The original exception should propagate after rollback."""
        factory = _make_factory()
        sf = SessionFactory(factory)

        with sf.get_session() as session:
            session.execute(text("CREATE TABLE test_exc (id INTEGER PRIMARY KEY)"))

        caught = False
        try:
            with sf.get_session() as session:
                session.execute(text("INSERT INTO test_exc (id) VALUES (1)"))
                raise RuntimeError("boom")
        except RuntimeError as e:
            caught = True
            assert str(e) == "boom"
        assert caught, "RuntimeError should have propagated"


# ===================================================================
# Test: get_readonly_session() prevents writes
# ===================================================================


class TestGetReadonlySession:
    """get_readonly_session() raises ReadOnlySessionError on commit attempts."""

    def test_yields_session(self):
        """get_readonly_session() yields an active SQLAlchemy Session."""
        factory = _make_factory()
        sf = SessionFactory(factory)
        with sf.get_readonly_session() as session:
            assert isinstance(session, Session)

    def test_read_only_session_can_read(self):
        """A read-only session can execute SELECT queries."""
        factory = _make_factory()
        sf = SessionFactory(factory)

        with sf.get_session() as session:
            session.execute(text("CREATE TABLE test_ro (id INTEGER PRIMARY KEY, val TEXT)"))
            session.execute(text("INSERT INTO test_ro (id, val) VALUES (1, 'data')"))

        with sf.get_readonly_session() as session:
            result = session.execute(text("SELECT val FROM test_ro WHERE id = 1"))
            assert result.scalar() == "data"

    def test_read_only_session_rejects_commit(self):
        """Committing a write in a read-only session raises ReadOnlySessionError."""
        factory = _make_factory()
        sf = SessionFactory(factory)

        # Create the table in a writable session
        with sf.get_session() as session:
            session.execute(text("CREATE TABLE test_ro_reject (id INTEGER PRIMARY KEY, val TEXT)"))

        with pytest.raises(ReadOnlySessionError, match="read-only session"):
            with sf.get_readonly_session() as session:
                session.execute(text("INSERT INTO test_ro_reject (id, val) VALUES (1, 'sneaky')"))
                session.commit()

    def test_readonly_session_is_closed_after_context(self):
        """After the context exits, the session releases its connection."""
        factory = _make_factory()
        sf = SessionFactory(factory)
        with sf.get_readonly_session() as session:
            pass
        assert not session.in_transaction()


# ===================================================================
# Test: close_all_sessions() cleanup
# ===================================================================


class TestCleanup:
    """close_all_sessions() and dispose_engine() clean up resources."""

    def test_close_all_sessions(self):
        """close_all_sessions() closes tracked sessions."""
        factory = _make_factory()
        sf = SessionFactory(factory)

        with sf.get_session() as session:
            session.execute(text("SELECT 1"))

        # After the session context exits, close_all_sessions should work
        sf.close_all_sessions()
        # No exception = success

    def test_dispose_engine(self):
        """dispose_engine() delegates to the engine factory's dispose()."""
        factory = _make_factory()
        sf = SessionFactory(factory)

        # Ensure engine is created
        engine = factory.get_engine()
        assert factory._engine is not None

        sf.dispose_engine()
        assert factory._engine is None
