"""T9: Public API — all public symbols importable from the top-level package."""

import pytest

import db_common
from db_common import (
    ConfigurationError,
    ConnectionError,
    DatabaseDriver,
    DatabaseError,
    DatabaseSettings,
    DeclarativeBase,
    EngineFactory,
    ReadOnlySessionError,
    SessionError,
    SessionFactory,
    TimestampMixin,
    health_check,
)

# The spec's public surface as (name, original-object) pairs.
# Drives both the per-symbol identity test and the __all__ exactness test.
PUBLIC_SYMBOLS = [
    ("DatabaseSettings", DatabaseSettings),
    ("DatabaseDriver", DatabaseDriver),
    ("EngineFactory", EngineFactory),
    ("SessionFactory", SessionFactory),
    ("DeclarativeBase", DeclarativeBase),
    ("TimestampMixin", TimestampMixin),
    ("DatabaseError", DatabaseError),
    ("ConfigurationError", ConfigurationError),
    ("ConnectionError", ConnectionError),
    ("SessionError", SessionError),
    ("ReadOnlySessionError", ReadOnlySessionError),
    ("health_check", health_check),
]
PUBLIC_SYMBOL_NAMES = {name for name, _ in PUBLIC_SYMBOLS}


# ===================================================================
# Test: every public symbol is exported and identity-equal
# ===================================================================


@pytest.mark.parametrize("name, original", PUBLIC_SYMBOLS)
def test_symbol_exported_and_identity_equal(name, original):
    """Each public symbol is exported from db_common and is the same object
    as its submodule original (guards against accidental shadowing)."""
    assert getattr(db_common, name) is original


# ===================================================================
# Test: __all__ declares the exact public surface
# ===================================================================


def test_all_declares_exact_public_surface():
    """__all__ contains exactly the spec's symbols — no missing, no extras."""
    declared = set(db_common.__all__)
    missing = PUBLIC_SYMBOL_NAMES - declared
    extra = declared - PUBLIC_SYMBOL_NAMES
    assert not missing, f"missing from __all__: {sorted(missing)}"
    assert not extra, f"unexpected extra entries in __all__: {sorted(extra)}"
