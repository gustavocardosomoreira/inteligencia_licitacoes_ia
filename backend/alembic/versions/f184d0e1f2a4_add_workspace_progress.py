"""Persist immutable Maestro progress and recoverable receipts."""

from alembic import op
import sqlalchemy as sa

revision = "f184d0e1f2a4"
down_revision = "f183d0e1f2a3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workspace_progress_revisions",
        sa.Column("id", sa.String(68), primary_key=True),
        sa.Column("workspace_id", sa.String(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scope_key", sa.String(68), nullable=False),
        sa.Column("referential_revision", sa.String(), nullable=True),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("state_json", sa.Text(), nullable=False),
        sa.Column("actor", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workspace_id", "scope_key", "sequence", name="uq_progress_scope_sequence"),
    )
    op.create_index("ix_workspace_progress_revisions_workspace_id", "workspace_progress_revisions", ["workspace_id"])
    op.create_table(
        "workspace_progress_receipts",
        sa.Column("id", sa.String(68), primary_key=True),
        sa.Column("workspace_id", sa.String(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("request_json", sa.Text(), nullable=False),
        sa.Column("result_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_workspace_progress_receipts_workspace_id", "workspace_progress_receipts", ["workspace_id"])


def downgrade():
    op.drop_table("workspace_progress_receipts")
    op.drop_table("workspace_progress_revisions")
