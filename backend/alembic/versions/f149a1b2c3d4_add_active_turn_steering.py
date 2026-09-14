"""add durable active-turn steering

Revision ID: f149a1b2c3d4
Revises: e4b7c9d2a610
Create Date: 2026-09-14
"""

from alembic import op
import sqlalchemy as sa


revision = "f149a1b2c3d4"
down_revision = "e4b7c9d2a610"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("workspace_chats") as batch_op:
        batch_op.add_column(sa.Column("client_message_id", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("delivery_state", sa.String(length=32), nullable=True))
        batch_op.create_index("ix_workspace_chats_client_message_id", ["client_message_id"])
        batch_op.create_unique_constraint(
            "uq_workspace_chat_client_message",
            ["workspace_id", "conversation_id", "client_message_id"],
        )

    op.create_table(
        "workspace_turn_steering",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("conversation_id", sa.String(), nullable=False),
        sa.Column("turn_id", sa.String(), nullable=False),
        sa.Column("investigation_id", sa.String(), nullable=True),
        sa.Column("message_id", sa.Integer(), nullable=False),
        sa.Column("client_message_id", sa.String(length=160), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("requested_delivery_policy", sa.String(length=32), nullable=False),
        sa.Column("delivery_mode", sa.String(length=32), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("promoted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["workspace_conversations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["turn_id"], ["workspace_turns.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["message_id"], ["workspace_chats.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "conversation_id",
            "idempotency_key",
            name="uq_workspace_turn_steering_idempotency",
        ),
        sa.UniqueConstraint(
            "turn_id",
            "sequence",
            name="uq_workspace_turn_steering_sequence",
        ),
    )
    for column in ("workspace_id", "conversation_id", "turn_id", "investigation_id", "message_id"):
        op.create_index(
            f"ix_workspace_turn_steering_{column}",
            "workspace_turn_steering",
            [column],
        )


def downgrade() -> None:
    op.drop_table("workspace_turn_steering")
    with op.batch_alter_table("workspace_chats") as batch_op:
        batch_op.drop_constraint("uq_workspace_chat_client_message", type_="unique")
        batch_op.drop_index("ix_workspace_chats_client_message_id")
        batch_op.drop_column("delivery_state")
        batch_op.drop_column("client_message_id")
