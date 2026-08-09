"""
Compatibility re-export — canonical definitions live in app.integrations.pncp_enums.

Import from here if your code already used app.domain.pncp_enums.
For new code, import from app.integrations.pncp_enums directly.

See: docs/adr/ADR-002-pncp-enums-layer.md
"""

from app.integrations.pncp_enums import *  # noqa: F401,F403
