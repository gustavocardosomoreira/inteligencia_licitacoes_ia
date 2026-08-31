"""merge workspace, runtime, and legacy chat migration heads

Revision ID: e8f1c2d3a4b5
Revises: d4f2c6a8b1e0, c4e8f2a1b9d0
"""

from typing import Sequence, Union


revision: str = "e8f1c2d3a4b5"
down_revision: Union[str, Sequence[str], None] = (
    "d4f2c6a8b1e0",
    "c4e8f2a1b9d0",
)
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
