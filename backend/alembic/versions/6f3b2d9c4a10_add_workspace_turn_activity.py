"""persist safe ordered activity for AGY workspace turns

Revision ID: 6f3b2d9c4a10
Revises: 2f4a6e1b9c02
Create Date: 2026-08-30
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "6f3b2d9c4a10"
down_revision: Union[str, Sequence[str], None] = "2f4a6e1b9c02"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "workspace_turn_activities" in inspector.get_table_names():
        return

    op.create_table(
        "workspace_turns",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("conversation_id", sa.String(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome_status", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.ForeignKeyConstraint(["conversation_id"], ["workspace_conversations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_workspace_turns_workspace_id",
        "workspace_turns",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        "ix_workspace_turns_conversation_id",
        "workspace_turns",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        "ix_workspace_turns_workspace_started",
        "workspace_turns",
        ["workspace_id", "started_at"],
        unique=False,
    )
    op.create_index(
        "ix_workspace_turns_conversation",
        "workspace_turns",
        ["workspace_id", "conversation_id"],
        unique=False,
    )

    op.create_table(
        "workspace_turn_activities",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("conversation_id", sa.String(), nullable=True),
        sa.Column("turn_id", sa.String(), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("step_id", sa.String(), nullable=False),
        sa.Column("event_type", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("subagent_id", sa.String(), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.ForeignKeyConstraint(["conversation_id"], ["workspace_conversations.id"]),
        sa.ForeignKeyConstraint(["turn_id"], ["workspace_turns.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "turn_id",
            "step_id",
            name="uq_workspace_turn_activity_step",
        ),
    )
    op.create_index(
        "ix_workspace_turn_activities_id",
        "workspace_turn_activities",
        ["id"],
        unique=False,
    )
    op.create_index(
        "ix_workspace_turn_activities_workspace_id",
        "workspace_turn_activities",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        "ix_workspace_turn_activities_conversation_id",
        "workspace_turn_activities",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(
        "ix_workspace_turn_activities_turn_id",
        "workspace_turn_activities",
        ["turn_id"],
        unique=False,
    )
    op.create_index(
        "ix_workspace_turn_activities_step_id",
        "workspace_turn_activities",
        ["step_id"],
        unique=False,
    )
    op.create_index(
        "ix_workspace_turn_activities_workspace_turn",
        "workspace_turn_activities",
        ["workspace_id", "turn_id", "sequence"],
        unique=False,
    )
    op.create_index(
        "ix_workspace_turn_activities_conversation",
        "workspace_turn_activities",
        ["workspace_id", "conversation_id", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "workspace_turn_activities" not in inspector.get_table_names():
        return
    for index_name in (
        "ix_workspace_turn_activities_conversation",
        "ix_workspace_turn_activities_workspace_turn",
        "ix_workspace_turn_activities_turn_id",
        "ix_workspace_turn_activities_step_id",
        "ix_workspace_turn_activities_conversation_id",
        "ix_workspace_turn_activities_workspace_id",
        "ix_workspace_turn_activities_id",
    ):
        existing = {index["name"] for index in inspector.get_indexes("workspace_turn_activities")}
        if index_name in existing:
            op.drop_index(index_name, table_name="workspace_turn_activities")
    op.drop_table("workspace_turn_activities")
    for index_name in (
        "ix_workspace_turns_conversation",
        "ix_workspace_turns_workspace_started",
        "ix_workspace_turns_conversation_id",
        "ix_workspace_turns_workspace_id",
    ):
        existing = {index["name"] for index in inspector.get_indexes("workspace_turns")}
        if index_name in existing:
            op.drop_index(index_name, table_name="workspace_turns")
    op.drop_table("workspace_turns")
