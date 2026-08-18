"""
Shared database utilities.
"""

from datetime import datetime, timezone


def _utcnow() -> datetime:
    """Timezone-aware UTC now — use as default/onupdate for DateTime columns."""
    return datetime.now(timezone.utc)
