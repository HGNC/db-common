"""T6: Tests for base model classes — DeclarativeBase and TimestampMixin."""

import time
from datetime import datetime

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from db_common.base import DeclarativeBase, TimestampMixin
from db_common.engine import EngineFactory
from db_common.session import SessionFactory
from db_common.settings import DatabaseSettings


# ---------------------------------------------------------------------------
# Test models (module-level so SQLAlchemy's registry/metadata are stable)
# ---------------------------------------------------------------------------


class Widget(DeclarativeBase):
    """A plain model — no timestamp mixin."""

    __tablename__ = "widgets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))


class TimestampedWidget(TimestampMixin, DeclarativeBase):
    """A model that uses TimestampMixin."""

    __tablename__ = "timestamped_widgets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_session_factory() -> SessionFactory:
    """Create a fresh SQLite in-memory engine with all tables created."""
    factory = EngineFactory(DatabaseSettings(driver="sqlite"))
    DeclarativeBase.metadata.create_all(factory.get_engine())
    return SessionFactory(factory)


# ===================================================================
# Test: DeclarativeBase
# ===================================================================


class TestDeclarativeBase:
    """Subclassing DeclarativeBase produces a real mapped model with a table."""

    def test_subclass_has_table(self):
        """A DeclarativeBase subclass gets a __table__ with the declared columns."""
        assert Widget.__tablename__ == "widgets"
        assert Widget.__table__ is not None
        column_names = {c.name for c in Widget.__table__.columns}
        assert "id" in column_names
        assert "name" in column_names

    def test_subclass_shares_metadata(self):
        """All DeclarativeBase subclasses share one metadata/registry."""
        assert Widget.__table__.metadata is DeclarativeBase.metadata
        assert TimestampedWidget.__table__.metadata is DeclarativeBase.metadata

    def test_model_persists_via_session(self):
        """A DeclarativeBase model can be inserted and read back via a session."""
        sf = _make_session_factory()
        with sf.get_session() as session:
            session.add(Widget(id=1, name="gadget"))

        with sf.get_session() as session:
            row = session.get(Widget, 1)
            assert row is not None
            assert row.name == "gadget"


# ===================================================================
# Test: TimestampMixin
# ===================================================================


class TestTimestampMixin:
    """TimestampMixin adds created_at and updated_at columns."""

    def test_has_timestamp_columns(self):
        """A model using TimestampMixin has created_at and updated_at columns."""
        column_names = {c.name for c in TimestampedWidget.__table__.columns}
        assert "created_at" in column_names
        assert "updated_at" in column_names

    def test_plain_model_has_no_timestamp_columns(self):
        """A plain DeclarativeBase model does NOT get timestamp columns."""
        column_names = {c.name for c in Widget.__table__.columns}
        assert "created_at" not in column_names
        assert "updated_at" not in column_names

    def test_created_at_set_on_insert(self):
        """created_at is populated automatically on insert."""
        sf = _make_session_factory()
        with sf.get_session() as session:
            session.add(TimestampedWidget(id=1, name="thing"))

        with sf.get_session() as session:
            row = session.get(TimestampedWidget, 1)
            assert row.created_at is not None
            assert isinstance(row.created_at, datetime)

    def test_updated_at_set_on_insert(self):
        """updated_at is also populated on insert (so it is never null)."""
        sf = _make_session_factory()
        with sf.get_session() as session:
            session.add(TimestampedWidget(id=1, name="thing"))

        with sf.get_session() as session:
            row = session.get(TimestampedWidget, 1)
            assert row.updated_at is not None
            assert isinstance(row.updated_at, datetime)

    def test_updated_at_auto_refreshes_on_update(self):
        """Changing a non-timestamp column auto-refreshes updated_at (onupdate)."""
        sf = _make_session_factory()
        with sf.get_session() as session:
            session.add(TimestampedWidget(id=1, name="v1"))

        with sf.get_session() as session:
            row = session.get(TimestampedWidget, 1)
            original_updated = row.updated_at

        # Sleep past SQLite's second-precision clock so the new value differs.
        time.sleep(1.1)

        # Mutate a DIFFERENT column — onupdate=func.now() should bump updated_at.
        with sf.get_session() as session:
            row = session.get(TimestampedWidget, 1)
            row.name = "v2"

        with sf.get_session() as session:
            row = session.get(TimestampedWidget, 1)
            assert row.updated_at != original_updated


# ===================================================================
# Test: touch()
# ===================================================================


class TestTouch:
    """touch() updates updated_at."""

    def test_touch_updates_updated_at(self):
        """Calling touch() bumps updated_at to a later value that persists."""
        sf = _make_session_factory()
        with sf.get_session() as session:
            session.add(TimestampedWidget(id=1, name="v1"))

        # Capture the original updated_at, then touch() in a new transaction.
        with sf.get_session() as session:
            row = session.get(TimestampedWidget, 1)
            original_updated = row.updated_at
            assert original_updated is not None
            row.touch()

        with sf.get_session() as session:
            row = session.get(TimestampedWidget, 1)
            assert row.updated_at != original_updated
            assert isinstance(row.updated_at, datetime)

    def test_touch_does_not_change_created_at(self):
        """touch() only affects updated_at, not created_at."""
        sf = _make_session_factory()
        with sf.get_session() as session:
            session.add(TimestampedWidget(id=1, name="v1"))

        with sf.get_session() as session:
            row = session.get(TimestampedWidget, 1)
            original_created = row.created_at
            row.touch()

        with sf.get_session() as session:
            row = session.get(TimestampedWidget, 1)
            assert row.created_at == original_created
