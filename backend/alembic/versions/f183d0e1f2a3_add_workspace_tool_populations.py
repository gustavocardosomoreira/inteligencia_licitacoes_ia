"""Freeze workspace tool populations independently of investigation state."""

from alembic import op
import sqlalchemy as sa

revision = "f183d0e1f2a3"
down_revision = "f179f7a8b9c0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workspace_tool_populations",
        sa.Column("id", sa.String(68), primary_key=True),
        sa.Column(
            "workspace_id", sa.String(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("query_json", sa.Text(), nullable=False),
        sa.Column("rows_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_workspace_tool_populations_workspace_id",
        "workspace_tool_populations", ["workspace_id"],
    )

    op.create_table(
        "workspace_expansion_receipts",
        sa.Column("id", sa.String(68), primary_key=True),
        sa.Column(
            "workspace_id", sa.String(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False,
        ),
        sa.Column("request_json", sa.Text(), nullable=False),
        sa.Column("result_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_workspace_expansion_receipts_workspace_id",
        "workspace_expansion_receipts", ["workspace_id"],
    )


def downgrade():
    op.drop_table("workspace_expansion_receipts")
    op.drop_index(
        "ix_workspace_tool_populations_workspace_id", table_name="workspace_tool_populations"
    )
    op.drop_table("workspace_tool_populations")
