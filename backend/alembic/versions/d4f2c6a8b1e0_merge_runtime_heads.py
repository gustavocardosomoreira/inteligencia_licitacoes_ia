"""merge durable chat and runtime convergence migration heads

Revision ID: d4f2c6a8b1e0
Revises: c93f1a6b4e21, b7d4e6f8a9c1
Create Date: 2026-08-31
"""

from typing import Sequence, Union


revision: str = "d4f2c6a8b1e0"
down_revision: Union[str, Sequence[str], None] = ("c93f1a6b4e21", "b7d4e6f8a9c1")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
