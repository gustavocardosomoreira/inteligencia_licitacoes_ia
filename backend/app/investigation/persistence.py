"""Investigation-owned persistence rows.

These rows preserve mission and continuity metadata. Capability evidence and
conversation transcripts remain in their existing owning modules.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint

from app.db.base import _utcnow
from app.db.models import Base


class WorkspaceInvestigation(Base):
    __tablename__ = "workspace_investigations"
    __table_args__ = (
        UniqueConstraint(
            "workspace_id",
            "idempotency_key",
            name="uq_workspace_investigations_idempotency",
        ),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(
        String,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    referential_revision = Column(String, nullable=True)
    primary_capability = Column(String, nullable=False)
    mission = Column(Text, nullable=False)
    origin = Column(String, nullable=False)
    status = Column(String, nullable=False, default="open")
    summary_line = Column(String(240), nullable=False)
    idempotency_key = Column(String(160), nullable=True)
    predecessor_investigation_id = Column(
        String,
        ForeignKey("workspace_investigations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    successor_investigation_id = Column(
        String,
        ForeignKey("workspace_investigations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    completion_reason = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )
    completed_at = Column(DateTime(timezone=True), nullable=True)


class InvestigationCandidateLink(Base):
    __tablename__ = "investigation_candidate_links"

    investigation_id = Column(
        String,
        ForeignKey("workspace_investigations.id", ondelete="CASCADE"),
        primary_key=True,
    )
    candidate_id = Column(
        Integer,
        ForeignKey("workspace_candidates.id", ondelete="CASCADE"),
        primary_key=True,
    )
    linked_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class InvestigationScopeSnapshotRow(Base):
    __tablename__ = "investigation_scope_snapshots"
    __table_args__ = (
        UniqueConstraint(
            "investigation_id",
            "sequence",
            name="uq_investigation_scope_sequence",
        ),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    investigation_id = Column(
        String,
        ForeignKey("workspace_investigations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workspace_id = Column(
        String,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sequence = Column(Integer, nullable=False)
    referential_revision = Column(String, nullable=True)
    population_count = Column(Integer, nullable=False)
    reason = Column(String(80), nullable=False)
    trigger_ref = Column(String(200), nullable=True)
    acquisition_json = Column(Text, nullable=False, default="{}")
    previous_snapshot_id = Column(
        String,
        ForeignKey("investigation_scope_snapshots.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class InvestigationScopeMemberRow(Base):
    __tablename__ = "investigation_scope_members"

    snapshot_id = Column(
        String,
        ForeignKey("investigation_scope_snapshots.id", ondelete="CASCADE"),
        primary_key=True,
    )
    candidate_id = Column(Integer, primary_key=True)
    canonical_candidate_key = Column(String, nullable=False)
    ordinal = Column(Integer, nullable=False)


class InvestigationTrajectoryRow(Base):
    __tablename__ = "investigation_trajectories"

    id = Column(String, primary_key=True)
    investigation_id = Column(
        String,
        ForeignKey("workspace_investigations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workspace_id = Column(
        String,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    candidate_id = Column(
        Integer,
        ForeignKey("workspace_candidates.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    purpose = Column(String(120), nullable=False)
    conversation_id = Column(
        String,
        ForeignKey("workspace_conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    root_turn_id = Column(
        String,
        ForeignKey("workspace_turns.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    child_turn_id = Column(
        String,
        ForeignKey("workspace_turns.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    provider_trajectory_ref = Column(Text, nullable=True)
    predecessor_trajectory_id = Column(
        String,
        ForeignKey("investigation_trajectories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    successor_trajectory_id = Column(
        String,
        ForeignKey("investigation_trajectories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    replacement_reason = Column(Text, nullable=True)
    continuation_status = Column(String(40), nullable=False, default="resumable")
    strategy_id = Column(String(120), nullable=True)
    strategy_version = Column(String(80), nullable=True)
    strategy_origin = Column(String(240), nullable=True)
    strategy_notice = Column(Text, nullable=True)
    strategy_is_adapted = Column(Boolean, nullable=False, default=False)
    harness_id = Column(String(120), nullable=True)
    harness_version = Column(String(80), nullable=True)
    model_id = Column(String(200), nullable=True)
    target_scope_count = Column(Integer, nullable=True)
    steering_count = Column(Integer, nullable=False, default=0)
    outcome = Column(String(40), nullable=True)
    latency_ms = Column(Float, nullable=True)
    provider_cost = Column(Float, nullable=True)
    proposed_claim_count = Column(Integer, nullable=False, default=0)
    admitted_evidence_count = Column(Integer, nullable=False, default=0)
    evaluation_json = Column(Text, nullable=False, default="{}")
    first_activity_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    last_activity_at = Column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )


class InvestigationCheckpointRow(Base):
    __tablename__ = "investigation_checkpoints"
    __table_args__ = (
        UniqueConstraint(
            "investigation_id",
            "sequence",
            name="uq_investigation_checkpoint_sequence",
        ),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    investigation_id = Column(
        String,
        ForeignKey("workspace_investigations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    workspace_id = Column(
        String,
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sequence = Column(Integer, nullable=False)
    schema_version = Column(Integer, nullable=False, default=1)
    reason = Column(String(80), nullable=False)
    payload_json = Column(Text, nullable=False)
    trajectory_id = Column(
        String,
        ForeignKey("investigation_trajectories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    conversation_id = Column(
        String,
        ForeignKey("workspace_conversations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    turn_id = Column(
        String,
        ForeignKey("workspace_turns.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
