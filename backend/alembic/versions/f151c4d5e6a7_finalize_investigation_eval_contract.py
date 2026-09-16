"""finalize investigation evaluation and price admission contract

Revision ID: f151c4d5e6a7
Revises: f149a1b2c3d4
Create Date: 2026-09-15
"""

from alembic import op
import sqlalchemy as sa


revision = "f151c4d5e6a7"
down_revision = "f149a1b2c3d4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("price_observations") as batch_op:
        batch_op.add_column(sa.Column("admission_operation_id", sa.String(length=200), nullable=True))
        batch_op.create_unique_constraint(
            "uq_price_observations_admission_operation",
            ["workspace_id", "admission_operation_id"],
        )

    with op.batch_alter_table("investigation_trajectories") as batch_op:
        batch_op.add_column(sa.Column("strategy_id", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("strategy_version", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("strategy_origin", sa.String(length=240), nullable=True))
        batch_op.add_column(sa.Column("strategy_notice", sa.Text(), nullable=True))
        batch_op.add_column(
            sa.Column("strategy_is_adapted", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(sa.Column("harness_id", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("harness_version", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("model_id", sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column("target_scope_count", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("steering_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(sa.Column("outcome", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("latency_ms", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("provider_cost", sa.Float(), nullable=True))
        batch_op.add_column(
            sa.Column("proposed_claim_count", sa.Integer(), nullable=False, server_default="0")
        )
        batch_op.add_column(
            sa.Column("admitted_evidence_count", sa.Integer(), nullable=False, server_default="0")
        )


def downgrade() -> None:
    with op.batch_alter_table("investigation_trajectories") as batch_op:
        batch_op.drop_column("admitted_evidence_count")
        batch_op.drop_column("proposed_claim_count")
        batch_op.drop_column("provider_cost")
        batch_op.drop_column("latency_ms")
        batch_op.drop_column("outcome")
        batch_op.drop_column("steering_count")
        batch_op.drop_column("target_scope_count")
        batch_op.drop_column("model_id")
        batch_op.drop_column("harness_version")
        batch_op.drop_column("harness_id")
        batch_op.drop_column("strategy_is_adapted")
        batch_op.drop_column("strategy_notice")
        batch_op.drop_column("strategy_origin")
        batch_op.drop_column("strategy_version")
        batch_op.drop_column("strategy_id")

    with op.batch_alter_table("price_observations") as batch_op:
        batch_op.drop_constraint("uq_price_observations_admission_operation", type_="unique")
        batch_op.drop_column("admission_operation_id")
