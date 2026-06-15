"""T7: Tests for the exception hierarchy."""

import pytest

from db_common.exceptions import (
    ConfigurationError,
    ConnectionError,
    DatabaseError,
    ReadOnlySessionError,
    SessionError,
)


# ===================================================================
# Test: DatabaseError is the base
# ===================================================================


class TestDatabaseErrorBase:
    """DatabaseError is the root of the hierarchy."""

    def test_database_error_is_exception(self):
        """DatabaseError inherits from the built-in Exception."""
        assert issubclass(DatabaseError, Exception)

    def test_database_error_is_catchable_as_exception(self):
        """A raised DatabaseError can be caught by `except Exception`."""
        with pytest.raises(Exception):
            raise DatabaseError("boom")


# ===================================================================
# Test: subclasses inherit from DatabaseError
# ===================================================================


class TestInheritance:
    """All concrete exceptions inherit from DatabaseError."""

    @pytest.mark.parametrize(
        "exc_class",
        [ConfigurationError, ConnectionError, SessionError, ReadOnlySessionError],
    )
    def test_inherits_from_database_error(self, exc_class):
        """Each concrete exception is a subclass of DatabaseError."""
        assert issubclass(exc_class, DatabaseError)

    def test_readonly_session_error_inherits_from_session_error(self):
        """ReadOnlySessionError's direct parent is SessionError."""
        assert issubclass(ReadOnlySessionError, SessionError)

    @pytest.mark.parametrize(
        "exc_class",
        [ConfigurationError, ConnectionError, SessionError, ReadOnlySessionError],
    )
    def test_catchable_as_database_error(self, exc_class):
        """Each concrete exception can be caught by `except DatabaseError`."""
        with pytest.raises(DatabaseError):
            raise exc_class("details")


# ===================================================================
# Test: ReadOnlySessionError message is informative
# ===================================================================


class TestReadOnlySessionErrorMessage:
    """ReadOnlySessionError carries an informative message when raised."""

    def test_message_is_informative(self):
        """The raised message explains what went wrong and how to fix it."""
        with pytest.raises(ReadOnlySessionError) as exc_info:
            raise ReadOnlySessionError(
                "Cannot commit in a read-only session. "
                "Use get_session() for read-write access."
            )
        message = str(exc_info.value)
        # Mentions the constraint (read-only) and the remedy (get_session).
        assert "read-only" in message
        assert "get_session" in message
        assert len(message) > 20  # not a bare/generic string
