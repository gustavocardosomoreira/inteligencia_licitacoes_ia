"""Link comparability to a confirmed reference target without backfilling history.

Revision ID: f176c3d4e5f6
Revises: f175b2c3d4e5
Create Date: 2026-11-12

The nullable link belongs to the assessment. Observations, existing assessments
and frozen report JSON remain untouched on both SQLite and PostgreSQL.
"""

from alembic import op
import sqlalchemy as sa


revision = "f176c3d4e5f6"
down_revision = "f175b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "price_comparability_assessments",
        sa.Column("reference_target_key", sa.String(), nullable=True),
    )
    op.create_index(
        "ix_price_assessments_workspace_revision_target",
        "price_comparability_assessments",
        ["workspace_id", "referential_revision", "reference_target_key"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_price_assessments_workspace_revision_target",
        table_name="price_comparability_assessments",
    )
    op.drop_column("price_comparability_assessments", "reference_target_key")
