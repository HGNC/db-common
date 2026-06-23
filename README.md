# db-common

Shared database infrastructure library for SQLAlchemy-based ORMs.

`db-common` extracts the database plumbing that every ORM in this repo
re-implements on its own — connection **settings**, engine creation with
**connection pooling**, **session management** (read-write *and* read-only),
**base model** classes, a small **exception hierarchy**, and a **health
check** — into one pure-SQLAlchemy package. Each consumer ORM keeps its own
domain models and config prefix; `db-common` provides the stable foundation
underneath.

- **Sync only in v1** — PostgreSQL (psycopg), MySQL (mysqlclient / pymysql),
  and SQLite are supported. Async is deliberately out of scope for now.
- **No SQLModel dependency** — `db-common` stays pure SQLAlchemy so it can be
  shared by ORMs that use SQLModel and ORMs that do not.
- **Python ≥ 3.13**, SQLAlchemy ≥ 2.0, pydantic ≥ 2.0, pydantic-settings ≥ 2.0.

## Installation

```bash
uv add db-common            # if published to your index
```

Or, from this monorepo, add the path as a dependency and `uv sync`.

Runtime driver packages (`psycopg`, `mysqlclient`/`pymysql`, ...) are
**consumer** dependencies — `db-common` never imports them, so you only pay
for the driver you actually use.

db-common ships a PEP 561 `py.typed` marker, so consumers type-checking against
it see its real (fully-annotated) types rather than `Any`. The library itself
passes `mypy --strict`:

```bash
uv run mypy db_common/   # 0 errors under strict = true
```

## Quick start

```python
from sqlalchemy import text

from db_common import (
    DatabaseSettings,
    EngineFactory,
    SessionFactory,
    DeclarativeBase,
    TimestampMixin,
    health_check,
)

# 1. Configure (constructor args, or DB_* environment variables).
settings = DatabaseSettings(
    driver="postgresql+psycopg",
    host="localhost",
    port=5432,
    username="app",
    password="s3cret",
    database="appdb",
)

# 2. Build a pooled engine (created lazily, cached as a thread-safe singleton).
engine_factory = EngineFactory(settings)
engine = engine_factory.get_engine()
print("db reachable:", health_check(engine))   # -> True

# 3. Open managed sessions.
sessions = SessionFactory(engine_factory)
with sessions.get_session() as session:        # read-write: auto-commit / rollback
    session.execute(text("SELECT 1"))
```

## Configuration — `DatabaseSettings`

`DatabaseSettings` is a `pydantic-settings` `BaseSettings` class. Construct it
explicitly, or let it read its values from the environment.

### Constructor form

```python
from db_common import DatabaseSettings, DatabaseDriver

settings = DatabaseSettings(
    driver=DatabaseDriver.POSTGRESQL_PSYCOPG,   # "postgresql+psycopg"
    host="db.example.com",
    port=5432,
    username="app",
    password="s3cret",
    database="appdb",
    pool_size=10,
    max_overflow=20,
    pool_recycle=1800,
    pool_pre_ping=True,
)

print(settings.get_url().render_as_string(hide_password=False))
# postgresql+psycopg://app:s3cret@db.example.com:5432/appdb
```

Supported `driver` values (also exposed as the `DatabaseDriver` enum):

| Driver                       | SQLAlchemy string     |
|------------------------------|-----------------------|
| `DatabaseDriver.POSTGRESQL_PSYCOPG` | `postgresql+psycopg`  |
| `DatabaseDriver.MYSQL_MYSQLCLIENT`  | `mysql+mysqldb`       |
| `DatabaseDriver.MYSQL_PYMYSQL`      | `mysql+pymysql`       |
| `DatabaseDriver.SQLITE`             | `sqlite`              |

### Environment variables

By default every field is read from `DB_*` environment variables. Each ORM can
give itself its own prefix at construction time so several ORMs can coexist in
the same process:

```bash
export DB_DRIVER="mysql+pymysql"
export DB_HOST="db.example.com"
export DB_PORT="3306"
export DB_USERNAME="app"
export DB_PASSWORD="s3cret"
export DB_DATABASE="appdb"
export DB_CHARSET="utf8mb4"                  # MySQL-only: enforced at connect via SET NAMES
# export DB_COLLATION="utf8mb4_0900_ai_ci"   # MySQL-only: optional; appended as COLLATE <name>
```

```python
from db_common import DatabaseSettings

settings = DatabaseSettings()              # reads DB_* from the environment

# A second ORM in the same process keeps its own namespace:
settings = DatabaseSettings(_env_prefix="ENSEMBL_")   # reads ENSEMBL_*
```

> Host, username, password, and database are **required** for every non-SQLite
> driver and raise a `pydantic.ValidationError` if omitted. SQLite needs none of
> them — `DatabaseSettings(driver="sqlite")` is valid on its own and builds the
> in-memory URL `sqlite:///:memory:`.

### Charset & collation (MySQL only)

`charset` (default `utf8mb4`) and `collation` (default `None`) configure the
**connection** charset enforced at connect time on MySQL — they are **not** part
of `get_url()` (enforcement happens via a `connect`-event listener, see
`EngineFactory`). They are read from the environment as `DB_CHARSET` /
`DB_COLLATION` (or `<PREFIX>_CHARSET` / `<PREFIX>_COLLATION` with a custom
prefix), or set on the constructor:

```python
settings = DatabaseSettings(
    driver="mysql+pymysql",
    host="db.example.com",
    port=3306,
    username="app",
    password="s3cret",
    database="appdb",
    charset="utf8mb4",
    collation="utf8mb4_0900_ai_ci",  # optional
)
```

These fields are ignored for PostgreSQL and SQLite drivers. Values are
restricted to the identifier alphabet (letters, digits, underscores) at
config-load time, since they are interpolated into the `SET NAMES` statement.

## Engine factory — `EngineFactory`

`EngineFactory` turns `DatabaseSettings` into a single pooled SQLAlchemy
`Engine`, created lazily and cached behind a thread-safe singleton. Call
`dispose()` to release it and force a fresh engine on the next `get_engine()`.

```python
from db_common import DatabaseSettings, EngineFactory, health_check

settings = DatabaseSettings(driver="sqlite")     # in-memory, no external DB
engine_factory = EngineFactory(settings)

engine = engine_factory.get_engine()
assert engine_factory.get_engine() is engine     # cached singleton
assert health_check(engine) is True

engine_factory.dispose()                          # release the engine
assert engine_factory.get_engine() is not engine  # rebuilt on next call
```

Pool behaviour:

- **MySQL / PostgreSQL** → `QueuePool` sized from
  `pool_size` / `max_overflow`, with `pool_recycle` (default **3600 s**) and
  `pool_pre_ping=True`.
- **SQLite** → `StaticPool` with `check_same_thread=False`, so the in-memory
  database is shared across threads/sessions (ideal for tests).

> **Behavior change (v0.2.0).** MySQL connections now enforce the configured
> `charset` (default `utf8mb4`) at connect time: a `connect`-event listener
> runs `SET NAMES <charset>` (and, when `collation` is set, ` … COLLATE
> <collation>`) on every physical DBAPI connection — so pooled connections are
> covered too. PostgreSQL and SQLite register no charset listener (the field is
> simply ignored for them). Previously db-common set no charset and relied on
> the server default.

## Session management — `SessionFactory`

`SessionFactory` wraps an `EngineFactory` and hands out context-managed
sessions. `get_session()` is read-write; `get_readonly_session()` rejects any
attempt to commit.

### Read-write sessions

The block commits on clean exit and rolls back on any exception (which then
re-raises):

```python
from sqlalchemy import text
from db_common import DatabaseSettings, EngineFactory, SessionFactory

engine_factory = EngineFactory(DatabaseSettings(driver="sqlite"))
sessions = SessionFactory(engine_factory)

with sessions.get_session() as session:
    session.execute(text("CREATE TABLE widgets (id INTEGER PRIMARY KEY, name TEXT)"))
    session.execute(text("INSERT INTO widgets (id, name) VALUES (1, 'gadget')"))
# -> committed automatically

with sessions.get_session() as session:
    assert session.execute(text("SELECT name FROM widgets WHERE id = 1")).scalar() == "gadget"
```

### Read-only sessions

A read-only session can `SELECT` freely, but any `commit()` raises
`ReadOnlySessionError` (enforced via SQLAlchemy's `before_commit` event hook,
so it works identically across every dialect including SQLite):

```python
from sqlalchemy import text

from db_common import DatabaseSettings, EngineFactory, SessionFactory, ReadOnlySessionError

engine_factory = EngineFactory(DatabaseSettings(driver="sqlite"))
sessions = SessionFactory(engine_factory)

try:
    with sessions.get_readonly_session() as session:
        rows = session.execute(text("SELECT 1")).all()   # reads are fine
        session.commit()                                  # raises ReadOnlySessionError
except ReadOnlySessionError:
    print("write blocked, as expected")
```

### Cleanup

```python
sessions.close_all_sessions()   # close every session SQLAlchemy is tracking
sessions.dispose_engine()        # release the underlying engine (delegates to EngineFactory)
```

## Base models — `DeclarativeBase` & `TimestampMixin`

`DeclarativeBase` is a plain SQLAlchemy 2.0 declarative base; all subclasses
share one `MetaData`/registry, so `create_all` builds every table at once.
`TimestampMixin` adds `created_at`/`updated_at` (both default to `func.now()`,
with `updated_at` auto-refreshed on `UPDATE`) and a `touch()` helper. List the
mixin **before** `DeclarativeBase`:

```python
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy import String
from db_common import DatabaseSettings, EngineFactory, SessionFactory, DeclarativeBase, TimestampMixin


class Widget(TimestampMixin, DeclarativeBase):
    __tablename__ = "widgets"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))


engine_factory = EngineFactory(DatabaseSettings(driver="sqlite"))
DeclarativeBase.metadata.create_all(engine_factory.get_engine())
sessions = SessionFactory(engine_factory)

with sessions.get_session() as session:
    w = Widget(id=1, name="gadget")
    session.add(w)

with sessions.get_session() as session:
    row = session.get(Widget, 1)
    assert row.created_at is not None
    row.touch()                       # bumps updated_at to "now"
```

> Using SQLModel in your ORM? Keep defining your own `SQLModel` base —
> `db-common` deliberately does not depend on SQLModel.

## Exceptions

A small hierarchy rooted at `DatabaseError`. Consumer ORMs wrap or re-export
these as needed.

```
DatabaseError                  # base for every db-common error
├── ConfigurationError         # invalid / missing configuration
├── ConnectionError            # could not reach the database
└── SessionError
    └── ReadOnlySessionError   # commit attempted on a read-only session
```

```python
from db_common import (
    DatabaseError,
    ConfigurationError,
    ConnectionError,
    SessionError,
    ReadOnlySessionError,
)

assert issubclass(ConfigurationError, DatabaseError)
assert issubclass(ConnectionError, DatabaseError)
assert issubclass(SessionError, DatabaseError)
assert issubclass(ReadOnlySessionError, SessionError)
```

## Health check

`health_check(engine)` runs `SELECT 1` and returns a boolean — it **never
raises**, so it is safe to call from liveness/readiness probes:

```python
from db_common import DatabaseSettings, EngineFactory, health_check

engine = EngineFactory(DatabaseSettings(driver="sqlite")).get_engine()
assert health_check(engine) is True
```

## Design notes

- **Sync only in v1.** `vgnc-internal-orm` needs async; the other three ORMs do
  not. Async engine/session factories will be added in a later iteration.
- **No domain models, repositories, query helpers, Alembic, or DI containers.**
  Those belong to the consumer ORMs. `db-common` is infrastructure only.
- **Read-only enforcement is a SQLAlchemy `before_commit` hook**, not a
  dialect-level `SET TRANSACTION READ ONLY`, so it behaves the same everywhere.

## Development

```bash
cd db_common
uv sync --extra dev                        # install dev extras (pytest, ruff, mypy, …)
uv run pytest                              # full suite
uv run pytest tests/test_session.py -v     # one module
uv run ruff check .                        # lint
uv run mypy db_common/                     # type-check the library (strict)
```
