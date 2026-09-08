"""scope active-turn leases to durable conversations

Revision ID: a9d7c2e4f601
Revises: f3a6b8c1d4e2
Create Date: 2026-09-05
"""

from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa


revision: str = "a9d7c2e4f601"
down_revision: Union[str, Sequence[str], None] = "f3a6b8c1d4e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _durable_conversation_id(connection, workspace_id: str, value: str | None) -> str:
    if value:
        exact = connection.execute(
            sa.text(
                "SELECT id FROM workspace_conversations "
                "WHERE workspace_id = :workspace_id AND id = :value LIMIT 1"
            ),
            {"workspace_id": workspace_id, "value": value},
        ).first()
        if exact:
            return exact[0]
        by_sdk = connection.execute(
            sa.text(
                "SELECT id FROM workspace_conversations "
                "WHERE workspace_id = :workspace_id AND sdk_conversation_id = :value "
                "ORDER BY created_at ASC, id ASC LIMIT 1"
            ),
            {"workspace_id": workspace_id, "value": value},
        ).first()
        if by_sdk:
            return by_sdk[0]

    existing = connection.execute(
        sa.text(
            "SELECT id FROM workspace_conversations "
            "WHERE workspace_id = :workspace_id "
            "ORDER BY created_at ASC, id ASC LIMIT 1"
        ),
        {"workspace_id": workspace_id},
    ).first()
    if existing:
        return existing[0]

    workspace = connection.execute(
        sa.text(
            "SELECT sdk_conversation_id, sdk_storage_path FROM workspaces "
            "WHERE id = :workspace_id"
        ),
        {"workspace_id": workspace_id},
    ).mappings().first()
    conversation_id = str(uuid.uuid4())
    connection.execute(
        sa.text(
            "INSERT INTO workspace_conversations "
            "(id, workspace_id, title, sdk_conversation_id, sdk_storage_path, created_at, updated_at) "
            "VALUES (:id, :workspace_id, :title, :sdk_conversation_id, :sdk_storage_path, "
            "CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
        ),
        {
            "id": conversation_id,
            "workspace_id": workspace_id,
            "title": "Conversa Principal",
            "sdk_conversation_id": workspace["sdk_conversation_id"] if workspace else None,
            "sdk_storage_path": workspace["sdk_storage_path"] if workspace else None,
        },
    )
    return conversation_id


def upgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    if "workspace_conversation_leases" not in inspector.get_table_names():
        return

    rows = connection.execute(
        sa.text(
            "SELECT workspace_id, conversation_id, lease_token, acquired_at, expires_at "
            "FROM workspace_conversation_leases"
        )
    ).mappings().all()

    op.create_table(
        "workspace_conversation_leases_v2",
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("conversation_id", sa.String(), nullable=False),
        sa.Column("lease_token", sa.String(), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("workspace_id", "conversation_id"),
    )
    for row in rows:
        conversation_id = _durable_conversation_id(
            connection,
            row["workspace_id"],
            row["conversation_id"],
        )
        connection.execute(
            sa.text(
                "INSERT INTO workspace_conversation_leases_v2 "
                "(workspace_id, conversation_id, lease_token, acquired_at, expires_at) "
                "VALUES (:workspace_id, :conversation_id, :lease_token, :acquired_at, :expires_at)"
            ),
            {
                "workspace_id": row["workspace_id"],
                "conversation_id": conversation_id,
                "lease_token": row["lease_token"],
                "acquired_at": row["acquired_at"],
                "expires_at": row["expires_at"],
            },
        )

    if "ix_workspace_conversation_leases_lease_token" in {
        index["name"] for index in inspector.get_indexes("workspace_conversation_leases")
    }:
        op.drop_index(
            "ix_workspace_conversation_leases_lease_token",
            table_name="workspace_conversation_leases",
        )
    op.drop_table("workspace_conversation_leases")
    op.rename_table("workspace_conversation_leases_v2", "workspace_conversation_leases")
    op.create_index(
        "ix_workspace_conversation_leases_lease_token",
        "workspace_conversation_leases",
        ["lease_token"],
        unique=False,
    )


def downgrade() -> None:
    connection = op.get_bind()
    inspector = sa.inspect(connection)
    if "workspace_conversation_leases" not in inspector.get_table_names():
        return

    rows = connection.execute(
        sa.text(
            "SELECT workspace_id, conversation_id, lease_token, acquired_at, expires_at "
            "FROM workspace_conversation_leases ORDER BY acquired_at DESC"
        )
    ).mappings().all()

    op.create_table(
        "workspace_conversation_leases_v1",
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("conversation_id", sa.String(), nullable=True),
        sa.Column("lease_token", sa.String(), nullable=False),
        sa.Column("acquired_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.PrimaryKeyConstraint("workspace_id"),
    )
    kept_workspaces: set[str] = set()
    for row in rows:
        if row["workspace_id"] in kept_workspaces:
            continue
        kept_workspaces.add(row["workspace_id"])
        connection.execute(
            sa.text(
                "INSERT INTO workspace_conversation_leases_v1 "
                "(workspace_id, conversation_id, lease_token, acquired_at, expires_at) "
                "VALUES (:workspace_id, :conversation_id, :lease_token, :acquired_at, :expires_at)"
            ),
            dict(row),
        )

    if "ix_workspace_conversation_leases_lease_token" in {
        index["name"] for index in inspector.get_indexes("workspace_conversation_leases")
    }:
        op.drop_index(
            "ix_workspace_conversation_leases_lease_token",
            table_name="workspace_conversation_leases",
        )
    op.drop_table("workspace_conversation_leases")
    op.rename_table("workspace_conversation_leases_v1", "workspace_conversation_leases")
    op.create_index(
        "ix_workspace_conversation_leases_lease_token",
        "workspace_conversation_leases",
        ["lease_token"],
        unique=False,
    )
