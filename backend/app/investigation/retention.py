"""Investigation-owned retention adapter for destructive conversation boundaries."""

from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.db.workspace_models import WorkspaceConversation
from app.workspace_core.execution import ExecutionContext

from .models import InvestigationLifecycleStatus, TrajectoryContinuationStatus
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


class InvestigationConversationRetention:
    """Preserve Investigation continuity using only canonical local application state."""

    def preserve_before_delete(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        conversation_id: str,
    ) -> None:
        if context.workspace_id is not None and context.workspace_id != workspace_id:
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        conversation = (
            db.query(WorkspaceConversation.id)
            .filter_by(id=conversation_id, workspace_id=workspace_id)
            .first()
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
                if has_target_resumable and other_resumable is None:
                    latest_checkpoint = self._ensure_continuation_checkpoint(
                        db,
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
        if latest_checkpoint is not None and self._checkpoint_is_sufficient(
            latest_checkpoint,
            investigation,
            scope,
            candidate_ids,
        ):
            return latest_checkpoint

        prior_state = self._checkpoint_state(latest_checkpoint)
        limitations = self._string_tuple(prior_state.get("limitations"))
        if _PROVIDER_HISTORY_LIMITATION not in limitations:
            limitations = (*limitations, _PROVIDER_HISTORY_LIMITATION)
        next_steps = self._string_tuple(prior_state.get("next_steps"))
        if not next_steps:
            next_steps = ("Retomar a Investigation por uma trajetória sucessora.",)
        state = {
            "current_scope_snapshot_id": scope.id if scope is not None else None,
            "current_candidate_ids": list(candidate_ids),
            "scope_changes": list(self._string_tuple(prior_state.get("scope_changes"))),
            "progress": list(self._string_tuple(prior_state.get("progress"))),
            "decisions": list(self._string_tuple(prior_state.get("decisions"))),
            "constraints": list(self._string_tuple(prior_state.get("constraints"))),
            "attempted_paths": list(self._string_tuple(prior_state.get("attempted_paths"))),
            "open_hypotheses": list(self._string_tuple(prior_state.get("open_hypotheses"))),
            "open_questions": list(self._string_tuple(prior_state.get("open_questions"))),
            "important_source_refs": list(
                self._string_tuple(prior_state.get("important_source_refs"))
            ),
            "admitted_evidence_refs": list(
                self._string_tuple(prior_state.get("admitted_evidence_refs"))
            ),
            "next_steps": list(next_steps),
            "limitations": list(limitations),
        }
        row = InvestigationCheckpointRow(
            investigation_id=investigation.id,
            workspace_id=investigation.workspace_id,
            sequence=(latest_checkpoint.sequence + 1) if latest_checkpoint is not None else 1,
            schema_version=1,
            reason="conversation_deletion",
            payload_json=json.dumps(
                {"mission": investigation.mission, "state": state},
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
        state = payload.get("state")
        if not isinstance(state, dict):
            return {}
        return state

    def _checkpoint_is_sufficient(
        self,
        checkpoint: InvestigationCheckpointRow,
        investigation: WorkspaceInvestigation,
        scope: InvestigationScopeSnapshotRow | None,
        candidate_ids: tuple[int, ...],
    ) -> bool:
        if checkpoint.schema_version < 1:
            return False
        try:
            payload = json.loads(checkpoint.payload_json)
        except (TypeError, ValueError):
            return False
        if payload.get("mission") != investigation.mission:
            return False
        state = payload.get("state")
        if not isinstance(state, dict):
            return False
        if state.get("current_scope_snapshot_id") != (scope.id if scope is not None else None):
            return False
        raw_candidates = state.get("current_candidate_ids") or []
        try:
            checkpoint_candidates = tuple(int(candidate_id) for candidate_id in raw_candidates)
        except (TypeError, ValueError):
            return False
        return checkpoint_candidates == candidate_ids

    @staticmethod
    def _string_tuple(value) -> tuple[str, ...]:
        if not isinstance(value, (list, tuple)):
            return ()
        return tuple(str(item) for item in value if str(item).strip())
