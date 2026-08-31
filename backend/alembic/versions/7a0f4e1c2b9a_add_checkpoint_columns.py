"""add workspace turn checkpoint columns

Revision ID: 7a0f4e1c2b9a
Revises: 6f3b2d9c4a10
Create Date: 2026-08-30
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7a0f4e1c2b9a"
down_revision: Union[str, Sequence[str], None] = "6f3b2d9c4a10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = [col["name"] for col in inspector.get_columns("workspace_turns")]
    
    if "checkpoint_id" not in columns:
        op.add_column("workspace_turns", sa.Column("checkpoint_id", sa.String(), nullable=True))
    if "checkpoint_question" not in columns:
        op.add_column("workspace_turns", sa.Column("checkpoint_question", sa.String(), nullable=True))
    if "checkpoint_options_json" not in columns:
        op.add_column("workspace_turns", sa.Column("checkpoint_options_json", sa.Text(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = [col["name"] for col in inspector.get_columns("workspace_turns")]
    
    if "checkpoint_options_json" in columns:
        op.drop_column("workspace_turns", "checkpoint_options_json")
    if "checkpoint_question" in columns:
        op.drop_column("workspace_turns", "checkpoint_question")
    if "checkpoint_id" in columns:
        op.drop_column("workspace_turns", "checkpoint_id")
