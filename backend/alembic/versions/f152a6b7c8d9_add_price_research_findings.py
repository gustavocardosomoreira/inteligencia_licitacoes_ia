"""add capability-owned Price Research findings

Revision ID: f152a6b7c8d9
Revises: f151c4d5e6a7
Create Date: 2026-09-15
"""

from alembic import op
import sqlalchemy as sa


revision = "f152a6b7c8d9"
down_revision = "f151c4d5e6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "price_research_findings",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("workspace_id", sa.String(), nullable=False),
        sa.Column("investigation_id", sa.String(), nullable=False),
        sa.Column("scope_snapshot_id", sa.String(), nullable=True),
        sa.Column("referential_revision", sa.String(), nullable=False),
        sa.Column("candidate_id", sa.Integer(), nullable=True),
        sa.Column("claim_text", sa.Text(), nullable=False),
        sa.Column("evidence_refs_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("assessment_refs_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("requires_comparability", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("admission_operation_id", sa.String(length=200), nullable=False),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["candidate_id"], ["workspace_candidates.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id",
            "admission_operation_id",
            name="uq_price_research_findings_admission_operation",
        ),
    )
    op.create_index(
        "ix_price_research_findings_workspace_investigation",
        "price_research_findings",
        ["workspace_id", "investigation_id"],
        unique=False,
    )
    op.create_index(
        "ix_price_research_findings_workspace_revision",
        "price_research_findings",
        ["workspace_id", "referential_revision"],
        unique=False,
    )
    op.create_index(
        "ix_price_research_findings_investigation_id",
        "price_research_findings",
        ["investigation_id"],
        unique=False,
    )
    op.create_index(
        "ix_price_research_findings_scope_snapshot_id",
        "price_research_findings",
        ["scope_snapshot_id"],
        unique=False,
    )
    op.create_index(
        "ix_price_research_findings_referential_revision",
        "price_research_findings",
        ["referential_revision"],
        unique=False,
    )
    op.create_index(
        "ix_price_research_findings_candidate_id",
        "price_research_findings",
        ["candidate_id"],
        unique=False,
    )
    op.create_index(
        "ix_price_research_findings_workspace_id",
        "price_research_findings",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("price_research_findings")
