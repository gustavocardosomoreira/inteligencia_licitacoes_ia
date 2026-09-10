"""remove retired pre-triage schema

Revision ID: d2e3f4a5b620
Revises: b1c2d3e4f519
Create Date: 2026-09-09
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d2e3f4a5b620"
down_revision: Union[str, Sequence[str], None] = "b1c2d3e4f519"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("workspaces") as batch_op:
        batch_op.drop_column("auto_triage_enabled")

    with op.batch_alter_table("workspace_candidates") as batch_op:
        batch_op.drop_index("ix_workspace_candidates_blended_rank")
        batch_op.drop_column("blended_rank")
        batch_op.drop_column("triagem_resultado")
        batch_op.drop_column("triagem_justificativa")
        batch_op.drop_column("triagem_avaliado_em")
        batch_op.drop_column("user_flag")
        batch_op.drop_column("user_flag_at")


def downgrade() -> None:
    with op.batch_alter_table("workspace_candidates") as batch_op:
        batch_op.add_column(sa.Column("user_flag_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("user_flag", sa.String(), nullable=True))
        batch_op.add_column(
            sa.Column("triagem_avaliado_em", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(sa.Column("triagem_justificativa", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("triagem_resultado", sa.String(), nullable=True))
        batch_op.add_column(sa.Column("blended_rank", sa.Float(), nullable=True))
        batch_op.create_index(
            "ix_workspace_candidates_blended_rank", ["blended_rank"], unique=False
        )

    with op.batch_alter_table("workspaces") as batch_op:
        batch_op.add_column(sa.Column("auto_triage_enabled", sa.Boolean(), nullable=True))
