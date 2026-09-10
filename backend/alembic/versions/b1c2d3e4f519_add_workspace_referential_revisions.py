"""add workspace-owned referential revisions

Revision ID: b1c2d3e4f519
Revises: a9d7c2e4f601
Create Date: 2026-09-08
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b1c2d3e4f519"
down_revision: Union[str, Sequence[str], None] = "a9d7c2e4f601"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column("active_referential_revision", sa.String(), nullable=True),
    )
    op.create_table(
        "research_referential_revisions",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("revision_id", sa.String(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("descricao_necessidade", sa.Text(), nullable=False),
        sa.Column("criterios_json", sa.Text(), nullable=False),
        sa.Column("confirmed_by", sa.String(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id",
            "revision_id",
            name="uq_research_referential_workspace_revision",
        ),
        sa.UniqueConstraint(
            "workspace_id",
            "sequence",
            name="uq_research_referential_workspace_sequence",
        ),
    )
    op.create_index(
        "ix_research_referential_revisions_workspace_id",
        "research_referential_revisions",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        "ix_research_referential_workspace_sequence",
        "research_referential_revisions",
        ["workspace_id", "sequence"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_research_referential_workspace_sequence",
        table_name="research_referential_revisions",
    )
    op.drop_index(
        "ix_research_referential_revisions_workspace_id",
        table_name="research_referential_revisions",
    )
    op.drop_table("research_referential_revisions")
    op.drop_column("workspaces", "active_referential_revision")
