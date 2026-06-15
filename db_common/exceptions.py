"""Exception hierarchy for db-common.

All database-related exceptions inherit from :class:`DatabaseError`.
"""


class DatabaseError(Exception):
    """Base exception for all db-common errors."""


class ConfigurationError(DatabaseError):
    """Invalid or missing configuration."""


class ConnectionError(DatabaseError):
    """Failed to connect to the database."""


class SessionError(DatabaseError):
    """Error during session management."""


class ReadOnlySessionError(SessionError):
    """Attempted a write operation on a read-only session."""
