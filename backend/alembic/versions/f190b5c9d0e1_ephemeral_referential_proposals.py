"""Remove unused persistent editing state, retaining confirmed receipts (#203)."""
from alembic import op
import sqlalchemy as sa

revision = "f190b5c9d0e1"
down_revision = "f189a4b8c9d0"
branch_labels = None
depends_on = None

DRAFTS = "research_referential_drafts"
RECEIPTS = "referential_confirmation_receipts"


def _require_empty(table):
    # Never discard unconfirmed work or synthesize unavailable receipt identity.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(sa.text(f"LOCK TABLE {table} IN ACCESS EXCLUSIVE MODE"))
    if bind.execute(sa.text(f"SELECT COUNT(*) FROM {table}")).scalar_one():
        raise RuntimeError(f"Cannot migrate nonempty {table}; reconcile existing data first")


def upgrade():
    _require_empty(DRAFTS)
    # Old receipts retain command, actor and result. They cannot be replayed
    # under the new content-based protocol because their payload is unavailable.
    with op.batch_alter_table(RECEIPTS) as batch:
        batch.add_column(sa.Column("request_fingerprint", sa.String(64), nullable=True))
        batch.drop_column("draft_id")
        batch.drop_column("draft_version")
    op.drop_table(DRAFTS)


def downgrade():
    _require_empty(RECEIPTS)
    with op.batch_alter_table(RECEIPTS) as batch:
        batch.drop_column("request_fingerprint")
        batch.add_column(sa.Column("draft_id", sa.String(), nullable=False))
        batch.add_column(sa.Column("draft_version", sa.Integer(), nullable=False))
    op.create_table(
        DRAFTS,
        sa.Column("workspace_id", sa.String(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("draft_id", sa.String(), nullable=False, unique=True),
        sa.Column("base_revision_id", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("descricao_necessidade", sa.Text(), nullable=False),
        sa.Column("criterios_json", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
