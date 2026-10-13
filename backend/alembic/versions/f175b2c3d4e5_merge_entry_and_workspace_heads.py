"""merge the Home intake and canonical Workspace migration heads

Revision ID: f175b2c3d4e5
Revises: f157f2a3b5c8, f174a1b2c3d4
Create Date: 2026-10-13
"""

revision = "f175b2c3d4e5"
down_revision = ("f157f2a3b5c8", "f174a1b2c3d4")
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Join independent schema changes without changing database state."""


def downgrade() -> None:
    """Re-open the two already-applied migration branches."""
