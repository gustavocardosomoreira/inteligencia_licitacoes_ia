"""Immutable progress revisions and operation receipts."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from app.db.base import _utcnow
from app.db.models import Base


class WorkspaceProgressRevision(Base):
    __tablename__ = "workspace_progress_revisions"
    __table_args__ = (
        UniqueConstraint("workspace_id", "scope_key", "sequence", name="uq_progress_scope_sequence"),
    )

    id = Column(String(68), primary_key=True)
    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    scope_key = Column(String(68), nullable=False)
    referential_revision = Column(String, nullable=True)
    sequence = Column(Integer, nullable=False)
    state_json = Column(Text, nullable=False)
    actor = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class WorkspaceProgressReceipt(Base):
    __tablename__ = "workspace_progress_receipts"

    id = Column(String(68), primary_key=True)
    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    request_json = Column(Text, nullable=False)
    result_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
