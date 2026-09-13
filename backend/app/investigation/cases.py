"""Workspace-scoped Investigation application cases."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Optional

from sqlalchemy.orm import Session

from app.db.base import _utcnow
from app.db.workspace_models import ResearchReferentialRevision, Workspace, WorkspaceCandidate
from app.db.workspace_models import WorkspaceConversation, WorkspaceTurn
from app.workspace_core.execution import AuthorizationPolicy, ExecutionContext

from .models import (
    CaptureInvestigationScopeRequest,
    CheckpointState,
    CreateInvestigationCheckpointRequest,
    InvestigationCheckpointView,
    InvestigationFinishRequest,
    InvestigationLifecycleStatus,
    InvestigationScopeSnapshot,
    InvestigationSnapshot,
    InvestigationStartRequest,
    InvestigationTrajectoryView,
    LinkInvestigationCandidatesRequest,
    LinkInvestigationTrajectoryRequest,
    ScopeAcquisitionProvenance,
)
from .persistence import (
    InvestigationCandidateLink,
    InvestigationCheckpointRow,
    InvestigationScopeMemberRow,
    InvestigationScopeSnapshotRow,
    InvestigationTrajectoryRow,
    WorkspaceInvestigation,
)


class InvestigationCases:
    def __init__(self, policy: AuthorizationPolicy) -> None:
        self._policy = policy

    def _authorize(
        self,
        context: ExecutionContext,
        *,
        action: str,
        workspace_id: str,
        investigation_id: Optional[str] = None,
    ) -> None:
        if context.workspace_id is not None and context.workspace_id != workspace_id:
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        self._policy.authorize(
            context,
            action=action,
            workspace_id=workspace_id,
            resource_kind="investigation" if investigation_id else None,
            resource_id=investigation_id,
        )

    @staticmethod
    def _workspace(db: Session, workspace_id: str) -> Workspace:
        workspace = db.query(Workspace).filter_by(id=workspace_id).first()
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        return workspace

    @staticmethod
    def _active_revision(db: Session, workspace: Workspace) -> Optional[str]:
        if workspace.active_referential_revision:
            return str(workspace.active_referential_revision)
        latest = (
            db.query(ResearchReferentialRevision)
            .filter_by(workspace_id=workspace.id)
            .order_by(ResearchReferentialRevision.sequence.desc())
            .first()
        )
        return latest.revision_id if latest is not None else None

    @staticmethod
    def _clean_required(value: str, label: str) -> str:
        clean = " ".join(str(value or "").split())
        if not clean:
            raise ValueError(f"{label} é obrigatório")
        return clean

    def start(
        self,
        db: Session,
        context: ExecutionContext,
        request: InvestigationStartRequest,
    ) -> InvestigationSnapshot:
        self._authorize(
            context,
            action="investigation.create",
            workspace_id=request.workspace_id,
        )
        workspace = self._workspace(db, request.workspace_id)
        mission = self._clean_required(request.mission, "mission")
        capability = self._clean_required(request.primary_capability, "primary_capability")
        summary_line = self._clean_required(request.summary_line, "summary_line")[:240]
        idempotency_key = " ".join(str(request.idempotency_key or "").split()) or None

        if idempotency_key is not None:
            existing = (
                db.query(WorkspaceInvestigation)
                .filter_by(
                    workspace_id=request.workspace_id,
                    idempotency_key=idempotency_key,
                )
                .first()
            )
            if existing is not None:
                return self._snapshot(db, existing)

        predecessor = None
        if request.predecessor_investigation_id is not None:
            predecessor = (
                db.query(WorkspaceInvestigation)
                .filter_by(
                    id=request.predecessor_investigation_id,
                    workspace_id=request.workspace_id,
                )
                .with_for_update()
                .first()
            )
            if predecessor is None:
                raise ValueError("Investigation predecessora não pertence ao workspace")
            if predecessor.successor_investigation_id is not None:
                raise ValueError("Investigation predecessora já possui Investigation sucessora")

        row = WorkspaceInvestigation(
            workspace_id=request.workspace_id,
            referential_revision=self._active_revision(db, workspace),
            primary_capability=capability,
            mission=mission,
            origin=request.origin.value,
            summary_line=summary_line,
            idempotency_key=idempotency_key,
            predecessor_investigation_id=request.predecessor_investigation_id,
        )
        db.add(row)
        db.flush()
        if predecessor is not None:
            predecessor.successor_investigation_id = row.id
            if predecessor.referential_revision != row.referential_revision:
                predecessor.status = InvestigationLifecycleStatus.SUPERSEDED.value
                predecessor.completion_reason = "Referential Revision sucedida"
                predecessor.completed_at = _utcnow()
        candidate_ids = tuple(sorted(set(request.candidate_ids)))
        if candidate_ids:
            candidates = (
                db.query(WorkspaceCandidate.id)
                .filter(
                    WorkspaceCandidate.workspace_id == request.workspace_id,
                    WorkspaceCandidate.id.in_(candidate_ids),
                )
                .all()
            )
            existing_candidate_ids = {int(candidate_id) for (candidate_id,) in candidates}
            missing = set(candidate_ids) - existing_candidate_ids
            if missing:
                raise ValueError(
                    "Candidato não pertence ao workspace solicitado: "
                    + ", ".join(str(candidate_id) for candidate_id in sorted(missing))
                )
            db.add_all(
                [
                    InvestigationCandidateLink(
                        investigation_id=row.id,
                        candidate_id=candidate_id,
                    )
                    for candidate_id in candidate_ids
                ]
            )
        db.commit()
        db.refresh(row)
        return self._snapshot(db, row)

    def get(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        investigation_id: str,
    ) -> Optional[InvestigationSnapshot]:
        self._authorize(
            context,
            action="investigation.read",
            workspace_id=workspace_id,
            investigation_id=investigation_id,
        )
        row = (
            db.query(WorkspaceInvestigation)
            .filter_by(id=investigation_id, workspace_id=workspace_id)
            .first()
        )
        return self._snapshot(db, row) if row is not None else None

    def list_for_workspace(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
    ) -> list[InvestigationSnapshot]:
        self._authorize(
            context,
            action="investigation.list",
            workspace_id=workspace_id,
        )
        rows = (
            db.query(WorkspaceInvestigation)
            .filter_by(workspace_id=workspace_id)
            .order_by(WorkspaceInvestigation.created_at.asc(), WorkspaceInvestigation.id.asc())
            .all()
        )
        return [self._snapshot(db, row) for row in rows]

    def finish(
        self,
        db: Session,
        context: ExecutionContext,
        request: InvestigationFinishRequest,
    ) -> InvestigationSnapshot:
        self._authorize(
            context,
            action="investigation.finish",
            workspace_id=request.workspace_id,
            investigation_id=request.investigation_id,
        )
        row = (
            db.query(WorkspaceInvestigation)
            .filter_by(id=request.investigation_id, workspace_id=request.workspace_id)
            .with_for_update()
            .first()
        )
        if row is None:
            raise ValueError(f"Investigation {request.investigation_id} não encontrada")
        if request.status is InvestigationLifecycleStatus.OPEN:
            raise ValueError("finish exige um lifecycle terminal")
        reason = self._clean_required(request.completion_reason, "completion reason")
        row.status = request.status.value
        row.completion_reason = reason
        row.completed_at = _utcnow()
        db.commit()
        db.refresh(row)
        return self._snapshot(db, row)

    def link_candidates(
        self,
        db: Session,
        context: ExecutionContext,
        request: LinkInvestigationCandidatesRequest,
    ) -> InvestigationSnapshot:
        self._authorize(
            context,
            action="investigation.candidates.link",
            workspace_id=request.workspace_id,
            investigation_id=request.investigation_id,
        )
        investigation = (
            db.query(WorkspaceInvestigation)
            .filter_by(id=request.investigation_id, workspace_id=request.workspace_id)
            .with_for_update()
            .first()
        )
        if investigation is None:
            raise ValueError(f"Investigation {request.investigation_id} não encontrada")

        candidate_ids = tuple(sorted(set(request.candidate_ids)))
        if candidate_ids:
            candidates = (
                db.query(WorkspaceCandidate.id)
                .filter(
                    WorkspaceCandidate.workspace_id == request.workspace_id,
                    WorkspaceCandidate.id.in_(candidate_ids),
                )
                .all()
            )
            found_ids = {int(candidate_id) for (candidate_id,) in candidates}
            missing = set(candidate_ids) - found_ids
            if missing:
                raise ValueError(
                    "Candidato não pertence ao workspace solicitado: "
                    + ", ".join(str(candidate_id) for candidate_id in sorted(missing))
                )

            linked_ids = {
                int(candidate_id)
                for (candidate_id,) in (
                    db.query(InvestigationCandidateLink.candidate_id)
                    .filter_by(investigation_id=investigation.id)
                    .all()
                )
            }
            db.add_all(
                [
                    InvestigationCandidateLink(
                        investigation_id=investigation.id,
                        candidate_id=candidate_id,
                    )
                    for candidate_id in candidate_ids
                    if candidate_id not in linked_ids
                ]
            )
        db.commit()
        db.refresh(investigation)
        return self._snapshot(db, investigation)

    def capture_scope(
        self,
        db: Session,
        context: ExecutionContext,
        request: CaptureInvestigationScopeRequest,
    ) -> InvestigationScopeSnapshot:
        self._authorize(
            context,
            action="investigation.scope.capture",
            workspace_id=request.workspace_id,
            investigation_id=request.investigation_id,
        )
        investigation = (
            db.query(WorkspaceInvestigation)
            .filter_by(id=request.investigation_id, workspace_id=request.workspace_id)
            .with_for_update()
            .first()
        )
        if investigation is None:
            raise ValueError(f"Investigation {request.investigation_id} não encontrada")
        workspace = self._workspace(db, request.workspace_id)
        active_revision = self._active_revision(db, workspace)
        if (
            investigation.referential_revision is not None
            and active_revision is not None
            and investigation.referential_revision != active_revision
        ):
            raise ValueError(
                "Investigation está vinculada a uma Referential Revision histórica; "
                "abra uma Investigation sucessora"
            )

        candidate_ids = tuple(sorted(set(request.candidate_ids)))
        candidates = []
        if candidate_ids:
            candidates = (
                db.query(WorkspaceCandidate.id, WorkspaceCandidate.numero_controle_pncp)
                .filter(
                    WorkspaceCandidate.workspace_id == request.workspace_id,
                    WorkspaceCandidate.id.in_(candidate_ids),
                )
                .order_by(WorkspaceCandidate.id.asc())
                .all()
            )
            found_ids = {int(candidate_id) for candidate_id, _ in candidates}
            missing = set(candidate_ids) - found_ids
            if missing:
                raise ValueError(
                    "Candidato não pertence ao workspace solicitado: "
                    + ", ".join(str(candidate_id) for candidate_id in sorted(missing))
                )

        latest = (
            db.query(InvestigationScopeSnapshotRow)
            .filter_by(investigation_id=investigation.id)
            .order_by(InvestigationScopeSnapshotRow.sequence.desc())
            .first()
        )
        same_population = (
            latest is not None and self._scope_candidate_ids(db, latest.id) == candidate_ids
        )
        duplicate_only_discovery = (
            request.acquisition is not None and request.acquisition.new_count == 0
        )
        if same_population and duplicate_only_discovery:
            return self._scope_snapshot(db, latest)

        reason = self._clean_required(request.reason, "scope reason")[:80]
        trigger_ref = " ".join(str(request.trigger_ref or "").split())[:200] or None
        acquisition_json = self._serialize_acquisition(request.acquisition)
        row = InvestigationScopeSnapshotRow(
            investigation_id=investigation.id,
            workspace_id=request.workspace_id,
            sequence=(latest.sequence + 1) if latest is not None else 1,
            referential_revision=investigation.referential_revision,
            population_count=len(candidate_ids),
            reason=reason,
            trigger_ref=trigger_ref,
            acquisition_json=acquisition_json,
            previous_snapshot_id=latest.id if latest is not None else None,
        )
        db.add(row)
        db.flush()
        db.add_all(
            [
                InvestigationScopeMemberRow(
                    snapshot_id=row.id,
                    candidate_id=int(candidate_id),
                    canonical_candidate_key=str(candidate_key),
                    ordinal=ordinal,
                )
                for ordinal, (candidate_id, candidate_key) in enumerate(candidates, start=1)
            ]
        )

        linked_ids = {
            int(candidate_id)
            for (candidate_id,) in (
                db.query(InvestigationCandidateLink.candidate_id)
                .filter_by(investigation_id=investigation.id)
                .all()
            )
        }
        db.add_all(
            [
                InvestigationCandidateLink(
                    investigation_id=investigation.id,
                    candidate_id=candidate_id,
                )
                for candidate_id in candidate_ids
                if candidate_id not in linked_ids
            ]
        )
        db.commit()
        db.refresh(row)
        return self._scope_snapshot(db, row)

    def list_scopes(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        investigation_id: str,
    ) -> list[InvestigationScopeSnapshot]:
        self._authorize(
            context,
            action="investigation.scope.list",
            workspace_id=workspace_id,
            investigation_id=investigation_id,
        )
        exists = (
            db.query(WorkspaceInvestigation.id)
            .filter_by(id=investigation_id, workspace_id=workspace_id)
            .first()
        )
        if exists is None:
            return []
        rows = (
            db.query(InvestigationScopeSnapshotRow)
            .filter_by(investigation_id=investigation_id, workspace_id=workspace_id)
            .order_by(InvestigationScopeSnapshotRow.sequence.asc())
            .all()
        )
        return [self._scope_snapshot(db, row) for row in rows]

    def checkpoint(
        self,
        db: Session,
        context: ExecutionContext,
        request: CreateInvestigationCheckpointRequest,
    ) -> InvestigationCheckpointView:
        self._authorize(
            context,
            action="investigation.checkpoint.create",
            workspace_id=request.workspace_id,
            investigation_id=request.investigation_id,
        )
        investigation = (
            db.query(WorkspaceInvestigation)
            .filter_by(id=request.investigation_id, workspace_id=request.workspace_id)
            .with_for_update()
            .first()
        )
        if investigation is None:
            raise ValueError(f"Investigation {request.investigation_id} não encontrada")
        if request.schema_version < 1:
            raise ValueError("checkpoint schema_version deve ser >= 1")
        if request.state.current_scope_snapshot_id is not None:
            scope = (
                db.query(InvestigationScopeSnapshotRow.id)
                .filter_by(
                    id=request.state.current_scope_snapshot_id,
                    investigation_id=investigation.id,
                    workspace_id=request.workspace_id,
                )
                .first()
            )
            if scope is None:
                raise ValueError("Scope snapshot não pertence à Investigation solicitada")
        if request.trajectory_id is not None:
            trajectory = (
                db.query(InvestigationTrajectoryRow.id)
                .filter_by(
                    id=request.trajectory_id,
                    investigation_id=investigation.id,
                    workspace_id=request.workspace_id,
                )
                .first()
            )
            if trajectory is None:
                raise ValueError("Trajectory não pertence à Investigation solicitada")
        if request.conversation_id is not None:
            conversation = (
                db.query(WorkspaceConversation.id)
                .filter_by(
                    id=request.conversation_id,
                    workspace_id=request.workspace_id,
                )
                .first()
            )
            if conversation is None:
                raise ValueError("Conversa não pertence ao workspace solicitado")
        if request.turn_id is not None:
            turn = (
                db.query(WorkspaceTurn)
                .filter_by(id=request.turn_id, workspace_id=request.workspace_id)
                .first()
            )
            if turn is None:
                raise ValueError("Turn não pertence ao workspace solicitado")
            if (
                request.conversation_id is not None
                and turn.conversation_id != request.conversation_id
            ):
                raise ValueError("Turn não pertence à conversa informada")

        latest = (
            db.query(InvestigationCheckpointRow)
            .filter_by(investigation_id=investigation.id)
            .order_by(InvestigationCheckpointRow.sequence.desc())
            .first()
        )
        reason = self._clean_required(request.reason, "checkpoint reason")[:80]
        payload_json = json.dumps(
            {
                "mission": investigation.mission,
                "state": asdict(request.state),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        row = InvestigationCheckpointRow(
            investigation_id=investigation.id,
            workspace_id=request.workspace_id,
            sequence=(latest.sequence + 1) if latest is not None else 1,
            schema_version=request.schema_version,
            reason=reason,
            payload_json=payload_json,
            trajectory_id=request.trajectory_id,
            conversation_id=request.conversation_id,
            turn_id=request.turn_id,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return self._checkpoint_view(row)

    def list_checkpoints(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        investigation_id: str,
    ) -> list[InvestigationCheckpointView]:
        self._authorize(
            context,
            action="investigation.checkpoint.list",
            workspace_id=workspace_id,
            investigation_id=investigation_id,
        )
        exists = (
            db.query(WorkspaceInvestigation.id)
            .filter_by(id=investigation_id, workspace_id=workspace_id)
            .first()
        )
        if exists is None:
            return []
        rows = (
            db.query(InvestigationCheckpointRow)
            .filter_by(investigation_id=investigation_id, workspace_id=workspace_id)
            .order_by(InvestigationCheckpointRow.sequence.asc())
            .all()
        )
        return [self._checkpoint_view(row) for row in rows]

    def link_trajectory(
        self,
        db: Session,
        context: ExecutionContext,
        request: LinkInvestigationTrajectoryRequest,
    ) -> InvestigationTrajectoryView:
        trajectory_id = self._clean_required(request.trajectory_id, "trajectory_id")
        purpose = self._clean_required(request.purpose, "trajectory purpose")[:120]
        self._authorize(
            context,
            action="investigation.trajectory.link",
            workspace_id=request.workspace_id,
            investigation_id=request.investigation_id,
        )
        investigation = (
            db.query(WorkspaceInvestigation)
            .filter_by(id=request.investigation_id, workspace_id=request.workspace_id)
            .first()
        )
        if investigation is None:
            raise ValueError(f"Investigation {request.investigation_id} não encontrada")

        existing = db.query(InvestigationTrajectoryRow).filter_by(id=trajectory_id).first()
        if existing is not None:
            if (
                existing.workspace_id != request.workspace_id
                or existing.investigation_id != request.investigation_id
            ):
                raise ValueError("trajectory_id já pertence a outra Investigation")
            return self._trajectory_view(existing)

        if request.candidate_id is not None:
            candidate = (
                db.query(WorkspaceCandidate.id)
                .filter_by(
                    id=request.candidate_id,
                    workspace_id=request.workspace_id,
                )
                .first()
            )
            if candidate is None:
                raise ValueError("Candidato não pertence ao workspace solicitado")

        if request.conversation_id is not None:
            conversation = (
                db.query(WorkspaceConversation.id)
                .filter_by(
                    id=request.conversation_id,
                    workspace_id=request.workspace_id,
                )
                .first()
            )
            if conversation is None:
                raise ValueError("Conversa não pertence ao workspace solicitado")

        runtime_turns: dict[str, WorkspaceTurn] = {}
        for label, turn_id in (
            ("root turn", request.root_turn_id),
            ("child turn", request.child_turn_id),
        ):
            if turn_id is None:
                continue
            turn = (
                db.query(WorkspaceTurn)
                .filter_by(id=turn_id, workspace_id=request.workspace_id)
                .first()
            )
            if turn is None:
                raise ValueError(f"{label} não pertence ao workspace solicitado")
            if (
                request.conversation_id is not None
                and turn.conversation_id != request.conversation_id
            ):
                raise ValueError(f"{label} não pertence à conversa informada")
            runtime_turns[label] = turn
        if (
            request.root_turn_id is not None
            and request.child_turn_id is not None
            and runtime_turns["child turn"].parent_turn_id != request.root_turn_id
        ):
            raise ValueError("child turn não pertence ao root turn informado")

        predecessor = None
        if request.predecessor_trajectory_id is not None:
            predecessor = (
                db.query(InvestigationTrajectoryRow)
                .filter_by(
                    id=request.predecessor_trajectory_id,
                    investigation_id=request.investigation_id,
                    workspace_id=request.workspace_id,
                )
                .with_for_update()
                .first()
            )
            if predecessor is None:
                raise ValueError("Trajectory predecessora não pertence à Investigation")
            if predecessor.successor_trajectory_id is not None:
                raise ValueError("Trajectory predecessora já possui trajectory sucessora")

        provider_ref = str(request.provider_trajectory_ref or "").strip() or None
        replacement_reason = (
            " ".join(str(request.replacement_reason or "").split()) or None
        )
        row = InvestigationTrajectoryRow(
            id=trajectory_id,
            investigation_id=request.investigation_id,
            workspace_id=request.workspace_id,
            candidate_id=request.candidate_id,
            purpose=purpose,
            conversation_id=request.conversation_id,
            root_turn_id=request.root_turn_id,
            child_turn_id=request.child_turn_id,
            provider_trajectory_ref=provider_ref,
            predecessor_trajectory_id=request.predecessor_trajectory_id,
            replacement_reason=replacement_reason,
            continuation_status=request.continuation_status.value,
        )
        db.add(row)
        db.flush()
        if predecessor is not None:
            predecessor.successor_trajectory_id = row.id
        db.commit()
        db.refresh(row)
        return self._trajectory_view(row)

    def list_trajectories(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        investigation_id: str,
    ) -> list[InvestigationTrajectoryView]:
        self._authorize(
            context,
            action="investigation.trajectory.list",
            workspace_id=workspace_id,
            investigation_id=investigation_id,
        )
        exists = (
            db.query(WorkspaceInvestigation.id)
            .filter_by(id=investigation_id, workspace_id=workspace_id)
            .first()
        )
        if exists is None:
            return []
        rows = (
            db.query(InvestigationTrajectoryRow)
            .filter_by(investigation_id=investigation_id, workspace_id=workspace_id)
            .order_by(
                InvestigationTrajectoryRow.first_activity_at.asc(),
                InvestigationTrajectoryRow.id.asc(),
            )
            .all()
        )
        return [self._trajectory_view(row) for row in rows]

    @staticmethod
    def _trajectory_view(row: InvestigationTrajectoryRow) -> InvestigationTrajectoryView:
        return InvestigationTrajectoryView(
            id=row.id,
            investigation_id=row.investigation_id,
            workspace_id=row.workspace_id,
            candidate_id=row.candidate_id,
            purpose=row.purpose,
            conversation_id=row.conversation_id,
            root_turn_id=row.root_turn_id,
            child_turn_id=row.child_turn_id,
            predecessor_trajectory_id=row.predecessor_trajectory_id,
            successor_trajectory_id=row.successor_trajectory_id,
            replacement_reason=row.replacement_reason,
            continuation_status=row.continuation_status,
            first_activity_at=row.first_activity_at,
            last_activity_at=row.last_activity_at,
        )

    @staticmethod
    def _checkpoint_view(row: InvestigationCheckpointRow) -> InvestigationCheckpointView:
        payload = json.loads(row.payload_json)
        state_payload = dict(payload["state"])
        tuple_fields = (
            "scope_changes",
            "progress",
            "decisions",
            "constraints",
            "attempted_paths",
            "open_hypotheses",
            "open_questions",
            "important_source_refs",
            "admitted_evidence_refs",
            "next_steps",
            "limitations",
        )
        for field_name in tuple_fields:
            state_payload[field_name] = tuple(state_payload.get(field_name) or ())
        state = CheckpointState(**state_payload)
        return InvestigationCheckpointView(
            id=row.id,
            investigation_id=row.investigation_id,
            workspace_id=row.workspace_id,
            sequence=row.sequence,
            schema_version=row.schema_version,
            reason=row.reason,
            mission=str(payload["mission"]),
            state=state,
            trajectory_id=row.trajectory_id,
            conversation_id=row.conversation_id,
            turn_id=row.turn_id,
            created_at=row.created_at,
        )

    @staticmethod
    def _serialize_acquisition(acquisition: Optional[ScopeAcquisitionProvenance]) -> str:
        if acquisition is None:
            return "{}"
        payload = asdict(acquisition)
        for count_name in ("returned_count", "duplicate_count", "new_count"):
            count = payload[count_name]
            if count is not None and int(count) < 0:
                raise ValueError(f"{count_name} não pode ser negativo")
        if payload["query"] is not None:
            payload["query"] = str(payload["query"])[:500]
        if payload["page_descriptor"] is not None:
            payload["page_descriptor"] = str(payload["page_descriptor"])[:240]
        return json.dumps(payload, ensure_ascii=False, sort_keys=True)

    @staticmethod
    def _scope_candidate_ids(db: Session, snapshot_id: str) -> tuple[int, ...]:
        return tuple(
            int(candidate_id)
            for (candidate_id,) in (
                db.query(InvestigationScopeMemberRow.candidate_id)
                .filter_by(snapshot_id=snapshot_id)
                .order_by(InvestigationScopeMemberRow.ordinal.asc())
                .all()
            )
        )

    @staticmethod
    def _scope_snapshot(
        db: Session,
        row: InvestigationScopeSnapshotRow,
    ) -> InvestigationScopeSnapshot:
        members = (
            db.query(
                InvestigationScopeMemberRow.candidate_id,
                InvestigationScopeMemberRow.canonical_candidate_key,
            )
            .filter_by(snapshot_id=row.id)
            .order_by(InvestigationScopeMemberRow.ordinal.asc())
            .all()
        )
        raw_acquisition = json.loads(row.acquisition_json or "{}")
        acquisition = (
            ScopeAcquisitionProvenance(**raw_acquisition) if raw_acquisition else None
        )
        return InvestigationScopeSnapshot(
            id=row.id,
            investigation_id=row.investigation_id,
            workspace_id=row.workspace_id,
            sequence=row.sequence,
            referential_revision=row.referential_revision,
            candidate_ids=tuple(int(candidate_id) for candidate_id, _ in members),
            canonical_candidate_keys=tuple(str(key) for _, key in members),
            population_count=row.population_count,
            reason=row.reason,
            trigger_ref=row.trigger_ref,
            acquisition=acquisition,
            previous_snapshot_id=row.previous_snapshot_id,
            created_at=row.created_at,
        )

    @staticmethod
    def _snapshot(db: Session, row: WorkspaceInvestigation) -> InvestigationSnapshot:
        candidate_ids = tuple(
            int(candidate_id)
            for (candidate_id,) in (
                db.query(InvestigationCandidateLink.candidate_id)
                .filter_by(investigation_id=row.id)
                .order_by(InvestigationCandidateLink.candidate_id.asc())
                .all()
            )
        )
        return InvestigationSnapshot(
            id=row.id,
            workspace_id=row.workspace_id,
            referential_revision=row.referential_revision,
            primary_capability=row.primary_capability,
            mission=row.mission,
            origin=row.origin,
            status=row.status,
            summary_line=row.summary_line,
            candidate_ids=candidate_ids,
            predecessor_investigation_id=row.predecessor_investigation_id,
            successor_investigation_id=row.successor_investigation_id,
            completion_reason=row.completion_reason,
            created_at=row.created_at,
            updated_at=row.updated_at,
            completed_at=row.completed_at,
        )
