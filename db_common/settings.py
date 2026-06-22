"""DatabaseSettings, DatabaseDriver enum, and ConnectionPoolSettings."""

from enum import StrEnum

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class DatabaseDriver(StrEnum):
    """Supported SQLAlchemy database drivers (sync).

    Each member's value is the SQLAlchemy driver string.
    Use the ``sync_driver`` property (which just returns ``self.value``)
    when resolving the driver for engine creation.
    """

    POSTGRESQL_PSYCOPG = "postgresql+psycopg"
    MYSQL_MYSQLCLIENT = "mysql+mysqldb"
    MYSQL_PYMYSQL = "mysql+pymysql"
    SQLITE = "sqlite"

    @property
    def sync_driver(self) -> str:
        """Return the SQLAlchemy sync driver string for this backend."""
        return self.value


class ConnectionPoolSettings(BaseModel):
    """Connection-pool configuration (pure pydantic model — no env reading)."""

    pool_size: int = Field(default=5, description="Connection pool size.")
    max_overflow: int = Field(default=10, description="Max overflow connections beyond pool_size.")
    pool_recycle: int = Field(default=3600, description="Recycle connections after this many seconds.")
    pool_pre_ping: bool = Field(default=True, description="Test connections before checkout.")


class DatabaseSettings(BaseSettings):
    """Connection and pooling settings for a SQLAlchemy database engine.

    Supports PostgreSQL (psycopg), MySQL (mysqlclient / pymysql), and SQLite.

    Environment variables are read with a configurable prefix (default ``DB_``).
    Override the prefix by passing ``_env_prefix="MYAPP_"`` at construction time.
    """

    model_config = SettingsConfigDict(env_prefix="DB_")

    # -- Driver / dialect ---------------------------------------------------
    driver: str = Field(
        default="postgresql+psycopg",
        description="SQLAlchemy driver string, e.g. 'postgresql+psycopg', 'mysql+pymysql', 'sqlite'.",
    )

    # -- Connection fields (required for non-SQLite) -------------------------
    host: str | None = Field(default=None, description="Database host.")
    port: int | None = Field(default=None, description="Database port.")
    username: str | None = Field(default=None, description="Database user.")
    password: str | None = Field(default=None, description="Database password.")
    database: str | None = Field(default=None, description="Database name.")

    # -- Pooling defaults ----------------------------------------------------
    pool_size: int = Field(default=5, description="Connection pool size.")
    max_overflow: int = Field(default=10, description="Max overflow connections beyond pool_size.")
    pool_recycle: int = Field(default=3600, description="Recycle connections after this many seconds.")
    pool_pre_ping: bool = Field(default=True, description="Test connections before checkout.")

    # -- Charset / collation (MySQL connect-time) ----------------------------
    charset: str = Field(default="utf8mb4", description="Connection charset enforced at connect time (MySQL only).")
    collation: str | None = Field(
        default=None, description="Optional connection collation enforced at connect time (MySQL only)."
    )

    # -- Validation ----------------------------------------------------------

    @field_validator("host", "username", "password", "database", mode="after")
    @classmethod
    def _require_for_non_sqlite(cls, v: str | None, info) -> str | None:
        """Non-SQLite drivers must supply host, username, password, and database."""
        if v is None and info.data.get("driver") != "sqlite":
            raise ValueError(f"{info.field_name} is required for non-SQLite drivers")
        return v

    # -- URL builder ---------------------------------------------------------

    def get_url(self) -> URL:
        """Build a SQLAlchemy :class:`~sqlalchemy.engine.URL` from the settings.

        For ``sqlite`` driver, returns ``sqlite:///:memory:``.
        """
        if self.driver == "sqlite":
            return URL.create(drivername="sqlite", database=":memory:")

        return URL.create(
            drivername=self.driver,
            username=self.username,
            password=self.password,
            host=self.host,
            port=self.port,
            database=self.database,
        )
