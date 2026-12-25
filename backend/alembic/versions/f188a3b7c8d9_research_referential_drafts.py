"""Persist Workspace-owned formal Referential drafts (#203)."""

from alembic import op
import sqlalchemy as sa


revision = "f188a3b7c8d9"
down_revision = "f187f2a6b7c8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "research_referential_drafts",
        sa.Column("workspace_id", sa.String(), sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("draft_id", sa.String(), nullable=False, unique=True),
        sa.Column("base_revision_id", sa.String(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("descricao_necessidade", sa.Text(), nullable=False),
        sa.Column("criterios_json", sa.Text(), nullable=False),
        sa.Column("updated_by", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("research_referential_drafts")
