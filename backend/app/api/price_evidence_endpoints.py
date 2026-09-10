"""HTTP adapter for the auditable price-evidence ledger."""

from __future__ import annotations

from typing import Any, Optional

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
    verification_state: str = "unverified"
    verification_reason: Optional[str] = None
    discovery_referential_revision: Optional[str] = None
    price_origin: str = "source_document"


class PriceAssessmentRequest(BaseModel):
    referential_revision: str
    score: float = Field(ge=0, le=100)
    rationale: str
    dimension_scores: dict[str, Any] = Field(default_factory=dict)
    mismatches: list[str] = Field(default_factory=list)
    evidence_satisfied: Optional[bool] = None
    unit_understood: bool = True
    price_basis_accepted: bool = True


class PartialPromotionRequest(BaseModel):
    actor: str
    rationale: str


class DerivedObservationRequest(BaseModel):
    candidate_id: Optional[int] = None
    input_observation_ids: list[str] = Field(min_length=1)
    description: str
    unit: str
    price: float = Field(gt=0)
    formula: str
    assumptions: str
    policy_scope: str
    approved_by: str
    normalization_proposal_id: Optional[str] = None
    source_unit: Optional[str] = None
    before_score: Optional[float] = Field(default=None, ge=0, le=100)
    after_score: Optional[float] = Field(default=None, ge=0, le=100)
    provenance: str = "explicit_user_request"


class DerivedAssessmentRequest(BaseModel):
    referential_revision: str
    score: float = Field(ge=0, le=100)
    rationale: str
    dimension_scores: dict[str, Any] = Field(default_factory=dict)
    mismatches: list[str] = Field(default_factory=list)


class FreezeEvidenceRequest(BaseModel):
    assessment_ids: list[str] = Field(min_length=1)
    referential_revision: str
    created_by: Optional[str] = None
    metric: Optional[str] = None
    exclusion_reasons: dict[str, str] = Field(default_factory=dict)
    objective: str = "neutral"
    objective_threshold: Optional[float] = None
    objective_referential_revision: Optional[str] = None
    limitation: Optional[str] = None
    sensitivity_analysis: Optional[dict[str, Any]] = None


class NormalizationProposalRequest(BaseModel):
    candidate_id: Optional[int] = None
    input_observation_ids: list[str] = Field(min_length=1)
    description: str
    source_unit: str
    target_unit: str
    formula: str
    assumptions: str
    policy_scope: str
    before_score: Optional[float] = Field(default=None, ge=0, le=100)
    after_score: Optional[float] = Field(default=None, ge=0, le=100)
    provenance: str


class NormalizationApprovalRequest(BaseModel):
    actor: str
    rationale: str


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


@router.get("/{workspace_id}/price-evidence/summary", summary="Obter status da coleta de evidências")
def get_price_evidence_summary(
    workspace_id: str,
    referential_revision: str = Query(...),
    homologated_search_exhausted: bool = Query(default=False),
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
            homologated_search_exhausted=homologated_search_exhausted,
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
    homologated_search_exhausted: bool = Query(default=False),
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
            homologated_search_exhausted=homologated_search_exhausted,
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
            client_actor=request.created_by,
            metric=request.metric,
            exclusion_reasons=request.exclusion_reasons,
            objective=request.objective,
            objective_threshold=request.objective_threshold,
            objective_referential_revision=request.objective_referential_revision,
            limitation=request.limitation,
            sensitivity_analysis=request.sensitivity_analysis,
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc


@router.get("/{workspace_id}/price-evidence/frozen/{report_id}", summary="Ler amostra de evidências congelada")
def get_frozen_price_evidence(
    workspace_id: str,
    report_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        return cases.get_frozen_sample(db, context, workspace_id, report_id)
    except AuthorizationDenied as exc:
        raise _error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/{workspace_id}/normalization-proposals", summary="Registrar proposta futura de normalização")
def create_normalization_proposal(
    workspace_id: str,
    request: NormalizationProposalRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        return cases.create_normalization_proposal(
            db, context, workspace_id, **request.model_dump()
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc


@router.get("/{workspace_id}/normalization-proposals", summary="Listar propostas de normalização")
def list_normalization_proposals(
    workspace_id: str,
    approval_state: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        proposals = cases.list_normalization_proposals(
            db, context, workspace_id, approval_state=approval_state
        )
    except AuthorizationDenied as exc:
        raise _error(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "workspace_id": workspace_id,
        "proposals": proposals,
    }


@router.post(
    "/{workspace_id}/normalization-proposals/{proposal_id}/approve",
    summary="Aprovar proposta de normalização sem ativar evidência direta",
)
def approve_normalization_proposal(
    workspace_id: str,
    proposal_id: str,
    request: NormalizationApprovalRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        return cases.approve_normalization_proposal(
            db,
            context,
            workspace_id,
            proposal_id,
            client_actor=request.actor,
            rationale=request.rationale,
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc


@router.post("/{workspace_id}/derived-price-observations", summary="Registrar observação derivada auditável")
def create_derived_price_observation(
    workspace_id: str,
    request: DerivedObservationRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        return cases.create_derived_observation(
            db, context, workspace_id, **request.model_dump()
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc


def json_loads(value: str) -> Any:
    import json

    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return []


@router.post("/{workspace_id}/derived-price-observations/{derived_observation_id}/assessments", summary="Avaliar observação derivada")
def assess_derived_price_observation(
    workspace_id: str,
    derived_observation_id: str,
    request: DerivedAssessmentRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_research_cases),
):
    try:
        return cases.assess_derived_observation(
            db,
            context,
            workspace_id,
            derived_observation_id,
            **request.model_dump(),
        )
    except (AuthorizationDenied, ValueError) as exc:
        raise _error(exc) from exc
