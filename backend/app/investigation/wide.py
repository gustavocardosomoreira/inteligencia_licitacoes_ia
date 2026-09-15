"""Cohesive application cases for wide Investigation tool coordination."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional

from sqlalchemy.orm import Session

from app.workspace_core.execution import ExecutionContext

from .cases import InvestigationCases
from .models import (
    CaptureInvestigationScopeRequest,
    InvestigationOrigin,
    InvestigationReassessmentReason,
    InvestigationScopeSnapshot,
    InvestigationStartRequest,
    InvestigationWideCoveragePlan,
    InvestigationWideCoverageSummary,
    PrepareWideInvestigationRequest,
    RecordWideCoverageRequest,
    ScopeAcquisitionProvenance,
)


@dataclass(frozen=True)
class WideExpansionResult:
    scope: InvestigationScopeSnapshot
    previous_scope_snapshot_id: Optional[str]
    plan: Optional[InvestigationWideCoveragePlan]


class WideInvestigationCases:
    """Own the use-case coordination behind wide Investigation domain tools.

    Procurement still owns search/dedup/ingestion. This seam only creates or selects
    the Investigation, captures its immutable population snapshots, and prepares the
    persisted wide-coverage plan that authorizes subsequent reconciliation.
    """

    def __init__(self, investigations: InvestigationCases, workspace_cases: Any) -> None:
        self._investigations = investigations
        self._workspace_cases = workspace_cases

    def prepare_for_workspace(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        question: str,
        investigation_id: Optional[str],
        trigger_ref: Optional[str],
        revisit_reasons: Optional[Mapping[int, InvestigationReassessmentReason | str]] = None,
    ) -> InvestigationWideCoveragePlan:
        clean_question = " ".join(str(question or "").split())
        if not clean_question:
            raise ValueError("Cobertura ampla exige uma pergunta")

        attributed_id = str(investigation_id or "").strip() or None
        if attributed_id is None:
            workspace = self._workspace_cases.get(db, context, workspace_id)
            if workspace is None:
                raise ValueError("Workspace não encontrado para Investigation ampla")
            investigation = self._investigations.start(
                db,
                context,
                InvestigationStartRequest(
                    workspace_id=workspace_id,
                    mission=clean_question,
                    origin=InvestigationOrigin.USER_CHAT,
                    primary_capability=str(
                        getattr(workspace, "modo_operacao", None) or "pesquisa_precos"
                    ),
                    summary_line=clean_question[:240],
                    idempotency_key=(
                        f"{trigger_ref}:wide-investigation"
                        if str(trigger_ref or "").strip()
                        else None
                    ),
                ),
            )
            attributed_id = investigation.id

        scopes = self._investigations.list_scopes(
            db, context, workspace_id, attributed_id
        )
        if not scopes:
            population_ids = tuple(
                int(candidate.id)
                for candidate in self._workspace_cases.list_candidates(
                    db, context, workspace_id, limit=100_000
                )
            )
            self._investigations.capture_scope(
                db,
                context,
                CaptureInvestigationScopeRequest(
                    workspace_id=workspace_id,
                    investigation_id=attributed_id,
                    candidate_ids=population_ids,
                    reason="initial_wide_scope",
                    trigger_ref=trigger_ref,
                ),
            )

        return self._investigations.prepare_wide_coverage(
            db,
            context,
            PrepareWideInvestigationRequest(
                workspace_id=workspace_id,
                investigation_id=attributed_id,
                question=clean_question,
                revisit_reasons={
                    int(candidate_id): reason
                    for candidate_id, reason in (revisit_reasons or {}).items()
                },
            ),
        )

    def capture_discovery_expansion(
        self,
        db: Session,
        context: ExecutionContext,
        workspace_id: str,
        *,
        investigation_id: str,
        returned_candidate_ids: tuple[int, ...],
        query: str,
        page: int,
        page_size: int,
        duplicate_count: int,
        new_count: int,
        trigger_ref: Optional[str],
        question: Optional[str],
    ) -> WideExpansionResult:
        scopes = self._investigations.list_scopes(
            db, context, workspace_id, investigation_id
        )
        previous_scope = scopes[-1] if scopes else None
        if previous_scope is not None:
            population_ids = tuple(
                dict.fromkeys((*previous_scope.candidate_ids, *returned_candidate_ids))
            )
        else:
            population_ids = tuple(
                int(candidate.id)
                for candidate in self._workspace_cases.list_candidates(
                    db, context, workspace_id, limit=100_000
                )
            )

        scope = self._investigations.capture_scope(
            db,
            context,
            CaptureInvestigationScopeRequest(
                workspace_id=workspace_id,
                investigation_id=investigation_id,
                candidate_ids=population_ids,
                reason="pagination_expansion" if page > 1 else "query_expansion",
                trigger_ref=trigger_ref,
                acquisition=ScopeAcquisitionProvenance(
                    query=query,
                    page_descriptor=f"page={page};page_size={page_size}",
                    returned_count=len(returned_candidate_ids),
                    duplicate_count=duplicate_count,
                    new_count=new_count,
                ),
            ),
        )
        plan = None
        if str(question or "").strip():
            plan = self._investigations.prepare_wide_coverage(
                db,
                context,
                PrepareWideInvestigationRequest(
                    workspace_id=workspace_id,
                    investigation_id=investigation_id,
                    question=str(question),
                ),
            )
        return WideExpansionResult(
            scope=scope,
            previous_scope_snapshot_id=(previous_scope.id if previous_scope is not None else None),
            plan=plan,
        )

    def record(
        self,
        db: Session,
        context: ExecutionContext,
        request: RecordWideCoverageRequest,
    ) -> InvestigationWideCoverageSummary:
        return self._investigations.record_wide_coverage(db, context, request)
