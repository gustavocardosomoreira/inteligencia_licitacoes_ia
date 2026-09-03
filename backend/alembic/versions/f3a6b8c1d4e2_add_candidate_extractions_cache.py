"""persist candidate document extraction results

Revision ID: f3a6b8c1d4e2
Revises: e8f1c2d3a4b5
Create Date: 2026-09-03
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f3a6b8c1d4e2"
down_revision: Union[str, Sequence[str], None] = "e8f1c2d3a4b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    columns = {
        column["name"]
        for column in sa.inspect(op.get_bind()).get_columns("workspace_candidates")
    }
    if "extracoes_json" not in columns:
        op.add_column(
            "workspace_candidates",
            sa.Column("extracoes_json", sa.Text(), nullable=True),
        )


def downgrade() -> None:
    columns = {
        column["name"]
        for column in sa.inspect(op.get_bind()).get_columns("workspace_candidates")
    }
    if "extracoes_json" in columns:
        op.drop_column("workspace_candidates", "extracoes_json")
