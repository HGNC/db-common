"""T2+T3: Tests for DatabaseSettings, DatabaseDriver, and ConnectionPoolSettings."""

import os
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from db_common.settings import ConnectionPoolSettings, DatabaseDriver, DatabaseSettings


# ---------------------------------------------------------------------------
# Helper: construct settings without touching real env vars
# ---------------------------------------------------------------------------


def _make_settings(**overrides):
    """Create DatabaseSettings with sensible defaults for testing."""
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
# Test: constructing with defaults (all required fields provided)
# ===================================================================

class TestDefaults:
    """Settings constructed with explicit values."""

    def test_basic_construction(self):
        settings = _make_settings()
        assert settings.host == "localhost"
        assert settings.port == 5432
        assert settings.username == "testuser"
        assert settings.password == "testpass"
        assert settings.database == "testdb"
        assert settings.driver == "postgresql+psycopg"

    def test_default_pool_settings(self):
        settings = _make_settings()
        assert settings.pool_size == 5
        assert settings.max_overflow == 10
        assert settings.pool_recycle == 3600
        assert settings.pool_pre_ping is True

    def test_default_env_prefix(self):
        """Default env_prefix should be 'DB_'."""
        assert DatabaseSettings.model_config["env_prefix"] == "DB_"


# ===================================================================
# Test: building PostgreSQL URL
# ===================================================================

class TestPostgreSQLURL:
    def test_postgresql_url_with_psycopg(self):
        settings = _make_settings(driver="postgresql+psycopg")
        url = settings.get_url()
        assert url.render_as_string(hide_password=False) == "postgresql+psycopg://testuser:testpass@localhost:5432/testdb"

    def test_postgresql_url_with_password_special_chars(self):
        settings = _make_settings(password="p@ss:w0rd/encoded")
        url = settings.get_url()
        # URL should have the password percent-encoded
        url_str = str(url)
        assert "testuser:" in url_str
        assert "@localhost:5432/testdb" in url_str


# ===================================================================
# Test: building MySQL URL
# ===================================================================

class TestMySQLURL:
    def test_mysql_url_with_mysqldb(self):
        settings = _make_settings(
            driver="mysql+pymysql",
            host="db.example.com",
            port=3306,
            username="root",
            password="secret",
            database="mydb",
        )
        url = settings.get_url()
        assert url.render_as_string(hide_password=False) == "mysql+pymysql://root:secret@db.example.com:3306/mydb"

    def test_mysql_url_with_mysqlclient(self):
        settings = _make_settings(driver="mysql+mysqldb")
        url = settings.get_url()
        assert str(url).startswith("mysql+mysqldb://")


# ===================================================================
# Test: custom env-prefix
# ===================================================================

class TestCustomEnvPrefix:
    def test_custom_prefix_via_constructor(self):
        """DatabaseSettings must accept _env_prefix to override the default."""
        with patch.dict(os.environ, {
            "MYAPP_HOST": "envhost",
            "MYAPP_PORT": "3307",
            "MYAPP_USERNAME": "envuser",
            "MYAPP_PASSWORD": "envpass",
            "MYAPP_DATABASE": "envdb",
            "MYAPP_DRIVER": "mysql+pymysql",
        }):
            settings = DatabaseSettings(_env_prefix="MYAPP_")
            assert settings.host == "envhost"
            assert settings.port == 3307


# ===================================================================
# Test: pool settings override
# ===================================================================

class TestPoolSettings:
    def test_custom_pool_settings(self):
        settings = _make_settings(pool_size=20, max_overflow=30, pool_recycle=1800, pool_pre_ping=False)
        assert settings.pool_size == 20
        assert settings.max_overflow == 30
        assert settings.pool_recycle == 1800
        assert settings.pool_pre_ping is False


# ===================================================================
# T1: charset / collation fields (MySQL connect-time enforcement config)
# ===================================================================

class TestCharset:
    """charset (default utf8mb4) + optional collation on DatabaseSettings.

    These are connection-time enforcement knobs for MySQL; they must NOT leak
    into get_url() (enforcement happens via a connect-event listener in T2).
    """

    def test_charset_default_is_utf8mb4(self):
        settings = DatabaseSettings(driver="sqlite")
        assert settings.charset == "utf8mb4"

    def test_collation_default_is_none(self):
        settings = DatabaseSettings(driver="sqlite")
        assert settings.collation is None

    def test_charset_override_via_constructor_round_trips(self):
        settings = _make_settings(charset="latin1")
        assert settings.charset == "latin1"

    def test_collation_override_via_constructor_round_trips(self):
        settings = _make_settings(collation="utf8mb4_unicode_ci")
        assert settings.collation == "utf8mb4_unicode_ci"

    def test_charset_env_override_default_prefix(self):
        with patch.dict(os.environ, {"DB_CHARSET": "latin1"}):
            settings = DatabaseSettings(driver="sqlite")
            assert settings.charset == "latin1"

    def test_collation_env_override_default_prefix(self):
        with patch.dict(os.environ, {"DB_COLLATION": "utf8mb4_unicode_ci"}):
            settings = DatabaseSettings(driver="sqlite")
            assert settings.collation == "utf8mb4_unicode_ci"

    def test_charset_env_override_custom_prefix(self):
        with patch.dict(os.environ, {"MYAPP_CHARSET": "latin1"}):
            settings = DatabaseSettings(driver="sqlite", _env_prefix="MYAPP_")
            assert settings.charset == "latin1"

    def test_collation_env_override_custom_prefix(self):
        with patch.dict(os.environ, {"MYAPP_COLLATION": "latin1_swedish_ci"}):
            settings = DatabaseSettings(driver="sqlite", _env_prefix="MYAPP_")
            assert settings.collation == "latin1_swedish_ci"

    def test_mysql_url_does_not_include_charset_query_param(self):
        """Regression: charset is connect-time, not a URL query param —
        get_url() output must stay byte-for-byte unchanged."""
        settings = _make_settings(
            driver="mysql+pymysql",
            host="db.example.com",
            port=3306,
            username="root",
            password="secret",
            database="mydb",
            charset="utf8mb4",
            collation="utf8mb4_unicode_ci",
        )
        url_str = settings.get_url().render_as_string(hide_password=False)
        assert "charset=" not in url_str
        assert "collation=" not in url_str

    # -- format validation (fail-fast on misconfiguration) -----------------
    # charset/collation are interpolated into `SET NAMES` (MySQL DBAPIs don't
    # bind the charset/collation name as a parameter), so anything outside the
    # identifier alphabet must be rejected at config-load — not surface as an
    # opaque SQL syntax error at connect time.

    def test_charset_rejects_sql_injection_style_value(self):
        with pytest.raises(ValidationError):
            _make_settings(charset="utf8mb4; DROP TABLE x")

    def test_charset_rejects_whitespace(self):
        with pytest.raises(ValidationError):
            _make_settings(charset="utf8 mb4")

    def test_charset_rejects_empty_string(self):
        with pytest.raises(ValidationError):
            _make_settings(charset="")

    def test_collation_rejects_quote_semicolon_value(self):
        with pytest.raises(ValidationError):
            _make_settings(collation="utf8mb4'; --")

    def test_collation_allows_none(self):
        """collation is Optional — None must still pass validation."""
        settings = _make_settings(collation=None)
        assert settings.collation is None

    def test_charset_accepts_real_mysql_identifiers(self):
        """Regression: real charset/collation names are alphanumeric + underscore."""
        settings = _make_settings(charset="utf8mb3", collation="utf8mb4_0900_ai_ci")
        assert settings.charset == "utf8mb3"
        assert settings.collation == "utf8mb4_0900_ai_ci"


# ===================================================================
# Test: validation errors on missing required fields for non-SQLite
# ===================================================================

class TestValidationErrors:
    def test_missing_host_raises(self):
        with pytest.raises(ValidationError, match="host"):
            DatabaseSettings(
                driver="postgresql+psycopg",
                port=5432,
                username="u",
                password="p",
                database="db",
                # host omitted
            )

    def test_missing_database_raises(self):
        with pytest.raises(ValidationError, match="database"):
            DatabaseSettings(
                driver="postgresql+psycopg",
                host="localhost",
                port=5432,
                username="u",
                password="p",
                # database omitted
            )

    def test_sqlite_no_required_fields(self):
        """SQLite in-memory should not require host/port/username/password/database."""
        settings = DatabaseSettings(driver="sqlite")
        assert settings.driver == "sqlite"
        url = settings.get_url()
        assert str(url) == "sqlite:///:memory:"


# ===================================================================
# T3: DatabaseDriver enum
# ===================================================================

class TestDatabaseDriver:
    """DatabaseDriver enum — values and sync driver string resolution."""

    def test_enum_has_postgresql_psycopg(self):
        assert DatabaseDriver.POSTGRESQL_PSYCOPG.value == "postgresql+psycopg"

    def test_enum_has_mysql_mysqlclient(self):
        assert DatabaseDriver.MYSQL_MYSQLCLIENT.value == "mysql+mysqldb"

    def test_enum_has_mysql_pymysql(self):
        assert DatabaseDriver.MYSQL_PYMYSQL.value == "mysql+pymysql"

    def test_enum_has_sqlite(self):
        assert DatabaseDriver.SQLITE.value == "sqlite"

    def test_postgresql_psycopg_sync_driver_string(self):
        assert DatabaseDriver.POSTGRESQL_PSYCOPG.sync_driver == "postgresql+psycopg"

    def test_mysql_mysqlclient_sync_driver_string(self):
        assert DatabaseDriver.MYSQL_MYSQLCLIENT.sync_driver == "mysql+mysqldb"

    def test_mysql_pymysql_sync_driver_string(self):
        assert DatabaseDriver.MYSQL_PYMYSQL.sync_driver == "mysql+pymysql"

    def test_sqlite_sync_driver_string(self):
        assert DatabaseDriver.SQLITE.sync_driver == "sqlite"

    def test_all_variants_covered(self):
        """Ensure no enum members are missing from tests."""
        expected = {"POSTGRESQL_PSYCOPG", "MYSQL_MYSQLCLIENT", "MYSQL_PYMYSQL", "SQLITE"}
        actual = {m.name for m in DatabaseDriver}
        assert actual == expected


# ===================================================================
# T3: ConnectionPoolSettings
# ===================================================================

class TestConnectionPoolSettings:
    """ConnectionPoolSettings — pool configuration model."""

    def test_defaults(self):
        pool = ConnectionPoolSettings()
        assert pool.pool_size == 5
        assert pool.max_overflow == 10
        assert pool.pool_recycle == 3600
        assert pool.pool_pre_ping is True

    def test_custom_values(self):
        pool = ConnectionPoolSettings(
            pool_size=20, max_overflow=30, pool_recycle=1800, pool_pre_ping=False
        )
        assert pool.pool_size == 20
        assert pool.max_overflow == 30
        assert pool.pool_recycle == 1800
        assert pool.pool_pre_ping is False
