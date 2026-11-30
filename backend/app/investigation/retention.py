"""Investigation-owned retention adapter for destructive conversation boundaries."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy.orm import Session

from app.domain.research_capability import is_price_research
from app.workspace_core.execution import ExecutionContext, PermitAllAuthorizationPolicy
from app.workspace_core.read_ports import WorkspaceCoreReadPort, WorkspaceReadPort

from .models import InvestigationLifecycleStatus, TrajectoryContinuationStatus
from .checkpoint_safety import safe_checkpoint_mission, safe_checkpoint_state_payload
from .persistence import (
    InvestigationCandidateLink,
    InvestigationCheckpointRow,
    InvestigationScopeMemberRow,
    InvestigationScopeSnapshotRow,
    InvestigationTrajectoryRow,
    WorkspaceInvestigation,
)


_PROVIDER_HISTORY_LIMITATION = (
    "O histórico do provider desta conversa não está mais disponível; "
    "a continuação deve usar um checkpoint e uma trajetória sucessora."
)
_PROVIDER_HISTORY_LOSS_REASON = "provider history unavailable after conversation deletion"


@dataclass(frozen=True)
class InvestigationAdmittedState:
    admitted_evidence_refs: tuple[str, ...] = ()
    admitted_finding_refs: tuple[str, ...] = ()
    important_source_refs: tuple[str, ...] = ()


class InvestigationAdmittedStatePort(Protocol):
    """Read capability-owned admitted state without exposing capability persistence."""

    def read(
        self,
        db: Session,
        *,
        workspace_id: str,
        investigation_id: str,
        primary_capability: str,
        candidate_ids: tuple[int, ...],
    ) -> InvestigationAdmittedState: ...


class InvestigationConversationRetention:
    """Preserve Investigation continuity using only canonical local application state."""

    def __init__(
        self,
        admitted_state: InvestigationAdmittedStatePort,
        workspace_reads: WorkspaceReadPort | None = None,
    ) -> None:
        self._admitted_state = admitted_state
        self._workspace_reads = workspace_reads or WorkspaceCoreReadPort(
            # Retention is invoked after ConversationCases has already enforced
            # the user-facing authorization boundary; the port still receives
            # the original context for scoped checks.
            PermitAllAuthorizationPolicy()
        )

    def preserve_before_delete(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        conversation_id: str,
    ) -> None:
        if context.workspace_id is not None and context.workspace_id != workspace_id:
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        conversation = self._workspace_reads.conversation_snapshot(
            db, context, workspace_id, conversation_id
        )
        if conversation is None:
            raise ValueError("Conversa não pertence ao workspace solicitado")

        affected = (
            db.query(InvestigationTrajectoryRow)
            .filter_by(workspace_id=workspace_id, conversation_id=conversation_id)
            .order_by(InvestigationTrajectoryRow.id.asc())
            .all()
        )
        investigation_ids = sorted({row.investigation_id for row in affected})
        for investigation_id in investigation_ids:
            investigation = (
                db.query(WorkspaceInvestigation)
                .filter_by(id=investigation_id, workspace_id=workspace_id)
                .with_for_update()
                .first()
            )
            if investigation is None:
                raise ValueError("Trajectory referencia Investigation ausente no workspace")

            target_rows = [row for row in affected if row.investigation_id == investigation_id]
            latest_checkpoint = self._latest_checkpoint(db, workspace_id, investigation_id)
            if investigation.status == InvestigationLifecycleStatus.OPEN.value:
                has_target_resumable = any(
                    row.continuation_status == TrajectoryContinuationStatus.RESUMABLE.value
                    for row in target_rows
                )
                other_resumable = (
                    db.query(InvestigationTrajectoryRow.id)
                    .filter(
                        InvestigationTrajectoryRow.workspace_id == workspace_id,
                        InvestigationTrajectoryRow.investigation_id == investigation_id,
                        InvestigationTrajectoryRow.conversation_id != conversation_id,
                        InvestigationTrajectoryRow.continuation_status
                        == TrajectoryContinuationStatus.RESUMABLE.value,
                    )
                    .first()
                )
                # Native children may already be checkpoint-only. Refresh canonical
                # admitted facts before their provider history is removed as well.
                has_native_target = any(
                    row.provider_trajectory_ref and not row.root_turn_id and not row.child_turn_id
                    for row in target_rows
                )
                if (has_target_resumable or has_native_target) and other_resumable is None:
                    latest_checkpoint = self._ensure_continuation_checkpoint(
                        db,
                        context,
                        investigation,
                        target_rows,
                        latest_checkpoint,
                    )

            for trajectory in target_rows:
                trajectory.provider_trajectory_ref = None
                trajectory.conversation_id = None
                trajectory.root_turn_id = None
                trajectory.child_turn_id = None
                trajectory.replacement_reason = _PROVIDER_HISTORY_LOSS_REASON
                trajectory.continuation_status = (
                    TrajectoryContinuationStatus.CHECKPOINT_ONLY.value
                    if latest_checkpoint is not None
                    else TrajectoryContinuationStatus.UNAVAILABLE.value
                )

            db.query(InvestigationCheckpointRow).filter_by(
                workspace_id=workspace_id,
                investigation_id=investigation_id,
                conversation_id=conversation_id,
            ).update(
                {
                    InvestigationCheckpointRow.conversation_id: None,
                    InvestigationCheckpointRow.turn_id: None,
                },
                synchronize_session=False,
            )
        db.flush()

    @staticmethod
    def _latest_checkpoint(
        db: Session, workspace_id: str, investigation_id: str
    ) -> InvestigationCheckpointRow | None:
        return (
            db.query(InvestigationCheckpointRow)
            .filter_by(workspace_id=workspace_id, investigation_id=investigation_id)
            .order_by(InvestigationCheckpointRow.sequence.desc())
            .first()
        )

    def _ensure_continuation_checkpoint(
        self,
        db: Session,
        context: ExecutionContext,
        investigation: WorkspaceInvestigation,
        target_trajectories: list[InvestigationTrajectoryRow],
        latest_checkpoint: InvestigationCheckpointRow | None,
    ) -> InvestigationCheckpointRow:
        scope = (
            db.query(InvestigationScopeSnapshotRow)
            .filter_by(
                workspace_id=investigation.workspace_id,
                investigation_id=investigation.id,
            )
            .order_by(InvestigationScopeSnapshotRow.sequence.desc())
            .first()
        )
        candidate_ids = self._canonical_candidate_ids(db, investigation, scope)
        admitted_state = self._admitted_state.read(
            db,
            workspace_id=investigation.workspace_id,
            investigation_id=investigation.id,
            primary_capability=investigation.primary_capability,
            candidate_ids=candidate_ids,
        )
        admitted_evidence_refs = admitted_state.admitted_evidence_refs
        admitted_finding_refs = admitted_state.admitted_finding_refs
        important_source_refs = admitted_state.important_source_refs
        if latest_checkpoint is not None and self._checkpoint_is_sufficient(
            db,
            latest_checkpoint,
            investigation,
            scope,
            candidate_ids,
            target_trajectories,
            context,
            admitted_evidence_refs,
            admitted_finding_refs,
            important_source_refs,
        ):
            return latest_checkpoint

        prior_state = self._checkpoint_state(latest_checkpoint)
        activity_after = latest_checkpoint.created_at if prior_state else None
        activity_progress = self._safe_activity_progress(
            db,
            context,
            target_trajectories,
            after=activity_after,
        )
        limitations = self._string_tuple(prior_state.get("limitations"))
        if _PROVIDER_HISTORY_LIMITATION not in limitations:
            limitations = (*limitations, _PROVIDER_HISTORY_LIMITATION)
        next_steps = self._string_tuple(prior_state.get("next_steps"))
        if not next_steps:
            next_steps = ("Retomar a Investigation por uma trajetória sucessora.",)
        progress = self._merge_strings(
            self._string_tuple(prior_state.get("progress")),
            activity_progress,
        )
        source_refs = self._merge_strings(
            self._string_tuple(prior_state.get("important_source_refs")),
            important_source_refs,
        )
        price_research_admission = is_price_research(investigation.primary_capability)
        evidence_refs = (
            self._merge_strings(
                self._string_tuple(prior_state.get("admitted_evidence_refs")),
                admitted_evidence_refs,
            )
            if price_research_admission
            else ()
        )
        finding_refs = (
            self._merge_strings(
                self._string_tuple(prior_state.get("admitted_finding_refs")),
                admitted_finding_refs,
            )
            if price_research_admission
            else ()
        )
        synthesis_claims = []
        if price_research_admission:
            admitted_set = set(evidence_refs)
            admitted_finding_set = set(finding_refs)
            for claim in prior_state.get("synthesis_claims") or []:
                if not isinstance(claim, dict):
                    continue
                claim_refs = self._string_tuple(claim.get("evidence_refs"))
                finding_ref = str(claim.get("finding_ref") or "").strip() or None
                if (
                    claim_refs
                    and set(claim_refs).issubset(admitted_set)
                    and finding_ref is not None
                    and finding_ref in admitted_finding_set
                ):
                    synthesis_claims.append(claim)
        state = safe_checkpoint_state_payload({
            "current_scope_snapshot_id": scope.id if scope is not None else None,
            "current_candidate_ids": list(candidate_ids),
            "scope_changes": list(self._string_tuple(prior_state.get("scope_changes"))),
            "progress": list(progress),
            "decisions": list(self._string_tuple(prior_state.get("decisions"))),
            "constraints": list(self._string_tuple(prior_state.get("constraints"))),
            "attempted_paths": list(self._string_tuple(prior_state.get("attempted_paths"))),
            "open_hypotheses": list(self._string_tuple(prior_state.get("open_hypotheses"))),
            "open_questions": list(self._string_tuple(prior_state.get("open_questions"))),
            "important_source_refs": list(source_refs),
            "admitted_evidence_refs": list(evidence_refs),
            "admitted_finding_refs": list(finding_refs),
            "synthesis_claims": synthesis_claims,
            "next_steps": list(next_steps),
            "limitations": list(limitations),
        })
        row = InvestigationCheckpointRow(
            investigation_id=investigation.id,
            workspace_id=investigation.workspace_id,
            sequence=(latest_checkpoint.sequence + 1) if latest_checkpoint is not None else 1,
            schema_version=1,
            reason="conversation_deletion",
            payload_json=json.dumps(
                {
                    "mission": safe_checkpoint_mission(investigation.mission),
                    "state": state,
                },
                ensure_ascii=False,
                sort_keys=True,
            ),
            trajectory_id=target_trajectories[0].id if target_trajectories else None,
            conversation_id=None,
            turn_id=None,
        )
        db.add(row)
        db.flush()
        return row

    @staticmethod
    def _canonical_candidate_ids(
        db: Session,
        investigation: WorkspaceInvestigation,
        scope: InvestigationScopeSnapshotRow | None,
    ) -> tuple[int, ...]:
        if scope is not None:
            members = (
                db.query(InvestigationScopeMemberRow)
                .filter_by(snapshot_id=scope.id)
                .order_by(InvestigationScopeMemberRow.ordinal.asc())
                .all()
            )
            if len(members) != scope.population_count:
                raise ValueError("Scope snapshot inconsistente; continuidade não pode ser preservada")
            return tuple(int(member.candidate_id) for member in members)
        return tuple(
            int(candidate_id)
            for (candidate_id,) in (
                db.query(InvestigationCandidateLink.candidate_id)
                .filter_by(investigation_id=investigation.id)
                .order_by(InvestigationCandidateLink.candidate_id.asc())
                .all()
            )
        )

    @staticmethod
    def _checkpoint_state(checkpoint: InvestigationCheckpointRow | None) -> dict:
        if checkpoint is None:
            return {}
        try:
            payload = json.loads(checkpoint.payload_json)
        except (TypeError, ValueError):
            return {}
        return safe_checkpoint_state_payload(payload.get("state"))

    def _checkpoint_is_sufficient(
        self,
        db: Session,
        checkpoint: InvestigationCheckpointRow,
        investigation: WorkspaceInvestigation,
        scope: InvestigationScopeSnapshotRow | None,
        candidate_ids: tuple[int, ...],
        target_trajectories: list[InvestigationTrajectoryRow],
        context: ExecutionContext,
        admitted_evidence_refs: tuple[str, ...],
        admitted_finding_refs: tuple[str, ...],
        important_source_refs: tuple[str, ...],
    ) -> bool:
        if checkpoint.schema_version < 1:
            return False
        try:
            payload = json.loads(checkpoint.payload_json)
        except (TypeError, ValueError):
            return False
        if payload.get("mission") != safe_checkpoint_mission(investigation.mission):
            return False
        state = safe_checkpoint_state_payload(payload.get("state"))
        if state.get("current_scope_snapshot_id") != (scope.id if scope is not None else None):
            return False
        raw_candidates = state.get("current_candidate_ids") or []
        try:
            checkpoint_candidates = tuple(int(candidate_id) for candidate_id in raw_candidates)
        except (TypeError, ValueError):
            return False
        if checkpoint_candidates != candidate_ids:
            return False
        checkpoint_evidence = set(self._string_tuple(state.get("admitted_evidence_refs")))
        if (
            not is_price_research(investigation.primary_capability)
            and (
                checkpoint_evidence
                or state.get("admitted_finding_refs")
                or state.get("synthesis_claims")
            )
        ):
            return False
        if not set(admitted_evidence_refs).issubset(checkpoint_evidence):
            return False
        checkpoint_findings = set(self._string_tuple(state.get("admitted_finding_refs")))
        if not set(admitted_finding_refs).issubset(checkpoint_findings):
            return False
        checkpoint_sources = set(self._string_tuple(state.get("important_source_refs")))
        if not set(important_source_refs).issubset(checkpoint_sources):
            return False
        return not self._safe_activity_progress(
            db,
            context,
            target_trajectories,
            after=checkpoint.created_at,
        )

    def _safe_activity_progress(
        self,
        db: Session,
        context: ExecutionContext,
        target_trajectories: list[InvestigationTrajectoryRow],
        *,
        after,
    ) -> tuple[str, ...]:
        turn_ids = sorted(
            {
                turn_id
                for trajectory in target_trajectories
                for turn_id in (trajectory.root_turn_id, trajectory.child_turn_id)
                if turn_id
            }
        )
        if not turn_ids:
            return ()
        summaries = self._workspace_reads.activity_summaries(
            db,
            context,
            target_trajectories[0].workspace_id,
            turn_ids,
            after=after,
        )
        return self._merge_strings(
            (),
            summaries,
        )

    @staticmethod
    def _merge_strings(*values: tuple[str, ...]) -> tuple[str, ...]:
        merged: list[str] = []
        for group in values:
            for value in group:
                if value not in merged:
                    merged.append(value)
        return tuple(merged)

    @staticmethod
    def _string_tuple(value) -> tuple[str, ...]:
        if not isinstance(value, (list, tuple)):
            return ()
        return tuple(str(item) for item in value if str(item).strip())
