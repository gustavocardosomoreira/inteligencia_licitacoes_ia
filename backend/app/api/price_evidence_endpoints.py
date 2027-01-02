"""HTTP adapter for the auditable price-evidence ledger."""

from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.execution_dependencies import get_authorization_policy, get_execution_context
from app.db.session import get_db
from app.services.candidate_decision_service import CandidateDecisionService
from app.workspace_core.execution import (
    AuthorizationDenied,
    AuthorizationPolicy,
    ExecutionContext,
)
from app.workspace_core.referential import ReferentialRevisionService


from app.api.execution_dependencies import require_active_workspace

router = APIRouter(prefix="/api/workspace", tags=["Price Evidence"], dependencies=[Depends(require_active_workspace)])


class PriceObservationRequest(BaseModel):
    candidate_id: int
    source_identity: str
    item_key: str
    description: str
    unit: str
    evidence_quote: str
    price_basis: str = "homologated"
    source_kind: Optional[str] = None
    source_reference: Optional[str] = None
    source_url: Optional[str] = None
    source_document_id: Optional[str] = None
    source_document_name: Optional[str] = None
    source_hash: Optional[str] = None
    observation_level: str = "item"
    quantity: Optional[float] = None
    unit_price: Optional[float] = None
    total_price: Optional[float] = None
    observed_at: Optional[str] = None
    evidence_page: Optional[int] = None
    evidence_locator: Optional[str] = None
    evidence_pdf_path: Optional[str] = None
    # Server-managed. Public callers may create an unverified observation, but
    # cannot promote their own payload to verified evidence.
    verification_state: Literal["unverified"] = "unverified"
    verification_reason: Optional[str] = None
    discovery_referential_revision: Optional[str] = None
    price_origin: str = "source_document"






def get_price_research_cases(
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
) -> Any:
    from app.price_research.cases import PriceResearchCases
    from app.services.price_evidence_service import PriceEvidenceService

    decisions = CandidateDecisionService()
    return PriceResearchCases(
        PriceEvidenceService(),
        policy,
        ReferentialRevisionService(decisions),
    )


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, AuthorizationDenied):
        return HTTPException(status_code=403, detail=str(exc))
    return HTTPException(status_code=422, detail=str(exc))


def _filter_reference_target(
    db: Session,
    workspace_id: str,
    referential_revision: Optional[str],
    reference_target_key: Optional[str],
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Filter authorized history using the confirmed referential, never source item_key."""
    if reference_target_key is None:
        return rows
    referentials = ReferentialRevisionService(CandidateDecisionService())
    revision = referential_revision or referentials.active_revision_id(db, workspace_id)
    if revision is None:
        raise ValueError("reference_target_key exige uma revisão confirmada")
    referentials.require_target(db, workspace_id, revision, reference_target_key)
    return [row for row in rows if row.get("reference_target_key") == reference_target_key]


@router.post("/{workspace_id}/price-observations", summary="Registrar observação de preço auditável")
def create_price_observation(
    workspace_id: str,
    request: PriceObservationRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: Any = Depends(get_price_research_cases),
):
    try:
        return cases.create_observation(
            db, context, workspace_id, **request.model_dump()
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc


@router.get("/{workspace_id}/price-observations", summary="Listar observações de preço auditáveis")
def list_price_observations(
    workspace_id: str,
    candidate_id: Optional[int] = Query(default=None),
    source_identity: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: Any = Depends(get_price_research_cases),
):
    try:
        observations = cases.list_observations(
            db,
            context,
            workspace_id,
            candidate_id=candidate_id,
            source_identity=source_identity,
        )
    except AuthorizationDenied as exc:
        raise _error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "workspace_id": workspace_id,
        "observations": observations,
    }


@router.get("/{workspace_id}/price-observations/{observation_id}", summary="Obter observação de preço")
def get_price_observation(
    workspace_id: str,
    observation_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: Any = Depends(get_price_research_cases),
):
    try:
        return cases.get_observation(
            db, context, workspace_id, observation_id
        )
    except AuthorizationDenied as exc:
        raise _error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc



@router.get(
    "/{workspace_id}/price-observations/{observation_id}/assessments",
    summary="Listar avaliações de comparabilidade",
)
def list_price_assessments(
    workspace_id: str,
    observation_id: str,
    referential_revision: Optional[str] = Query(default=None),
    reference_target_key: Optional[str] = Query(default=None, min_length=1),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: Any = Depends(get_price_research_cases),
):
    try:
        rows = cases.list_assessments(
            db,
            context,
            workspace_id,
            observation_id,
            referential_revision=referential_revision,
        )
        rows = _filter_reference_target(
            db, workspace_id, referential_revision, reference_target_key, rows
        )
    except AuthorizationDenied as exc:
        raise _error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "workspace_id": workspace_id,
        "observation_id": observation_id,
        "assessments": rows,
    }




@router.get(
    "/{workspace_id}/price-basis-transformations",
    summary="Listar transformações auditáveis da base de preço",
)
def list_price_basis_transformations(
    workspace_id: str,
    observation_id: Optional[str] = Query(default=None),
    assessment_id: Optional[str] = Query(default=None),
    referential_revision: Optional[str] = Query(default=None),
    reference_target_key: Optional[str] = Query(default=None, min_length=1),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: Any = Depends(get_price_research_cases),
):
    try:
        rows = cases.list_price_basis_transformations(
            db,
            context,
            workspace_id,
            observation_id=observation_id,
            assessment_id=assessment_id,
            referential_revision=referential_revision,
        )
        rows = _filter_reference_target(
            db, workspace_id, referential_revision, reference_target_key, rows
        )
        return {"workspace_id": workspace_id, "transformations": rows}
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc




@router.get("/{workspace_id}/price-evidence/summary", summary="Obter status da coleta de evidências")
def get_price_evidence_summary(
    workspace_id: str,
    referential_revision: str = Query(...),
    reference_target_key: str = Query(..., min_length=1),
    objective: str = Query(default="neutral"),
    objective_threshold: Optional[float] = Query(default=None),
    objective_referential_revision: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: Any = Depends(get_price_research_cases),
):
    try:
        return cases.collection_status(
            db,
            context,
            workspace_id,
            referential_revision,
            reference_target_key=reference_target_key,
            objective=objective,
            objective_threshold=objective_threshold,
            objective_referential_revision=objective_referential_revision,
            qualitative=True,
        )
    except AuthorizationDenied as exc:
        raise _error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{workspace_id}/price-evidence/report", summary="Projetar evidências para relatório")
def get_price_evidence_report_projection(
    workspace_id: str,
    referential_revision: str = Query(...),
    reference_target_key: str = Query(..., min_length=1),
    objective: str = Query(default="neutral"),
    objective_threshold: Optional[float] = Query(default=None),
    objective_referential_revision: Optional[str] = Query(default=None),
    metric: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: Any = Depends(get_price_research_cases),
):
    try:
        return cases.report_projection(
            db,
            context,
            workspace_id,
            referential_revision=referential_revision,
            reference_target_key=reference_target_key,
            objective=objective,
            objective_threshold=objective_threshold,
            objective_referential_revision=objective_referential_revision,
            metric=metric,
            qualitative=True,
        )
    except AuthorizationDenied as exc:
        raise _error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc






@router.get("/{workspace_id}/price-evidence/targets", summary="Listar alvos confirmados da pesquisa")
def get_price_research_targets(
    workspace_id: str,
    referential_revision: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: Any = Depends(get_price_research_cases),
):
    try:
        return cases.research_targets(
            db, context, workspace_id, referential_revision=referential_revision
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc


@router.get("/{workspace_id}/price-evidence/research-state", summary="Consultar estado da pesquisa por alvo")
def get_price_research_state(
    workspace_id: str,
    referential_revision: Optional[str] = Query(default=None),
    reference_target_key: Optional[str] = Query(default=None, min_length=1),
    candidate_id: Optional[int] = Query(default=None),
    observation_id: Optional[str] = Query(default=None),
    cursor: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: Any = Depends(get_price_research_cases),
):
    try:
        return cases.research_state(
            db, context, workspace_id, referential_revision=referential_revision,
            reference_target_key=reference_target_key, candidate_id=candidate_id,
            observation_id=observation_id, cursor=cursor,
            qualitative=True,
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc
