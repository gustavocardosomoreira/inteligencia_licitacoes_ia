"""freeze exact unit-price statistics on reports

Revision ID: f155d0e1f3a6
Revises: f154c9d0e2f5
Create Date: 2026-09-20
"""

from alembic import op
import sqlalchemy as sa


revision = "f155d0e1f3a6"
down_revision = "f154c9d0e2f5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "frozen_reports",
        sa.Column("statistics_measure", sa.String(), nullable=True),
    )
    op.add_column(
        "frozen_reports",
        sa.Column("statistics_method", sa.String(), nullable=True),
    )
    op.add_column(
        "frozen_reports",
        sa.Column("statistics_result_json", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("frozen_reports", "statistics_result_json")
    op.drop_column("frozen_reports", "statistics_method")
    op.drop_column("frozen_reports", "statistics_measure")
