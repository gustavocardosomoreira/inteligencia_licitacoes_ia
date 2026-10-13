"""Application-owned candidate decisions, cohorts, and frozen report samples.

This service is intentionally separate from the legacy workspace service.  It
offers small public seams that can later be called by an API or Maestro while
keeping the five candidate dimensions independent and auditable.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import posixpath
import zipfile
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.db.candidate_decision_models import (
    CandidateDecisionEvent,
    CandidateDecisionState,
    FrozenReport,
    FrozenReportEntry,
    ResearchCohort,
    ResearchCohortMember,
)
from app.db.workspace_models import Workspace, WorkspaceCandidate

logger = logging.getLogger(__name__)


QUICK_VIABILITY_VALUES = frozenset({"unknown", "viable", "discarded"})
USER_DISPOSITIONS = frozenset({"neutral", "prioritized", "excluded"})
ANALYSIS_LIFECYCLES = frozenset(
    {
        "not_started",
        "queued",
        "running",
        "awaiting_input",
        "completed",
        "failed",
        "cancelled",
        "stale",
    }
)
EVIDENCE_ELIGIBILITY_VALUES = frozenset({"unknown", "eligible", "partial", "ineligible"})

_TRIAGE_ORDER = {
    "MATCH": 0,
    "COMPLETO": 0,
    "PARTIAL": 1,
    "PARCIAL": 1,
    "UNKNOWN": 2,
    "DISCARD": 3,
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _clean_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _required_revision(value: Optional[str], dimension: str) -> str:
    revision = _clean_text(value)
    if not revision:
        raise ValueError(f"{dimension} exige uma referential revision")
    return revision


def _normalise_quick_viability(status: Any) -> str:
    if isinstance(status, bool):
        return "discarded" if status else "viable"
    value = str(status or "unknown").strip().lower()
    aliases = {
        "pass": "viable",
        "passed": "viable",
        "ok": "viable",
        "discard": "discarded",
        "false": "viable",
        "true": "discarded",
    }
    value = aliases.get(value, value)
    if value not in QUICK_VIABILITY_VALUES:
        raise ValueError(f"quick viability inválida: {status}")
    return value


def _normalise_disposition(disposition: str) -> str:
    value = str(disposition or "").strip().lower()
    aliases = {"prioritize": "prioritized", "exclude": "excluded", "none": "neutral"}
    value = aliases.get(value, value)
    if value not in USER_DISPOSITIONS:
        raise ValueError(f"user disposition inválida: {disposition}")
    return value


def _normalise_lifecycle(status: str) -> str:
    value = str(status or "").strip().lower()
    aliases = {"pending": "not_started", "not-started": "not_started"}
    value = aliases.get(value, value)
    if value not in ANALYSIS_LIFECYCLES:
        raise ValueError(f"analysis lifecycle inválido: {status}")
    return value


def _normalise_eligibility(status: str) -> str:
    if isinstance(status, bool):
        return "eligible" if status else "ineligible"
    value = str(status or "").strip().lower()
    aliases = {"valid": "eligible", "invalid": "ineligible"}
    value = aliases.get(value, value)
    if value not in EVIDENCE_ELIGIBILITY_VALUES:
        raise ValueError(f"evidence eligibility inválida: {status}")
    return value


class CandidateDecisionService:
    """Persist and query the independent candidate-state dimensions."""

    def __init__(
        self,
        *,
        clock: Callable[[], datetime] = _utcnow,
        file_provider: Optional[Callable[[WorkspaceCandidate], Iterable[Any]]] = None,
    ) -> None:
        self.clock = clock
        self.file_provider = file_provider

    # ------------------------------------------------------------------
    # Candidate state and transition ledger
    # ------------------------------------------------------------------
    @staticmethod
    def _workspace(db: Session, workspace_id: str) -> Workspace:
        workspace = db.query(Workspace).filter_by(id=workspace_id).first()
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        return workspace

    def _candidate(self, db: Session, workspace_id: str, candidate_id: int) -> WorkspaceCandidate:
        candidate = (
            db.query(WorkspaceCandidate)
            .filter(
                WorkspaceCandidate.workspace_id == workspace_id,
                WorkspaceCandidate.id == candidate_id,
            )
            .first()
        )
        if candidate is None:
            raise ValueError(f"Candidato {candidate_id} não encontrado no workspace {workspace_id}")
        if candidate.merged_into_candidate_id is not None:
            canonical = (
                db.query(WorkspaceCandidate)
                .filter(
                    WorkspaceCandidate.workspace_id == workspace_id,
                    WorkspaceCandidate.id == candidate.merged_into_candidate_id,
                    WorkspaceCandidate.merged_into_candidate_id.is_(None),
                )
                .first()
            )
            if canonical is not None:
                return canonical
        return candidate

    @staticmethod
    def _candidate_family_ids(
        db: Session,
        workspace_id: str,
        candidate_id: int,
    ) -> tuple[int, ...]:
        candidate = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id, id=candidate_id)
            .first()
        )
        if candidate is None:
            return ()
        canonical_id = int(candidate.merged_into_candidate_id or candidate.id)
        aliases = (
            db.query(WorkspaceCandidate.id)
            .filter_by(
                workspace_id=workspace_id,
                merged_into_candidate_id=canonical_id,
            )
            .order_by(WorkspaceCandidate.id.asc())
            .all()
        )
        return (canonical_id, *(int(row[0]) for row in aliases))

    def _state(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        *,
        create: bool = True,
    ) -> Optional[CandidateDecisionState]:
        canonical_candidate = self._candidate(db, workspace_id, candidate_id)
        candidate_id = int(canonical_candidate.id)
        state = (
            db.query(CandidateDecisionState)
            .filter_by(workspace_id=workspace_id, candidate_id=candidate_id)
            .first()
        )
        if state is None and create:
            state = CandidateDecisionState(
                workspace_id=workspace_id,
                candidate_id=candidate_id,
                created_at=self.clock(),
                updated_at=self.clock(),
            )
            db.add(state)
            db.flush()
        return state

    def _commit(self, db: Session, state: CandidateDecisionState) -> CandidateDecisionState:
        state.updated_at = self.clock()
        db.commit()
        db.refresh(state)
        return state

    def _event(
        self,
        db: Session,
        state: CandidateDecisionState,
        *,
        dimension: str,
        previous_value: Optional[str],
        new_value: str,
        reason: Optional[str] = None,
        actor: Optional[str] = None,
        referential_revision: Optional[str] = None,
    ) -> None:
        db.add(
            CandidateDecisionEvent(
                workspace_id=state.workspace_id,
                candidate_id=state.candidate_id,
                dimension=dimension,
                previous_value=previous_value,
                new_value=new_value,
                reason=reason,
                actor=actor,
                referential_revision=referential_revision,
                occurred_at=self.clock(),
            )
        )

    def get_state(
        self, db: Session, workspace_id: str, candidate_id: int
    ) -> Optional[CandidateDecisionState]:
        """Return the projection without creating an empty state."""
        self._candidate(db, workspace_id, candidate_id)
        return self._state(db, workspace_id, candidate_id, create=False)

    def list_events(
        self, db: Session, workspace_id: str, candidate_id: int
    ) -> list[CandidateDecisionEvent]:
        canonical = self._candidate(db, workspace_id, candidate_id)
        family_ids = self._candidate_family_ids(db, workspace_id, canonical.id)
        return (
            db.query(CandidateDecisionEvent)
            .filter(
                CandidateDecisionEvent.workspace_id == workspace_id,
                CandidateDecisionEvent.candidate_id.in_(family_ids),
            )
            .order_by(CandidateDecisionEvent.id.asc())
            .all()
        )

    @staticmethod
    def _dimension_is_explicit(value: Any, default: str) -> bool:
        return str(value or default).strip().lower() != default.lower()

    @classmethod
    def _copy_preferred_dimension(
        cls,
        parent: CandidateDecisionState,
        alias: CandidateDecisionState,
        *,
        value_field: str,
        default: str,
        timestamp_field: str,
        related_fields: Sequence[str],
    ) -> None:
        parent_value = getattr(parent, value_field)
        alias_value = getattr(alias, value_field)
        parent_explicit = cls._dimension_is_explicit(parent_value, default)
        alias_explicit = cls._dimension_is_explicit(alias_value, default)
        if not alias_explicit:
            return
        if parent_explicit:
            parent_at = getattr(parent, timestamp_field)
            alias_at = getattr(alias, timestamp_field)
            if parent_at is not None and (alias_at is None or alias_at <= parent_at):
                return
        for field in (value_field, *related_fields):
            setattr(parent, field, getattr(alias, field))

    def merge_candidate_alias(
        self,
        db: Session,
        workspace_id: str,
        alias_id: int,
        parent_id: int,
    ) -> None:
        """Merge mutable decision/cohort projections without rewriting audit history."""
        alias = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id, id=alias_id)
            .first()
        )
        parent = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id, id=parent_id)
            .first()
        )
        if alias is None or parent is None:
            raise ValueError("Alias e candidato canônico devem pertencer ao mesmo workspace")

        alias_state = (
            db.query(CandidateDecisionState)
            .filter_by(workspace_id=workspace_id, candidate_id=alias_id)
            .first()
        )
        parent_state = (
            db.query(CandidateDecisionState)
            .filter_by(workspace_id=workspace_id, candidate_id=parent_id)
            .first()
        )
        if alias_state is not None and parent_state is None:
            alias_state.candidate_id = parent_id
            parent_state = alias_state
        elif alias_state is not None and parent_state is not None:
            dimensions = (
                (
                    "quick_viability",
                    "unknown",
                    "quick_viability_at",
                    ("quick_viability_reason",),
                ),
                (
                    "semantic_triage",
                    "unknown",
                    "semantic_triage_at",
                    (
                        "semantic_triage_rationale",
                        "semantic_triage_referential_revision",
                    ),
                ),
                (
                    "user_disposition",
                    "neutral",
                    "disposition_at",
                    (
                        "disposition_reason",
                        "disposition_actor",
                        "disposition_referential_revision",
                    ),
                ),
                (
                    "analysis_lifecycle",
                    "not_started",
                    "analysis_lifecycle_at",
                    (
                        "analysis_lifecycle_reason",
                        "analysis_lifecycle_referential_revision",
                    ),
                ),
                (
                    "evidence_eligibility",
                    "unknown",
                    "evidence_eligibility_at",
                    (
                        "evidence_eligibility_reason",
                        "evidence_eligibility_referential_revision",
                    ),
                ),
            )
            for value_field, default, timestamp_field, related_fields in dimensions:
                self._copy_preferred_dimension(
                    parent_state,
                    alias_state,
                    value_field=value_field,
                    default=default,
                    timestamp_field=timestamp_field,
                    related_fields=related_fields,
                )
            if (
                parent_state.current_referential_revision is None
                and alias_state.current_referential_revision is not None
            ):
                parent_state.current_referential_revision = alias_state.current_referential_revision
            parent_state.updated_at = self.clock()
            db.delete(alias_state)

        alias_memberships = (
            db.query(ResearchCohortMember)
            .filter_by(candidate_id=alias_id)
            .order_by(ResearchCohortMember.id.asc())
            .all()
        )
        for membership in alias_memberships:
            existing = (
                db.query(ResearchCohortMember)
                .filter_by(cohort_id=membership.cohort_id, candidate_id=parent_id)
                .first()
            )
            if existing is None:
                membership.candidate_id = parent_id
            else:
                existing.position = min(existing.position, membership.position)
                db.delete(membership)
        db.flush()

    def list_states(self, db: Session, workspace_id: str) -> list[CandidateDecisionState]:
        """Return current projections without collapsing their dimensions."""
        self._workspace(db, workspace_id)
        return (
            db.query(CandidateDecisionState)
            .filter_by(workspace_id=workspace_id)
            .order_by(CandidateDecisionState.candidate_id.asc())
            .all()
        )

    @staticmethod
    def state_payload(state: CandidateDecisionState) -> dict[str, Any]:
        """Serialize all dimensions for an API adapter without legacy aliases."""
        return {
            "candidate_id": state.candidate_id,
            "workspace_id": state.workspace_id,
            "quick_viability": state.quick_viability,
            "quick_viability_reason": state.quick_viability_reason,
            "quick_viability_at": state.quick_viability_at,
            "semantic_triage": state.semantic_triage,
            "semantic_triage_rationale": state.semantic_triage_rationale,
            "semantic_triage_at": state.semantic_triage_at,
            "semantic_triage_referential_revision": state.semantic_triage_referential_revision,
            "user_disposition": state.user_disposition,
            "disposition_reason": state.disposition_reason,
            "disposition_actor": state.disposition_actor,
            "disposition_at": state.disposition_at,
            "disposition_referential_revision": state.disposition_referential_revision,
            "analysis_lifecycle": state.analysis_lifecycle,
            "analysis_lifecycle_reason": state.analysis_lifecycle_reason,
            "analysis_lifecycle_at": state.analysis_lifecycle_at,
            "analysis_lifecycle_referential_revision": state.analysis_lifecycle_referential_revision,
            "evidence_eligibility": state.evidence_eligibility,
            "evidence_eligibility_reason": state.evidence_eligibility_reason,
            "evidence_eligibility_at": state.evidence_eligibility_at,
            "evidence_eligibility_referential_revision": state.evidence_eligibility_referential_revision,
            "current_referential_revision": state.current_referential_revision,
        }

    def record_quick_viability(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        status: Any,
        reason: Optional[str] = None,
        *,
        actor: str = "system",
        evaluated_at: Optional[datetime] = None,
        commit: bool = True,
    ) -> CandidateDecisionState:
        value = _normalise_quick_viability(status)
        state = self._state(db, workspace_id, candidate_id)
        previous = state.quick_viability
        state.quick_viability = value
        state.quick_viability_reason = _clean_text(reason)
        state.quick_viability_at = evaluated_at or self.clock()
        self._event(
            db,
            state,
            dimension="quick_viability",
            previous_value=previous,
            new_value=value,
            reason=reason,
            actor=actor,
        )
        if commit:
            return self._commit(db, state)
        state.updated_at = self.clock()
        db.flush()
        return state

    def record_quick_discard(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        *,
        discarded: bool,
        reason: Optional[str] = None,
        actor: str = "system",
        evaluated_at: Optional[datetime] = None,
        commit: bool = True,
    ) -> CandidateDecisionState:
        """Record a legacy quick-discard result without making it terminal."""
        return self.record_quick_viability(
            db,
            workspace_id,
            candidate_id,
            status=discarded,
            reason=reason,
            actor=actor,
            evaluated_at=evaluated_at,
            commit=commit,
        )

    def record_semantic_triage(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        result: str,
        rationale: Optional[str] = None,
        referential_revision: Optional[str] = None,
        *,
        actor: str = "machine",
        evaluated_at: Optional[datetime] = None,
    ) -> CandidateDecisionState:
        revision = _required_revision(referential_revision, "semantic triage")
        value = str(result or "unknown").strip().upper()
        if not value:
            value = "UNKNOWN"
        state = self._state(db, workspace_id, candidate_id)
        previous = state.semantic_triage
        state.semantic_triage = value
        state.semantic_triage_rationale = _clean_text(rationale)
        state.semantic_triage_at = evaluated_at or self.clock()
        state.semantic_triage_referential_revision = revision
        state.current_referential_revision = revision
        self._event(
            db,
            state,
            dimension="semantic_triage",
            previous_value=previous,
            new_value=value,
            reason=rationale,
            actor=actor,
            referential_revision=revision,
        )
        return self._commit(db, state)

    def set_user_disposition(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        disposition: str,
        reason: str,
        actor: str,
        referential_revision: Optional[str] = None,
        *,
        decided_at: Optional[datetime] = None,
    ) -> CandidateDecisionState:
        value = _normalise_disposition(disposition)
        revision = _required_revision(referential_revision, "user disposition")
        clean_reason = _clean_text(reason)
        if not clean_reason:
            raise ValueError("user disposition exige um motivo")
        clean_actor = _clean_text(actor)
        if not clean_actor:
            raise ValueError("user disposition exige um ator")
        state = self._state(db, workspace_id, candidate_id)
        previous = state.user_disposition
        state.user_disposition = value
        state.disposition_reason = clean_reason
        state.disposition_actor = clean_actor
        state.disposition_at = decided_at or self.clock()
        state.disposition_referential_revision = revision
        state.current_referential_revision = revision
        self._event(
            db,
            state,
            dimension="user_disposition",
            previous_value=previous,
            new_value=value,
            reason=clean_reason,
            actor=clean_actor,
            referential_revision=revision,
        )
        return self._commit(db, state)

    def reintroduce_candidate(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        reason: str,
        actor: str,
        referential_revision: Optional[str] = None,
        *,
        prioritize: bool = False,
    ) -> CandidateDecisionState:
        """Explicitly return an excluded candidate to neutral or priority work."""
        return self.set_user_disposition(
            db,
            workspace_id,
            candidate_id,
            "prioritized" if prioritize else "neutral",
            reason,
            actor,
            referential_revision,
        )

    def set_analysis_lifecycle(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        status: str,
        reason: Optional[str] = None,
        *,
        actor: str = "system",
        changed_at: Optional[datetime] = None,
        referential_revision: Optional[str] = None,
    ) -> CandidateDecisionState:
        revision = _clean_text(referential_revision)
        value = _normalise_lifecycle(status)
        state = self._state(db, workspace_id, candidate_id)
        previous = state.analysis_lifecycle
        state.analysis_lifecycle = value
        state.analysis_lifecycle_reason = _clean_text(reason)
        state.analysis_lifecycle_at = changed_at or self.clock()
        state.analysis_lifecycle_referential_revision = revision
        self._event(
            db,
            state,
            dimension="analysis_lifecycle",
            previous_value=previous,
            new_value=value,
            reason=reason,
            actor=actor,
            referential_revision=revision,
        )
        return self._commit(db, state)

    def set_evidence_eligibility(
        self,
        db: Session,
        workspace_id: str,
        candidate_id: int,
        status: str,
        reason: Optional[str] = None,
        referential_revision: Optional[str] = None,
        *,
        actor: str = "system",
        evaluated_at: Optional[datetime] = None,
    ) -> CandidateDecisionState:
        revision = _required_revision(referential_revision, "evidence eligibility")
        value = _normalise_eligibility(status)
        state = self._state(db, workspace_id, candidate_id)
        previous = state.evidence_eligibility
        state.evidence_eligibility = value
        state.evidence_eligibility_reason = _clean_text(reason)
        state.evidence_eligibility_at = evaluated_at or self.clock()
        state.evidence_eligibility_referential_revision = revision
        state.current_referential_revision = revision
        self._event(
            db,
            state,
            dimension="evidence_eligibility",
            previous_value=previous,
            new_value=value,
            reason=reason,
            actor=actor,
            referential_revision=revision,
        )
        return self._commit(db, state)

    def advance_referential_revision(
        self,
        db: Session,
        workspace_id: str,
        referential_revision: str,
        *,
        commit: bool = True,
    ) -> list[CandidateDecisionState]:
        """Move current projections to a new revision and stale old results."""
        revision = _clean_text(referential_revision)
        if not revision:
            raise ValueError("referential revision é obrigatória")
        states = (
            db.query(CandidateDecisionState)
            .filter_by(workspace_id=workspace_id)
            .order_by(CandidateDecisionState.candidate_id.asc())
            .all()
        )
        for state in states:
            prior_revision = state.current_referential_revision
            if prior_revision == revision:
                continue
            state.current_referential_revision = revision
            if state.analysis_lifecycle in {"running", "awaiting_input", "completed", "failed", "cancelled"} or state.semantic_triage_at or state.evidence_eligibility_at:
                old_lifecycle = state.analysis_lifecycle
                state.analysis_lifecycle = "stale"
                state.analysis_lifecycle_reason = "Referential revision changed."
                state.analysis_lifecycle_at = self.clock()
                state.analysis_lifecycle_referential_revision = revision
                self._event(
                    db,
                    state,
                    dimension="analysis_lifecycle",
                    previous_value=old_lifecycle,
                    new_value="stale",
                    reason=state.analysis_lifecycle_reason,
                    actor="system",
                    referential_revision=revision,
                )
            if state.evidence_eligibility != "unknown":
                old_eligibility = state.evidence_eligibility
                state.evidence_eligibility = "unknown"
                state.evidence_eligibility_reason = "Referential revision changed."
                state.evidence_eligibility_at = self.clock()
                state.evidence_eligibility_referential_revision = revision
                self._event(
                    db,
                    state,
                    dimension="evidence_eligibility",
                    previous_value=old_eligibility,
                    new_value="unknown",
                    reason=state.evidence_eligibility_reason,
                    actor="system",
                    referential_revision=revision,
                )
            self._event(
                db,
                state,
                dimension="referential_revision",
                previous_value=prior_revision,
                new_value=revision,
                actor="system",
                referential_revision=revision,
            )
            state.updated_at = self.clock()
        if commit:
            db.commit()
        else:
            db.flush()
        return states

    # ------------------------------------------------------------------
    # Scheduling (never a destructive filter)
    # ------------------------------------------------------------------
    @staticmethod
    def effective_user_disposition(
        candidate: WorkspaceCandidate,
        state: Optional[CandidateDecisionState],
    ) -> str:
        """Project only the canonical user disposition state."""
        del candidate
        return state.user_disposition if state and state.user_disposition else "neutral"

    def schedule_candidates(
        self,
        db: Session,
        workspace_id: str,
        explicit_current_intent: Optional[Sequence[int]] = None,
    ) -> list[WorkspaceCandidate]:
        """Return candidates in intent > priority > triage > PNCP order.

        Excluded candidates leave the automatic queue, but an explicit current
        intent can focus one intentionally selected candidate.  No candidate
        is deleted or made ineligible by this scheduling projection.
        """
        self._workspace(db, workspace_id)
        candidates = (
            db.query(WorkspaceCandidate)
            .filter_by(workspace_id=workspace_id, merged_into_candidate_id=None)
            .order_by(WorkspaceCandidate.id.asc())
            .all()
        )
        states = {
            state.candidate_id: state
            for state in db.query(CandidateDecisionState).filter_by(workspace_id=workspace_id).all()
        }
        by_id = {candidate.id: candidate for candidate in candidates}
        intent_ids = []
        seen_intent: set[int] = set()
        for candidate_id in explicit_current_intent or ():
            try:
                canonical_id = int(self._candidate(db, workspace_id, candidate_id).id)
            except ValueError:
                continue
            if canonical_id in by_id and canonical_id not in seen_intent:
                intent_ids.append(canonical_id)
                seen_intent.add(canonical_id)

        def priority_key(candidate: WorkspaceCandidate) -> tuple[int, int, int, int]:
            state = states.get(candidate.id)
            disposition = self.effective_user_disposition(candidate, state)
            disposition_rank = 0 if disposition == "prioritized" else 1
            triage = (state.semantic_triage if state else "UNKNOWN").upper()
            triage_rank = _TRIAGE_ORDER.get(triage, _TRIAGE_ORDER["UNKNOWN"])
            natural_rank = candidate.es_rank if candidate.es_rank is not None else 2**31 - 1
            return disposition_rank, triage_rank, natural_rank, candidate.id

        remainder = [
            candidate
            for candidate in candidates
            if candidate.id not in seen_intent
            and self.effective_user_disposition(candidate, states.get(candidate.id)) != "excluded"
        ]
        remainder.sort(key=priority_key)
        return [by_id[candidate_id] for candidate_id in intent_ids] + remainder

    def get_focus_queue(
        self,
        db: Session,
        workspace_id: str,
        explicit_current_intent: Optional[Sequence[int]] = None,
    ) -> list[WorkspaceCandidate]:
        """Named seam for the transient queue (not a durable cohort)."""
        return self.schedule_candidates(db, workspace_id, explicit_current_intent)

    def get_eligible_evidence_candidates(
        self, db: Session, workspace_id: str
    ) -> list[WorkspaceCandidate]:
        """Return the evidence set independently from queue and cohorts."""
        self._workspace(db, workspace_id)
        eligible_ids = [
            state.candidate_id
            for state in db.query(CandidateDecisionState)
            .filter_by(workspace_id=workspace_id, evidence_eligibility="eligible")
            .order_by(CandidateDecisionState.candidate_id.asc())
            .all()
        ]
        if not eligible_ids:
            return []
        candidates = (
            db.query(WorkspaceCandidate)
            .filter(
                WorkspaceCandidate.id.in_(eligible_ids),
                WorkspaceCandidate.merged_into_candidate_id.is_(None),
            )
            .all()
        )
        by_id = {candidate.id: candidate for candidate in candidates}
        return [by_id[candidate_id] for candidate_id in eligible_ids if candidate_id in by_id]

    # ------------------------------------------------------------------
    # Research cohorts
    # ------------------------------------------------------------------
    def create_cohort(
        self,
        db: Session,
        workspace_id: str,
        name: str,
        candidate_ids: Optional[Sequence[int]] = None,
        *,
        description: Optional[str] = None,
        created_by: Optional[str] = None,
        referential_revision: Optional[str] = None,
    ) -> ResearchCohort:
        self._workspace(db, workspace_id)
        clean_name = _clean_text(name)
        if not clean_name:
            raise ValueError("cohort exige um nome")
        requested_ids = []
        seen: set[int] = set()
        for candidate_id in candidate_ids or ():
            if candidate_id in seen:
                continue
            self._candidate(db, workspace_id, candidate_id)
            requested_ids.append(candidate_id)
            seen.add(candidate_id)
        cohort = ResearchCohort(
            workspace_id=workspace_id,
            name=clean_name,
            description=_clean_text(description),
            created_by=_clean_text(created_by),
            referential_revision=_clean_text(referential_revision),
            created_at=self.clock(),
            updated_at=self.clock(),
        )
        db.add(cohort)
        db.flush()
        for position, candidate_id in enumerate(requested_ids):
            db.add(
                ResearchCohortMember(
                    cohort_id=cohort.id,
                    candidate_id=candidate_id,
                    position=position,
                    added_by=created_by,
                    added_at=self.clock(),
                )
            )
        db.commit()
        db.refresh(cohort)
        return cohort

    def _cohort(self, db: Session, cohort_id: str) -> ResearchCohort:
        cohort = db.query(ResearchCohort).filter_by(id=cohort_id).first()
        if cohort is None:
            raise ValueError(f"Cohort {cohort_id} não encontrada")
        return cohort

    def get_cohort(self, db: Session, cohort_id: str) -> ResearchCohort:
        """Return cohort metadata without applying candidate eligibility."""
        return self._cohort(db, cohort_id)

    def list_cohorts(self, db: Session, workspace_id: str) -> list[ResearchCohort]:
        self._workspace(db, workspace_id)
        return (
            db.query(ResearchCohort)
            .filter_by(workspace_id=workspace_id)
            .order_by(ResearchCohort.created_at.asc(), ResearchCohort.id.asc())
            .all()
        )

    def add_to_cohort(
        self,
        db: Session,
        cohort_id: str,
        candidate_id: int,
        *,
        added_by: Optional[str] = None,
    ) -> ResearchCohortMember:
        cohort = self._cohort(db, cohort_id)
        self._candidate(db, cohort.workspace_id, candidate_id)
        existing = (
            db.query(ResearchCohortMember)
            .filter_by(cohort_id=cohort_id, candidate_id=candidate_id)
            .first()
        )
        if existing is not None:
            return existing
        max_position = (
            db.query(ResearchCohortMember.position)
            .filter_by(cohort_id=cohort_id)
            .order_by(ResearchCohortMember.position.desc())
            .first()
        )
        position = (max_position[0] + 1) if max_position else 0
        member = ResearchCohortMember(
            cohort_id=cohort_id,
            candidate_id=candidate_id,
            position=position,
            added_by=_clean_text(added_by),
            added_at=self.clock(),
        )
        db.add(member)
        cohort.updated_at = self.clock()
        db.commit()
        db.refresh(member)
        return member

    def remove_from_cohort(self, db: Session, cohort_id: str, candidate_id: int) -> bool:
        cohort = self._cohort(db, cohort_id)
        member = (
            db.query(ResearchCohortMember)
            .filter_by(cohort_id=cohort_id, candidate_id=candidate_id)
            .first()
        )
        if member is None:
            return False
        db.delete(member)
        cohort.updated_at = self.clock()
        db.commit()
        return True

    def get_cohort_candidate_ids(self, db: Session, cohort_id: str) -> list[int]:
        self._cohort(db, cohort_id)
        return [
            member.candidate_id
            for member in db.query(ResearchCohortMember)
            .filter_by(cohort_id=cohort_id)
            .order_by(ResearchCohortMember.position.asc(), ResearchCohortMember.id.asc())
            .all()
        ]

    def get_cohort_candidates(self, db: Session, cohort_id: str) -> list[WorkspaceCandidate]:
        cohort = self._cohort(db, cohort_id)
        ids = self.get_cohort_candidate_ids(db, cohort_id)
        candidates = db.query(WorkspaceCandidate).filter(WorkspaceCandidate.id.in_(ids)).all() if ids else []
        by_id = {candidate.id: candidate for candidate in candidates}
        return [by_id[candidate_id] for candidate_id in ids if candidate_id in by_id]

    def get_cohort_analysis_input(self, db: Session, cohort_id: str) -> list[dict[str, Any]]:
        """Return every cohort member for joint analysis, regardless of eligibility."""
        return [self._candidate_payload(candidate) for candidate in self.get_cohort_candidates(db, cohort_id)]

    # ------------------------------------------------------------------
    # Cohort ZIP download
    # ------------------------------------------------------------------
    def _candidate_files(self, candidate: WorkspaceCandidate) -> list[tuple[str, bytes]]:
        raw_files: Iterable[Any]
        if self.file_provider is not None:
            raw_files = self.file_provider(candidate)
        else:
            try:
                raw_files = json.loads(candidate.arquivos_json or "[]")
            except (TypeError, json.JSONDecodeError):
                raw_files = []
        if isinstance(raw_files, dict):
            raw_files = raw_files.items()
        files: list[tuple[str, bytes]] = []
        for raw_file in raw_files or ():
            if isinstance(raw_file, (tuple, list)) and len(raw_file) == 2:
                name, content = raw_file
                if isinstance(content, str):
                    content = content.encode("utf-8")
                if isinstance(content, Path):
                    try:
                        content = content.read_bytes()
                    except OSError as exc:
                        logger.warning("Unable to read cohort file %s: %s", content, exc)
                if isinstance(content, (bytes, bytearray)):
                    files.append((str(name), bytes(content)))
                continue
            if isinstance(raw_file, dict):
                name = raw_file.get("nome_arquivo") or raw_file.get("name") or raw_file.get("filename")
                content = raw_file.get("content")
                if isinstance(content, str):
                    content = content.encode("utf-8")
                path_value = (
                    raw_file.get("caminho_disco")
                    or raw_file.get("caminho_local")
                    or raw_file.get("local_path")
                    or raw_file.get("path")
                )
                if content is None and path_value:
                    try:
                        content = Path(path_value).read_bytes()
                    except (OSError, ValueError) as exc:
                        logger.warning("Unable to read cohort file %s: %s", path_value, exc)
                if name and isinstance(content, (bytes, bytearray)):
                    files.append((str(name), bytes(content)))
                continue
            if isinstance(raw_file, Path):
                try:
                    files.append((raw_file.name, raw_file.read_bytes()))
                except OSError as exc:
                    logger.warning("Unable to read cohort file %s: %s", raw_file, exc)
        return files

    @staticmethod
    def _safe_zip_name(name: str) -> str:
        basename = posixpath.basename(str(name).replace("\\", "/"))
        return basename or "arquivo"

    def download_cohort_zip(
        self, db: Session, cohort_id: str, *, filename: Optional[str] = None
    ) -> Optional[tuple[bytes, str]]:
        candidates = self.get_cohort_candidates(db, cohort_id)
        if not candidates:
            return None
        zip_buffer = io.BytesIO()
        total_files = 0
        used_names: set[str] = set()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for candidate in candidates:
                for raw_name, content in self._candidate_files(candidate):
                    safe_name = self._safe_zip_name(raw_name)
                    archive_name = f"{candidate.id}_{safe_name}"
                    suffix = 2
                    while archive_name in used_names:
                        archive_name = f"{candidate.id}_{suffix}_{safe_name}"
                        suffix += 1
                    used_names.add(archive_name)
                    archive.writestr(archive_name, content)
                    total_files += 1
        if total_files == 0:
            return None
        zip_buffer.seek(0)
        return zip_buffer.getvalue(), filename or f"cohort_{cohort_id[:8]}_arquivos.zip"

    # ------------------------------------------------------------------
    # Immutable report sample
    # ------------------------------------------------------------------
    @staticmethod
    def _candidate_payload(candidate: WorkspaceCandidate, state: Optional[CandidateDecisionState] = None) -> dict[str, Any]:
        analysis: Any = {}
        if candidate.analise_profunda_json:
            try:
                decoded_analysis = json.loads(candidate.analise_profunda_json)
                analysis = decoded_analysis if isinstance(decoded_analysis, dict) else {}
            except (TypeError, json.JSONDecodeError):
                analysis = {}
        payload = {
            "candidate_id": candidate.id,
            "numero_controle_pncp": candidate.numero_controle_pncp,
            "title": candidate.title,
            "description": candidate.description,
            "orgao_nome": candidate.orgao_nome,
            "uf": candidate.uf,
            "data_publicacao": candidate.data_publicacao,
            "tipo_documento": candidate.tipo_documento,
            "valor_estimado": candidate.valor_estimado,
            "valor_homologado": candidate.valor_homologado,
            "semantic_similarity": candidate.semantic_similarity,
            "analysis": analysis,
            "es_rank": candidate.es_rank,
        }
        if state is not None:
            payload.update(
                {
                    "quick_viability": state.quick_viability,
                    "semantic_triage": state.semantic_triage,
                    "semantic_triage_rationale": state.semantic_triage_rationale,
                    "user_disposition": state.user_disposition,
                    "disposition_reason": state.disposition_reason,
                    "analysis_lifecycle": state.analysis_lifecycle,
                    "analysis_lifecycle_referential_revision": state.analysis_lifecycle_referential_revision,
                    "evidence_eligibility": state.evidence_eligibility,
                    "evidence_eligibility_reason": state.evidence_eligibility_reason,
                    "current_referential_revision": state.current_referential_revision,
                }
            )
        return payload

    def freeze_report_sample(
        self,
        db: Session,
        workspace_id: str,
        candidate_ids: Sequence[int],
        *,
        exclusion_reasons: Optional[dict[int, str]] = None,
        referential_revision: Optional[str] = None,
        created_by: Optional[str] = None,
        metric: Optional[str] = None,
    ) -> FrozenReport:
        self._workspace(db, workspace_id)
        revision = _required_revision(referential_revision, "frozen report")
        ordered_ids: list[int] = []
        seen: set[int] = set()
        for candidate_id in candidate_ids:
            if candidate_id in seen:
                raise ValueError(f"Candidato {candidate_id} repetido na amostra")
            self._candidate(db, workspace_id, candidate_id)
            ordered_ids.append(candidate_id)
            seen.add(candidate_id)
        reasons = exclusion_reasons or {}
        states = {
            state.candidate_id: state
            for state in db.query(CandidateDecisionState).filter_by(workspace_id=workspace_id).all()
        }
        candidates = db.query(WorkspaceCandidate).filter(WorkspaceCandidate.id.in_(ordered_ids)).all() if ordered_ids else []
        by_id = {candidate.id: candidate for candidate in candidates}
        entries_payload: list[dict[str, Any]] = []
        for position, candidate_id in enumerate(ordered_ids):
            candidate = by_id[candidate_id]
            state = states.get(candidate_id)
            reason = reasons.get(candidate_id) or reasons.get(str(candidate_id))
            if not reason and state and state.user_disposition == "excluded":
                reason = "user_excluded"
            snapshot = self._candidate_payload(candidate, state)
            entry_payload = {
                "candidate_id": candidate_id,
                "position": position,
                "included": not bool(reason),
                "exclusion_reason": reason,
                "candidate_snapshot": snapshot,
            }
            entries_payload.append(entry_payload)
        hash_input = json.dumps(entries_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        sample_hash = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
        report = FrozenReport(
            workspace_id=workspace_id,
            referential_revision=revision,
            metric=_clean_text(metric),
            created_by=_clean_text(created_by),
            sample_hash=sample_hash,
            created_at=self.clock(),
        )
        db.add(report)
        db.flush()
        for entry_payload in entries_payload:
            db.add(
                FrozenReportEntry(
                    report_id=report.id,
                    candidate_id=entry_payload["candidate_id"],
                    position=entry_payload["position"],
                    included=entry_payload["included"],
                    exclusion_reason=entry_payload["exclusion_reason"],
                    candidate_snapshot_json=json.dumps(
                        entry_payload["candidate_snapshot"],
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    created_at=self.clock(),
                )
            )
        db.commit()
        db.refresh(report)
        return report

    # Alias matching the domain noun used by API adapters.
    freeze_report = freeze_report_sample

    def get_frozen_report(self, db: Session, report_id: str) -> dict[str, Any]:
        report = db.query(FrozenReport).filter_by(id=report_id).first()
        if report is None:
            raise ValueError(f"Relatório congelado {report_id} não encontrado")
        entries = (
            db.query(FrozenReportEntry)
            .filter_by(report_id=report.id)
            .order_by(FrozenReportEntry.position.asc(), FrozenReportEntry.id.asc())
            .all()
        )
        decoded_entries = []
        for entry in entries:
            decoded_entries.append(
                {
                    "candidate_id": entry.candidate_id,
                    "position": entry.position,
                    "included": entry.included,
                    "exclusion_reason": entry.exclusion_reason,
                    "candidate_snapshot": json.loads(entry.candidate_snapshot_json),
                }
            )
        return {
            "report_id": report.id,
            "workspace_id": report.workspace_id,
            "referential_revision": report.referential_revision,
            "metric": report.metric,
            "objective": report.objective,
            "objective_threshold": report.objective_threshold,
            "objective_referential_revision": report.objective_referential_revision,
            "limitation": report.limitation,
            "sensitivity_analysis": (
                json.loads(report.sensitivity_analysis_json or "{}")
                if report.sensitivity_analysis_json
                else {}
            ),
            "created_by": report.created_by,
            "created_at": report.created_at,
            "sample_hash": report.sample_hash,
            "candidate_ids": [entry["candidate_id"] for entry in decoded_entries],
            "included_candidate_ids": [
                entry["candidate_id"] for entry in decoded_entries if entry["included"]
            ],
            "entries": decoded_entries,
        }
