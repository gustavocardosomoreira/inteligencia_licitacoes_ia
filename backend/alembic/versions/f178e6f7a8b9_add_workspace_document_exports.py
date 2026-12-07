"""Add durable asynchronous Workspace document exports.

Revision ID: f178e6f7a8b9
Revises: f182c9d0e1f2
"""

from alembic import op
import sqlalchemy as sa


revision = "f178e6f7a8b9"
down_revision = "f182c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workspace_document_exports",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "workspace_id",
            sa.String(),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("candidate_ids_json", sa.Text(), nullable=False),
        sa.Column("candidate_signature", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("candidate_total", sa.Integer(), nullable=False),
        sa.Column("candidate_completed", sa.Integer(), nullable=False),
        sa.Column("file_total", sa.Integer(), nullable=False),
        sa.Column("file_completed", sa.Integer(), nullable=False),
        sa.Column("bytes_processed", sa.BigInteger(), nullable=False),
        sa.Column("omitted_count", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(), nullable=True),
        sa.Column("artifact_key", sa.String(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_workspace_document_exports_workspace_id",
        "workspace_document_exports",
        ["workspace_id"],
    )
    op.create_index(
        "ix_workspace_document_exports_status",
        "workspace_document_exports",
        ["status"],
    )
    op.create_index(
        "ix_workspace_document_exports_expires_at",
        "workspace_document_exports",
        ["expires_at"],
    )
    op.create_index(
        "ix_workspace_document_export_workspace_created",
        "workspace_document_exports",
        ["workspace_id", "created_at"],
    )
    op.create_index(
        "uq_workspace_document_export_active_signature",
        "workspace_document_exports",
        ["workspace_id", "scope", "candidate_signature"],
        unique=True,
        sqlite_where=sa.text("status IN ('queued', 'running')"),
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )


def downgrade():
    op.drop_index(
        "uq_workspace_document_export_active_signature",
        table_name="workspace_document_exports",
    )
    op.drop_index(
        "ix_workspace_document_export_workspace_created",
        table_name="workspace_document_exports",
    )
    op.drop_index(
        "ix_workspace_document_exports_expires_at",
        table_name="workspace_document_exports",
    )
    op.drop_index(
        "ix_workspace_document_exports_status",
        table_name="workspace_document_exports",
    )
    op.drop_index(
        "ix_workspace_document_exports_workspace_id",
        table_name="workspace_document_exports",
    )
    op.drop_table("workspace_document_exports")
