"""Durable projection for asynchronous Workspace document exports."""

from __future__ import annotations

import uuid

from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Index, Integer, String, Text, text

from app.db.base import _utcnow
from app.db.models import Base


class WorkspaceDocumentExport(Base):
    """One durable collective ZIP job owned by a Workspace."""

    __tablename__ = "workspace_document_exports"
    __table_args__ = (
        Index(
            "uq_workspace_document_export_active_signature",
            "workspace_id",
            "candidate_signature",
            unique=True,
            sqlite_where=text("status IN ('queued', 'running')"),
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
        Index(
            "ix_workspace_document_export_workspace_created",
            "workspace_id",
            "created_at",
        ),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(
        String,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    scope = Column(String(16), nullable=False)
    candidate_ids_json = Column(Text, nullable=False)
    candidate_signature = Column(String(64), nullable=False)
    status = Column(String(24), nullable=False, default="queued", index=True)

    candidate_total = Column(Integer, nullable=False, default=0)
    candidate_completed = Column(Integer, nullable=False, default=0)
    file_total = Column(Integer, nullable=False, default=0)
    file_completed = Column(Integer, nullable=False, default=0)
    bytes_processed = Column(BigInteger, nullable=False, default=0)
    omitted_count = Column(Integer, nullable=False, default=0)

    filename = Column(String, nullable=True)
    artifact_key = Column(String, nullable=True)
    error = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    run_token = Column(String(36), nullable=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True, index=True)
    recovery_count = Column(Integer, nullable=False, default=0)
    last_enqueued_at = Column(DateTime(timezone=True), nullable=True)
