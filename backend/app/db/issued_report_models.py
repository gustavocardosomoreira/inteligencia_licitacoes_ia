"""Durable metadata for PDF reports that were actually emitted."""

import uuid

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text

from app.db.base import _utcnow
from app.db.models import Base


class IssuedPriceReport(Base):
    """One emitted PDF whose original bytes are retained in persistent storage."""

    __tablename__ = "issued_price_reports"
    __table_args__ = (
        Index(
            "ix_issued_price_reports_workspace_created_at",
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
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    query_json = Column(Text, nullable=False, default="{}")
    context_json = Column(Text, nullable=False, default="{}")
    filename = Column(String(255), nullable=False)
    media_type = Column(String(100), nullable=False, default="application/pdf")
    storage_relpath = Column(String(512), nullable=False, unique=True)
    sha256 = Column(String(64), nullable=False)
    size_bytes = Column(Integer, nullable=False)
