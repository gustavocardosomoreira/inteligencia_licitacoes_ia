"""HTTP adapter for the auditable price-evidence ledger."""

from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.execution_dependencies import get_authorization_policy, get_execution_context
from app.db.session import get_db
from app.price_research import PriceResearchCases
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.price_evidence_service import PriceEvidenceService
from app.workspace_core import (
    AuthorizationDenied,
    AuthorizationPolicy,
    ExecutionContext,
    ReferentialRevisionService,
)


router = APIRouter(prefix="/api/workspace", tags=["Price Evidence"])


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


class PriceAssessmentRequest(BaseModel):
    referential_revision: str
    reference_target_key: str = Field(min_length=1)
    score: float = Field(ge=0, le=100)
    rationale: str
    dimension_scores: dict[str, Any] = Field(default_factory=dict)
    mismatches: list[str] = Field(default_factory=list)
    evidence_satisfied: Optional[bool] = None
    unit_understood: bool = True
    price_basis_accepted: bool = True
    price_basis_relation: str = "same_basis"


class PartialPromotionRequest(BaseModel):
    actor: str
    rationale: str


class PriceBasisTransformationRequest(BaseModel):
    relation: str
    source_basis: str
    target_basis: str
    source_value_field: str
    divisors: list[dict[str, Any]] = Field(min_length=1)
    rationale: str
    provenance: str


class PriceBasisTransformationAcceptanceRequest(BaseModel):
    actor: str
    rationale: str


class FreezeEvidenceRequest(BaseModel):
    assessment_ids: list[str] = Field(min_length=1)
    referential_revision: str
    reference_target_key: str = Field(min_length=1)
    created_by: Optional[str] = None
    metric: Optional[str] = None
    research_quantity: Optional[float] = Field(default=None, gt=0)
    exclusion_reasons: dict[str, str] = Field(default_factory=dict)
    objective: str = "neutral"
    objective_threshold: Optional[float] = None
    objective_referential_revision: Optional[str] = None
    limitation: Optional[str] = None


def get_price_research_cases(
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
) -> PriceResearchCases:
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
    cases: PriceResearchCases = Depends(get_price_research_cases),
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
    cases: PriceResearchCases = Depends(get_price_research_cases),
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
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        return cases.get_observation(
            db, context, workspace_id, observation_id
        )
    except AuthorizationDenied as exc:
        raise _error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

@router.post(
    "/{workspace_id}/price-observations/{observation_id}/assessments",
    summary="Avaliar comparabilidade de observação",
)
@router.post(
    "/{workspace_id}/price-observations/{observation_id}/comparability",
    include_in_schema=False,
)
def assess_price_observation(
    workspace_id: str,
    observation_id: str,
    request: PriceAssessmentRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        return cases.assess_observation(
            db, context, workspace_id, observation_id, **request.model_dump()
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc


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
    cases: PriceResearchCases = Depends(get_price_research_cases),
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


@router.post(
    "/{workspace_id}/price-observations/{observation_id}/assessments/{assessment_id}/promote",
    summary="Promover avaliação parcial com justificativa",
)
def promote_price_assessment(
    workspace_id: str,
    observation_id: str,
    assessment_id: str,
    request: PartialPromotionRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        return cases.promote_assessment(
            db,
            context,
            workspace_id,
            observation_id,
            assessment_id,
            client_actor=request.actor,
            rationale=request.rationale,
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc


@router.post(
    "/{workspace_id}/price-observations/{observation_id}/assessments/{assessment_id}/price-basis-transformations",
    summary="Executar transformação auditável da base de preço",
)
def create_price_basis_transformation(
    workspace_id: str,
    observation_id: str,
    assessment_id: str,
    request: PriceBasisTransformationRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        return cases.create_price_basis_transformation(
            db,
            context,
            workspace_id,
            observation_id,
            assessment_id,
            **request.model_dump(),
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc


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
    cases: PriceResearchCases = Depends(get_price_research_cases),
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


@router.post(
    "/{workspace_id}/price-basis-transformations/{transformation_id}/accept",
    summary="Aceitar conversão de base para admissão estatística",
)
def accept_price_basis_transformation(
    workspace_id: str,
    transformation_id: str,
    request: PriceBasisTransformationAcceptanceRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        return cases.accept_price_basis_transformation(
            db,
            context,
            workspace_id,
            transformation_id,
            client_actor=request.actor,
            rationale=request.rationale,
        )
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
    cases: PriceResearchCases = Depends(get_price_research_cases),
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
    cases: PriceResearchCases = Depends(get_price_research_cases),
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
        )
    except AuthorizationDenied as exc:
        raise _error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{workspace_id}/price-evidence/freeze", summary="Congelar amostra de observações")
def freeze_price_evidence(
    workspace_id: str,
    request: FreezeEvidenceRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        return cases.freeze_sample(
            db,
            context,
            workspace_id,
            request.assessment_ids,
            referential_revision=request.referential_revision,
            reference_target_key=request.reference_target_key,
            client_actor=request.created_by,
            metric=request.metric,
            exclusion_reasons=request.exclusion_reasons,
            objective=request.objective,
            objective_threshold=request.objective_threshold,
            objective_referential_revision=request.objective_referential_revision,
            limitation=request.limitation,
            research_quantity=request.research_quantity,
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc


@router.get("/{workspace_id}/price-evidence/frozen/{report_id}", summary="Ler amostra de evidências congelada")
def get_frozen_price_evidence(
    workspace_id: str,
    report_id: str,
    reference_target_key: Optional[str] = Query(default=None, min_length=1),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        result = cases.get_frozen_sample(db, context, workspace_id, report_id)
        # A frozen report is one immutable population. Never filter its rows
        # while retaining statistics computed for another or an unscoped sample.
        if reference_target_key is not None and result.get("reference_target_key") != reference_target_key:
            raise ValueError("reference_target_key não corresponde à amostra congelada")
        return result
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
    cases: PriceResearchCases = Depends(get_price_research_cases),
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
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        return cases.research_state(
            db, context, workspace_id, referential_revision=referential_revision,
            reference_target_key=reference_target_key, candidate_id=candidate_id,
            observation_id=observation_id, cursor=cursor,
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc
