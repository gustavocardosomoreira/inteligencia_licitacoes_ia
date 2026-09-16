"""Public, provider-neutral Investigation application types."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Mapping, Optional


class InvestigationOrigin(str, Enum):
    USER_CHAT = "user_chat"
    CANDIDATE_ACTION = "candidate_action"
    MAESTRO_AUTONOMOUS = "maestro_autonomous"


class InvestigationLifecycleStatus(str, Enum):
    OPEN = "open"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    SUPERSEDED = "superseded"


@dataclass(frozen=True)
class InvestigationStartRequest:
    workspace_id: str
    mission: str
    origin: InvestigationOrigin
    primary_capability: str
    summary_line: str
    candidate_ids: tuple[int, ...] = ()
    idempotency_key: Optional[str] = None
    predecessor_investigation_id: Optional[str] = None


@dataclass(frozen=True)
class InvestigationSnapshot:
    id: str
    workspace_id: str
    referential_revision: Optional[str]
    primary_capability: str
    mission: str
    origin: InvestigationOrigin
    status: InvestigationLifecycleStatus
    summary_line: str
    candidate_ids: tuple[int, ...]
    predecessor_investigation_id: Optional[str]
    successor_investigation_id: Optional[str]
    completion_reason: Optional[str]
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime]


@dataclass(frozen=True)
class InvestigationFinishRequest:
    workspace_id: str
    investigation_id: str
    status: InvestigationLifecycleStatus
    completion_reason: str


@dataclass(frozen=True)
class LinkInvestigationCandidatesRequest:
    workspace_id: str
    investigation_id: str
    candidate_ids: tuple[int, ...]


@dataclass(frozen=True)
class ScopeAcquisitionProvenance:
    query: Optional[str] = None
    page_descriptor: Optional[str] = None
    returned_count: Optional[int] = None
    duplicate_count: Optional[int] = None
    new_count: Optional[int] = None


class InvestigationReassessmentReason(str, Enum):
    """Explicit reasons that may justify revisiting already-covered candidates."""

    DIFFERENT_QUESTION = "different_question"
    EVIDENCE_CHANGED = "evidence_changed"
    FRESHNESS = "freshness"
    REFERENTIAL_REVISION = "referential_revision"


@dataclass(frozen=True)
class CaptureInvestigationScopeRequest:
    workspace_id: str
    investigation_id: str
    candidate_ids: tuple[int, ...]
    reason: str
    trigger_ref: Optional[str] = None
    acquisition: Optional[ScopeAcquisitionProvenance] = None


@dataclass(frozen=True)
class InvestigationScopeSnapshot:
    id: str
    investigation_id: str
    workspace_id: str
    sequence: int
    referential_revision: Optional[str]
    candidate_ids: tuple[int, ...]
    canonical_candidate_keys: tuple[str, ...]
    population_count: int
    reason: str
    trigger_ref: Optional[str]
    acquisition: Optional[ScopeAcquisitionProvenance]
    previous_snapshot_id: Optional[str]
    created_at: datetime


@dataclass(frozen=True)
class PrepareWideInvestigationRequest:
    workspace_id: str
    investigation_id: str
    question: str
    scope_snapshot_id: Optional[str] = None
    revisit_reasons: Mapping[int, InvestigationReassessmentReason] = field(
        default_factory=dict
    )


@dataclass(frozen=True)
class InvestigationWideCoveragePlan:
    workspace_id: str
    investigation_id: str
    question: str
    referential_revision: Optional[str]
    scope_snapshot: InvestigationScopeSnapshot
    previous_scope_snapshot_id: Optional[str]
    new_candidate_ids: tuple[int, ...]
    reusable_candidate_ids: tuple[int, ...]
    candidate_ids_to_evaluate: tuple[int, ...]
    revisit_reasons: Mapping[int, InvestigationReassessmentReason]
    batch_before_selective_deepening: bool = True
    coverage_states: tuple[str, ...] = (
        "resolved",
        "unresolved",
        "excluded",
        "contradictory",
    )


class WideCoverageDisposition(str, Enum):
    RESOLVED = "resolved"
    UNRESOLVED = "unresolved"
    EXCLUDED = "excluded"
    CONTRADICTORY = "contradictory"


@dataclass(frozen=True)
class WideCoverageProgressEntry:
    """Typed codec for wide-coverage checkpoint progress records."""

    candidate_id: int
    disposition: Optional[WideCoverageDisposition] = None
    evaluated: bool = False
    note: Optional[str] = None

    @classmethod
    def parse(cls, raw: str) -> Optional["WideCoverageProgressEntry"]:
        parts = str(raw).split(":", 4)
        if len(parts) == 3 and parts[:2] == ["coverage", "evaluated"]:
            try:
                return cls(candidate_id=int(parts[2]), evaluated=True)
            except (TypeError, ValueError):
                return None
        if len(parts) < 4 or parts[:2] != ["coverage", "candidate"]:
            return None
        try:
            candidate_id = int(parts[2])
            disposition = WideCoverageDisposition(parts[3])
        except (TypeError, ValueError):
            return None
        return cls(
            candidate_id=candidate_id,
            disposition=disposition,
            note=parts[4] if len(parts) == 5 and parts[4] else None,
        )

    def serialize(self) -> str:
        if self.evaluated:
            return f"coverage:evaluated:{self.candidate_id}"
        if self.disposition is None:
            raise ValueError("Coverage progress requires a disposition")
        suffix = f":{self.note}" if self.note else ""
        return (
            f"coverage:candidate:{self.candidate_id}:"
            f"{self.disposition.value}{suffix}"
        )


@dataclass(frozen=True)
class WideCoverageUnitResult:
    candidate_id: int
    disposition: WideCoverageDisposition
    note: Optional[str] = None


@dataclass(frozen=True)
class RecordWideCoverageRequest:
    workspace_id: str
    investigation_id: str
    scope_snapshot_id: str
    results: tuple[WideCoverageUnitResult, ...]
    deepening_reasons: Mapping[str, str]


@dataclass(frozen=True)
class InvestigationWideCoverageSummary:
    workspace_id: str
    investigation_id: str
    scope_snapshot_id: str
    population_count: int
    resolved_candidate_ids: tuple[int, ...]
    unresolved_candidate_ids: tuple[int, ...]
    excluded_candidate_ids: tuple[int, ...]
    contradictory_candidate_ids: tuple[int, ...]
    incomplete: bool
    has_contradictions: bool
    checkpoint_id: str


@dataclass(frozen=True)
class InvestigationSynthesisClaim:
    """Checkpoint projection of a capability-owned Finding.

    ``finding_ref`` identifies the canonical owner.  The copied text/evidence
    is resumability context only and never establishes a Finding by itself.
    """

    text: str
    evidence_refs: tuple[str, ...]
    candidate_id: Optional[int] = None
    finding_ref: Optional[str] = None


@dataclass(frozen=True)
class CheckpointState:
    current_scope_snapshot_id: Optional[str] = None
    current_candidate_ids: tuple[int, ...] = ()
    scope_changes: tuple[str, ...] = ()
    progress: tuple[str, ...] = ()
    decisions: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()
    attempted_paths: tuple[str, ...] = ()
    open_hypotheses: tuple[str, ...] = ()
    open_questions: tuple[str, ...] = ()
    important_source_refs: tuple[str, ...] = ()
    admitted_evidence_refs: tuple[str, ...] = ()
    admitted_finding_refs: tuple[str, ...] = ()
    synthesis_claims: tuple[InvestigationSynthesisClaim, ...] = ()
    next_steps: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()


@dataclass(frozen=True)
class CreateInvestigationCheckpointRequest:
    workspace_id: str
    investigation_id: str
    reason: str
    state: CheckpointState
    schema_version: int = 1
    trajectory_id: Optional[str] = None
    conversation_id: Optional[str] = None
    turn_id: Optional[str] = None


@dataclass(frozen=True)
class InvestigationCheckpointView:
    id: str
    investigation_id: str
    workspace_id: str
    sequence: int
    schema_version: int
    reason: str
    mission: str
    state: CheckpointState
    trajectory_id: Optional[str]
    conversation_id: Optional[str]
    turn_id: Optional[str]
    created_at: datetime


class TrajectoryContinuationStatus(str, Enum):
    RESUMABLE = "resumable"
    CHECKPOINT_ONLY = "checkpoint_only"
    UNAVAILABLE = "unavailable"


class InvestigationTrajectoryIntent(str, Enum):
    """Provider-neutral intent selected by the Maestro for focused work."""

    DIRECT_READ = "direct_read"
    FOCUSED_CHILD = "focused_child"
    INDEPENDENT_REVIEW = "independent_review"


class InvestigationTrajectoryMode(str, Enum):
    """Concrete continuation strategy prepared by the Investigation module."""

    DIRECT_READ = "direct_read"
    START = "start"
    RESUME = "resume"
    SUCCESSOR = "successor"
    INDEPENDENT_REVIEW = "independent_review"


class CapabilityAdmission(str, Enum):
    """Durable-result boundary available to a focused child trajectory."""

    PRICE_RESEARCH = "price_research"
    CONVERSATIONAL_ONLY = "conversational_only"


@dataclass(frozen=True)
class PrepareInvestigationTrajectoryRequest:
    workspace_id: str
    investigation_id: str
    question: str
    candidate_id: Optional[int] = None
    intent: InvestigationTrajectoryIntent = InvestigationTrajectoryIntent.FOCUSED_CHILD
    purpose: str = "investigate"
    new_trajectory_reason: Optional[str] = None
    focus_packet: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class PrepareFocusedInvestigationRequest:
    workspace_id: str
    question: str
    primary_capability: str
    candidate_id: Optional[int]
    intent: InvestigationTrajectoryIntent
    purpose: str = "investigate"
    investigation_id: Optional[str] = None
    conversation_id: Optional[str] = None
    idempotency_key: Optional[str] = None
    new_trajectory_reason: Optional[str] = None
    focus_packet: Optional[Mapping[str, Any]] = None
    create_if_missing: bool = False


@dataclass(frozen=True)
class InvestigationTrajectoryPlan:
    workspace_id: str
    investigation_id: str
    question: str
    candidate_id: Optional[int]
    purpose: str
    mode: InvestigationTrajectoryMode
    referential_revision: Optional[str]
    focus_packet: Mapping[str, Any]
    checkpoint: Optional[InvestigationCheckpointView]
    trajectory_id: Optional[str] = None
    provider_trajectory_ref: Optional[str] = None
    predecessor_trajectory_id: Optional[str] = None
    replacement_reason: Optional[str] = None
    continuity_limitation: Optional[str] = None
    capability_admission: CapabilityAdmission = CapabilityAdmission.CONVERSATIONAL_ONLY


@dataclass(frozen=True)
class LinkInvestigationTrajectoryRequest:
    workspace_id: str
    investigation_id: str
    trajectory_id: str
    purpose: str
    candidate_id: Optional[int] = None
    conversation_id: Optional[str] = None
    root_turn_id: Optional[str] = None
    child_turn_id: Optional[str] = None
    provider_trajectory_ref: Optional[str] = None
    predecessor_trajectory_id: Optional[str] = None
    replacement_reason: Optional[str] = None
    continuation_status: TrajectoryContinuationStatus = (
        TrajectoryContinuationStatus.RESUMABLE
    )
    evaluation: Optional["InvestigationTrajectoryEvaluation"] = None


@dataclass(frozen=True)
class InvestigationTrajectoryEvaluation:
    """Safe provider-neutral observability metadata for one trajectory."""

    strategy_id: str
    strategy_version: Optional[str] = None
    strategy_origin: Optional[str] = None
    strategy_notice: Optional[str] = None
    strategy_is_adapted: bool = False
    harness_id: Optional[str] = None
    harness_version: Optional[str] = None
    model_id: Optional[str] = None
    target_scope_count: Optional[int] = None
    major_transitions: tuple[str, ...] = ()
    steering_count: int = 0
    steering_delivery_modes: tuple[str, ...] = ()
    outcome: Optional[str] = None
    latency_ms: Optional[float] = None
    provider_usage: Mapping[str, Any] = field(default_factory=dict)
    provider_cost: Optional[float] = None
    proposed_claim_count: int = 0
    admitted_evidence_count: int = 0

    @property
    def evidence_admission_yield(self) -> Optional[float]:
        if self.proposed_claim_count <= 0:
            return None
        return self.admitted_evidence_count / self.proposed_claim_count


@dataclass(frozen=True)
class InvestigationTrajectoryView:
    id: str
    investigation_id: str
    workspace_id: str
    candidate_id: Optional[int]
    purpose: str
    conversation_id: Optional[str]
    root_turn_id: Optional[str]
    child_turn_id: Optional[str]
    predecessor_trajectory_id: Optional[str]
    successor_trajectory_id: Optional[str]
    replacement_reason: Optional[str]
    continuation_status: TrajectoryContinuationStatus
    evaluation: Optional[InvestigationTrajectoryEvaluation]
    first_activity_at: datetime
    last_activity_at: datetime
