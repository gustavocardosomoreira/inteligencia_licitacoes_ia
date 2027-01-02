"""Retain deleted workspaces for restoration."""
from alembic import op
import sqlalchemy as sa

revision = "f192d7e1f3a4"
down_revision = "f191c6d0e1f2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("workspaces", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_workspaces_deleted_at", "workspaces", ["deleted_at"])


def downgrade():
    op.drop_index("ix_workspaces_deleted_at", table_name="workspaces")
    op.drop_column("workspaces", "deleted_at")
