"""Harden Workspace document export recovery and deduplication.

Revision ID: f179f7a8b9c0
Revises: f178e6f7a8b9
"""

from alembic import op
import sqlalchemy as sa


revision = "f179f7a8b9c0"
down_revision = "f178e6f7a8b9"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("workspace_document_exports", sa.Column("run_token", sa.String(length=36), nullable=True))
    op.add_column(
        "workspace_document_exports",
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "workspace_document_exports",
        sa.Column("recovery_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "workspace_document_exports",
        sa.Column("last_enqueued_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_workspace_document_exports_lease_expires_at",
        "workspace_document_exports",
        ["lease_expires_at"],
    )

    # Preserve one active materialization for each real work identity. Any
    # pre-existing cross-scope duplicate remains audit-visible as failed.
    connection = op.get_bind()
    duplicate_ids = connection.execute(sa.text("""
        SELECT id
        FROM (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY workspace_id, candidate_signature
                       ORDER BY created_at ASC, id ASC
                   ) AS duplicate_rank
            FROM workspace_document_exports
            WHERE status IN ('queued', 'running')
        ) ranked
        WHERE duplicate_rank > 1
    """)).scalars().all()
    if duplicate_ids:
        connection.execute(
            sa.text("""
                UPDATE workspace_document_exports
                SET status = 'failed',
                    error = 'Exportação ativa duplicada reconciliada durante migração.',
                    completed_at = CURRENT_TIMESTAMP,
                    run_token = NULL,
                    lease_expires_at = NULL
                WHERE id IN :ids
            """).bindparams(sa.bindparam("ids", expanding=True)),
            {"ids": list(duplicate_ids)},
        )

    op.drop_index(
        "uq_workspace_document_export_active_signature",
        table_name="workspace_document_exports",
    )
    op.create_index(
        "uq_workspace_document_export_active_signature",
        "workspace_document_exports",
        ["workspace_id", "candidate_signature"],
        unique=True,
        sqlite_where=sa.text("status IN ('queued', 'running')"),
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.alter_column("workspace_document_exports", "recovery_count", server_default=None)


def downgrade():
    op.drop_index(
        "uq_workspace_document_export_active_signature",
        table_name="workspace_document_exports",
    )
    op.create_index(
        "uq_workspace_document_export_active_signature",
        "workspace_document_exports",
        ["workspace_id", "scope", "candidate_signature"],
        unique=True,
        sqlite_where=sa.text("status IN ('queued', 'running')"),
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.drop_index(
        "ix_workspace_document_exports_lease_expires_at",
        table_name="workspace_document_exports",
    )
    op.drop_column("workspace_document_exports", "last_enqueued_at")
    op.drop_column("workspace_document_exports", "recovery_count")
    op.drop_column("workspace_document_exports", "lease_expires_at")
    op.drop_column("workspace_document_exports", "run_token")
