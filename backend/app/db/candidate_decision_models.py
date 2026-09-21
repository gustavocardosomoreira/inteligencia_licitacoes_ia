"""Durable projections for candidate decisions, cohorts, and report samples.

The legacy ``WorkspaceCandidate`` columns predate the workspace intelligence
model and intentionally remain untouched.  These tables are an additive
ledger: the current projection is convenient to query while every transition
is retained in ``CandidateDecisionEvent`` for audit and reversibility.

Importing this module registers the tables with the application's shared
SQLAlchemy ``Base``.  Production database startup/migrations should import it
alongside the other workspace models (see the integration note in the issue).
"""

import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.db.base import _utcnow
from app.db.models import Base


class CandidateDecisionState(Base):
    """Current, independently queryable dimensions for one candidate."""

    __tablename__ = "candidate_decision_states"
    __table_args__ = (
        UniqueConstraint("workspace_id", "candidate_id", name="uq_candidate_decision_state_candidate"),
    )

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    candidate_id = Column(Integer, ForeignKey("workspace_candidates.id", ondelete="CASCADE"), nullable=False, index=True)

    # Cheap metadata signal.  It is deliberately not a gate for semantic
    # review, cohort membership, or explicit user intent.
    quick_viability = Column(String, nullable=False, default="unknown")
    quick_viability_reason = Column(Text, nullable=True)
    quick_viability_at = Column(DateTime(timezone=True), nullable=True)

    # Recall-first machine advice.  User decisions never overwrite this.
    semantic_triage = Column(String, nullable=False, default="unknown")
    semantic_triage_rationale = Column(Text, nullable=True)
    semantic_triage_at = Column(DateTime(timezone=True), nullable=True)
    semantic_triage_referential_revision = Column(String, nullable=True)

    # Reversible human decision with complete attribution.
    user_disposition = Column(String, nullable=False, default="neutral")
    disposition_reason = Column(Text, nullable=True)
    disposition_actor = Column(String, nullable=True)
    disposition_at = Column(DateTime(timezone=True), nullable=True)
    disposition_referential_revision = Column(String, nullable=True)

    # Analysis execution lifecycle, independent from evidence validity.
    analysis_lifecycle = Column(String, nullable=False, default="not_started")
    analysis_lifecycle_reason = Column(Text, nullable=True)
    analysis_lifecycle_at = Column(DateTime(timezone=True), nullable=True)
    analysis_lifecycle_referential_revision = Column(String, nullable=True)

    # Evidence/report policy projection, independent from user disposition.
    evidence_eligibility = Column(String, nullable=False, default="unknown")
    evidence_eligibility_reason = Column(Text, nullable=True)
    evidence_eligibility_at = Column(DateTime(timezone=True), nullable=True)
    evidence_eligibility_referential_revision = Column(String, nullable=True)

    # Revision currently used for interpretation of this projection.
    current_referential_revision = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    workspace = relationship("Workspace", back_populates="decision_states")
    candidate = relationship("WorkspaceCandidate", back_populates="decision_states")


class CandidateDecisionEvent(Base):
    """Append-only audit entry for a dimension transition."""

    __tablename__ = "candidate_decision_events"

    id = Column(Integer, primary_key=True, index=True)
    workspace_id = Column(String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    candidate_id = Column(Integer, ForeignKey("workspace_candidates.id", ondelete="CASCADE"), nullable=False, index=True)
    dimension = Column(String, nullable=False, index=True)
    previous_value = Column(String, nullable=True)
    new_value = Column(String, nullable=False)
    reason = Column(Text, nullable=True)
    actor = Column(String, nullable=True)
    referential_revision = Column(String, nullable=True)
    occurred_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    workspace = relationship("Workspace", back_populates="decision_events")
    candidate = relationship("WorkspaceCandidate", back_populates="decision_events")


class ResearchCohort(Base):
    """User-curated set for joint work, intentionally not an evidence gate."""

    __tablename__ = "research_cohorts"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    created_by = Column(String, nullable=True)
    referential_revision = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow)

    workspace = relationship("Workspace", back_populates="research_cohorts")
    members = relationship(
        "ResearchCohortMember",
        back_populates="cohort",
        cascade="all, delete-orphan",
        order_by="ResearchCohortMember.position",
    )


class ResearchCohortMember(Base):
    """Ordered candidate membership in a research cohort."""

    __tablename__ = "research_cohort_members"
    __table_args__ = (
        UniqueConstraint("cohort_id", "candidate_id", name="uq_research_cohort_member_candidate"),
    )

    id = Column(Integer, primary_key=True, index=True)
    cohort_id = Column(String, ForeignKey("research_cohorts.id", ondelete="CASCADE"), nullable=False, index=True)
    candidate_id = Column(Integer, ForeignKey("workspace_candidates.id", ondelete="CASCADE"), nullable=False, index=True)
    position = Column(Integer, nullable=False, default=0)
    added_by = Column(String, nullable=True)
    added_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    cohort = relationship("ResearchCohort", back_populates="members")
    candidate = relationship("WorkspaceCandidate", back_populates="cohort_memberships")


class FrozenReport(Base):
    """Immutable report manifest pointing at an exact referential revision."""

    __tablename__ = "frozen_reports"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    referential_revision = Column(String, nullable=True)
    metric = Column(String, nullable=True)
    # Price-research report metadata is optional for legacy candidate freezes,
    # but when present it makes the exact estimator/objective/limitation and
    # sensitivity calculation reproducible.
    objective = Column(String, nullable=True)
    objective_threshold = Column(Float, nullable=True)
    objective_referential_revision = Column(String, nullable=True)
    limitation = Column(Text, nullable=True)
    sensitivity_analysis_json = Column(Text, nullable=False, default="{}")
    statistics_measure = Column(String, nullable=True)
    statistics_method = Column(String, nullable=True)
    statistics_result_json = Column(Text, nullable=True)
    created_by = Column(String, nullable=True)
    sample_hash = Column(String(64), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    workspace = relationship("Workspace", back_populates="frozen_reports")
    entries = relationship(
        "FrozenReportEntry",
        back_populates="report",
        cascade="all, delete-orphan",
        order_by="FrozenReportEntry.position",
    )


class FrozenReportEntry(Base):
    """Snapshot row in a frozen report, including excluded candidates."""

    __tablename__ = "frozen_report_entries"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(String, ForeignKey("frozen_reports.id", ondelete="CASCADE"), nullable=False, index=True)
    candidate_id = Column(Integer, nullable=False, index=True)
    position = Column(Integer, nullable=False)
    included = Column(Boolean, nullable=False, default=True)
    exclusion_reason = Column(Text, nullable=True)
    candidate_snapshot_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    report = relationship("FrozenReport", back_populates="entries")


# Friendly compatibility names for callers that prefer the domain nouns.
CandidateState = CandidateDecisionState
ResearchCohortCandidate = ResearchCohortMember
FrozenReportSample = FrozenReportEntry
