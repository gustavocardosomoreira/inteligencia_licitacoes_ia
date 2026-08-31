"""add durable workspace-owned experiential memory projection

Revision ID: c4e8f2a1b9d0
Revises: b7d4e6f8a9c1
Create Date: 2026-08-30

The column is intentionally nullable and has no backfill.  Existing
``maestro_instructions`` and candidate decision fields are not experiential
memory and must not be migrated into this projection.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4e8f2a1b9d0"
down_revision: Union[str, Sequence[str], None] = "b7d4e6f8a9c1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("workspaces")}
    if "experiential_memory_json" not in columns:
        op.add_column(
            "workspaces",
            sa.Column("experiential_memory_json", sa.Text(), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("workspaces")}
    if "experiential_memory_json" in columns:
        op.drop_column("workspaces", "experiential_memory_json")
