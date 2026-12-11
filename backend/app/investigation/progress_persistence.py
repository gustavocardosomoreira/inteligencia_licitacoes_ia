"""Immutable progress revisions and operation receipts."""

import json
from uuid import uuid4

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from app.db.base import _utcnow
from app.db.models import Base
from app.db.workspace_models import Workspace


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


def lock_progress_workspace(db, workspace_id):
    """Serialize progress mutations with the same lock, including price corrections."""
    return db.query(Workspace).filter_by(id=workspace_id).with_for_update().one_or_none()


def append_progress_revision(db, workspace_id, key, revision, sequence, state, *, actor):
    """Append to progress in the caller's transaction; the workspace lock is held."""
    ref = "bas_" + uuid4().hex
    db.add(WorkspaceProgressRevision(
        id=ref, workspace_id=workspace_id, scope_key=key,
        referential_revision=revision, sequence=sequence + 1,
        state_json=json.dumps(state, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        actor=actor,
    ))
    db.flush()
    return ref


def invalidate_price_findings(db, workspace_id, observation_ids, assessment_ids):
    """Remove affected current findings, leaving immutable revisions and receipts intact."""
    lock_progress_workspace(db, workspace_id)
    latest = {}
    rows = db.query(WorkspaceProgressRevision).filter_by(
        workspace_id=workspace_id,
    ).order_by(WorkspaceProgressRevision.sequence.desc()).all()
    for row in rows:
        latest.setdefault(row.scope_key, row)
    for row in latest.values():
        state = json.loads(row.state_json)
        findings = state.get("achados", [])
        removed = {
            finding["referencia"] for finding in findings
            if observation_ids.intersection(finding.get("observacoes_preco", []))
            or assessment_ids.intersection(finding.get("avaliacoes_preco", []))
        }
        if not removed:
            continue
        state["achados"] = [
            finding for finding in findings if finding["referencia"] not in removed
        ]
        for finding in state["achados"]:
            if finding.get("substitui") in removed:
                finding["substitui"] = None
        if state.get("encerramento"):
            state["encerramento"]["achados"] = [
                ref for ref in state["encerramento"]["achados"] if ref not in removed
            ]
        append_progress_revision(
            db, workspace_id, row.scope_key, row.referential_revision, row.sequence,
            state, actor="price-evidence-correction",
        )
