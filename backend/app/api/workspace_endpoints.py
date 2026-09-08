import logging
import json
import asyncio
import re
from typing import List, Dict, Any, Optional, AsyncGenerator
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from app.db.session import get_db
from app.db.workspace_models import WorkspaceTurn
from app.domain.agent_contract import AgentEventType
from app.services.workspace_service import WorkspaceService
from app.services.conversation_lease import acquire_workspace_lease, leased_event_stream
from app.services.turn_activity import (
    TurnActivityService,
    public_agent_event_payload,
    public_runtime_error_message,
    serialize_activity,
    serialize_turn,
)
from app.services.turn_control import turn_execution_registry

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/workspace", tags=["Workspace"])

# Pydantic Schemas for Requests
class CreateWorkspaceRequest(BaseModel):
    descricao_necessidade: str
    criterios: Dict[str, Any]
    max_pncp_results: int = Field(default=200, ge=10, le=2000)
    tipo_busca: str = Field(default="editais", description="editais, atas, ou ambos")
    estimated_value_min: Optional[float] = None
    estimated_value_max: Optional[float] = None

class ToggleAutoTriageRequest(BaseModel):
    enabled: bool

class ToggleLlmBatchRequest(BaseModel):
    enabled: bool
    batch_size: Optional[int] = Field(default=None, ge=1, le=50)

class UpdateCriteriaRequest(BaseModel):
    criterios: Dict[str, Any]

class EvaluateBatchRequest(BaseModel):
    candidate_ids: Optional[List[int]] = None
    limit: int = Field(default=50, ge=1, le=200)

class FlagCandidateRequest(BaseModel):
    candidate_id: int
    user_flag: Optional[str] = Field(default=None, description="applicable, unapplicable, or null")


class QuickViabilityRequest(BaseModel):
    candidate_id: int
    status: Any
    reason: Optional[str] = None
    actor: str = "system"


class SemanticTriageRequest(BaseModel):
    candidate_id: int
    result: str
    rationale: Optional[str] = None
    referential_revision: str
    actor: str = "machine"


class CandidateDispositionRequest(BaseModel):
    candidate_id: int
    disposition: str
    reason: str
    actor: str
    referential_revision: str


class AnalysisLifecycleRequest(BaseModel):
    candidate_id: int
    status: str
    reason: Optional[str] = None
    actor: str = "system"
    referential_revision: Optional[str] = None


class EvidenceEligibilityRequest(BaseModel):
    candidate_id: int
    status: str
    reason: Optional[str] = None
    referential_revision: str
    actor: str = "system"


class ReferentialRevisionRequest(BaseModel):
    referential_revision: str


class CreateResearchCohortRequest(BaseModel):
    name: str
    candidate_ids: List[int] = Field(default_factory=list)
    description: Optional[str] = None
    created_by: Optional[str] = None
    referential_revision: Optional[str] = None


class AddResearchCohortMemberRequest(BaseModel):
    candidate_id: int
    added_by: Optional[str] = None


class FreezeReportSampleRequest(BaseModel):
    candidate_ids: List[int] = Field(default_factory=list)
    exclusion_reasons: Dict[int, str] = Field(default_factory=dict)
    referential_revision: str
    created_by: Optional[str] = None
    metric: Optional[str] = None

class WorkspaceChatSchema(BaseModel):
    id: Optional[int] = None
    candidate_id: Optional[int] = None
    turn_id: Optional[str] = None
    role: str
    content: str
    reasoning: Optional[str] = None
    turn_id: Optional[str] = Field(default=None, max_length=120)
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class SaveWorkspaceChatRequest(BaseModel):
    conversation_id: Optional[str] = None
    sdk_conversation_id: Optional[str] = None
    messages: List[WorkspaceChatSchema] = Field(default_factory=list)

    @field_validator("sdk_conversation_id")
    @classmethod
    def validate_sdk_conversation_id(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        from app.services.maestro_agent import validate_saved_agent_conversation_id

        try:
            validate_saved_agent_conversation_id(value)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        return value


class ConversationTitleRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        # Keep the API error as a normal 422 while sharing the same title
        # normalization rules as direct service callers.
        return WorkspaceService.validate_conversation_title(value)

# Dependency
def get_workspace_service(db: Session = Depends(get_db)) -> WorkspaceService:
    from app.services.ingestion import IngestionService
    ingestion = IngestionService(db_session=db)
    return WorkspaceService(ingestion_service=ingestion)


@router.post("", summary="Criar um novo Workspace")
def create_workspace(
    req: CreateWorkspaceRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.create_workspace(
        db=db,
        descricao_necessidade=req.descricao_necessidade,
        criterios=req.criterios,
        max_pncp_results=req.max_pncp_results,
        tipo_busca=req.tipo_busca,
        estimated_value_min=req.estimated_value_min,
        estimated_value_max=req.estimated_value_max
    )
    return ws

@router.patch("/{workspace_id}/auto-triage", summary="Alternar auto-triagem contínua via SLM")
def toggle_auto_triage(
    workspace_id: str,
    req: ToggleAutoTriageRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    ws.auto_triage_enabled = req.enabled
    db.commit()
    db.refresh(ws)
    return {"workspace_id": workspace_id, "auto_triage_enabled": ws.auto_triage_enabled}

@router.patch("/{workspace_id}/llm-batch", summary="Alternar agrupamento de chamadas LLM por lote na triagem")
def toggle_llm_batch(
    workspace_id: str,
    req: ToggleLlmBatchRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    ws.llm_batch_enabled = req.enabled
    if req.batch_size is not None:
        ws.llm_batch_size = req.batch_size
    db.commit()
    db.refresh(ws)
    return {
        "workspace_id": workspace_id,
        "llm_batch_enabled": ws.llm_batch_enabled,
        "llm_batch_size": ws.llm_batch_size
    }


@router.get("s", summary="Listar todos os Workspaces")
def list_workspaces(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    from app.db.workspace_models import Workspace
    workspaces = db.query(Workspace).order_by(Workspace.created_at.desc()).offset(offset).limit(limit).all()
    return workspaces

@router.get("/{workspace_id}", summary="Obter um Workspace pelo ID")
def get_workspace(
    workspace_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    from app.services.scheduler import scheduler
    scheduler.set_active_workspace_id(workspace_id)
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return ws


def _conversation_payload(conversation):
    """Expose only the durable conversation resource fields to the UI."""
    return {
        "id": conversation.id,
        "workspace_id": conversation.workspace_id,
        "title": conversation.title,
        "sdk_conversation_id": conversation.sdk_conversation_id,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
    }


@router.get("/{workspace_id}/conversations", summary="Listar conversas duráveis do workspace")
def list_workspace_conversations(
    workspace_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    if not service.get_workspace(db, workspace_id):
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return [_conversation_payload(item) for item in service.list_conversations(db, workspace_id)]


@router.post(
    "/{workspace_id}/conversations",
    status_code=201,
    summary="Criar conversa durável no workspace",
)
def create_workspace_conversation(
    workspace_id: str,
    req: ConversationTitleRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    conversation = service.create_conversation(db, workspace_id, req.title)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return _conversation_payload(conversation)


@router.get(
    "/{workspace_id}/conversations/{conversation_id}",
    summary="Obter uma conversa durável",
)
def get_workspace_conversation(
    workspace_id: str,
    conversation_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    conversation = service.get_conversation(
        db, workspace_id, conversation_id, create_default=False
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return _conversation_payload(conversation)


@router.patch(
    "/{workspace_id}/conversations/{conversation_id}",
    summary="Renomear conversa durável",
)
def rename_workspace_conversation(
    workspace_id: str,
    conversation_id: str,
    req: ConversationTitleRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        conversation = service.rename_conversation(
            db, workspace_id, conversation_id, req.title
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return _conversation_payload(conversation)


@router.delete(
    "/{workspace_id}/conversations/{conversation_id}",
    summary="Excluir conversa durável",
)
def delete_workspace_conversation(
    workspace_id: str,
    conversation_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        result = service.delete_conversation(db, workspace_id, conversation_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return {
        "deleted_conversation_id": result["deleted_conversation_id"],
        "replacement_conversation": _conversation_payload(
            result["replacement_conversation"]
        ),
    }

@router.get("/{workspace_id}/candidates", summary="Listar candidatos ordenados por Blended Rank")
def get_workspace_candidates(
    workspace_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    triagem_resultado: Optional[str] = Query(default=None, description="Filtra por MATCH, COMPLETO, PARCIAL, DISCARD"),
    slm_tier: Optional[str] = Query(default=None, description="Deprecated alias para triagem_resultado"),
    user_flag: Optional[str] = Query(default=None, description="Filtra por applicable, unapplicable"),
    exclude_discarded: bool = Query(default=False, description="Excluir candidatos descartados pelo Quick Discard"),
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")

    candidates = service.get_candidates(
        db=db,
        workspace_id=workspace_id,
        limit=limit,
        offset=offset,
        triagem_resultado=triagem_resultado or slm_tier,
        user_flag=user_flag,
        exclude_discarded=exclude_discarded
    )
    return candidates


@router.get(
    "/{workspace_id}/candidate-decisions",
    summary="Listar dimensões independentes de decisão dos candidatos",
)
def list_candidate_decisions(
    workspace_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        states = service.decision_service.list_states(db, workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [service.decision_service.state_payload(state) for state in states]


@router.get(
    "/{workspace_id}/candidate/{candidate_id}/decisions",
    summary="Obter estado e histórico de decisões de um candidato",
)
def get_candidate_decisions(
    workspace_id: str,
    candidate_id: int,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        state = service.decision_service.get_state(db, workspace_id, candidate_id)
        events = service.decision_service.list_events(db, workspace_id, candidate_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "candidate_id": candidate_id,
        "state": service.decision_service.state_payload(state) if state else None,
        "events": [
            {
                "id": event.id,
                "dimension": event.dimension,
                "previous_value": event.previous_value,
                "new_value": event.new_value,
                "reason": event.reason,
                "actor": event.actor,
                "referential_revision": event.referential_revision,
                "occurred_at": event.occurred_at,
            }
            for event in events
        ],
    }


def _decision_state_response(call):
    try:
        return call()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/{workspace_id}/candidate-decisions/quick-viability",
    summary="Registrar viabilidade rápida sem excluir o candidato",
)
def record_quick_viability(
    workspace_id: str,
    req: QuickViabilityRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    state = _decision_state_response(
        lambda: service.decision_service.record_quick_viability(
            db, workspace_id, req.candidate_id, req.status, req.reason, actor=req.actor
        )
    )
    return service.decision_service.state_payload(state)


@router.post(
    "/{workspace_id}/candidate-decisions/semantic-triage",
    summary="Registrar triagem semântica revisionada",
)
def record_semantic_triage(
    workspace_id: str,
    req: SemanticTriageRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    state = _decision_state_response(
        lambda: service.decision_service.record_semantic_triage(
            db,
            workspace_id,
            req.candidate_id,
            req.result,
            req.rationale,
            req.referential_revision,
            actor=req.actor,
        )
    )
    return service.decision_service.state_payload(state)


@router.post(
    "/{workspace_id}/candidate-decisions/disposition",
    summary="Registrar disposição reversível do usuário",
)
def set_candidate_disposition(
    workspace_id: str,
    req: CandidateDispositionRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    state = _decision_state_response(
        lambda: service.decision_service.set_user_disposition(
            db,
            workspace_id,
            req.candidate_id,
            req.disposition,
            req.reason,
            req.actor,
            req.referential_revision,
        )
    )
    return service.decision_service.state_payload(state)


@router.post(
    "/{workspace_id}/candidate-decisions/analysis-lifecycle",
    summary="Atualizar ciclo de análise independente da evidência",
)
def set_candidate_analysis_lifecycle(
    workspace_id: str,
    req: AnalysisLifecycleRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    state = _decision_state_response(
        lambda: service.decision_service.set_analysis_lifecycle(
            db,
            workspace_id,
            req.candidate_id,
            req.status,
            req.reason,
            actor=req.actor,
            referential_revision=req.referential_revision,
        )
    )
    return service.decision_service.state_payload(state)


@router.post(
    "/{workspace_id}/candidate-decisions/evidence-eligibility",
    summary="Registrar elegibilidade de evidência revisionada",
)
def set_candidate_evidence_eligibility(
    workspace_id: str,
    req: EvidenceEligibilityRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    state = _decision_state_response(
        lambda: service.decision_service.set_evidence_eligibility(
            db,
            workspace_id,
            req.candidate_id,
            req.status,
            req.reason,
            req.referential_revision,
            actor=req.actor,
        )
    )
    return service.decision_service.state_payload(state)


@router.post(
    "/{workspace_id}/candidate-decisions/referential-revision",
    summary="Avançar a revisão do referencial e marcar resultados obsoletos",
)
def advance_candidate_referential_revision(
    workspace_id: str,
    req: ReferentialRevisionRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    states = _decision_state_response(
        lambda: service.decision_service.advance_referential_revision(
            db, workspace_id, req.referential_revision
        )
    )
    return [service.decision_service.state_payload(state) for state in states]


@router.get("/{workspace_id}/cohorts", summary="Listar coortes de pesquisa do workspace")
def list_research_cohorts(
    workspace_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        cohorts = service.decision_service.list_cohorts(db, workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [
        {
            "id": cohort.id,
            "workspace_id": cohort.workspace_id,
            "name": cohort.name,
            "description": cohort.description,
            "created_by": cohort.created_by,
            "referential_revision": cohort.referential_revision,
            "created_at": cohort.created_at,
            "updated_at": cohort.updated_at,
            "candidate_ids": service.decision_service.get_cohort_candidate_ids(db, cohort.id),
        }
        for cohort in cohorts
    ]


@router.post("/{workspace_id}/cohorts", summary="Criar coorte de pesquisa sem alterar elegibilidade")
def create_research_cohort(
    workspace_id: str,
    req: CreateResearchCohortRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        cohort = service.decision_service.create_cohort(
            db,
            workspace_id,
            req.name,
            req.candidate_ids,
            description=req.description,
            created_by=req.created_by,
            referential_revision=req.referential_revision,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "id": cohort.id,
        "workspace_id": cohort.workspace_id,
        "name": cohort.name,
        "description": cohort.description,
        "created_by": cohort.created_by,
        "referential_revision": cohort.referential_revision,
        "candidate_ids": service.decision_service.get_cohort_candidate_ids(db, cohort.id),
    }


@router.post(
    "/{workspace_id}/cohorts/{cohort_id}/members",
    summary="Adicionar candidato à coorte de pesquisa",
)
def add_research_cohort_member(
    workspace_id: str,
    cohort_id: str,
    req: AddResearchCohortMemberRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        cohort = service.decision_service.get_cohort(db, cohort_id)
        if cohort.workspace_id != workspace_id:
            raise ValueError("Cohort não pertence ao workspace")
        member = service.decision_service.add_to_cohort(
            db, cohort_id, req.candidate_id, added_by=req.added_by
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"cohort_id": member.cohort_id, "candidate_id": member.candidate_id, "position": member.position}


@router.delete(
    "/{workspace_id}/cohorts/{cohort_id}/members/{candidate_id}",
    summary="Remover candidato da coorte de pesquisa",
)
def remove_research_cohort_member(
    workspace_id: str,
    cohort_id: str,
    candidate_id: int,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        cohort = service.decision_service.get_cohort(db, cohort_id)
        if cohort.workspace_id != workspace_id:
            raise ValueError("Cohort não pertence ao workspace")
        removed = service.decision_service.remove_from_cohort(db, cohort_id, candidate_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"removed": removed}


@router.get(
    "/{workspace_id}/cohorts/{cohort_id}/download-files",
    summary="Baixar arquivos da coorte de pesquisa",
)
def download_research_cohort_files(
    workspace_id: str,
    cohort_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        cohort = service.decision_service.get_cohort(db, cohort_id)
        if cohort.workspace_id != workspace_id:
            raise ValueError("Cohort não pertence ao workspace")
        result = service.decision_service.download_cohort_zip(db, cohort_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if result is None:
        raise HTTPException(status_code=404, detail="Nenhum arquivo encontrado na coorte")
    content, filename = result
    return Response(content=content, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/{workspace_id}/frozen-reports", summary="Congelar a amostra exata de um relatório")
def freeze_research_report(
    workspace_id: str,
    req: FreezeReportSampleRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        report = service.decision_service.freeze_report_sample(
            db,
            workspace_id,
            req.candidate_ids,
            exclusion_reasons=req.exclusion_reasons,
            referential_revision=req.referential_revision,
            created_by=req.created_by,
            metric=req.metric,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return service.decision_service.get_frozen_report(db, report.id)


@router.get("/{workspace_id}/frozen-reports/{report_id}", summary="Ler amostra congelada de um relatório")
def get_frozen_research_report(
    workspace_id: str,
    report_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    try:
        report = service.decision_service.get_frozen_report(db, report_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if report["workspace_id"] != workspace_id:
        raise HTTPException(status_code=404, detail="Relatório não encontrado")
    return report

@router.patch("/{workspace_id}/criteria", summary="Editar critérios de busca do Workspace")
def update_criteria(
    workspace_id: str,
    req: UpdateCriteriaRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.update_criteria(db, workspace_id, req.criterios)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return ws

@router.post("/{workspace_id}/evaluate-batch", summary="Executar triagem IA em bloco")
def evaluate_batch(
    workspace_id: str,
    req: EvaluateBatchRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")

    evaluated = service.evaluate_batch(
        db=db,
        workspace_id=workspace_id,
        candidate_ids=req.candidate_ids,
        limit=req.limit
    )
    return evaluated

@router.post("/{workspace_id}/flag", summary="Sinalizar candidato (👍 / 👎)")
def flag_candidate(
    workspace_id: str,
    req: FlagCandidateRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    cand = service.flag_candidate(
        db=db,
        workspace_id=workspace_id,
        candidate_id=req.candidate_id,
        user_flag=req.user_flag
    )
    if not cand:
        raise HTTPException(status_code=404, detail="Candidato não encontrado")
    return cand

@router.post("/{workspace_id}/rerank", summary="Obter candidatos na ordem natural de busca PNCP")
def rerank_workspace(
    workspace_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")

    reranked = service.rerank_workspace(db, workspace_id)
    return reranked

class AgentTaskRequest(BaseModel):
    instruction: str
    autonomous_candidate_id: Optional[int] = None

class WorkspaceChatRequest(BaseModel):
    candidate_id: Optional[int] = None
    autonomous_candidate_id: Optional[int] = None
    message: str
    conversation_id: Optional[str] = None
    show_reasoning: bool = False


_CANDIDATE_REFERENCE = re.compile(r"(?<![\w-])@(?:candidate-)?\d+\b", re.IGNORECASE)


def _candidate_reference_from_message(message: str) -> Optional[str]:
    """Extract the first stable candidate reference from explicit user intent."""
    match = _CANDIDATE_REFERENCE.search(message or "")
    return match.group(0) if match else None

class TurnInputRequest(BaseModel):
    """Generic answer for a live supported agent interaction."""

    checkpoint_id: str = Field(..., min_length=1, max_length=200)
    answer: Optional[str] = Field(default=None, max_length=2_000)
    resposta: Optional[str] = Field(default=None, max_length=2_000)
    freeform_response: Optional[str] = Field(default=None, max_length=2_000)
    selected_option_ids: Optional[List[str]] = Field(default=None, max_length=20)

    def resolved_answer(self) -> Optional[str]:
        if self.answer is not None:
            return self.answer
        return self.resposta if self.resposta is not None else self.freeform_response


def _workspace_turn_or_404(db: Session, workspace_id: str, turn_id: str) -> WorkspaceTurn:
    turn = db.query(WorkspaceTurn).filter_by(
        id=turn_id,
        workspace_id=workspace_id,
    ).one_or_none()
    if turn is None:
        raise HTTPException(status_code=404, detail="Turn não encontrado")
    return turn


def _restart_limited_detail() -> str:
    return (
        "Esta interação não pode ser retomada após o reinício do processo; "
        "o estado vivo do agente não está disponível. Inicie um novo turno."
    )


async def _cancel_workspace_turn(
    workspace_id: str,
    turn_id: str,
    db: Session,
):
    turn = _workspace_turn_or_404(db, workspace_id, turn_id)
    if turn.outcome_status not in {"running", "awaiting_input", "waiting_for_input"}:
        raise HTTPException(status_code=409, detail="O turno já foi finalizado.")
    control = turn_execution_registry.get(turn_id)
    if control is None:
        raise HTTPException(status_code=409, detail=_restart_limited_detail())
    await control.cancel()
    TurnActivityService(db).finish_turn(
        workspace_id,
        turn_id,
        status="stopped",
        conversation_id=turn.conversation_id,
    )
    return {"turn_id": turn_id, "status": "stopped"}


async def _answer_workspace_turn(
    workspace_id: str,
    turn_id: str,
    req: TurnInputRequest,
    db: Session,
):
    turn = _workspace_turn_or_404(db, workspace_id, turn_id)
    control = turn_execution_registry.get(turn_id)
    if control is None:
        if turn.outcome_status in {"running", "awaiting_input", "waiting_for_input"}:
            raise HTTPException(status_code=409, detail=_restart_limited_detail())
        raise HTTPException(status_code=409, detail="O turno não está aguardando entrada.")
    if turn.outcome_status not in {"running", "awaiting_input", "waiting_for_input"}:
        raise HTTPException(status_code=409, detail="O turno não está aguardando entrada.")
    accepted = await control.answer(
        req.checkpoint_id,
        req.resolved_answer(),
        selected_option_ids=req.selected_option_ids,
        freeform_response=req.freeform_response,
    )
    if not accepted:
        raise HTTPException(
            status_code=409,
            detail="A interação não está mais aguardando esta resposta.",
        )
    return {"turn_id": turn_id, "status": "accepted"}


@router.post("/{workspace_id}/turns/{turn_id}/cancel", summary="Cancelar um turno ativo")
async def cancel_workspace_turn(
    workspace_id: str,
    turn_id: str,
    db: Session = Depends(get_db),
):
    return await _cancel_workspace_turn(workspace_id, turn_id, db)


@router.post("/{workspace_id}/turns/{turn_id}/input", summary="Responder a uma interação ativa")
async def answer_workspace_turn(
    workspace_id: str,
    turn_id: str,
    req: TurnInputRequest,
    db: Session = Depends(get_db),
):
    return await _answer_workspace_turn(workspace_id, turn_id, req, db)


# Short aliases keep the generic turn controls usable by older clients.
router.add_api_route(
    "/{workspace_id}/turn/{turn_id}/cancel",
    cancel_workspace_turn,
    methods=["POST"],
    include_in_schema=False,
)
router.add_api_route(
    "/{workspace_id}/turn/{turn_id}/input",
    answer_workspace_turn,
    methods=["POST"],
    include_in_schema=False,
)

@router.post("/{workspace_id}/agent-task", summary="Executar instrução em linguagem natural pelo Agente")
async def run_agent_task(
    workspace_id: str,
    req: AgentTaskRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    """Compatibility endpoint backed by the same AGY runtime as regular chat.

    The prototype's endpoint is retained for clients that still render its
    ``step``/``message`` log shape, but it no longer bypasses conversation
    leases, durable turns, safe activity projection, or AGY continuation.
    """
    ws = service.get_workspace(db, workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    conversation = service.get_conversation(db, workspace_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    try:
        lease = acquire_workspace_lease(service, db, workspace_id, conversation.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    activity = TurnActivityService(db)
    turn_id = activity.start_turn(workspace_id, conversation_id=conversation.id)
    turn_execution_registry.register(workspace_id, turn_id)
    events: list[dict[str, Any]] = []
    response_text: list[str] = []
    turn_status = "completed"

    def append_compat_event(agent_event, activity_row) -> None:
        nonlocal turn_status
        safe = public_agent_event_payload(agent_event)
        if activity_row.turn_id == turn_id:
            if agent_event.event_type is AgentEventType.ERROR:
                turn_status = "failed"
            elif agent_event.event_type is AgentEventType.CHECKPOINT:
                turn_status = "awaiting_input"
            elif (
                agent_event.event_type is AgentEventType.PIPELINE_STEP
                and agent_event.payload.get("status") in {"cancelled", "stopped"}
            ):
                turn_status = "stopped"

        if agent_event.event_type is AgentEventType.MESSAGE:
            message = safe.get("text") or ""
            if message:
                response_text.append(message)
        elif agent_event.event_type is AgentEventType.CHECKPOINT:
            message = safe.get("pergunta") or "O agente aguarda uma decisão."
        elif agent_event.event_type is AgentEventType.ERROR:
            message = "A execução encontrou um erro."
        elif agent_event.event_type is AgentEventType.TOOL_CALL:
            message = f"Executando {safe.get('tool_name', 'ferramenta')}."
        elif agent_event.event_type is AgentEventType.TOOL_RESULT:
            message = f"{safe.get('tool_name', 'Ferramenta')} concluída."
        elif agent_event.event_type is AgentEventType.PIPELINE_STEP:
            message = f"Etapa {safe.get('step', 'pipeline')}: {safe.get('status', 'progress')}."
        else:
            message = "O agente atualizou o raciocínio."
        events.append({
            "step": agent_event.event_type.value,
            "message": message,
            "activity": {
                **safe,
                "turn_id": activity_row.turn_id,
                "activity_id": activity_row.id,
                "sequence": activity_row.sequence,
            },
        })

    try:
        await lease.start()
        from app.services.maestro_agent import MaestroAgentService

        async for agent_event in MaestroAgentService().stream_run(
            _workspace_agent_context(
                ws,
                req.instruction,
                conversation=conversation,
                db=db,
                service=service,
                turn_id=turn_id,
                autonomous_candidate_id=req.autonomous_candidate_id,
            ),
            db=db,
        ):
            activity_row = activity.record_event(
                workspace_id,
                turn_id,
                agent_event,
                conversation_id=conversation.id,
            )
            append_compat_event(agent_event, activity_row)
        if response_text:
            events.append({
                "step": "completed",
                "message": "Execução concluída.",
                "result": "".join(response_text),
            })
        return {"events": events}
    finally:
        control = turn_execution_registry.get(turn_id)
        if control is not None and control.cancel_requested:
            turn_status = "stopped"
        activity.finish_turn(
            workspace_id,
            turn_id,
            status=turn_status,
            conversation_id=conversation.id,
        )
        turn_execution_registry.unregister(turn_id)
        await lease.close()

def _workspace_agent_context(
    ws,
    message: str,
    candidate_id: Optional[int] = None,
    conversation=None,
    turn_id: Optional[str] = None,
    *,
    db: Optional[Session] = None,
    service: Optional[WorkspaceService] = None,
    autonomous_candidate_id: Optional[int] = None,
):
    from app.domain.agent_contract import AgentInputContext

    try:
        criterios = json.loads(ws.criterios_json) if ws.criterios_json else {}
    except (TypeError, json.JSONDecodeError):
        criterios = {}
    metadata = {"conversation_id": conversation.id} if conversation else {}
    if db is not None and service is not None:
        at_reference = _candidate_reference_from_message(message)
        workspace_context = service.build_workspace_turn_context(
            db,
            ws.id,
            at_reference=at_reference,
            selected_candidate_id=candidate_id,
            autonomous_candidate_id=autonomous_candidate_id,
        )
        metadata["workspace_context"] = workspace_context
    return AgentInputContext(
        workspace_id=ws.id,
        workspace_type=ws.modo_operacao or "pesquisa_precos",
        descricao_necessidade=ws.descricao_necessidade,
        criterios=criterios,
        maestro_instructions=ws.maestro_instructions or "",
        user_message=(
            f"{message}\n\nFoque no candidato selecionado: {candidate_id}."
            if candidate_id is not None else message
        ),
        session_id=conversation.sdk_conversation_id if conversation else ws.sdk_conversation_id,
        metadata={**metadata, **({"turn_id": turn_id} if turn_id else {})},
    )


def _validate_workspace_agent_conversation(ws, conversation) -> None:
    from app.services.maestro_agent import validate_saved_agent_conversation_id

    saved_id = conversation.sdk_conversation_id if conversation else ws.sdk_conversation_id
    try:
        validate_saved_agent_conversation_id(saved_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{workspace_id}/chat", summary="Chat com o agente do workspace")
async def workspace_chat(
    workspace_id: str,
    req: WorkspaceChatRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    if ws.sdk_conversation_id:
        from app.services.maestro_agent import validate_saved_agent_conversation_id
        try:
            validate_saved_agent_conversation_id(ws.sdk_conversation_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    conversation = service.get_conversation(db, workspace_id, req.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    _validate_workspace_agent_conversation(ws, conversation)

    from app.domain.agent_contract import AgentEventType
    from app.services.maestro_agent import MaestroAgentService

    try:
        lease = acquire_workspace_lease(service, db, workspace_id, conversation.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    activity = TurnActivityService(db)
    turn_id = activity.start_turn(
        workspace_id,
        conversation_id=conversation.id,
    )
    turn_execution_registry.register(workspace_id, turn_id)
    turn_status = "completed"
    text = []
    try:
        await lease.start()
        async for event in MaestroAgentService().stream_run(
            _workspace_agent_context(
                ws,
                req.message,
                req.candidate_id,
                conversation,
                db=db,
                service=service,
                turn_id=turn_id,
                autonomous_candidate_id=req.autonomous_candidate_id,
            ),
            db=db,
        ):
            activity.record_event(workspace_id, turn_id, event)
            if event.event_type is AgentEventType.ERROR:
                turn_status = "failed"
                raise HTTPException(
                    status_code=502,
                    detail=public_runtime_error_message(event.payload.get("mensagem")),
                )
            if (
                event.event_type is AgentEventType.PIPELINE_STEP
                and event.payload.get("status") in {"cancelled", "stopped"}
            ):
                turn_status = "stopped"
            elif event.event_type is AgentEventType.CHECKPOINT:
                turn_status = "awaiting_input"
            elif (
                event.event_type is AgentEventType.PIPELINE_STEP
                and event.payload.get("step") == "agent_run"
                and event.payload.get("status") == "completed"
            ):
                turn_status = "completed"
            if event.event_type is AgentEventType.CHECKPOINT:
                activity.mark_awaiting_input(
                    workspace_id,
                    turn_id,
                    conversation_id=conversation.id,
                )
            if event.event_type is AgentEventType.MESSAGE:
                text.append(event.payload.get("text", ""))
        return {"response": "".join(text)}
    finally:
        control = turn_execution_registry.get(turn_id)
        if control is not None and control.cancel_requested:
            turn_status = "stopped"
        activity.finish_turn(workspace_id, turn_id, status=turn_status)
        turn_execution_registry.unregister(turn_id)
        await lease.close()

@router.post("/{workspace_id}/chat/stream", summary="Chat streaming via SSE")
async def workspace_chat_stream(
    workspace_id: str,
    req: WorkspaceChatRequest,
    request: Request = None,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    """
    SSE streaming version of the chat endpoint.
    Streams thought, tool_call, tool_result, pipeline_step, message, and error events.
    """
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    if ws.sdk_conversation_id:
        from app.services.maestro_agent import validate_saved_agent_conversation_id
        try:
            validate_saved_agent_conversation_id(ws.sdk_conversation_id)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    conversation = service.get_conversation(db, workspace_id, req.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    _validate_workspace_agent_conversation(ws, conversation)

    try:
        lease = acquire_workspace_lease(service, db, workspace_id, conversation.id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    activity = TurnActivityService(db)
    turn_id = activity.start_turn(
        workspace_id,
        conversation_id=conversation.id,
    )
    turn_execution_registry.register(workspace_id, turn_id)
    from app.services.e2e_agent import resolve_e2e_agent_service
    e2e_agent = resolve_e2e_agent_service(request) if request is not None else None

    async def chat_event_generator() -> AsyncGenerator[dict, None]:
        from app.services.maestro_agent import MaestroAgentService

        turn_status = "completed"
        stream_exhausted = False
        try:
            agent_service = e2e_agent or MaestroAgentService()
            async for event in agent_service.stream_run(
                _workspace_agent_context(
                    ws,
                    req.message,
                    req.candidate_id,
                    conversation,
                    db=db,
                    service=service,
                    turn_id=turn_id,
                    autonomous_candidate_id=req.autonomous_candidate_id,
                ),
                db=db,
            ):
                activity_row = activity.record_event(
                    workspace_id,
                    turn_id,
                    event,
                    conversation_id=conversation.id,
                )
                parent_event = activity_row.turn_id == turn_id
                if parent_event and event.event_type is AgentEventType.ERROR:
                    turn_status = "failed"
                elif parent_event and event.event_type is AgentEventType.CHECKPOINT:
                    turn_status = "awaiting_input"
                    activity.mark_awaiting_input(
                        workspace_id,
                        turn_id,
                        conversation_id=conversation.id,
                    )
                elif parent_event and (
                    event.event_type is AgentEventType.PIPELINE_STEP
                    and event.payload.get("status") in {"cancelled", "stopped"}
                ):
                    turn_status = "stopped"
                elif parent_event and (
                    event.event_type is AgentEventType.PIPELINE_STEP
                    and event.payload.get("step") == "agent_run"
                    and event.payload.get("status") == "completed"
                ):
                    turn_status = "completed"
                payload = public_agent_event_payload(event)
                if req.show_reasoning and event.event_type is AgentEventType.THOUGHT:
                    reasoning_text = event.payload.get("text")
                    if isinstance(reasoning_text, str) and reasoning_text.strip():
                        payload["text"] = reasoning_text[:8_000]
                payload.update({
                    "turn_id": turn_id,
                    "activity_id": activity_row.id,
                    "step_id": activity_row.step_id,
                    "sequence": activity_row.sequence,
                    "created_at": activity_row.created_at.isoformat() if activity_row.created_at else None,
                })
                target_turn = activity_row.turn
                payload.update({
                    "trajectory_id": target_turn.trajectory_id,
                    "parent_turn_id": target_turn.parent_turn_id,
                    "trajectory_kind": target_turn.trajectory_kind,
                    "trajectory_label": target_turn.trajectory_label,
                })
                yield {"event": event.event_type.value,
                       "data": json.dumps(payload, ensure_ascii=False)}
            stream_exhausted = True
        except asyncio.CancelledError:
            turn_status = "stopped"
            raise
        finally:
            if not stream_exhausted and turn_status == "completed":
                turn_status = "stopped"
            control = turn_execution_registry.get(turn_id)
            if control is not None and control.cancel_requested:
                turn_status = "stopped"
            activity.finish_turn(
                workspace_id,
                turn_id,
                status=turn_status,
                conversation_id=conversation.id,
            )
            turn_execution_registry.unregister(turn_id)

    return EventSourceResponse(
        leased_event_stream(lease, chat_event_generator()),
        media_type="text/event-stream",
    )


@router.get(
    "/{workspace_id}/activity",
    summary="Obter atividade segura persistida dos turns do workspace",
)
def get_workspace_activity(
    workspace_id: str,
    turn_id: Optional[str] = Query(default=None),
    conversation_id: Optional[str] = Query(default=None),
    limit: int = Query(default=500, ge=1, le=1000),
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    conversation = service.get_conversation(
        db, workspace_id, conversation_id, create_default=False
    ) if conversation_id else service.get_conversation(
        db, workspace_id, None, create_default=False
    )
    if conversation_id and conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    resolved_conversation_id = conversation.id if conversation is not None else conversation_id
    activity_service = TurnActivityService(db)
    rows = activity_service.list_activity(
        workspace_id,
        turn_id=turn_id,
        conversation_id=resolved_conversation_id,
        limit=limit,
    )
    turns = activity_service.list_turns(
        workspace_id,
        turn_id=turn_id,
        conversation_id=resolved_conversation_id,
        limit=limit,
    )
    return {
        "conversation_id": resolved_conversation_id or ws.sdk_conversation_id,
        "turn_id": turn_id,
        "turns": [serialize_turn(turn) for turn in turns],
        "activity": [serialize_activity(row) for row in rows],
    }

@router.get("/{workspace_id}/chat", summary="Obter histórico de mensagens e sdk_conversation_id do chat do workspace")
def get_workspace_chat(
    workspace_id: str,
    conversation_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    
    conversation = service.get_conversation(db, workspace_id, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    chats = service.get_workspace_chat_history(db, workspace_id, conversation.id)
    return {
        "conversation_id": conversation.id,
        "sdk_conversation_id": conversation.sdk_conversation_id,
        "messages": chats
    }

@router.put("/{workspace_id}/chat", summary="Salvar ou substituir o histórico de mensagens e atualizar sdk_conversation_id")
def save_workspace_chat(
    workspace_id: str,
    req: SaveWorkspaceChatRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    ws = service.get_workspace(db, workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")

    saved_chats = service.save_workspace_chat_history(
        db=db,
        workspace_id=workspace_id,
        messages=req.messages,
        sdk_conversation_id=req.sdk_conversation_id,
        conversation_id=req.conversation_id,
    )

    if saved_chats is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")

    conversation = service.get_conversation(db, workspace_id, req.conversation_id)

    return {
        "conversation_id": conversation.id,
        "sdk_conversation_id": conversation.sdk_conversation_id,
        "messages": saved_chats
    }


@router.get(
    "/{workspace_id}/conversations/{conversation_id}/chat",
    summary="Obter o histórico de uma conversa",
)
def get_conversation_chat(
    workspace_id: str,
    conversation_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    conversation = service.get_conversation(
        db, workspace_id, conversation_id, create_default=False
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return {
        "conversation_id": conversation.id,
        "sdk_conversation_id": conversation.sdk_conversation_id,
        "messages": service.get_workspace_chat_history(
            db, workspace_id, conversation.id
        ),
    }


@router.put(
    "/{workspace_id}/conversations/{conversation_id}/chat",
    summary="Salvar o histórico de uma conversa",
)
def save_conversation_chat(
    workspace_id: str,
    conversation_id: str,
    req: SaveWorkspaceChatRequest,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service),
):
    conversation = service.get_conversation(
        db, workspace_id, conversation_id, create_default=False
    )
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    saved_chats = service.save_workspace_chat_history(
        db=db,
        workspace_id=workspace_id,
        messages=req.messages,
        sdk_conversation_id=req.sdk_conversation_id,
        conversation_id=conversation_id,
    )
    conversation = service.get_conversation(
        db, workspace_id, conversation_id, create_default=False
    )
    return {
        "conversation_id": conversation.id,
        "sdk_conversation_id": conversation.sdk_conversation_id,
        "messages": saved_chats,
    }


@router.get("/{workspace_id}/candidate/{candidate_id}", summary="Obter detalhes de metadados e arquivos de um candidato")
def get_candidate_detail(
    workspace_id: str,
    candidate_id: int,
    fetch_files: bool = Query(default=False, description="Se true, inclui listagem de anexos"),
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    detail = service.get_candidate_detail(db, workspace_id, candidate_id, fetch_files=fetch_files)
    if not detail:
        raise HTTPException(status_code=404, detail="Candidato ou metadados não encontrados")
    return detail

@router.get("/{workspace_id}/download-all-files", summary="Baixar e compactar (ZIP) todos os arquivos anexos dos candidatos")
def download_all_files_zip(
    workspace_id: str,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    result = service.download_all_files_zip(db, workspace_id)
    if not result:
        raise HTTPException(status_code=404, detail="Nenhum arquivo encontrado para os candidatos deste workspace")
    
    zip_bytes, filename = result
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        }
    )

@router.get("/{workspace_id}/candidate/{candidate_id}/download-files", summary="Baixar e compactar (ZIP) todos os arquivos anexos de uma contratação")
def download_candidate_files_zip(
    workspace_id: str,
    candidate_id: int,
    db: Session = Depends(get_db),
    service: WorkspaceService = Depends(get_workspace_service)
):
    result = service.download_candidate_files_zip(db, workspace_id, candidate_id)
    if not result:
        raise HTTPException(status_code=404, detail="Nenhum arquivo encontrado para esta contratação")
    
    zip_bytes, filename = result
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        }
    )


# Schemas para Relatório de Síntese Consolidado (Fase 3 - Art. 23)
class ReportPreviewRequest(BaseModel):
    candidate_ids: Optional[List[int]] = None
    metrica_referencia: str = Field(default="mediana", description="mediana ou media")
    observacoes_usuario: Optional[str] = None
    frozen_report_id: Optional[str] = None
    referential_revision: Optional[str] = Field(
        default=None, description="Revisão referencial das avaliações de comparabilidade"
    )
    homologated_search_exhausted: bool = Field(
        default=False,
        description="Permite fallback explícito para preços estimados após esgotar homologados",
    )
    objective: str = Field(
        default="neutral",
        description="neutral, upper, lower, bounded ou exploratory",
    )
    objective_threshold: Optional[float] = None
    objective_referential_revision: Optional[str] = None

class ReportExportRequest(BaseModel):
    candidate_ids: Optional[List[int]] = None
    metrica_referencia: str = Field(default="mediana", description="mediana ou media")
    observacoes_usuario: Optional[str] = None
    format: str = Field(default="excel", description="excel, pdf, ou json")
    frozen_report_id: Optional[str] = None
    referential_revision: Optional[str] = Field(
        default=None, description="Revisão referencial das avaliações de comparabilidade"
    )
    homologated_search_exhausted: bool = Field(
        default=False,
        description="Permite fallback explícito para preços estimados após esgotar homologados",
    )
    objective: str = Field(
        default="neutral",
        description="neutral, upper, lower, bounded ou exploratory",
    )
    objective_threshold: Optional[float] = None
    objective_referential_revision: Optional[str] = None

@router.post("/{workspace_id}/relatorio/preview", summary="Gerar prévia do Relatório Consolidado de Pesquisa de Mercado (Art. 23)")
async def report_preview(
    workspace_id: str,
    req: ReportPreviewRequest,
    db: Session = Depends(get_db)
):
    from app.services.report_service import ReportService
    service = ReportService()
    try:
        data = await service.obter_dados_relatorio_consolidado(
            db=db,
            workspace_id=workspace_id,
            candidate_ids=req.candidate_ids,
            metrica_ref=req.metrica_referencia,
            observacoes_usuario=req.observacoes_usuario,
            frozen_report_id=req.frozen_report_id,
            referential_revision=req.referential_revision,
            homologated_search_exhausted=req.homologated_search_exhausted,
            objective=req.objective,
            objective_threshold=req.objective_threshold,
            objective_referential_revision=req.objective_referential_revision,
        )
        return data
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao gerar prévia do relatório: {e}")

@router.post("/{workspace_id}/relatorio/export", summary="Exportar o Relatório Consolidado (Excel .xlsx 3 abas, PDF ou JSON)")
async def report_export(
    workspace_id: str,
    req: ReportExportRequest,
    db: Session = Depends(get_db)
):
    from app.services.report_service import ReportService
    service = ReportService()
    try:
        data = await service.obter_dados_relatorio_consolidado(
            db=db,
            workspace_id=workspace_id,
            candidate_ids=req.candidate_ids,
            metrica_ref=req.metrica_referencia,
            observacoes_usuario=req.observacoes_usuario,
            frozen_report_id=req.frozen_report_id,
            referential_revision=req.referential_revision,
            homologated_search_exhausted=req.homologated_search_exhausted,
            objective=req.objective,
            objective_threshold=req.objective_threshold,
            objective_referential_revision=req.objective_referential_revision,
        )
        fmt = (req.format or "excel").lower()

        if fmt == "excel":
            excel_stream = service.gerar_planilha_excel(data)
            filename = f"Relatorio_Pesquisa_Mercado_{workspace_id[:8]}.xlsx"
            return Response(
                content=excel_stream.getvalue(),
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'}
            )
        elif fmt == "pdf":
            pdf_stream = service.gerar_relatorio_pdf(data)
            filename = f"Relatorio_Pesquisa_Mercado_{workspace_id[:8]}.pdf"
            return Response(
                content=pdf_stream.getvalue(),
                media_type="application/pdf",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'}
            )
        elif fmt == "json":
            json_bytes = json.dumps(data, ensure_ascii=False, indent=2, default=str).encode("utf-8")
            filename = f"Relatorio_Pesquisa_Mercado_{workspace_id[:8]}.json"
            return Response(
                content=json_bytes,
                media_type="application/json",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'}
            )
        else:
            raise HTTPException(status_code=400, detail=f"Formato de exportação '{req.format}' inválido. Use excel, pdf ou json.")
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.exception("Erro ao exportar relatorio:")
        raise HTTPException(status_code=500, detail=f"Erro ao exportar relatório: {e}")

