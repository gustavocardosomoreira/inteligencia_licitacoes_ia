"""add structural category to Price Research findings

Revision ID: f153b8c9d1e4
Revises: f152a6b7c8d9
Create Date: 2026-09-15
"""

from alembic import op
import sqlalchemy as sa


revision = "f153b8c9d1e4"
down_revision = "f152a6b7c8d9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "price_research_findings",
        sa.Column(
            "category",
            sa.String(),
            nullable=False,
            server_default="neutral_fact",
        ),
    )


def downgrade() -> None:
    op.drop_column("price_research_findings", "category")
