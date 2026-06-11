"""T1 scaffold test: verify the db_common package is importable."""


def test_db_common_importable() -> None:
    """The db_common package must be importable after scaffolding."""
    import db_common  # noqa: F401
