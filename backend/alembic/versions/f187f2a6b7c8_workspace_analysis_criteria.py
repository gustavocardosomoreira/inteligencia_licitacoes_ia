"""Versioned price analysis criteria owned by a Workspace."""

from alembic import op
import sqlalchemy as sa


revision = "f187f2a6b7c8"
down_revision = "f186e1f2a6b7"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "workspaces",
        sa.Column("analysis_criteria_version", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.create_table(
        "workspace_analysis_criteria_versions",
        sa.Column("workspace_id", sa.String(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("referential_revision", sa.String(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("workspace_analysis_criteria_versions")
    op.drop_column("workspaces", "analysis_criteria_version")
