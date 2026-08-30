"""add database-visible lease for default AGY conversation

Revision ID: 19dabac
Revises: a823b87
Create Date: 2026-08-29
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "19dabac"
down_revision: Union[str, Sequence[str], None] = "a823b87"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "workspace_conversation_leases",
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("conversation_id", sa.String(), nullable=True),
        sa.Column("lease_token", sa.String(), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("workspace_id"),
    )
    op.create_index(
        "ix_workspace_conversation_leases_lease_token",
        "workspace_conversation_leases",
        ["lease_token"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_workspace_conversation_leases_lease_token",
        table_name="workspace_conversation_leases",
    )
    op.drop_table("workspace_conversation_leases")
