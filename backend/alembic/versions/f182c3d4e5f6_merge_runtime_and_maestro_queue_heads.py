"""Join the deployed runtime schema with the Maestro queue schema.

Revision ID: f182c3d4e5f6
Revises: f181b8c9d0e1, f181b2c3d4e5
"""

from typing import Sequence, Union


revision: str = "f182c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = (
    "f181b8c9d0e1",
    "f181b2c3d4e5",
)
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
