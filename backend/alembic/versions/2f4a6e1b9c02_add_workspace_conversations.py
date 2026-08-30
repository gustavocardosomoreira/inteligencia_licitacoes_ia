"""add durable workspace conversations and partition legacy chat history

Revision ID: 2f4a6e1b9c02
Revises: 19dabac
Create Date: 2026-08-30
"""

from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa


revision: str = "2f4a6e1b9c02"
down_revision: Union[str, Sequence[str], None] = "19dabac"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    table_names = set(inspector.get_table_names())

    if "workspace_conversations" not in table_names:
        op.create_table(
            "workspace_conversations",
            sa.Column("id", sa.String(), nullable=False),
            sa.Column("workspace_id", sa.String(), nullable=False),
            sa.Column("title", sa.String(length=120), nullable=False),
            sa.Column("sdk_conversation_id", sa.String(), nullable=True),
            sa.Column("sdk_storage_path", sa.String(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
            sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            "ix_workspace_conversations_workspace_id",
            "workspace_conversations",
            ["workspace_id"],
            unique=False,
        )

    chat_columns = {column["name"] for column in inspector.get_columns("workspace_chats")}
    if "conversation_id" not in chat_columns:
        # Nullable is intentional: old rows are backfilled below and the
        # column remains nullable for rolling deployments during upgrade.
        op.add_column(
            "workspace_chats",
            sa.Column("conversation_id", sa.String(), nullable=True),
        )
        if "ix_workspace_chats_conversation_id" not in {
            index["name"] for index in sa.inspect(bind).get_indexes("workspace_chats")
        }:
            op.create_index(
                "ix_workspace_chats_conversation_id",
                "workspace_chats",
                ["conversation_id"],
                unique=False,
            )

    connection = op.get_bind()
    workspaces = connection.execute(
        sa.text(
            "SELECT id, sdk_conversation_id, sdk_storage_path "
            "FROM workspaces ORDER BY id"
        )
    ).mappings()
    for workspace in workspaces:
        existing = connection.execute(
            sa.text(
                "SELECT id FROM workspace_conversations "
                "WHERE workspace_id = :workspace_id "
                "ORDER BY created_at ASC, id ASC LIMIT 1"
            ),
            {"workspace_id": workspace["id"]},
        ).first()
        if existing:
            conversation_id = existing[0]
        else:
            conversation_id = str(uuid.uuid4())
            connection.execute(
                sa.text(
                    "INSERT INTO workspace_conversations "
                    "(id, workspace_id, title, sdk_conversation_id, sdk_storage_path, created_at, updated_at) "
                    "VALUES (:id, :workspace_id, :title, :sdk_conversation_id, :sdk_storage_path, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
                ),
                {
                    "id": conversation_id,
                    "workspace_id": workspace["id"],
                    "title": "Conversa Principal",
                    "sdk_conversation_id": workspace["sdk_conversation_id"],
                    "sdk_storage_path": workspace["sdk_storage_path"],
                },
            )
        connection.execute(
            sa.text(
                "UPDATE workspace_chats SET conversation_id = :conversation_id "
                "WHERE workspace_id = :workspace_id AND conversation_id IS NULL"
            ),
            {"conversation_id": conversation_id, "workspace_id": workspace["id"]},
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "workspace_chats" in inspector.get_table_names():
        if "conversation_id" in {
            column["name"] for column in inspector.get_columns("workspace_chats")
        }:
            if "ix_workspace_chats_conversation_id" in {
                index["name"] for index in inspector.get_indexes("workspace_chats")
            }:
                op.drop_index(
                    "ix_workspace_chats_conversation_id",
                    table_name="workspace_chats",
                )
            with op.batch_alter_table("workspace_chats") as batch_op:
                batch_op.drop_column("conversation_id")
    inspector = sa.inspect(bind)
    if "workspace_conversations" in inspector.get_table_names():
        if "ix_workspace_conversations_workspace_id" in {
            index["name"]
            for index in inspector.get_indexes("workspace_conversations")
        }:
            op.drop_index(
                "ix_workspace_conversations_workspace_id",
                table_name="workspace_conversations",
            )
        op.drop_table("workspace_conversations")
