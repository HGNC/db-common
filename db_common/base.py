"""Base model classes — DeclarativeBase and TimestampMixin."""

from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import DeclarativeBase as _DeclarativeBase, Mapped, mapped_column


class DeclarativeBase(_DeclarativeBase):
    """Base class for all db-common declarative models (plain SQLAlchemy).

    Consumers subclass this to define mapped models.  All subclasses share a
    single :class:`~sqlalchemy.MetaData` / registry, so
    ``DeclarativeBase.metadata.create_all(engine)`` creates every table.
    """


class TimestampMixin:
    """Mixin adding ``created_at`` and ``updated_at`` timestamp columns.

    Use by listing it before :class:`DeclarativeBase` in the bases::

        class MyModel(TimestampMixin, DeclarativeBase):
            __tablename__ = "my_model"
            ...

    ``created_at`` and ``updated_at`` default to the database's current time
    (``func.now()``); ``updated_at`` is also refreshed automatically on UPDATE
    via ``onupdate``.  Call :meth:`touch` to bump ``updated_at`` explicitly.
    """

    created_at: Mapped[datetime] = mapped_column(default=func.now())
    updated_at: Mapped[datetime] = mapped_column(default=func.now(), onupdate=func.now())

    def touch(self) -> None:
        """Set ``updated_at`` to the current time (local now)."""
        self.updated_at = datetime.now()
