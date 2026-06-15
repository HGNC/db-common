"""Health check utility for SQLAlchemy engines."""

import logging

from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)


def health_check(engine: Engine) -> bool:
    """Return ``True`` if ``engine`` can execute ``SELECT 1``.

    Any error (connection failure, dropped backend, etc.) is caught and
    reported as ``False`` — this function never raises.
    """
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:
        logger.debug("health_check failed for engine %s", engine, exc_info=True)
        return False
    return True
