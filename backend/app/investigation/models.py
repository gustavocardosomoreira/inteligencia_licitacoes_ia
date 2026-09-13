"""Public, provider-neutral Investigation application types."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional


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
    first_activity_at: datetime
    last_activity_at: datetime
