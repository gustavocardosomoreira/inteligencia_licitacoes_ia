"""Keep the last admitted confirmed revision per conversation (#203)."""
from alembic import op
import sqlalchemy as sa

revision = "f191c6d0e1f2"
down_revision = "f190b5c9d0e1"
branch_labels = None
depends_on = None


def upgrade():
    # Existing conversation history cannot establish a previous revision reliably.
    op.add_column("workspace_conversations", sa.Column("last_referential_revision", sa.String(), nullable=True))


def downgrade():
    op.drop_column("workspace_conversations", "last_referential_revision")
