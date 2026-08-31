"""Link persisted assistant messages to their activity turn.

Revision ID: c93f1a6b4e21
Revises: 6f3b2d9c4a10
Create Date: 2026-08-30
"""

from alembic import op
import sqlalchemy as sa


revision = "c93f1a6b4e21"
down_revision = "6f3b2d9c4a10"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("workspace_chats") as batch_op:
        batch_op.add_column(sa.Column("turn_id", sa.String(), nullable=True))
        batch_op.create_index("ix_workspace_chats_turn_id", ["turn_id"])
        batch_op.create_foreign_key(
            "fk_workspace_chats_turn_id_workspace_turns",
            "workspace_turns",
            ["turn_id"], ["id"],
        )


def downgrade():
    with op.batch_alter_table("workspace_chats") as batch_op:
        batch_op.drop_constraint("fk_workspace_chats_turn_id_workspace_turns", type_="foreignkey")
        batch_op.drop_index("ix_workspace_chats_turn_id")
        batch_op.drop_column("turn_id")
