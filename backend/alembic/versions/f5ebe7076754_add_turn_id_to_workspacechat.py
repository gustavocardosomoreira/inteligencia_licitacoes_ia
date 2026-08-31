"""Add turn_id to WorkspaceChat

Revision ID: f5ebe7076754
Revises: b7d4e6f8a9c1
Create Date: 2026-08-31 18:51:42.772076

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f5ebe7076754'
down_revision: Union[str, Sequence[str], None] = 'b7d4e6f8a9c1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('workspace_chats', sa.Column('turn_id', sa.String(), nullable=True))
    op.create_index(op.f('ix_workspace_chats_turn_id'), 'workspace_chats', ['turn_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_workspace_chats_turn_id'), table_name='workspace_chats')
    op.drop_column('workspace_chats', 'turn_id')
