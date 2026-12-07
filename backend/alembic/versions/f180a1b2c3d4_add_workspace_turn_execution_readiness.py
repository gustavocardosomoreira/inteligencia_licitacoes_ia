"""Persist readiness only after consumer finalization and lease release.

Revision ID: f180a1b2c3d4
Revises: f179f6a7b8c9
"""

from alembic import op
import sqlalchemy as sa


revision = "f180a1b2c3d4"
down_revision = "f179f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "workspace_turns",
        sa.Column("execution_ready_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_column("workspace_turns", "execution_ready_at")
