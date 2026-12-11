"""Add issued PDF history and notes for price observations."""

from alembic import op
import sqlalchemy as sa

revision = "f186e1f2a6b7"
down_revision = "f185d0e1f2a5"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("price_observations", sa.Column("notes", sa.Text(), nullable=True))
    op.create_table(
        "issued_price_reports",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("query_json", sa.Text(), nullable=False),
        sa.Column("context_json", sa.Text(), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("media_type", sa.String(length=100), nullable=False),
        sa.Column("storage_relpath", sa.String(length=512), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_relpath"),
    )
    op.create_index(
        "ix_issued_price_reports_workspace_id",
        "issued_price_reports",
        ["workspace_id"],
        unique=False,
    )
    op.create_index(
        "ix_issued_price_reports_workspace_created_at",
        "issued_price_reports",
        ["workspace_id", "created_at"],
        unique=False,
    )


def downgrade():
    op.drop_index(
        "ix_issued_price_reports_workspace_created_at",
        table_name="issued_price_reports",
    )
    op.drop_index(
        "ix_issued_price_reports_workspace_id",
        table_name="issued_price_reports",
    )
    op.drop_table("issued_price_reports")
    op.drop_column("price_observations", "notes")
