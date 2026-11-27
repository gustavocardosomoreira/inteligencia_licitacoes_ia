"""Persist the durable NORMAL queue envelope.

Revision ID: f181b2c3d4e5
Revises: f180a1b2c3d4
"""

from alembic import op
import sqlalchemy as sa


revision = "f181b2c3d4e5"
down_revision = "f180a1b2c3d4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "workspace_turn_steering",
        sa.Column("envelope_json", sa.Text(), nullable=True),
    )


def downgrade():
    op.drop_column("workspace_turn_steering", "envelope_json")
