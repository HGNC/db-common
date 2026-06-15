"""SessionFactory — sync read-write and read-only session context managers."""

from contextlib import contextmanager
from typing import Generator

from sqlalchemy import event
from sqlalchemy.orm import Session, close_all_sessions, sessionmaker

from db_common.engine import EngineFactory
from db_common.exceptions import ReadOnlySessionError


class SessionFactory:
    """Provide managed SQLAlchemy sessions from an :class:`EngineFactory`.

    * :meth:`get_session` — read-write session; commits on clean exit,
      rolls back on exception.
    * :meth:`get_readonly_session` — read-only session that raises
      :class:`ReadOnlySessionError` if a commit is attempted.
    * :meth:`close_all_sessions` / :meth:`dispose_engine` — cleanup helpers.
    """

    def __init__(self, engine_factory: EngineFactory) -> None:
        self._engine_factory = engine_factory
        self._session_factory = sessionmaker(bind=engine_factory.get_engine())

    # -- Read-write session --------------------------------------------------

    @contextmanager
    def get_session(self) -> Generator[Session]:
        """Yield a read-write session.  Commits on success, rolls back on error."""
        session: Session = self._session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    # -- Read-only session ---------------------------------------------------

    @contextmanager
    def get_readonly_session(self) -> Generator[Session]:
        """Yield a read-only session.  Any commit attempt raises
        :class:`ReadOnlySessionError`."""
        session: Session = self._session_factory()

        @event.listens_for(session, "before_commit")
        def _reject_commit(_sess: Session) -> None:
            raise ReadOnlySessionError(
                "Cannot commit in a read-only session. "
                "Use get_session() for read-write access."
            )

        try:
            yield session
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    # -- Cleanup -------------------------------------------------------------

    def close_all_sessions(self) -> None:
        """Close all sessions in memory (globally)."""
        close_all_sessions()

    def dispose_engine(self) -> None:
        """Dispose the underlying engine via the EngineFactory."""
        self._engine_factory.dispose()
