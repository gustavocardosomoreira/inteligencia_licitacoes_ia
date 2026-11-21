"""Add cross-process runtime coordination primitives.

Revision ID: f181b8c9d0e1
Revises: f180a7b8c9d0
"""

from alembic import op
import sqlalchemy as sa


revision = "f181b8c9d0e1"
down_revision = "f180a7b8c9d0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "hydration_runtime_control",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("requested_generation", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("observed_generation", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("priority_generation", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("lifecycle", sa.String(length=32), nullable=False, server_default="idle_complete"),
        sa.Column("session_id", sa.String(length=64), nullable=True),
        sa.Column("active_workspace_id", sa.String(length=255), nullable=True),
        sa.Column("focused_workspace_id", sa.String(length=255), nullable=True),
        sa.Column("focused_candidate_id", sa.Integer(), nullable=True),
        sa.Column("executor_owner", sa.String(length=96), nullable=True),
        sa.Column("executor_token", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("executor_lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.bulk_insert(
        sa.table(
            "hydration_runtime_control",
            sa.column("id", sa.Integer()),
            sa.column("requested_generation", sa.BigInteger()),
            sa.column("observed_generation", sa.BigInteger()),
            sa.column("priority_generation", sa.BigInteger()),
            sa.column("lifecycle", sa.String()),
            sa.column("executor_token", sa.BigInteger()),
        ),
        [
            {
                "id": 1,
                "requested_generation": 0,
                "observed_generation": 0,
                "priority_generation": 0,
                "lifecycle": "idle_complete",
                "executor_token": 0,
            }
        ],
    )

    op.create_table(
        "hydration_pending_signals",
        sa.Column("signal_key", sa.String(length=255), primary_key=True),
        sa.Column("signal_type", sa.String(length=64), nullable=False),
        sa.Column("generation", sa.BigInteger(), nullable=False),
        sa.Column("workspace_id", sa.String(length=255), nullable=True),
        sa.Column("candidate_id", sa.Integer(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index(
        "ix_hydration_pending_signals_generation",
        "hydration_pending_signals",
        ["generation"],
    )

    op.create_table(
        "procurement_foreground_presence",
        sa.Column("presence_id", sa.String(length=128), primary_key=True),
        sa.Column("owner_id", sa.String(length=96), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index(
        "ix_procurement_foreground_presence_lease",
        "procurement_foreground_presence",
        ["lease_until"],
    )

    op.create_table(
        "procurement_resource_claims",
        sa.Column("claim_key", sa.String(length=512), primary_key=True),
        sa.Column("owner_id", sa.String(length=96), nullable=False),
        sa.Column("fencing_token", sa.BigInteger(), nullable=False),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index(
        "ix_procurement_resource_claims_lease",
        "procurement_resource_claims",
        ["lease_until"],
    )

    op.create_table(
        "procurement_provider_cooldowns",
        sa.Column("provider_key", sa.String(length=64), primary_key=True),
        sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )


def downgrade():
    op.drop_table("procurement_provider_cooldowns")
    op.drop_index("ix_procurement_resource_claims_lease", table_name="procurement_resource_claims")
    op.drop_table("procurement_resource_claims")
    op.drop_index("ix_procurement_foreground_presence_lease", table_name="procurement_foreground_presence")
    op.drop_table("procurement_foreground_presence")
    op.drop_index("ix_hydration_pending_signals_generation", table_name="hydration_pending_signals")
    op.drop_table("hydration_pending_signals")
    op.drop_table("hydration_runtime_control")

