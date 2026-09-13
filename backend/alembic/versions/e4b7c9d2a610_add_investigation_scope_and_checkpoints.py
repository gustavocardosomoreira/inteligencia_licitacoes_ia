"""add durable investigation scope and checkpoints

Revision ID: e4b7c9d2a610
Revises: d2e3f4a5b620
Create Date: 2026-09-13
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e4b7c9d2a610"
down_revision: Union[str, Sequence[str], None] = "d2e3f4a5b620"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "workspace_investigations",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("referential_revision", sa.String(), nullable=True),
        sa.Column("primary_capability", sa.String(), nullable=False),
        sa.Column("mission", sa.Text(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("summary_line", sa.String(length=240), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=True),
        sa.Column("predecessor_investigation_id", sa.String(), nullable=True),
        sa.Column("successor_investigation_id", sa.String(), nullable=True),
        sa.Column("completion_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["predecessor_investigation_id"],
            ["workspace_investigations.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["successor_investigation_id"],
            ["workspace_investigations.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id",
            "idempotency_key",
            name="uq_workspace_investigations_idempotency",
        ),
    )
    op.create_index(
        "ix_workspace_investigations_workspace_id",
        "workspace_investigations",
        ["workspace_id"],
    )
    op.create_index(
        "ix_workspace_investigations_predecessor_investigation_id",
        "workspace_investigations",
        ["predecessor_investigation_id"],
    )
    op.create_index(
        "ix_workspace_investigations_successor_investigation_id",
        "workspace_investigations",
        ["successor_investigation_id"],
    )

    op.create_table(
        "investigation_candidate_links",
        sa.Column("investigation_id", sa.String(), nullable=False),
        sa.Column("candidate_id", sa.Integer(), nullable=False),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["investigation_id"], ["workspace_investigations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["candidate_id"], ["workspace_candidates.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("investigation_id", "candidate_id"),
    )

    op.create_table(
        "investigation_scope_snapshots",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("investigation_id", sa.String(), nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("referential_revision", sa.String(), nullable=True),
        sa.Column("population_count", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=80), nullable=False),
        sa.Column("trigger_ref", sa.String(length=200), nullable=True),
        sa.Column("acquisition_json", sa.Text(), nullable=False),
        sa.Column("previous_snapshot_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["investigation_id"], ["workspace_investigations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["previous_snapshot_id"],
            ["investigation_scope_snapshots.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "investigation_id", "sequence", name="uq_investigation_scope_sequence"
        ),
    )
    op.create_index(
        "ix_investigation_scope_snapshots_investigation_id",
        "investigation_scope_snapshots",
        ["investigation_id"],
    )
    op.create_index(
        "ix_investigation_scope_snapshots_workspace_id",
        "investigation_scope_snapshots",
        ["workspace_id"],
    )
    op.create_index(
        "ix_investigation_scope_snapshots_previous_snapshot_id",
        "investigation_scope_snapshots",
        ["previous_snapshot_id"],
    )

    op.create_table(
        "investigation_scope_members",
        sa.Column("snapshot_id", sa.String(), nullable=False),
        sa.Column("candidate_id", sa.Integer(), nullable=False),
        sa.Column("canonical_candidate_key", sa.String(), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["snapshot_id"], ["investigation_scope_snapshots.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("snapshot_id", "candidate_id"),
    )

    op.create_table(
        "investigation_trajectories",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("investigation_id", sa.String(), nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("candidate_id", sa.Integer(), nullable=True),
        sa.Column("purpose", sa.String(length=120), nullable=False),
        sa.Column("conversation_id", sa.String(), nullable=True),
        sa.Column("root_turn_id", sa.String(), nullable=True),
        sa.Column("child_turn_id", sa.String(), nullable=True),
        sa.Column("provider_trajectory_ref", sa.Text(), nullable=True),
        sa.Column("predecessor_trajectory_id", sa.String(), nullable=True),
        sa.Column("successor_trajectory_id", sa.String(), nullable=True),
        sa.Column("replacement_reason", sa.Text(), nullable=True),
        sa.Column("continuation_status", sa.String(length=40), nullable=False),
        sa.Column("evaluation_json", sa.Text(), nullable=False),
        sa.Column("first_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["investigation_id"], ["workspace_investigations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["candidate_id"], ["workspace_candidates.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["workspace_conversations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["root_turn_id"], ["workspace_turns.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["child_turn_id"], ["workspace_turns.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["predecessor_trajectory_id"],
            ["investigation_trajectories.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["successor_trajectory_id"],
            ["investigation_trajectories.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    for column_name in (
        "investigation_id",
        "workspace_id",
        "candidate_id",
        "conversation_id",
        "root_turn_id",
        "child_turn_id",
        "predecessor_trajectory_id",
        "successor_trajectory_id",
    ):
        op.create_index(
            f"ix_investigation_trajectories_{column_name}",
            "investigation_trajectories",
            [column_name],
        )

    op.create_table(
        "investigation_checkpoints",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("investigation_id", sa.String(), nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=80), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("trajectory_id", sa.String(), nullable=True),
        sa.Column("conversation_id", sa.String(), nullable=True),
        sa.Column("turn_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["investigation_id"], ["workspace_investigations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["trajectory_id"], ["investigation_trajectories.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["workspace_conversations.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(["turn_id"], ["workspace_turns.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "investigation_id", "sequence", name="uq_investigation_checkpoint_sequence"
        ),
    )
    for column_name in (
        "investigation_id",
        "workspace_id",
        "trajectory_id",
        "conversation_id",
        "turn_id",
    ):
        op.create_index(
            f"ix_investigation_checkpoints_{column_name}",
            "investigation_checkpoints",
            [column_name],
        )


def downgrade() -> None:
    op.drop_table("investigation_checkpoints")
    op.drop_table("investigation_trajectories")
    op.drop_table("investigation_scope_members")
    op.drop_table("investigation_scope_snapshots")
    op.drop_table("investigation_candidate_links")
    op.drop_table("workspace_investigations")
