"""Workspace-scoped Investigation application cases."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from typing import Any, Callable, Optional, Sequence
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.candidate_dossier import (
    focus_packet_candidate_id,
    focus_packet_evidence_refs,
    normalize_focus_packet,
)
from app.db.base import _utcnow
from app.domain.research_capability import is_price_research, normalize_research_capability
from app.workspace_core.execution import AuthorizationPolicy, ExecutionContext
from app.workspace_core.read_ports import (
    CandidateReadSnapshot,
    RuntimeTurnReadSnapshot,
    WorkspaceCoreReadPort,
    WorkspaceReadPort,
    WorkspaceReadSnapshot,
)

from .models import (
    CapabilityAdmission,
    CaptureInvestigationScopeRequest,
    CheckpointState,
    CreateInvestigationCheckpointRequest,
    InvestigationCheckpointView,
    InvestigationFinishRequest,
    InvestigationLifecycleStatus,
    InvestigationOrigin,
    InvestigationReassessmentReason,
    InvestigationScopeSnapshot,
    InvestigationSynthesisClaim,
    InvestigationSnapshot,
    InvestigationStartRequest,
    InvestigationTrajectoryIntent,
    InvestigationTrajectoryEvaluation,
    InvestigationTrajectoryMode,
    InvestigationTrajectoryPlan,
    InvestigationTrajectoryView,
    InvestigationWideCoveragePlan,
    InvestigationWideCoverageSummary,
    LinkInvestigationCandidatesRequest,
    LinkInvestigationTrajectoryRequest,
    PrepareInvestigationTrajectoryRequest,
    PrepareFocusedInvestigationRequest,
    PrepareWideInvestigationRequest,
    RecordWideCoverageRequest,
    ScopeAcquisitionProvenance,
    TrajectoryContinuationStatus,
    WideCoverageDisposition,
    WideCoverageProgressEntry,
)
from .checkpoint_safety import safe_checkpoint_mission, safe_checkpoint_state_payload
from .persistence import (
    InvestigationCandidateLink,
    InvestigationCheckpointRow,
    InvestigationScopeMemberRow,
    InvestigationScopeSnapshotRow,
    InvestigationTrajectoryRow,
    WorkspaceInvestigation,
)


def _is_derived_wide_open_question(value: str) -> bool:
    parts = str(value or "").split(":")
    return (
        len(parts) == 3
        and parts[0] == "candidate"
        and parts[1].isdigit()
        and parts[2] == "unresolved"
    )


def _is_derived_wide_limitation(value: str) -> bool:
    clean = str(value or "")
    return bool(
        re.fullmatch(
            r"Cobertura incompleta: \d+ de \d+ candidatos permanecem não resolvidos\.",
            clean,
        )
        or re.fullmatch(
            r"Contradições permanecem em \d+ candidato\(s\)\.",
            clean,
        )
    )


class InvestigationCases:
    def __init__(
        self,
        policy: AuthorizationPolicy,
        *,
        dossier_cases: Any = None,
        workspace_reads: Optional[WorkspaceReadPort] = None,
    ) -> None:
        self._policy = policy
        self._dossier_cases = dossier_cases
        self._workspace_reads = workspace_reads or WorkspaceCoreReadPort(policy)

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

    def _workspace(
        self, db: Session, context: ExecutionContext, workspace_id: str
    ) -> WorkspaceReadSnapshot:
        workspace = self._workspace_reads.workspace_snapshot(db, context, workspace_id)
        if workspace is None:
            raise ValueError(f"Workspace {workspace_id} não encontrado")
        return workspace

    @staticmethod
    def _active_revision(workspace: WorkspaceReadSnapshot) -> Optional[str]:
        return workspace.active_referential_revision

    def _require_current_revision(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        investigation: WorkspaceInvestigation,
    ) -> None:
        workspace = self._workspace(db, context, workspace_id)
        active_revision = self._active_revision(workspace)
        if (
            investigation.referential_revision is not None
            and active_revision is not None
            and investigation.referential_revision != active_revision
        ):
            raise ValueError(
                "Investigation está vinculada a uma Referential Revision histórica; "
                "abra uma Investigation sucessora"
            )

    @staticmethod
    def _clean_required(value: str, label: str) -> str:
        clean = " ".join(str(value or "").split())
        if not clean:
            raise ValueError(f"{label} é obrigatório")
        return clean

    def _candidate_rows(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        candidate_ids: tuple[int, ...],
    ) -> list[CandidateReadSnapshot]:
        return self._workspace_reads.candidate_snapshots(
            db, context, workspace_id, candidate_ids
        )

    @staticmethod
    def _add_missing_candidate_links(
        db: Session,
        investigation_id: str,
        candidates: list[CandidateReadSnapshot],
    ) -> None:
        if not candidates:
            return
        candidate_ids = {int(candidate.id) for candidate in candidates}
        linked_ids = {
            int(candidate_id)
            for (candidate_id,) in (
                db.query(InvestigationCandidateLink.candidate_id)
                .filter(
                    InvestigationCandidateLink.investigation_id == investigation_id,
                    InvestigationCandidateLink.candidate_id.in_(candidate_ids),
                )
                .all()
            )
        }
        db.add_all(
            [
                InvestigationCandidateLink(
                    investigation_id=investigation_id,
                    candidate_id=candidate_id,
                )
                for candidate_id in sorted(candidate_ids - linked_ids)
            ]
        )

    def _require_conversation(
        self, db: Session, context: ExecutionContext, workspace_id: str,
        conversation_id: Optional[str],
    ) -> None:
        if conversation_id is not None and self._workspace_reads.conversation_snapshot(
            db, context, workspace_id, conversation_id
        ) is None:
            raise ValueError("Conversa não pertence ao workspace solicitado")

    def _runtime_turns(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        conversation_id: Optional[str],
        turn_refs: tuple[tuple[str, Optional[str]], ...],
    ) -> dict[str, RuntimeTurnReadSnapshot]:
        self._require_conversation(db, context, workspace_id, conversation_id)

        turns: dict[str, RuntimeTurnReadSnapshot] = {}
        for label, turn_id in turn_refs:
            if turn_id is None:
                continue
            turn = self._workspace_reads.runtime_turn_snapshot(
                db, context, workspace_id, turn_id
            )
            if turn is None:
                raise ValueError(f"{label} não pertence ao workspace solicitado")
            if conversation_id is not None and turn.conversation_id != conversation_id:
                raise ValueError(f"{label} não pertence à conversa informada")
            turns[label] = turn
        return turns

    def start(
        self,
        db: Session,
        context: ExecutionContext,
        request: InvestigationStartRequest,
        *,
        commit: bool = True,
    ) -> InvestigationSnapshot:
        self._authorize(
            context,
            action="investigation.create",
            workspace_id=request.workspace_id,
        )
        workspace = self._workspace(db, context, request.workspace_id)
        mission = self._clean_required(request.mission, "mission")
        capability = normalize_research_capability(
            self._clean_required(request.primary_capability, "primary_capability")
        )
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

        candidates = self._candidate_rows(
            db,
            context,
            request.workspace_id,
            request.candidate_ids,
        )

        row = WorkspaceInvestigation(
            workspace_id=request.workspace_id,
            referential_revision=self._active_revision(workspace),
            primary_capability=capability,
            mission=mission,
            origin=request.origin.value,
            summary_line=summary_line,
            idempotency_key=idempotency_key,
            predecessor_investigation_id=request.predecessor_investigation_id,
        )
        try:
            # ``begin_nested`` flushes any pre-existing caller state before the
            # SAVEPOINT. Only this insert is then rolled back if a concurrent
            # idempotency winner commits first.
            with db.begin_nested():
                db.add(row)
                db.flush()
        except IntegrityError:
            if idempotency_key is None:
                raise
            existing = (
                db.query(WorkspaceInvestigation)
                .filter_by(
                    workspace_id=request.workspace_id,
                    idempotency_key=idempotency_key,
                )
                .first()
            )
            if existing is None:
                raise
            return self._snapshot(db, existing)
        if predecessor is not None:
            predecessor.successor_investigation_id = row.id
            if predecessor.referential_revision != row.referential_revision:
                predecessor.status = InvestigationLifecycleStatus.SUPERSEDED.value
                predecessor.completion_reason = "Referential Revision sucedida"
                predecessor.completed_at = _utcnow()
        self._add_missing_candidate_links(db, row.id, candidates)
        if commit:
            db.commit()
        else:
            db.flush()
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

    def find_active_for_focus(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        conversation_id: Optional[str],
        candidate_id: Optional[int],
    ) -> Optional[InvestigationSnapshot]:
        """Recover the latest open Investigation already used by this chat focus."""
        self._authorize(
            context,
            action="investigation.read",
            workspace_id=workspace_id,
        )
        if not conversation_id:
            return None
        query = (
            db.query(WorkspaceInvestigation)
            .join(
                InvestigationTrajectoryRow,
                InvestigationTrajectoryRow.investigation_id
                == WorkspaceInvestigation.id,
            )
            .filter(
                WorkspaceInvestigation.workspace_id == workspace_id,
                WorkspaceInvestigation.status == InvestigationLifecycleStatus.OPEN.value,
                InvestigationTrajectoryRow.workspace_id == workspace_id,
                InvestigationTrajectoryRow.conversation_id == conversation_id,
            )
        )
        if candidate_id is not None:
            query = query.filter(InvestigationTrajectoryRow.candidate_id == candidate_id)
        row = (
            query.order_by(
                InvestigationTrajectoryRow.last_activity_at.desc(),
                InvestigationTrajectoryRow.first_activity_at.desc(),
                WorkspaceInvestigation.created_at.desc(),
            )
            .first()
        )
        return self._snapshot(db, row) if row is not None else None

    def finish(
        self,
        db: Session,
        context: ExecutionContext,
        request: InvestigationFinishRequest,
        *,
        commit: bool = True,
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
        if commit:
            db.commit()
        else:
            db.flush()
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

        candidates = self._candidate_rows(
            db,
            context,
            request.workspace_id,
            request.candidate_ids,
        )
        self._add_missing_candidate_links(db, investigation.id, candidates)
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
        self._require_current_revision(db, context, request.workspace_id, investigation)

        candidates = self._candidate_rows(
            db,
            context,
            request.workspace_id,
            request.candidate_ids,
        )
        candidate_ids = tuple(int(candidate.id) for candidate in candidates)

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
                    candidate_id=int(candidate.id),
                    canonical_candidate_key=str(candidate.numero_controle_pncp),
                    ordinal=ordinal,
                )
                for ordinal, candidate in enumerate(candidates, start=1)
            ]
        )
        self._add_missing_candidate_links(db, investigation.id, candidates)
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

    def prepare_wide_coverage(
        self,
        db: Session,
        context: ExecutionContext,
        request: PrepareWideInvestigationRequest,
    ) -> InvestigationWideCoveragePlan:
        """Prepare deterministic cross-candidate work against one immutable scope.

        Existing candidates are reusable by default.  A successor scope contributes
        only its population delta to the next assessment unless the caller supplies an
        explicit, accepted reason for revisiting an older candidate.
        """
        self._authorize(
            context,
            action="investigation.wide_coverage.prepare",
            workspace_id=request.workspace_id,
            investigation_id=request.investigation_id,
        )
        investigation = (
            db.query(WorkspaceInvestigation)
            .filter_by(
                id=request.investigation_id,
                workspace_id=request.workspace_id,
            )
            .first()
        )
        if investigation is None:
            raise ValueError(f"Investigation {request.investigation_id} não encontrada")
        self._require_current_revision(db, context, request.workspace_id, investigation)

        scope_query = db.query(InvestigationScopeSnapshotRow).filter_by(
            investigation_id=investigation.id,
            workspace_id=request.workspace_id,
        )
        if request.scope_snapshot_id:
            scope_row = scope_query.filter_by(id=request.scope_snapshot_id).first()
        else:
            scope_row = scope_query.order_by(
                InvestigationScopeSnapshotRow.sequence.desc()
            ).first()
        if scope_row is None:
            raise ValueError("Investigation ampla exige um scope snapshot imutável")

        question = self._clean_required(request.question, "wide investigation question")
        scope = self._scope_snapshot(db, scope_row)
        previous_ids: tuple[int, ...] = ()
        if scope_row.previous_snapshot_id:
            previous_row = scope_query.filter_by(id=scope_row.previous_snapshot_id).first()
            if previous_row is not None:
                previous_ids = self._scope_candidate_ids(db, previous_row.id)

        previous_set = set(previous_ids)
        current_ids = scope.candidate_ids
        current_set = set(current_ids)
        new_candidate_ids = tuple(
            candidate_id
            for candidate_id in current_ids
            if candidate_id not in previous_set
        )

        evaluated_in_scope: set[int] = set()
        reconciliation_rows = (
            db.query(InvestigationCheckpointRow)
            .filter_by(
                investigation_id=investigation.id,
                workspace_id=request.workspace_id,
                reason="wide_coverage_reconciliation",
            )
            .order_by(InvestigationCheckpointRow.sequence.asc())
            .all()
        )
        for checkpoint_row in reconciliation_rows:
            checkpoint_state = self._checkpoint_view(checkpoint_row).state
            if checkpoint_state.current_scope_snapshot_id != scope.id:
                continue
            for progress_item in checkpoint_state.progress:
                entry = WideCoverageProgressEntry.parse(progress_item)
                if entry is None or not entry.evaluated:
                    continue
                if entry.candidate_id in current_set:
                    evaluated_in_scope.add(entry.candidate_id)

        pending_new_candidate_ids = tuple(
            candidate_id
            for candidate_id in new_candidate_ids
            if candidate_id not in evaluated_in_scope
        )

        revisit_reasons: dict[int, InvestigationReassessmentReason] = {}
        for raw_candidate_id, raw_reason in request.revisit_reasons.items():
            candidate_id = int(raw_candidate_id)
            if candidate_id not in current_set:
                raise ValueError("Candidato para reavaliação não pertence ao scope selecionado")
            if candidate_id not in previous_set and candidate_id not in evaluated_in_scope:
                raise ValueError("Candidato novo não precisa de motivo de reavaliação")
            try:
                reason = (
                    raw_reason
                    if isinstance(raw_reason, InvestigationReassessmentReason)
                    else InvestigationReassessmentReason(str(raw_reason))
                )
            except ValueError as exc:
                raise ValueError("Motivo de reavaliação não suportado") from exc
            revisit_reasons[candidate_id] = reason

        revisit_ids = tuple(
            candidate_id
            for candidate_id in current_ids
            if candidate_id in revisit_reasons
        )
        candidate_ids_to_evaluate = tuple(
            dict.fromkeys((*pending_new_candidate_ids, *revisit_ids))
        )
        evaluation_set = set(candidate_ids_to_evaluate)
        reusable_candidate_ids = tuple(
            candidate_id
            for candidate_id in current_ids
            if candidate_id not in evaluation_set
        )

        return InvestigationWideCoveragePlan(
            workspace_id=request.workspace_id,
            investigation_id=investigation.id,
            question=question,
            referential_revision=investigation.referential_revision,
            scope_snapshot=scope,
            previous_scope_snapshot_id=scope.previous_snapshot_id,
            new_candidate_ids=new_candidate_ids,
            reusable_candidate_ids=reusable_candidate_ids,
            candidate_ids_to_evaluate=candidate_ids_to_evaluate,
            revisit_reasons=revisit_reasons,
        )

    def record_wide_coverage(
        self,
        db: Session,
        context: ExecutionContext,
        request: RecordWideCoverageRequest,
    ) -> InvestigationWideCoverageSummary:
        """Persist coverage coordination without claiming capability-owned evidence."""
        self._authorize(
            context,
            action="investigation.wide_coverage.record",
            workspace_id=request.workspace_id,
            investigation_id=request.investigation_id,
        )
        investigation = (
            db.query(WorkspaceInvestigation)
            .filter_by(
                id=request.investigation_id,
                workspace_id=request.workspace_id,
            )
            .first()
        )
        if investigation is None:
            raise ValueError(f"Investigation {request.investigation_id} não encontrada")
        self._require_current_revision(db, context, request.workspace_id, investigation)
        scope_row = (
            db.query(InvestigationScopeSnapshotRow)
            .filter_by(
                id=request.scope_snapshot_id,
                investigation_id=investigation.id,
                workspace_id=request.workspace_id,
            )
            .first()
        )
        if scope_row is None:
            raise ValueError("Scope snapshot não pertence à Investigation solicitada")
        scope = self._scope_snapshot(db, scope_row)
        scope_ids = scope.candidate_ids
        scope_set = set(scope_ids)

        lineage_scope_ids: set[str] = set()
        lineage_row: Optional[InvestigationScopeSnapshotRow] = scope_row
        while lineage_row is not None and lineage_row.id not in lineage_scope_ids:
            lineage_scope_ids.add(lineage_row.id)
            if lineage_row.previous_snapshot_id is None:
                break
            lineage_row = (
                db.query(InvestigationScopeSnapshotRow)
                .filter_by(
                    id=lineage_row.previous_snapshot_id,
                    investigation_id=investigation.id,
                    workspace_id=request.workspace_id,
                )
                .first()
            )

        dispositions: dict[int, WideCoverageDisposition] = {}
        notes: dict[int, str] = {}
        prior_checkpoints = (
            db.query(InvestigationCheckpointRow)
            .filter_by(
                investigation_id=investigation.id,
                workspace_id=request.workspace_id,
                reason="wide_coverage_reconciliation",
            )
            .order_by(InvestigationCheckpointRow.sequence.desc())
            .all()
        )
        for checkpoint_row in prior_checkpoints:
            checkpoint_state = self._checkpoint_view(checkpoint_row).state
            if checkpoint_state.current_scope_snapshot_id not in lineage_scope_ids:
                continue
            for progress_item in checkpoint_state.progress:
                entry = WideCoverageProgressEntry.parse(progress_item)
                if entry is None or entry.evaluated or entry.disposition is None:
                    continue
                if (
                    entry.candidate_id not in scope_set
                    or entry.candidate_id in dispositions
                ):
                    continue
                dispositions[entry.candidate_id] = entry.disposition
                if entry.note:
                    notes[entry.candidate_id] = entry.note

        result_candidate_ids: set[int] = set()
        for result in request.results:
            candidate_id = int(result.candidate_id)
            if candidate_id not in scope_set:
                raise ValueError("Resultado de cobertura referencia candidato fora do scope")
            if candidate_id in result_candidate_ids:
                raise ValueError("Resultado de cobertura duplicado para o mesmo candidato")
            result_candidate_ids.add(candidate_id)
            disposition = (
                result.disposition
                if isinstance(result.disposition, WideCoverageDisposition)
                else WideCoverageDisposition(str(result.disposition))
            )
            dispositions[candidate_id] = disposition
            notes.pop(candidate_id, None)
            note = " ".join(str(result.note or "").split())[:500]
            if note:
                notes[candidate_id] = note

        resolved = tuple(
            candidate_id
            for candidate_id in scope_ids
            if dispositions.get(candidate_id) is WideCoverageDisposition.RESOLVED
        )
        excluded = tuple(
            candidate_id
            for candidate_id in scope_ids
            if dispositions.get(candidate_id) is WideCoverageDisposition.EXCLUDED
        )
        contradictory = tuple(
            candidate_id
            for candidate_id in scope_ids
            if dispositions.get(candidate_id) is WideCoverageDisposition.CONTRADICTORY
        )
        unresolved = tuple(
            candidate_id
            for candidate_id in scope_ids
            if dispositions.get(candidate_id, WideCoverageDisposition.UNRESOLVED)
            is WideCoverageDisposition.UNRESOLVED
        )

        progress: list[str] = []
        for candidate_id in scope_ids:
            if candidate_id in result_candidate_ids:
                progress.append(
                    WideCoverageProgressEntry(
                        candidate_id=candidate_id,
                        evaluated=True,
                    ).serialize()
                )
            disposition = dispositions.get(
                candidate_id, WideCoverageDisposition.UNRESOLVED
            )
            note = notes.get(candidate_id)
            progress.append(
                WideCoverageProgressEntry(
                    candidate_id=candidate_id,
                    disposition=disposition,
                    note=note,
                ).serialize()
            )
        decisions = tuple(
            f"deepening:{' '.join(str(unit).split())[:160]}:"
            f"{' '.join(str(reason).split())[:400]}"
            for unit, reason in request.deepening_reasons.items()
            if str(unit).strip() and str(reason).strip()
        )
        limitations: list[str] = []
        if unresolved:
            limitations.append(
                f"Cobertura incompleta: {len(unresolved)} de {scope.population_count} "
                "candidatos permanecem não resolvidos."
            )
        if contradictory:
            limitations.append(
                f"Contradições permanecem em {len(contradictory)} candidato(s)."
            )

        # Wide reconciliation is a coordination checkpoint.  If the same
        # immutable scope already has a synthesis boundary, retain its
        # capability-owned references and semantic continuation state rather
        # than letting a later coverage-only checkpoint shadow them.
        prior_scope_state = CheckpointState()
        checkpoint_rows = (
            db.query(InvestigationCheckpointRow)
            .filter_by(
                investigation_id=investigation.id,
                workspace_id=request.workspace_id,
            )
            .order_by(InvestigationCheckpointRow.sequence.desc())
            .all()
        )
        lineage_scope_ids: set[str] = set()
        lineage_scope = scope
        while lineage_scope is not None:
            if lineage_scope.id in lineage_scope_ids:
                break
            lineage_scope_ids.add(lineage_scope.id)
            predecessor_scope_id = lineage_scope.previous_snapshot_id
            if predecessor_scope_id is None:
                break
            lineage_scope = (
                db.query(InvestigationScopeSnapshotRow)
                .filter_by(
                    id=predecessor_scope_id,
                    investigation_id=investigation.id,
                    workspace_id=request.workspace_id,
                )
                .first()
            )
        for checkpoint_row in checkpoint_rows:
            candidate_state = self._checkpoint_view(checkpoint_row).state
            if candidate_state.current_scope_snapshot_id in lineage_scope_ids:
                prior_scope_state = candidate_state
                break

        merged_decisions = tuple(
            dict.fromkeys((*prior_scope_state.decisions, *decisions))
        )
        semantic_limitations = tuple(
            limitation
            for limitation in prior_scope_state.limitations
            if not _is_derived_wide_limitation(limitation)
        )
        merged_limitations = tuple(dict.fromkeys((*semantic_limitations, *limitations)))
        semantic_open_questions = tuple(
            question
            for question in prior_scope_state.open_questions
            if not _is_derived_wide_open_question(question)
        )
        merged_open_questions = tuple(
            dict.fromkeys(
                (
                    *semantic_open_questions,
                    *(
                        f"candidate:{candidate_id}:unresolved"
                        for candidate_id in unresolved
                    ),
                )
            )
        )

        checkpoint = self.checkpoint(
            db,
            context,
            CreateInvestigationCheckpointRequest(
                workspace_id=request.workspace_id,
                investigation_id=investigation.id,
                reason="wide_coverage_reconciliation",
                state=CheckpointState(
                    current_scope_snapshot_id=scope.id,
                    current_candidate_ids=scope_ids,
                    scope_changes=prior_scope_state.scope_changes,
                    progress=tuple(progress),
                    decisions=merged_decisions,
                    constraints=prior_scope_state.constraints,
                    attempted_paths=prior_scope_state.attempted_paths,
                    open_hypotheses=prior_scope_state.open_hypotheses,
                    open_questions=merged_open_questions,
                    important_source_refs=prior_scope_state.important_source_refs,
                    admitted_evidence_refs=prior_scope_state.admitted_evidence_refs,
                    admitted_finding_refs=prior_scope_state.admitted_finding_refs,
                    synthesis_claims=tuple(
                        claim
                        for claim in prior_scope_state.synthesis_claims
                        if str(claim.finding_ref or "").strip()
                    ),
                    limitations=merged_limitations,
                    next_steps=("Reconciliar a síntese do Maestro contra este snapshot.",),
                ),
            ),
        )
        return InvestigationWideCoverageSummary(
            workspace_id=request.workspace_id,
            investigation_id=investigation.id,
            scope_snapshot_id=scope.id,
            population_count=scope.population_count,
            resolved_candidate_ids=resolved,
            unresolved_candidate_ids=unresolved,
            excluded_candidate_ids=excluded,
            contradictory_candidate_ids=contradictory,
            incomplete=bool(unresolved),
            has_contradictions=bool(contradictory),
            checkpoint_id=checkpoint.id,
        )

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
        if (
            not is_price_research(investigation.primary_capability)
            and (
                request.state.admitted_evidence_refs
                or request.state.admitted_finding_refs
                or request.state.synthesis_claims
            )
        ):
            raise ValueError(
                "capability conversational_only não pode registrar evidência ou síntese canônica"
            )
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
        checkpoint_candidates = self._candidate_rows(
            db,
            context,
            request.workspace_id,
            request.state.current_candidate_ids,
        )
        self._add_missing_candidate_links(
            db,
            investigation.id,
            checkpoint_candidates,
        )
        if request.trajectory_id is not None:
            trajectory = (
                db.query(InvestigationTrajectoryRow)
                .filter_by(
                    id=request.trajectory_id,
                    investigation_id=investigation.id,
                    workspace_id=request.workspace_id,
                )
                .first()
            )
            if trajectory is None:
                raise ValueError("Trajectory não pertence à Investigation solicitada")
            if (
                request.conversation_id is not None
                and trajectory.conversation_id is not None
                and trajectory.conversation_id != request.conversation_id
            ):
                raise ValueError("Trajectory não pertence à conversa informada")
            trajectory_turn_ids = {
                turn_id
                for turn_id in (trajectory.root_turn_id, trajectory.child_turn_id)
                if turn_id is not None
            }
            if (
                request.turn_id is not None
                and trajectory_turn_ids
                and request.turn_id not in trajectory_turn_ids
            ):
                raise ValueError("Turn não pertence à Trajectory informada")
        self._runtime_turns(
            db,
            context,
            request.workspace_id,
            request.conversation_id,
            (("Turn", request.turn_id),),
        )

        admitted_refs = set(request.state.admitted_evidence_refs)
        admitted_finding_refs = set(request.state.admitted_finding_refs)
        for claim in request.state.synthesis_claims:
            if not str(claim.text or "").strip():
                raise ValueError("synthesis claim text não pode ser vazio")
            claim_refs = tuple(
                dict.fromkeys(str(ref).strip() for ref in claim.evidence_refs if str(ref).strip())
            )
            if not claim_refs:
                raise ValueError("synthesis claim exige evidência admitida")
            if not str(claim.finding_ref or "").strip():
                raise ValueError(
                    "synthesis claim exige referência a Finding canônico admitido"
                )
            missing_refs = [ref for ref in claim_refs if ref not in admitted_refs]
            if missing_refs:
                raise ValueError(
                    "synthesis claim referencia evidência não admitida: "
                    + ", ".join(missing_refs)
                )
            if claim.finding_ref not in admitted_finding_refs:
                raise ValueError(
                    "synthesis claim referencia Finding não admitido: " + claim.finding_ref
                )

        latest = (
            db.query(InvestigationCheckpointRow)
            .filter_by(investigation_id=investigation.id)
            .order_by(InvestigationCheckpointRow.sequence.desc())
            .first()
        )
        reason = self._clean_required(request.reason, "checkpoint reason")[:80]
        payload_json = json.dumps(
            {
                "mission": safe_checkpoint_mission(investigation.mission),
                "state": safe_checkpoint_state_payload(request.state),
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

    def prepare_focused_trajectory(
        self,
        db: Session,
        context: ExecutionContext,
        request: PrepareFocusedInvestigationRequest,
        *,
        can_resume_provider_trajectory: Optional[Callable[[str], bool]] = None,
        refresh_successor_checkpoint: bool = False,
    ) -> Optional[InvestigationTrajectoryPlan]:
        """Resolve focused Investigation lifecycle and return one runtime-ready plan."""
        question = self._clean_required(request.question, "investigation question")
        investigation = None
        if request.investigation_id:
            investigation = self.get(
                db,
                context,
                request.workspace_id,
                request.investigation_id,
            )
            if investigation is None:
                raise ValueError("Investigation solicitada não foi encontrada no workspace")
        else:
            investigation = self.find_active_for_focus(
                db,
                context,
                request.workspace_id,
                conversation_id=request.conversation_id,
                candidate_id=request.candidate_id,
            )

        if investigation is None and not request.create_if_missing:
            return None
        if investigation is None:
            investigation = self.start(
                db,
                context,
                InvestigationStartRequest(
                    workspace_id=request.workspace_id,
                    mission=question,
                    origin=(
                        InvestigationOrigin.CANDIDATE_ACTION
                        if request.candidate_id is not None
                        else InvestigationOrigin.USER_CHAT
                    ),
                    primary_capability=request.primary_capability,
                    summary_line=question[:240],
                    candidate_ids=(request.candidate_id,)
                    if request.candidate_id is not None
                    else (),
                    idempotency_key=request.idempotency_key,
                ),
            )

        focus_packet = normalize_focus_packet(request.focus_packet)
        prepare_request = PrepareInvestigationTrajectoryRequest(
            workspace_id=request.workspace_id,
            investigation_id=investigation.id,
            question=question,
            candidate_id=request.candidate_id,
            intent=request.intent,
            purpose=request.purpose,
            new_trajectory_reason=request.new_trajectory_reason,
            focus_packet=focus_packet,
        )
        try:
            return self.prepare_trajectory(
                db,
                context,
                prepare_request,
                can_resume_provider_trajectory=can_resume_provider_trajectory,
                refresh_successor_checkpoint=refresh_successor_checkpoint,
            )
        except ValueError as exc:
            if "Referential Revision histórica" not in str(exc):
                raise

        stale = self.get(
            db,
            context,
            request.workspace_id,
            investigation.id,
        )
        if stale is None:
            raise ValueError("Investigation histórica não foi encontrada no workspace")
        successor = None
        if stale.successor_investigation_id:
            successor = self.get(
                db,
                context,
                request.workspace_id,
                stale.successor_investigation_id,
            )
        if successor is None:
            successor = self.start(
                db,
                context,
                InvestigationStartRequest(
                    workspace_id=request.workspace_id,
                    mission=stale.mission,
                    origin=stale.origin,
                    primary_capability=stale.primary_capability,
                    summary_line=stale.summary_line,
                    candidate_ids=tuple(
                        dict.fromkeys(
                            (*stale.candidate_ids,)
                            + (
                                (request.candidate_id,)
                                if request.candidate_id is not None
                                else ()
                            )
                        )
                    ),
                    idempotency_key=f"referential-successor:{stale.id}",
                    predecessor_investigation_id=stale.id,
                ),
            )
        return self.prepare_trajectory(
            db,
            context,
            PrepareInvestigationTrajectoryRequest(
                **{
                    **prepare_request.__dict__,
                    "investigation_id": successor.id,
                }
            ),
            can_resume_provider_trajectory=can_resume_provider_trajectory,
            refresh_successor_checkpoint=refresh_successor_checkpoint,
        )

    def prepare_trajectory(
        self,
        db: Session,
        context: ExecutionContext,
        request: PrepareInvestigationTrajectoryRequest,
        *,
        can_resume_provider_trajectory: Optional[Callable[[str], bool]] = None,
        refresh_successor_checkpoint: bool = False,
    ) -> InvestigationTrajectoryPlan:
        """Prepare bounded focused context and explicit trajectory continuity.

        The Maestro owns the choice between a bounded read and child work. This
        case owns the application continuity rules once that intent is known:
        canonical Focus Packet assembly, referential validation, resumability,
        checkpoint fallback and duplicate-trajectory rationale.
        """
        self._authorize(
            context,
            action="investigation.trajectory.prepare",
            workspace_id=request.workspace_id,
            investigation_id=request.investigation_id,
        )
        investigation = (
            db.query(WorkspaceInvestigation)
            .filter_by(
                id=request.investigation_id,
                workspace_id=request.workspace_id,
            )
            .first()
        )
        if investigation is None:
            raise ValueError(f"Investigation {request.investigation_id} não encontrada")
        self._require_current_revision(db, context, request.workspace_id, investigation)

        question = self._clean_required(request.question, "trajectory question")
        purpose = self._clean_required(request.purpose, "trajectory purpose")[:120]
        focus_packet: dict[str, Any] = {}
        if request.candidate_id is not None:
            candidates = self._candidate_rows(
                db,
                context,
                request.workspace_id,
                (request.candidate_id,),
            )
            self._add_missing_candidate_links(db, investigation.id, candidates)
            if request.focus_packet is not None:
                focus_packet = normalize_focus_packet(request.focus_packet) or {}
                packet_candidate_id = focus_packet_candidate_id(focus_packet)
                if (
                    packet_candidate_id is not None
                    and packet_candidate_id != int(request.candidate_id)
                ):
                    raise ValueError("Focus Packet não pertence ao candidato solicitado")
                packet_revision = focus_packet.get("active_referential_revision")
                if (
                    packet_revision is not None
                    and investigation.referential_revision is not None
                    and str(packet_revision) != str(investigation.referential_revision)
                ):
                    raise ValueError("Focus Packet pertence a outra revisão referencial")
            else:
                if self._dossier_cases is None:
                    from app.candidate_dossier import CandidateDossierCases

                    self._dossier_cases = CandidateDossierCases(policy=self._policy)
                focus_packet = self._dossier_cases.focus_packet(
                    db,
                    context,
                    request.workspace_id,
                    request.candidate_id,
                ).to_dict()

        if is_price_research(investigation.primary_capability):
            capability_admission = CapabilityAdmission.PRICE_RESEARCH
        else:
            # Benchmarking does not own a canonical Finding ledger before #100.
            capability_admission = CapabilityAdmission.CONVERSATIONAL_ONLY

        if request.intent is InvestigationTrajectoryIntent.DIRECT_READ:
            return InvestigationTrajectoryPlan(
                workspace_id=request.workspace_id,
                investigation_id=investigation.id,
                question=question,
                candidate_id=request.candidate_id,
                purpose=purpose,
                mode=InvestigationTrajectoryMode.DIRECT_READ,
                referential_revision=investigation.referential_revision,
                focus_packet=focus_packet,
                checkpoint=None,
                capability_admission=capability_admission,
            )

        if request.intent is InvestigationTrajectoryIntent.INDEPENDENT_REVIEW:
            reason = " ".join(str(request.new_trajectory_reason or "").split())
            if not reason:
                raise ValueError(
                    "Uma segunda trajetória independente exige motivo explícito."
                )
            return InvestigationTrajectoryPlan(
                workspace_id=request.workspace_id,
                investigation_id=investigation.id,
                question=question,
                candidate_id=request.candidate_id,
                purpose=purpose,
                mode=InvestigationTrajectoryMode.INDEPENDENT_REVIEW,
                referential_revision=investigation.referential_revision,
                focus_packet=focus_packet,
                checkpoint=None,
                replacement_reason=reason[:240],
                capability_admission=capability_admission,
            )

        trajectory_query = db.query(InvestigationTrajectoryRow).filter_by(
            investigation_id=investigation.id,
            workspace_id=request.workspace_id,
            candidate_id=request.candidate_id,
            purpose=purpose,
        )
        latest = trajectory_query.order_by(
            InvestigationTrajectoryRow.last_activity_at.desc(),
            InvestigationTrajectoryRow.first_activity_at.desc(),
        ).first()
        if latest is None:
            return InvestigationTrajectoryPlan(
                workspace_id=request.workspace_id,
                investigation_id=investigation.id,
                question=question,
                candidate_id=request.candidate_id,
                purpose=purpose,
                mode=InvestigationTrajectoryMode.START,
                referential_revision=investigation.referential_revision,
                focus_packet=focus_packet,
                checkpoint=None,
                capability_admission=capability_admission,
            )

        provider_ref = str(latest.provider_trajectory_ref or "").strip() or None
        resume_probe = can_resume_provider_trajectory or (lambda _provider_ref: False)
        if (
            latest.continuation_status == TrajectoryContinuationStatus.RESUMABLE.value
            and provider_ref is not None
            and bool(resume_probe(provider_ref))
        ):
            return InvestigationTrajectoryPlan(
                workspace_id=request.workspace_id,
                investigation_id=investigation.id,
                question=question,
                candidate_id=request.candidate_id,
                purpose=purpose,
                mode=InvestigationTrajectoryMode.RESUME,
                referential_revision=investigation.referential_revision,
                focus_packet=focus_packet,
                checkpoint=None,
                trajectory_id=latest.id,
                provider_trajectory_ref=provider_ref,
                capability_admission=capability_admission,
            )

        checkpoint_row = (
            db.query(InvestigationCheckpointRow)
            .filter_by(
                investigation_id=investigation.id,
                workspace_id=request.workspace_id,
                trajectory_id=latest.id,
            )
            .order_by(InvestigationCheckpointRow.sequence.desc())
            .first()
        )
        if checkpoint_row is None or refresh_successor_checkpoint:
            source_refs, admitted_refs = focus_packet_evidence_refs(focus_packet)
            if capability_admission is CapabilityAdmission.CONVERSATIONAL_ONLY:
                admitted_refs = ()
            previous_state = (
                self._checkpoint_view(checkpoint_row).state
                if checkpoint_row is not None
                else CheckpointState()
            )
            generated = self.checkpoint(
                db,
                context,
                CreateInvestigationCheckpointRequest(
                    workspace_id=request.workspace_id,
                    investigation_id=investigation.id,
                    reason="trajectory_replacement",
                    trajectory_id=latest.id,
                    conversation_id=latest.conversation_id,
                    turn_id=latest.child_turn_id or latest.root_turn_id,
                    state=CheckpointState(
                        current_scope_snapshot_id=previous_state.current_scope_snapshot_id,
                        current_candidate_ids=(
                            (request.candidate_id,)
                            if request.candidate_id is not None
                            else previous_state.current_candidate_ids
                        ),
                        scope_changes=previous_state.scope_changes,
                        progress=previous_state.progress,
                        decisions=previous_state.decisions,
                        constraints=previous_state.constraints,
                        attempted_paths=previous_state.attempted_paths,
                        open_hypotheses=previous_state.open_hypotheses,
                        open_questions=previous_state.open_questions,
                        important_source_refs=tuple(
                            dict.fromkeys(
                                (*previous_state.important_source_refs, *source_refs)
                            )
                        ),
                        admitted_evidence_refs=tuple(
                            dict.fromkeys(
                                (*previous_state.admitted_evidence_refs, *admitted_refs)
                            )
                        )
                        if capability_admission is CapabilityAdmission.PRICE_RESEARCH
                        else (),
                        admitted_finding_refs=(
                            previous_state.admitted_finding_refs
                            if capability_admission is CapabilityAdmission.PRICE_RESEARCH
                            else ()
                        ),
                        synthesis_claims=(
                            tuple(
                                claim
                                for claim in previous_state.synthesis_claims
                                if str(claim.finding_ref or "").strip()
                            )
                            if capability_admission is CapabilityAdmission.PRICE_RESEARCH
                            else ()
                        ),
                        next_steps=previous_state.next_steps or (question,),
                        limitations=tuple(
                            dict.fromkeys(
                                (
                                    *previous_state.limitations,
                                    "A trajetória anterior não pôde ser retomada diretamente.",
                                )
                            )
                        ),
                    ),
                ),
            )
            checkpoint = generated
        else:
            checkpoint = self._checkpoint_view(checkpoint_row)

        return InvestigationTrajectoryPlan(
            workspace_id=request.workspace_id,
            investigation_id=investigation.id,
            question=question,
            candidate_id=request.candidate_id,
            purpose=purpose,
            mode=InvestigationTrajectoryMode.SUCCESSOR,
            referential_revision=investigation.referential_revision,
            focus_packet=focus_packet,
            checkpoint=checkpoint,
            predecessor_trajectory_id=latest.id,
            replacement_reason="provider continuation unavailable",
            continuity_limitation=(
                "A retomada direta da trajetória anterior não foi comprovada pelo adapter; "
                "a continuação deve usar um sucessor ligado ao checkpoint semântico."
            ),
            capability_admission=capability_admission,
        )

    def register_runtime_children(
        self,
        db: Session,
        context: ExecutionContext,
        plan: InvestigationTrajectoryPlan,
        *,
        conversation_id: Optional[str] = None,
        native_trajectory_ids: Optional[Sequence[str]] = None,
        root_turn_id: Optional[str] = None,
        can_resume_provider_trajectory: Optional[Callable[[str], bool]] = None,
    ) -> list[InvestigationTrajectoryView]:
        """Register children observed in the authorized native AGY run.

        The runtime supplies only child identities observed for this plan's run,
        not an entire historical conversation. Provider ids stay private.
        The root_turn_id form is transitional until the old stream is removed.
        """
        if plan.workspace_id != context.workspace_id:
            raise ValueError("Trajectory plan não pertence ao ExecutionContext")
        self._authorize(
            context,
            action="investigation.trajectory.register_runtime_children",
            workspace_id=plan.workspace_id,
            investigation_id=plan.investigation_id,
        )
        native = native_trajectory_ids is not None
        if native:
            if root_turn_id is not None or not conversation_id:
                raise ValueError("Conversa obrigatória para registrar trajetórias nativas")
            self._require_conversation(db, context, plan.workspace_id, conversation_id)
            provider_ids = tuple(dict.fromkeys(native_trajectory_ids))
            children = [
                (
                    str(uuid5(NAMESPACE_URL, json.dumps(
                        [plan.workspace_id, conversation_id, provider_id],
                        ensure_ascii=False,
                    ))),
                    provider_id,
                    None,
                    conversation_id,
                )
                for provider_id in provider_ids if provider_id
            ]
        else:
            # Keep the existing caller working until the composed AG-UI cutover.
            if not root_turn_id:
                raise ValueError("Root turn da Investigation não foi informado")
            root = self._workspace_reads.runtime_turn_snapshot(
                db, context, plan.workspace_id, root_turn_id
            )
            if root is None or root.parent_turn_id is not None:
                raise ValueError("Root turn da Investigation não foi encontrado")
            children = [
                (str(child.trajectory_id or "").strip(),
                 str(child.sdk_trajectory_id or "").strip() or None,
                 child.id, child.conversation_id)
                for child in self._workspace_reads.child_runtime_turns(
                    db, context, plan.workspace_id, root_turn_id
                )
            ]

        resume_probe = can_resume_provider_trajectory or (lambda _provider_ref: False)
        linked: list[InvestigationTrajectoryView] = []
        for index, (public_id, provider_ref, child_turn_id, child_conversation_id) in enumerate(children):
            if not public_id:
                continue
            provider_resumable = False
            if provider_ref is not None:
                try:
                    provider_resumable = bool(resume_probe(provider_ref))
                except Exception:
                    provider_resumable = False
            if plan.mode is InvestigationTrajectoryMode.RESUME:
                if index > 0:
                    raise ValueError(
                        "Retomada direta não pode materializar múltiplos filhos no mesmo turno"
                    )
                row = (
                    db.query(InvestigationTrajectoryRow)
                    .filter_by(
                        id=plan.trajectory_id,
                        investigation_id=plan.investigation_id,
                        workspace_id=plan.workspace_id,
                    )
                    .with_for_update()
                    .first()
                )
                if row is None:
                    raise ValueError("Trajectory retomada não pertence à Investigation")
                if (
                    plan.provider_trajectory_ref is not None
                    and provider_ref is not None
                    and provider_ref != plan.provider_trajectory_ref
                ):
                    raise ValueError(
                        "Adapter retomou uma identidade de trajetória diferente da preparada"
                    )
                row.conversation_id = child_conversation_id or row.conversation_id
                row.root_turn_id = root_turn_id
                row.child_turn_id = child_turn_id
                row.last_activity_at = _utcnow()
                row.continuation_status = (
                    TrajectoryContinuationStatus.RESUMABLE.value
                    if provider_resumable
                    else TrajectoryContinuationStatus.CHECKPOINT_ONLY.value
                )
                db.commit()
                db.refresh(row)
                trajectory = self._trajectory_view(row)
            else:
                predecessor_id = (
                    plan.predecessor_trajectory_id
                    if index == 0 and plan.mode is InvestigationTrajectoryMode.SUCCESSOR
                    else None
                )
                replacement_reason = (
                    plan.replacement_reason
                    if predecessor_id is not None
                    or plan.mode is InvestigationTrajectoryMode.INDEPENDENT_REVIEW
                    else None
                )
                trajectory = self.link_trajectory(
                    db,
                    context,
                    LinkInvestigationTrajectoryRequest(
                        workspace_id=plan.workspace_id,
                        investigation_id=plan.investigation_id,
                        trajectory_id=public_id,
                        purpose=plan.purpose,
                        candidate_id=plan.candidate_id,
                        conversation_id=child_conversation_id,
                        root_turn_id=root_turn_id,
                        child_turn_id=child_turn_id,
                        provider_trajectory_ref=provider_ref,
                        predecessor_trajectory_id=predecessor_id,
                        replacement_reason=replacement_reason,
                        continuation_status=(
                            TrajectoryContinuationStatus.RESUMABLE
                            if provider_resumable
                            else TrajectoryContinuationStatus.CHECKPOINT_ONLY
                        ),
                    ),
                )
            linked.append(trajectory)

            checkpoint_exists = (
                db.query(InvestigationCheckpointRow.id)
                .filter_by(
                    investigation_id=plan.investigation_id,
                    workspace_id=plan.workspace_id,
                    trajectory_id=trajectory.id,
                    turn_id=child_turn_id,
                    reason="trajectory_boundary",
                )
                .first()
            )
            if checkpoint_exists is not None:
                continue

            focus_packet = dict(plan.focus_packet)
            if plan.candidate_id is not None:
                try:
                    if self._dossier_cases is None:
                        from app.candidate_dossier import CandidateDossierCases

                        self._dossier_cases = CandidateDossierCases(policy=self._policy)
                    focus_packet = self._dossier_cases.focus_packet(
                        db,
                        context,
                        plan.workspace_id,
                        plan.candidate_id,
                    ).to_dict()
                except Exception:
                    # The pre-turn Focus Packet remains a canonical bounded
                    # snapshot if a post-turn refresh is temporarily unavailable.
                    focus_packet = dict(plan.focus_packet)

            source_refs, admitted_refs = focus_packet_evidence_refs(focus_packet)
            if plan.capability_admission is CapabilityAdmission.CONVERSATIONAL_ONLY:
                admitted_refs = ()
            previous_checkpoint = (
                db.query(InvestigationCheckpointRow)
                .filter_by(
                    investigation_id=plan.investigation_id,
                    workspace_id=plan.workspace_id,
                )
                .order_by(InvestigationCheckpointRow.sequence.desc())
                .first()
            )
            previous_state = (
                self._checkpoint_view(previous_checkpoint).state
                if previous_checkpoint is not None
                else CheckpointState()
            )
            limitations = tuple(
                item
                for item in (plan.continuity_limitation,)
                if isinstance(item, str) and item.strip()
            )
            self.checkpoint(
                db,
                context,
                CreateInvestigationCheckpointRequest(
                    workspace_id=plan.workspace_id,
                    investigation_id=plan.investigation_id,
                    trajectory_id=trajectory.id,
                    conversation_id=child_conversation_id,
                    turn_id=child_turn_id,
                    reason="trajectory_boundary",
                    state=CheckpointState(
                        current_scope_snapshot_id=previous_state.current_scope_snapshot_id,
                        current_candidate_ids=(
                            previous_state.current_candidate_ids
                            or (
                                (plan.candidate_id,)
                                if plan.candidate_id is not None
                                else ()
                            )
                        ),
                        scope_changes=previous_state.scope_changes,
                        progress=tuple(dict.fromkeys((
                            *previous_state.progress,
                            "Trajetória focada registrada no limite do turno.",
                        ))),
                        decisions=previous_state.decisions,
                        constraints=previous_state.constraints,
                        attempted_paths=previous_state.attempted_paths,
                        open_hypotheses=previous_state.open_hypotheses,
                        open_questions=previous_state.open_questions,
                        next_steps=previous_state.next_steps,
                        important_source_refs=tuple(
                            dict.fromkeys(
                                (*previous_state.important_source_refs, *source_refs)
                            )
                        ),
                        admitted_evidence_refs=(
                            tuple(
                                dict.fromkeys(
                                    (*previous_state.admitted_evidence_refs, *admitted_refs)
                                )
                            )
                            if plan.capability_admission is CapabilityAdmission.PRICE_RESEARCH
                            else ()
                        ),
                        admitted_finding_refs=(
                            previous_state.admitted_finding_refs
                            if plan.capability_admission is CapabilityAdmission.PRICE_RESEARCH
                            else ()
                        ),
                        synthesis_claims=(
                            tuple(
                                claim
                                for claim in previous_state.synthesis_claims
                                if str(claim.finding_ref or "").strip()
                            )
                            if plan.capability_admission is CapabilityAdmission.PRICE_RESEARCH
                            else ()
                        ),
                        limitations=tuple(
                            dict.fromkeys((*previous_state.limitations, *limitations))
                        ),
                    ),
                ),
            )
        return linked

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
        self._require_current_revision(db, context, request.workspace_id, investigation)

        existing = db.query(InvestigationTrajectoryRow).filter_by(id=trajectory_id).first()
        if existing is not None:
            if (
                existing.workspace_id != request.workspace_id
                or existing.investigation_id != request.investigation_id
            ):
                raise ValueError("trajectory_id já pertence a outra Investigation")
            if (
                request.conversation_id is not None
                and existing.conversation_id != request.conversation_id
            ):
                raise ValueError("Trajectory não pertence à conversa informada")
            if (
                request.provider_trajectory_ref is not None
                and existing.provider_trajectory_ref != request.provider_trajectory_ref
            ):
                raise ValueError("Identidade da trajetória não corresponde ao registro existente")
            return self._trajectory_view(existing)

        if request.candidate_id is not None:
            candidates = self._candidate_rows(
                db,
                context,
                request.workspace_id,
                (request.candidate_id,),
            )
            self._add_missing_candidate_links(db, investigation.id, candidates)

        runtime_turns = self._runtime_turns(
            db,
            context,
            request.workspace_id,
            request.conversation_id,
            (
                ("root turn", request.root_turn_id),
                ("child turn", request.child_turn_id),
            ),
        )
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
        evaluation = request.evaluation
        evaluation_json = "{}"
        if evaluation is not None:
            strategy_id = self._clean_required(evaluation.strategy_id, "strategy_id")[:120]
            strategy_origin = " ".join(str(evaluation.strategy_origin or "").split()) or None
            strategy_notice = " ".join(str(evaluation.strategy_notice or "").split()) or None
            if strategy_origin and not strategy_notice:
                raise ValueError("strategy_origin exige strategy_notice/licença preservada")
            if evaluation.strategy_is_adapted and strategy_origin:
                origin_name = strategy_origin.rsplit("/", 1)[-1].lower().replace("-", "_")
                if strategy_id.lower().replace("-", "_") == origin_name:
                    raise ValueError("Estratégia materialmente adaptada exige strategy_id distinto da origem")
            if evaluation.steering_count < 0:
                raise ValueError("steering_count não pode ser negativo")
            if evaluation.proposed_claim_count < 0 or evaluation.admitted_evidence_count < 0:
                raise ValueError("contagens de claims/evidências não podem ser negativas")
            if evaluation.admitted_evidence_count > evaluation.proposed_claim_count:
                raise ValueError("admitted_evidence_count não pode exceder proposed_claim_count")
            if evaluation.target_scope_count is not None and evaluation.target_scope_count < 0:
                raise ValueError("target_scope_count não pode ser negativo")
            evaluation_json = json.dumps(
                {
                    "major_transitions": list(evaluation.major_transitions),
                    "steering_delivery_modes": list(evaluation.steering_delivery_modes),
                    "provider_usage": dict(evaluation.provider_usage),
                },
                ensure_ascii=False,
                sort_keys=True,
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
            strategy_id=(strategy_id if evaluation is not None else None),
            strategy_version=(str(evaluation.strategy_version).strip()[:80] or None if evaluation is not None and evaluation.strategy_version is not None else None),
            strategy_origin=(strategy_origin if evaluation is not None else None),
            strategy_notice=(strategy_notice if evaluation is not None else None),
            strategy_is_adapted=(evaluation.strategy_is_adapted if evaluation is not None else False),
            harness_id=(str(evaluation.harness_id).strip()[:120] or None if evaluation is not None and evaluation.harness_id is not None else None),
            harness_version=(str(evaluation.harness_version).strip()[:80] or None if evaluation is not None and evaluation.harness_version is not None else None),
            model_id=(str(evaluation.model_id).strip()[:200] or None if evaluation is not None and evaluation.model_id is not None else None),
            target_scope_count=(evaluation.target_scope_count if evaluation is not None else None),
            steering_count=(evaluation.steering_count if evaluation is not None else 0),
            outcome=(str(evaluation.outcome).strip()[:40] or None if evaluation is not None and evaluation.outcome is not None else None),
            latency_ms=(evaluation.latency_ms if evaluation is not None else None),
            provider_cost=(evaluation.provider_cost if evaluation is not None else None),
            proposed_claim_count=(evaluation.proposed_claim_count if evaluation is not None else 0),
            admitted_evidence_count=(evaluation.admitted_evidence_count if evaluation is not None else 0),
            evaluation_json=evaluation_json,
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
        raw_evaluation = json.loads(row.evaluation_json or "{}")
        evaluation = None
        if row.strategy_id:
            evaluation = InvestigationTrajectoryEvaluation(
                strategy_id=row.strategy_id,
                strategy_version=row.strategy_version,
                strategy_origin=row.strategy_origin,
                strategy_notice=row.strategy_notice,
                strategy_is_adapted=bool(row.strategy_is_adapted),
                harness_id=row.harness_id,
                harness_version=row.harness_version,
                model_id=row.model_id,
                target_scope_count=row.target_scope_count,
                major_transitions=tuple(raw_evaluation.get("major_transitions") or ()),
                steering_count=int(row.steering_count or 0),
                steering_delivery_modes=tuple(raw_evaluation.get("steering_delivery_modes") or ()),
                outcome=row.outcome,
                latency_ms=row.latency_ms,
                provider_usage=dict(raw_evaluation.get("provider_usage") or {}),
                provider_cost=row.provider_cost,
                proposed_claim_count=int(row.proposed_claim_count or 0),
                admitted_evidence_count=int(row.admitted_evidence_count or 0),
            )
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
            continuation_status=TrajectoryContinuationStatus(row.continuation_status),
            evaluation=evaluation,
            first_activity_at=row.first_activity_at,
            last_activity_at=row.last_activity_at,
        )

    @staticmethod
    def _checkpoint_view(row: InvestigationCheckpointRow) -> InvestigationCheckpointView:
        payload = json.loads(row.payload_json)
        state_payload = safe_checkpoint_state_payload(payload.get("state"))
        tuple_fields = (
            "current_candidate_ids",
            "scope_changes",
            "progress",
            "decisions",
            "constraints",
            "attempted_paths",
            "open_hypotheses",
            "open_questions",
            "important_source_refs",
            "admitted_evidence_refs",
            "admitted_finding_refs",
            "next_steps",
            "limitations",
        )
        for field_name in tuple_fields:
            state_payload[field_name] = tuple(state_payload.get(field_name) or ())
        state_payload["synthesis_claims"] = tuple(
            InvestigationSynthesisClaim(
                text=str(item.get("text") or ""),
                evidence_refs=tuple(item.get("evidence_refs") or ()),
                candidate_id=item.get("candidate_id"),
                finding_ref=(str(item.get("finding_ref") or "").strip() or None),
            )
            for item in (state_payload.get("synthesis_claims") or ())
            if isinstance(item, dict)
        )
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
            origin=InvestigationOrigin(row.origin),
            status=InvestigationLifecycleStatus(row.status),
            summary_line=row.summary_line,
            candidate_ids=candidate_ids,
            predecessor_investigation_id=row.predecessor_investigation_id,
            successor_investigation_id=row.successor_investigation_id,
            completion_reason=row.completion_reason,
            created_at=row.created_at,
            updated_at=row.updated_at,
            completed_at=row.completed_at,
        )
