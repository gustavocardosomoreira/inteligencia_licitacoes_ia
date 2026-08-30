"""add workspace chat reasoning

Revision ID: 9c2b4ad13e7f
Revises: 16deba2d2515
Create Date: 2026-08-26
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9c2b4ad13e7f"
down_revision: Union[str, Sequence[str], None] = "16deba2d2515"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if "reasoning" not in {column["name"] for column in sa.inspect(op.get_bind()).get_columns("workspace_chats")}:
        op.add_column("workspace_chats", sa.Column("reasoning", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("workspace_chats", "reasoning")
