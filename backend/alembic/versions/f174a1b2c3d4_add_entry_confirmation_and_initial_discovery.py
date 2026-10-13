"""add Home intake confirmation receipt and initial discovery state

Revision ID: f174a1b2c3d4
Revises: f155d0e1f3a6
Create Date: 2026-10-12
"""

from alembic import op
import sqlalchemy as sa


revision = "f174a1b2c3d4"
down_revision = "f155d0e1f3a6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "workspaces",
        sa.Column("display_title", sa.String(), nullable=True),
    )
    op.create_table(
        "entry_confirmation_receipts",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("preparation_id", sa.String(), nullable=False),
        sa.Column("idempotency_key_hash", sa.String(length=64), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("command_hash", sa.String(length=64), nullable=False),
        sa.Column("snapshot_hash", sa.String(length=64), nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("referential_revision", sa.String(), nullable=False),
        sa.Column("source_manifest_json", sa.Text(), nullable=False),
        sa.Column("discovery_plan_json", sa.Text(), nullable=False),
        sa.Column("discovery_status", sa.String(length=20), nullable=False),
        sa.Column("discovery_source", sa.String(length=20), nullable=True),
        sa.Column("discovery_term_index", sa.Integer(), nullable=False),
        sa.Column("discovery_page", sa.Integer(), nullable=False),
        sa.Column("discovery_consumed_editais", sa.Integer(), nullable=False),
        sa.Column("discovery_consumed_atas", sa.Integer(), nullable=False),
        sa.Column("discovery_error", sa.Text(), nullable=True),
        sa.Column("discovery_lease_token", sa.String(), nullable=True),
        sa.Column("discovery_lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "preparation_id",
            name="uq_entry_confirmation_preparation",
        ),
        sa.UniqueConstraint(
            "idempotency_key_hash",
            name="uq_entry_confirmation_idempotency_key",
        ),
        sa.UniqueConstraint(
            "workspace_id",
            name="uq_entry_confirmation_workspace",
        ),
    )
    op.create_index(
        "ix_entry_confirmation_receipts_preparation_id",
        "entry_confirmation_receipts",
        ["preparation_id"],
        unique=False,
    )
    op.create_index(
        "ix_entry_confirmation_receipts_workspace_id",
        "entry_confirmation_receipts",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_entry_confirmation_receipts_workspace_id",
        table_name="entry_confirmation_receipts",
    )
    op.drop_index(
        "ix_entry_confirmation_receipts_preparation_id",
        table_name="entry_confirmation_receipts",
    )
    op.drop_table("entry_confirmation_receipts")
    op.drop_column("workspaces", "display_title")
