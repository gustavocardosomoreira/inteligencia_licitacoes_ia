"""Record factual price-search routes instead of inferred market exhaustion.

Revision ID: f179f6a7b8c9
Revises: f178e5f6a7b8
"""

from alembic import op
import sqlalchemy as sa


revision = "f179f6a7b8c9"
down_revision = "f178e5f6a7b8"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "price_search_receipts",
        sa.Column(
            "homologated_search_performed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "price_search_receipts",
        sa.Column(
            "estimated_search_performed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    # Before this migration every persisted expansion always executed the
    # homologated route first. The old exhaustion flag meant the same call also
    # executed the estimated route, so it can be backfilled as an execution fact.
    op.execute(
        sa.text(
            "UPDATE price_search_receipts "
            "SET homologated_search_performed = TRUE, "
            "estimated_search_performed = homologated_search_exhausted"
        )
    )
    op.drop_column("price_search_receipts", "homologated_search_exhausted")


def downgrade():
    op.add_column(
        "price_search_receipts",
        sa.Column(
            "homologated_search_exhausted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.execute(
        sa.text(
            "UPDATE price_search_receipts "
            "SET homologated_search_exhausted = estimated_search_performed"
        )
    )
    op.drop_column("price_search_receipts", "estimated_search_performed")
    op.drop_column("price_search_receipts", "homologated_search_performed")
