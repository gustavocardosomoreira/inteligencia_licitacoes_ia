"""persist exact AGY storage path per workspace

Revision ID: a823b87
Revises: 9c2b4ad13e7f
Create Date: 2026-08-29
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a823b87"
down_revision: Union[str, Sequence[str], None] = "9c2b4ad13e7f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if "sdk_storage_path" not in {column["name"] for column in sa.inspect(op.get_bind()).get_columns("workspaces")}:
        op.add_column("workspaces", sa.Column("sdk_storage_path", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("workspaces", "sdk_storage_path")
