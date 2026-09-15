"""Read-only, provider-neutral projections for Investigation UX.

This module deliberately composes canonical application state instead of
persisting another research representation. Provider trajectory references,
SDK storage paths and raw tool payloads never enter these projections.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.db.workspace_models import WorkspaceCandidate, WorkspaceTurn
from app.services.turn_activity import TurnActivityService, serialize_activity, serialize_turn
from app.workspace_core.execution import AuthorizationPolicy, ExecutionContext

from .cases import InvestigationCases
from .models import (
    InvestigationCheckpointView,
    InvestigationScopeSnapshot,
    WideCoverageProgressEntry,
)


_BENCHMARKING_NOTICE = (
    "Nenhum Benchmarking Finding canônico foi admitido; a síntese permanece conversacional."
)


class InvestigationProjectionService:
    """Build safe read models for trajectory inspection and Research Artifact UX."""

    def __init__(self, policy: AuthorizationPolicy, *, price_research: Any = None) -> None:
        self._cases = InvestigationCases(policy)
        self._price_research = price_research

    @staticmethod
    def _scope_payload(scope: Optional[InvestigationScopeSnapshot]) -> Optional[dict[str, Any]]:
        if scope is None:
            return None
        payload = asdict(scope)
        payload["candidate_ids"] = list(scope.candidate_ids)
        payload["canonical_candidate_keys"] = list(scope.canonical_candidate_keys)
        if scope.acquisition is not None:
            payload["acquisition"] = asdict(scope.acquisition)
        return payload

    @staticmethod
    def _checkpoint_payload(
        checkpoint: Optional[InvestigationCheckpointView],
    ) -> Optional[dict[str, Any]]:
        if checkpoint is None:
            return None
        return {
            "id": checkpoint.id,
            "sequence": checkpoint.sequence,
            "schema_version": checkpoint.schema_version,
            "reason": checkpoint.reason,
            "created_at": checkpoint.created_at,
            "scope_snapshot_id": checkpoint.state.current_scope_snapshot_id,
            "progress": list(checkpoint.state.progress),
            "decisions": list(checkpoint.state.decisions),
            "constraints": list(checkpoint.state.constraints),
            "open_questions": list(checkpoint.state.open_questions),
            "next_steps": list(checkpoint.state.next_steps),
            "limitations": list(checkpoint.state.limitations),
            "important_source_refs": list(checkpoint.state.important_source_refs),
            "admitted_evidence_refs": list(checkpoint.state.admitted_evidence_refs),
        }

    @staticmethod
    def _coverage(
        scope: InvestigationScopeSnapshot,
        checkpoint: Optional[InvestigationCheckpointView],
    ) -> dict[str, Any]:
        dispositions: dict[int, str] = {}
        if checkpoint is not None:
            for progress_item in checkpoint.state.progress:
                entry = WideCoverageProgressEntry.parse(progress_item)
                if entry is None or entry.evaluated or entry.disposition is None:
                    continue
                dispositions[entry.candidate_id] = entry.disposition.value

        result = {
            "resolved": [],
            "unresolved": [],
            "excluded": [],
            "contradictory": [],
        }
        for candidate_id in scope.candidate_ids:
            disposition = dispositions.get(candidate_id, "unresolved")
            result[disposition].append(candidate_id)
        result["covered_count"] = (
            len(result["resolved"]) + len(result["excluded"]) + len(result["contradictory"])
        )
        result["population_count"] = scope.population_count
        return result

    @staticmethod
    def _candidate_payload(db: Session, workspace_id: str, candidate_id: Optional[int]) -> Optional[dict[str, Any]]:
        if candidate_id is None:
            return None
        candidate = (
            db.query(WorkspaceCandidate)
            .filter_by(id=candidate_id, workspace_id=workspace_id)
            .first()
        )
        if candidate is None:
            return {"id": candidate_id}
        return {
            "id": candidate.id,
            "canonical_key": candidate.numero_controle_pncp,
            "title": candidate.title,
            "orgao_nome": candidate.orgao_nome,
            "uf": candidate.uf,
        }

    def _verified_evidence(
        self,
        db: Session,
        context: ExecutionContext,
        *,
        workspace_id: str,
        candidate_ids: tuple[int, ...],
        admitted_ids: Optional[set[str]] = None,
        referential_revision: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        if self._price_research is None or not candidate_ids:
            return []
        candidate_id_set = set(candidate_ids)
        evidence: list[dict[str, Any]] = []
        seen: set[str] = set()
        observations = self._price_research.list_observations(
            db,
            context,
            workspace_id,
        )
        for observation in observations:
            try:
                candidate_id = int(observation.get("candidate_id"))
            except (TypeError, ValueError):
                continue
            if candidate_id not in candidate_id_set:
                continue
            observation_id = str(observation.get("id") or "").strip()
            if not observation_id or observation_id in seen:
                continue
            if admitted_ids is not None and observation_id not in admitted_ids:
                continue
            if observation.get("verification_state") != "verified":
                continue
            observation_revision = observation.get("referential_revision") or observation.get(
                "discovery_referential_revision"
            )
            if (
                referential_revision is not None
                and observation_revision != referential_revision
            ):
                continue
            seen.add(observation_id)
            item = {
                "id": observation_id,
                "candidate_id": candidate_id,
                "source_reference": observation.get("source_reference")
                or observation.get("source_identity"),
                "source_url": observation.get("source_url"),
                "source_document_name": observation.get("source_document_name"),
                "quote": observation.get("evidence_quote"),
                "locator": observation.get("evidence_locator"),
            }
            # Page is exposed only when the capability actually persisted it.
            if observation.get("evidence_page") is not None:
                item["page"] = observation.get("evidence_page")
            evidence.append(item)
        return evidence

    def trajectory_inspection(
        self,
        db: Session,
        context: ExecutionContext,
        *,
        workspace_id: str,
        investigation_id: str,
        trajectory_id: str,
    ) -> dict[str, Any]:
        investigation = self._cases.get(db, context, workspace_id, investigation_id)
        if investigation is None:
            raise ValueError("Investigation não encontrada")
        trajectories = self._cases.list_trajectories(
            db, context, workspace_id, investigation_id
        )
        trajectory = next((item for item in trajectories if item.id == trajectory_id), None)
        if trajectory is None:
            raise ValueError("Trajetória não pertence à Investigation")

        checkpoints = self._cases.list_checkpoints(
            db, context, workspace_id, investigation_id
        )
        trajectory_checkpoints = [
            checkpoint for checkpoint in checkpoints if checkpoint.trajectory_id == trajectory.id
        ]
        checkpoint = trajectory_checkpoints[-1] if trajectory_checkpoints else None
        scopes = self._cases.list_scopes(db, context, workspace_id, investigation_id)
        scope = None
        if checkpoint is not None and checkpoint.state.current_scope_snapshot_id:
            scope = next(
                (
                    item
                    for item in scopes
                    if item.id == checkpoint.state.current_scope_snapshot_id
                ),
                None,
            )
        if scope is None and scopes:
            scope = scopes[-1]

        turn = None
        activity: list[dict[str, Any]] = []
        if trajectory.child_turn_id:
            turn = (
                db.query(WorkspaceTurn)
                .filter_by(
                    id=trajectory.child_turn_id,
                    workspace_id=workspace_id,
                )
                .first()
            )
            if turn is not None:
                rows = TurnActivityService(db).list_activity(
                    workspace_id,
                    turn_id=turn.id,
                    limit=1000,
                )
                activity = [serialize_activity(row) for row in rows]

        admitted_ids = (
            set(checkpoint.state.admitted_evidence_refs) if checkpoint is not None else set()
        )
        evidence_candidates = (
            (trajectory.candidate_id,)
            if trajectory.candidate_id is not None
            else (scope.candidate_ids if scope is not None else investigation.candidate_ids)
        )
        admitted_evidence = self._verified_evidence(
            db,
            context,
            workspace_id=workspace_id,
            candidate_ids=tuple(evidence_candidates),
            admitted_ids=admitted_ids,
            referential_revision=(
                scope.referential_revision if scope is not None else investigation.referential_revision
            ),
        )

        return {
            "investigation_id": investigation.id,
            "question": investigation.mission,
            "summary": investigation.summary_line,
            "scope": self._scope_payload(scope),
            "candidate": self._candidate_payload(
                db, workspace_id, trajectory.candidate_id
            ),
            "purpose": trajectory.purpose,
            "status": serialize_turn(turn)["outcome_status"] if turn is not None else "unavailable",
            "trajectory": {
                "id": trajectory.id,
                "predecessor_id": trajectory.predecessor_trajectory_id,
                "successor_id": trajectory.successor_trajectory_id,
                "root_turn_id": trajectory.root_turn_id,
                "child_turn_id": trajectory.child_turn_id,
            },
            "continuation": {
                "status": trajectory.continuation_status.value,
                "replacement_reason": trajectory.replacement_reason,
                "next_steps": list(checkpoint.state.next_steps) if checkpoint else [],
                "limitations": list(checkpoint.state.limitations) if checkpoint else [],
            },
            "checkpoint": self._checkpoint_payload(checkpoint),
            "activity": activity,
            "admitted_evidence": admitted_evidence,
        }

    def trajectory_inspection_by_id(
        self,
        db: Session,
        context: ExecutionContext,
        *,
        workspace_id: str,
        trajectory_id: str,
    ) -> dict[str, Any]:
        """Resolve a public application trajectory id without exposing provider ids."""
        for investigation in self._cases.list_for_workspace(db, context, workspace_id):
            trajectories = self._cases.list_trajectories(
                db,
                context,
                workspace_id,
                investigation.id,
            )
            if any(item.id == trajectory_id for item in trajectories):
                return self.trajectory_inspection(
                    db,
                    context,
                    workspace_id=workspace_id,
                    investigation_id=investigation.id,
                    trajectory_id=trajectory_id,
                )
        raise ValueError("Trajetória não encontrada")

    def list_investigations(
        self,
        db: Session,
        context: ExecutionContext,
        *,
        workspace_id: str,
    ) -> list[dict[str, Any]]:
        """Project the Workspace Investigation index using only application state."""
        projected: list[dict[str, Any]] = []
        for investigation in self._cases.list_for_workspace(db, context, workspace_id):
            scopes = self._cases.list_scopes(
                db,
                context,
                workspace_id,
                investigation.id,
            )
            trajectories = self._cases.list_trajectories(
                db,
                context,
                workspace_id,
                investigation.id,
            )
            latest_scope = scopes[-1] if scopes else None
            last_activity = max(
                (item.last_activity_at for item in trajectories),
                default=investigation.updated_at,
            )
            projected.append(
                {
                    "id": investigation.id,
                    "question": investigation.mission,
                    "summary": investigation.summary_line,
                    "primary_capability": investigation.primary_capability,
                    "origin": investigation.origin.value,
                    "status": investigation.status.value,
                    "candidate_count": (
                        latest_scope.population_count
                        if latest_scope is not None
                        else len(investigation.candidate_ids)
                    ),
                    "scope": self._scope_payload(latest_scope),
                    "last_activity_at": last_activity,
                    "predecessor_investigation_id": investigation.predecessor_investigation_id,
                    "successor_investigation_id": investigation.successor_investigation_id,
                }
            )
        return projected

    def research_artifact(
        self,
        db: Session,
        context: ExecutionContext,
        *,
        workspace_id: str,
        investigation_id: str,
        scope_snapshot_id: Optional[str] = None,
    ) -> dict[str, Any]:
        investigation = self._cases.get(db, context, workspace_id, investigation_id)
        if investigation is None:
            raise ValueError("Investigation não encontrada")
        scopes = self._cases.list_scopes(db, context, workspace_id, investigation_id)
        checkpoints = self._cases.list_checkpoints(
            db, context, workspace_id, investigation_id
        )

        checkpoints_by_scope: dict[str, InvestigationCheckpointView] = {}
        coverage_checkpoints_by_scope: dict[str, InvestigationCheckpointView] = {}
        for checkpoint in checkpoints:
            scope_id = checkpoint.state.current_scope_snapshot_id
            if scope_id:
                checkpoints_by_scope[scope_id] = checkpoint
                if checkpoint.reason == "wide_coverage_reconciliation":
                    coverage_checkpoints_by_scope[scope_id] = checkpoint

        syntheses: list[dict[str, Any]] = []
        for index, scope in enumerate(scopes):
            checkpoint = checkpoints_by_scope.get(scope.id)
            coverage_checkpoint = coverage_checkpoints_by_scope.get(scope.id)
            admitted_ids = (
                set(checkpoint.state.admitted_evidence_refs) if checkpoint is not None else set()
            )
            synthesis_evidence = (
                self._verified_evidence(
                    db,
                    context,
                    workspace_id=workspace_id,
                    candidate_ids=scope.candidate_ids,
                    admitted_ids=admitted_ids,
                    referential_revision=scope.referential_revision,
                )
                if investigation.primary_capability == "pesquisa_precos" and admitted_ids
                else []
            )
            previous_ids = set(scopes[index - 1].candidate_ids) if index > 0 else set()
            recently_added = (
                [
                    candidate_id
                    for candidate_id in scope.candidate_ids
                    if candidate_id not in previous_ids
                ]
                if index > 0
                else []
            )
            syntheses.append(
                {
                    "scope": self._scope_payload(scope),
                    "coverage": self._coverage(scope, coverage_checkpoint),
                    "conclusions": list(checkpoint.state.decisions) if checkpoint else [],
                    "important_source_refs": (
                        list(checkpoint.state.important_source_refs) if checkpoint else []
                    ),
                    "admitted_evidence_refs": (
                        list(checkpoint.state.admitted_evidence_refs) if checkpoint else []
                    ),
                    "admitted_evidence": synthesis_evidence,
                    "limitations": list(checkpoint.state.limitations) if checkpoint else [],
                    "open_questions": list(checkpoint.state.open_questions) if checkpoint else [],
                    "checkpoint_id": checkpoint.id if checkpoint else None,
                    "recently_added_candidate_ids": recently_added,
                    "is_current": index == len(scopes) - 1,
                }
            )

        selected_scope = None
        if scope_snapshot_id is not None:
            selected_scope = next(
                (scope for scope in scopes if scope.id == scope_snapshot_id), None
            )
            if selected_scope is None:
                raise ValueError("Scope snapshot não pertence à Investigation")
        elif scopes:
            selected_scope = scopes[-1]

        selected_synthesis = next(
            (
                item
                for item in syntheses
                if selected_scope is not None and item["scope"]["id"] == selected_scope.id
            ),
            None,
        )
        evidence_candidate_ids = (
            selected_scope.candidate_ids if selected_scope is not None else investigation.candidate_ids
        )
        selected_admitted_ids = (
            set(selected_synthesis["admitted_evidence_refs"])
            if selected_synthesis is not None
            else set()
        )
        admitted_evidence = (
            self._verified_evidence(
                db,
                context,
                workspace_id=workspace_id,
                candidate_ids=tuple(evidence_candidate_ids),
                admitted_ids=selected_admitted_ids,
                referential_revision=(
                    selected_scope.referential_revision
                    if selected_scope is not None
                    else investigation.referential_revision
                ),
            )
            if investigation.primary_capability == "pesquisa_precos"
            and selected_admitted_ids
            else []
        )
        sources: list[str] = []
        for evidence in admitted_evidence:
            source = evidence.get("source_reference")
            if source and source not in sources:
                sources.append(source)

        return {
            "investigation_id": investigation.id,
            "question": investigation.mission,
            "summary": investigation.summary_line,
            "primary_capability": investigation.primary_capability,
            "referential_revision": investigation.referential_revision,
            "status": investigation.status.value,
            "selected_scope_id": selected_scope.id if selected_scope else None,
            "syntheses": syntheses,
            "sources": sources,
            "admitted_evidence": admitted_evidence,
            "conclusions": selected_synthesis["conclusions"] if selected_synthesis else [],
            "limitations": selected_synthesis["limitations"] if selected_synthesis else [],
            "open_questions": selected_synthesis["open_questions"] if selected_synthesis else [],
            "benchmarking_notice": (
                _BENCHMARKING_NOTICE
                if investigation.primary_capability == "benchmarking"
                else None
            ),
        }


__all__ = ["InvestigationProjectionService"]
