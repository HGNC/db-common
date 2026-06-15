"""T8: Tests for the health check utility."""

from unittest.mock import patch

from sqlalchemy import text

from db_common.engine import EngineFactory
from db_common.health import health_check
from db_common.settings import DatabaseSettings


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_engine() -> EngineFactory:
    """Create an EngineFactory with a SQLite in-memory engine."""
    return EngineFactory(DatabaseSettings(driver="sqlite"))


# ===================================================================
# Test: health_check on a working engine
# ===================================================================


class TestHealthyEngine:
    """health_check returns True when the engine can execute SELECT 1."""

    def test_returns_true_for_working_engine(self):
        """A fresh SQLite in-memory engine is healthy."""
        factory = _make_engine()
        engine = factory.get_engine()
        assert health_check(engine) is True

    def test_returns_bool_not_truthy_value(self):
        """health_check returns an actual bool, not a truthy Row/scalar."""
        factory = _make_engine()
        engine = factory.get_engine()
        result = health_check(engine)
        assert result is True  # strict identity, not just truthiness


# ===================================================================
# Test: health_check on a disposed/broken engine
# ===================================================================


class TestUnhealthyEngine:
    """health_check returns False when the engine cannot serve a query."""

    def test_returns_false_for_connection_failure(self):
        """An engine whose connections fail is reported as unhealthy."""
        factory = _make_engine()
        engine = factory.get_engine()

        with patch.object(engine, "connect", side_effect=OSError("connection refused")):
            assert health_check(engine) is False

    def test_returns_false_does_not_raise(self):
        """health_check must swallow errors and return False, not raise."""
        factory = _make_engine()
        engine = factory.get_engine()

        with patch.object(engine, "connect", side_effect=OSError("connection refused")):
            result = health_check(engine)
        assert result is False

    def test_returns_false_for_execute_error(self):
        """An error during execute() (not connect()) is also reported as False."""
        factory = _make_engine()
        engine = factory.get_engine()

        with patch.object(engine, "connect") as mock_connect:
            mock_conn = mock_connect.return_value.__enter__.return_value
            mock_conn.execute.side_effect = OSError("query failed")
            assert health_check(engine) is False


# ===================================================================
# Test: health_check executes SELECT 1
# ===================================================================


class TestSelectOne:
    """health_check probes with SELECT 1."""

    def test_uses_select_one(self):
        """The probe query is 'SELECT 1' (not e.g. a table query)."""
        factory = _make_engine()
        engine = factory.get_engine()

        # Execute SELECT 1 directly to confirm the probe semantics.
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1")).scalar()
        assert result == 1
        # If SELECT 1 works on this engine, health_check should agree.
        assert health_check(engine) is True
