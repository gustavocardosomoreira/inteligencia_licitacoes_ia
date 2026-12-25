"""Persist atomic explicit referential confirmation receipts (#203)."""

from alembic import op
import sqlalchemy as sa


revision = "f189a4b8c9d0"
down_revision = "f188a3b7c8d9"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "referential_confirmation_receipts",
        sa.Column("workspace_id", sa.String(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("command_id", sa.String(128), primary_key=True),
        sa.Column("draft_id", sa.String(), nullable=False),
        sa.Column("base_revision_id", sa.String(), nullable=False),
        sa.Column("draft_version", sa.Integer(), nullable=False),
        sa.Column("revision_id", sa.String(), nullable=False),
        sa.Column("changed", sa.Boolean(), nullable=False),
        sa.Column("confirmed_by", sa.String(), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("referential_confirmation_receipts")
