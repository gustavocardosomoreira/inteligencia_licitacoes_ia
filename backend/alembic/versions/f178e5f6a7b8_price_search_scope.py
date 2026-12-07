"""Preserve the exact query-page coverage of price discovery.

Revision ID: f178e5f6a7b8
Revises: f177d4e5f6a7
"""
from alembic import op
import sqlalchemy as sa

revision = "f178e5f6a7b8"
down_revision = "f177d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("price_search_receipts", sa.Column("scope_json", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("price_search_receipts", "scope_json")
