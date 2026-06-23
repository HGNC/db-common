# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-06-23

### Added

- **`charset` / `collation` fields on `DatabaseSettings`** (default
  `utf8mb4` / `None`), read from the environment as `DB_CHARSET` /
  `DB_COLLATION` (or `<PREFIX>_CHARSET` / `<PREFIX>_COLLATION` with a custom
  prefix). These configure the connection charset enforced at connect time on
  MySQL.
- **MySQL connect-time charset enforcement.** `EngineFactory` now registers a
  SQLAlchemy `connect`-event listener for MySQL drivers that runs
  `SET NAMES <charset>` (and, when `collation` is set, ` … COLLATE <collation>`)
  on every physical DBAPI connection, so pooled connections are covered.
  PostgreSQL and SQLite are unaffected.
- **PEP 561 `py.typed` marker**, shipped inside the wheel — consumers
  type-checking against db-common now see its real (fully-annotated) types
  instead of `Any`.
- **mypy gate.** `mypy>=1.5` is now part of the `dev` extra, with a
  `[tool.mypy] strict = true` configuration; `uv run mypy db_common/` reports
  0 errors. Local-only — db-common remains CI-workflow-free.

### Changed

- **Behavior change for MySQL consumers:** connections now enforce
  `SET NAMES utf8mb4` (configurable) at connect time. Previously db-common set
  no charset and relied on the server default. This affects every MySQL driver
  (`mysql+mysqldb`, `mysql+pymysql`).

### Notes

- The public API (`db_common.__all__`) is **unchanged** — `charset`/`collation`
  are fields on `DatabaseSettings`, and charset enforcement is a private
  connect-time listener. `get_url()` output is byte-for-byte unchanged.
- `db_common/py.typed` is included in the built wheel (verified by
  `tests/test_packaging.py::test_py_typed_in_wheel`).

[0.2.0]: https://github.com/HGNC/db-common/releases/tag/v0.2.0
