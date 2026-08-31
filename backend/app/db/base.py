"""
Shared database utilities.
"""

from datetime import datetime, timezone


def _utcnow() -> datetime:
    """Timezone-aware UTC now — use as default/onupdate for DateTime columns."""
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    """Return a database timestamp as a UTC-aware datetime.

    Legacy SQLite rows may be naive while PostgreSQL returns aware values for
    the same ``DateTime(timezone=True)`` columns.  TTL comparisons need one
    representation for both during the migration period.
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
