"""Durable, auditable price evidence projections.

Price evidence deliberately lives outside ``WorkspaceCandidate``.  A
candidate may yield no price, one price, or several item/lot observations and
the fact itself must not be overwritten when the research referential changes.
Comparability is therefore an append-only, revisioned interpretation of an
observation rather than a column on the candidate or observation.
"""

from __future__ import annotations

import uuid

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, event
from sqlalchemy.orm import synonym

from app.db.base import _utcnow
from app.db.models import Base


class PriceObservation(Base):
    """Immutable item- or lot-level price fact with explicit provenance."""

    __tablename__ = "price_observations"
    __table_args__ = (
        Index("ix_price_observations_workspace_source", "workspace_id", "source_identity"),
        Index("ix_price_observations_workspace_candidate", "workspace_id", "candidate_id"),
        Index("ix_price_observations_basis", "workspace_id", "price_basis"),
        UniqueConstraint(
            "workspace_id",
            "admission_operation_id",
            name="uq_price_observations_admission_operation",
        ),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    candidate_id = Column(
        Integer, ForeignKey("workspace_candidates.id", ondelete="CASCADE"), nullable=False, index=True
    )
    admission_operation_id = Column(String(200), nullable=True)

    # ``source_identity`` is intentionally not derived from candidate_id:
    # several candidates can come from one portal/authority and one candidate
    # can contain multiple source documents.
    source_identity = Column(String, nullable=False)
    source_kind = Column(String, nullable=True)
    source_reference = Column(String, nullable=True)
    source_url = Column(Text, nullable=True)
    source_document_id = Column(String, nullable=True)
    source_document_name = Column(String, nullable=True)
    source_hash = Column(String(64), nullable=True)

    observation_level = Column(String, nullable=False, default="item")  # item | lot
    item_key = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    quantity = Column(Float, nullable=True)
    unit = Column(String, nullable=False)
    unit_price = Column(Float, nullable=True)
    total_price = Column(Float, nullable=True)
    observed_at = Column(String, nullable=True)
    price_basis = Column(String, nullable=False)  # homologated | estimated
    # Explicitly records that the number came from a source/document.  This
    # prevents an ``estimated`` label from being used as a proxy for a model
    # guess.
    price_origin = Column(String, nullable=False, default="source_document")

    # Citation and verification are part of the fact, not a later report-only
    # decoration.  A failed citation can remain available for audit but can
    # never become directly valid.
    evidence_quote = Column(Text, nullable=False)
    evidence_page = Column(Integer, nullable=True)
    evidence_locator = Column(String, nullable=True)
    evidence_pdf_path = Column(Text, nullable=True)
    verification_state = Column(String, nullable=False, default="unverified")
    verification_reason = Column(Text, nullable=True)

    # The revision that motivated discovery is informational only.  The fact
    # remains referential-neutral; assessments carry the authoritative revision.
    discovery_referential_revision = Column(String, nullable=True)
    # Public domain alias: observations retain the revision that motivated
    # discovery, while assessments carry the authoritative interpretation
    # revision.  A synonym keeps the storage intentionally single-valued.
    referential_revision = synonym("discovery_referential_revision")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class PriceComparabilityAssessment(Base):
    """Append-only interpretation of an observation for one revision."""

    __tablename__ = "price_comparability_assessments"
    __table_args__ = (
        Index(
            "ix_price_assessments_observation_revision",
            "observation_id",
            "referential_revision",
        ),
        Index(
            "ix_price_assessments_workspace_revision",
            "workspace_id",
            "referential_revision",
        ),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    observation_id = Column(
        String,
        ForeignKey("price_observations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    derived_observation_id = Column(
        String,
        ForeignKey("derived_comparable_observations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    referential_revision = Column(String, nullable=False)
    score = Column(Float, nullable=False)
    comparability_status = Column(String, nullable=False)  # direct | partial | incompatible | ineligible
    report_visibility = Column(String, nullable=False)  # primary | partial | hidden
    eligible_for_statistics = Column(Boolean, nullable=False, default=False)
    evidence_satisfied = Column(Boolean, nullable=False, default=False)
    unit_understood = Column(Boolean, nullable=False, default=False)
    price_basis_accepted = Column(Boolean, nullable=False, default=False)
    is_derived = Column(Boolean, nullable=False, default=False)
    dimension_scores_json = Column(Text, nullable=False, default="{}")
    mismatches_json = Column(Text, nullable=False, default="[]")
    rationale = Column(Text, nullable=False)
    promotion_actor = Column(String, nullable=True)
    promotion_rationale = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class PriceResearchFinding(Base):
    """Capability-owned, evidence-linked conclusion for Price Research.

    ``investigation_id`` and ``scope_snapshot_id`` are provenance references to
    the coordination layer, not ownership FKs.  The Finding remains Price
    Research state and survives conversation/trajectory lifecycle changes.
    """

    __tablename__ = "price_research_findings"
    __table_args__ = (
        Index(
            "ix_price_research_findings_workspace_investigation",
            "workspace_id",
            "investigation_id",
        ),
        Index(
            "ix_price_research_findings_workspace_revision",
            "workspace_id",
            "referential_revision",
        ),
        UniqueConstraint(
            "workspace_id",
            "admission_operation_id",
            name="uq_price_research_findings_admission_operation",
        ),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    investigation_id = Column(String, nullable=False, index=True)
    scope_snapshot_id = Column(String, nullable=True, index=True)
    referential_revision = Column(String, nullable=False, index=True)
    candidate_id = Column(
        Integer,
        ForeignKey("workspace_candidates.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    claim_text = Column(Text, nullable=False)
    evidence_refs_json = Column(Text, nullable=False, default="[]")
    assessment_refs_json = Column(Text, nullable=False, default="[]")
    category = Column(String, nullable=False, default="neutral_fact")
    requires_comparability = Column(Boolean, nullable=False, default=False)
    admission_operation_id = Column(String(200), nullable=False)
    created_by = Column(String, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class NormalizationProposal(Base):
    """Future, policy-scoped arithmetic transformation proposal.

    Proposals are immutable versions.  Approval creates a new approved row,
    retaining the original proposal and its input evidence.  Nothing in the
    current report path consumes this table as direct evidence.
    """

    __tablename__ = "normalization_proposals"
    __table_args__ = (
        Index("ix_normalization_proposals_workspace", "workspace_id"),
        Index("ix_normalization_proposals_candidate", "candidate_id"),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    candidate_id = Column(
        Integer, ForeignKey("workspace_candidates.id", ondelete="CASCADE"), nullable=True, index=True
    )
    input_observation_ids_json = Column(Text, nullable=False)
    description = Column(Text, nullable=False)
    source_unit = Column(String, nullable=False)
    target_unit = Column(String, nullable=False)
    formula = Column(Text, nullable=False)
    assumptions = Column(Text, nullable=False)
    policy_scope = Column(String, nullable=False)
    before_score = Column(Float, nullable=True)
    after_score = Column(Float, nullable=True)
    provenance = Column(Text, nullable=False)
    approval_state = Column(String, nullable=False, default="proposed")  # proposed | approved | rejected
    approved_by = Column(String, nullable=True)
    approval_rationale = Column(Text, nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    supersedes_proposal_id = Column(String, nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class DerivedComparableObservation(Base):
    """Auditable output of an approved arithmetic normalization proposal.

    It is a separate table instead of a flag on ``PriceObservation`` so a
    derived value cannot accidentally enter a direct-evidence query.
    """

    __tablename__ = "derived_comparable_observations"
    __table_args__ = (
        Index("ix_derived_observations_workspace", "workspace_id"),
        Index("ix_derived_observations_candidate", "candidate_id"),
    )

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(
        String, ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    candidate_id = Column(
        Integer, ForeignKey("workspace_candidates.id", ondelete="CASCADE"), nullable=True, index=True
    )
    derived_from_observation_ids_json = Column(Text, nullable=False)
    description = Column(Text, nullable=False)
    unit = Column(String, nullable=False)
    price = Column(Float, nullable=False)
    formula = Column(Text, nullable=False)
    assumptions = Column(Text, nullable=False)
    policy_scope = Column(String, nullable=False)
    approved_by = Column(String, nullable=False)
    normalization_proposal_id = Column(
        String,
        ForeignKey("normalization_proposals.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    source_unit = Column(String, nullable=True)
    before_score = Column(Float, nullable=True)
    after_score = Column(Float, nullable=True)
    provenance = Column(Text, nullable=False, default="explicit_user_request")
    approved_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class FrozenPriceObservation(Base):
    """Snapshot rows attached to an immutable ``FrozenReport`` sample."""

    __tablename__ = "frozen_price_observations"
    __table_args__ = (
        Index("ix_frozen_price_observations_report", "report_id", "position"),
    )

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(
        String, ForeignKey("frozen_reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    observation_id = Column(String, nullable=True, index=True)
    assessment_id = Column(String, nullable=True, index=True)
    position = Column(Integer, nullable=False)
    included = Column(Boolean, nullable=False, default=True)
    exclusion_reason = Column(Text, nullable=True)
    observation_snapshot_json = Column(Text, nullable=False)
    assessment_snapshot_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


def _reject_immutable_update(mapper, connection, target) -> None:
    raise ValueError(f"{target.__class__.__name__} é imutável; registre uma nova versão")


def _reject_immutable_delete(mapper, connection, target) -> None:
    raise ValueError(f"{target.__class__.__name__} é imutável; a remoção não é permitida")


# Facts, interpretations, derived proposals, and frozen snapshots are
# append-only domain records.  Reassessment and correction happen by adding a
# new row (with its own revision/rationale), never by rewriting audit history.
for _immutable_model in (
    PriceObservation,
    PriceResearchFinding,
    NormalizationProposal,
    PriceComparabilityAssessment,
    DerivedComparableObservation,
    FrozenPriceObservation,
):
    event.listen(_immutable_model, "before_update", _reject_immutable_update)
    event.listen(_immutable_model, "before_delete", _reject_immutable_delete)


# Friendly aliases used by domain adapters and external callers.
ComparabilityAssessment = PriceComparabilityAssessment
PriceObservationSnapshot = FrozenPriceObservation
