"""Persist bounded search outcomes without rewriting source evidence.

Revision ID: f177d4e5f6a7
Revises: f176c3d4e5f6
"""

from alembic import op
import sqlalchemy as sa


revision = "f177d4e5f6a7"
down_revision = "f176c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "price_search_receipts",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("workspace_id", sa.String(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("referential_revision", sa.String(), nullable=False),
        sa.Column("reference_target_key", sa.String(), nullable=False),
        sa.Column("query_text", sa.Text(), nullable=False),
        sa.Column("result_status", sa.String(), nullable=False),
        sa.Column("homologated_search_exhausted", sa.Boolean(), nullable=False),
        sa.Column("recorded_by", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_price_search_receipts_target", "price_search_receipts",
        ["workspace_id", "referential_revision", "reference_target_key"],
    )


def downgrade():
    op.drop_index("ix_price_search_receipts_target", table_name="price_search_receipts")
    op.drop_table("price_search_receipts")
