import logging
import json
import asyncio
import re
import unicodedata
from uuid import uuid4
from typing import (
    Annotated,
    Any,
    AsyncGenerator,
    Dict,
    List,
    Literal,
    Optional,
    Sequence,
    TYPE_CHECKING,
)
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session, sessionmaker
from starlette.responses import FileResponse, StreamingResponse

from app.api.execution_dependencies import get_authorization_policy, get_execution_context
from app.candidate_dossier.errors import (
    CandidateDossierNotFound,
    ProjectionBudgetExceeded,
    ReferentialRevisionConflict,
)
from app.db.session import get_db
from app.domain.agent_contract import AgentEvent, AgentEventType
from app.investigation.contracts import InvestigationLifecycleStatus
from app.services.candidate_decision_service import CandidateDecisionService
from app.services.turn_activity import (
    TurnActivityService,
    public_agent_event_payload,
    serialize_activity,
    serialize_turn,
)
from app.services.turn_control import turn_execution_registry
from app.services.turn_steering import (
    TurnSteeringService,
    serialize_queue_admission,
)
from app.services.workspace_trajectory import (
    event_sdk_trajectory_id,
    event_trajectory_relation,
)
from app.workspace_core.errors import (
    AnalysisCriteriaConflict,
    AnalysisCriteriaNotFound,
    CandidateNavigationNotFound,
    ReferentialDraftConflict,
)
from app.workspace_core.execution import (
    AuthorizationDenied,
    AuthorizationPolicy,
    ExecutionContext,
)
from app.workspace_core.referential import ReferentialRevisionService
from app.workspace_core.referential_sources import ENTRY_REFERENCE_STORAGE_ROOT

if TYPE_CHECKING:
    from app.candidate_dossier.cases import CandidateDossierCases
    from app.entry_preparation.confirmation import EntryReferenceService
    from app.entry_preparation.initial_discovery import InitialDiscoveryService, InitialDiscoveryWaker
    from app.investigation.cases import InvestigationCases
    from app.investigation.projection import InvestigationProjectionService
    from app.price_research.cases import PriceResearchCases
    from app.price_research.issued_report_cases import IssuedReportCases
    from app.procurement.acquisition import ProcurementAcquisition
    from app.services.scheduler import HydrationCoordinator
    from app.services.workspace_context_service import WorkspaceContextService
    from app.services.workspace_document_download import WorkspaceDocumentDownloadService
    from app.services.workspace_document_export import WorkspaceDocumentExportService
    from app.services.document_export_artifact_client import DocumentExportArtifactClient
    from app.workspace_core.cases import (
        AgentTurnCases,
        CandidateDecisionCases,
        CandidateNavigationCases,
        ConversationCases,
        ResearchCohortCases,
        WorkspaceBrowserCases,
        WorkspaceLifecycleCases,
    )
    from app.workspace_core.retention import ConversationRetentionPort
    from app.workspace_core.referential_sources import ReferentialSourceCases
    from app.workspace_core.service import WorkspaceCoreService
else:
    CandidateDossierCases = Any
    EntryReferenceService = Any
    InitialDiscoveryService = Any
    InitialDiscoveryWaker = Any
    InvestigationCases = Any
    InvestigationProjectionService = Any
    PriceResearchCases = Any
    IssuedReportCases = Any
    ProcurementAcquisition = Any
    HydrationCoordinator = Any
    WorkspaceContextService = Any
    WorkspaceDocumentDownloadService = Any
    WorkspaceDocumentExportService = Any
    DocumentExportArtifactClient = Any
    AgentTurnCases = Any
    CandidateDecisionCases = Any
    CandidateNavigationCases = Any
    ConversationCases = Any
    ConversationRetentionPort = Any
    ResearchCohortCases = Any
    WorkspaceCoreService = Any
    WorkspaceBrowserCases = Any
    WorkspaceLifecycleCases = Any
    ReferentialSourceCases = Any

logger = logging.getLogger(__name__)

from app.api.execution_dependencies import require_active_workspace

router = APIRouter(prefix="/api/workspace", tags=["Workspace"], dependencies=[Depends(require_active_workspace)])


def acquire_workspace_lease(*args, **kwargs):
    from app.services.conversation_lease import acquire_workspace_lease as _acquire_workspace_lease

    return _acquire_workspace_lease(*args, **kwargs)


def leased_event_stream(*args, **kwargs):
    from app.services.conversation_lease import leased_event_stream as _leased_event_stream

    return _leased_event_stream(*args, **kwargs)


def lease_guarded_events(*args, **kwargs):
    from app.services.conversation_lease import lease_guarded_events as _lease_guarded_events

    return _lease_guarded_events(*args, **kwargs)


def normalize_focus_packet(*args, **kwargs):
    from app.candidate_dossier.models import normalize_focus_packet as _normalize_focus_packet

    return _normalize_focus_packet(*args, **kwargs)


def focus_packet_candidate_id(*args, **kwargs):
    from app.candidate_dossier.models import focus_packet_candidate_id as _focus_packet_candidate_id

    return _focus_packet_candidate_id(*args, **kwargs)


def ArchiveManifestQuery(*args, **kwargs):
    from app.candidate_dossier.models import ArchiveManifestQuery as _ArchiveManifestQuery

    return _ArchiveManifestQuery(*args, **kwargs)


def InvestigationFinishRequest(*args, **kwargs):
    from app.investigation.models import InvestigationFinishRequest as _InvestigationFinishRequest

    return _InvestigationFinishRequest(*args, **kwargs)


# Pydantic Schemas for Requests
class CreateWorkspaceRequest(BaseModel):
    descricao_necessidade: str
    criterios: Dict[str, Any]
    max_pncp_results: int = Field(default=200, ge=10, le=2000)
    tipo_busca: str = Field(default="editais", description="editais, atas, ou ambos")
    estimated_value_min: Optional[float] = None
    estimated_value_max: Optional[float] = None

class UpdateCriteriaRequest(BaseModel):
    criterios: Dict[str, Any]


class ReferentialConfirmationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_revision: str = Field(min_length=1)
    command_id: str = Field(min_length=1, max_length=128, pattern=r"^\S+$")
    descricao_necessidade: str
    criterios: Dict[str, Any]


class SaveAnalysisCriteriaRequest(BaseModel):
    text: str
    expected_version: int = Field(ge=0, strict=True)


class ResearchCapabilityRequest(BaseModel):
    modo_operacao: str


class WorkspaceBrowserEditalRow(BaseModel):
    kind: Literal["edital"]
    candidate_id: int
    numero_controle_pncp: str
    title: Optional[str] = None
    objeto: Optional[str] = None
    orgao_nome: Optional[str] = None
    local: Optional[str] = None
    modalidade: Optional[str] = None
    valor_estimado: Optional[float] = None
    valor_homologado: Optional[float] = None
    sigiloso: bool = False
    data_atualizacao: Optional[str] = None
    position: int
    pncp_url: Optional[str] = None
    base_state: str


class WorkspaceBrowserAtaRow(BaseModel):
    kind: Literal["ata"]
    candidate_id: int
    numero_controle_pncp: str
    ata_pncp_id: str
    numero_ata: Optional[str] = None
    data_atualizacao: Optional[str] = None
    orgao_nome: Optional[str] = None
    local: Optional[str] = None
    permite_adesao: Optional[bool] = None
    objeto: Optional[str] = None
    parent_summary: WorkspaceBrowserEditalRow
    resource_state: str
    metadata_source: str
    pncp_url: Optional[str] = None
    source_url: Optional[str] = None
    position: int


class WorkspaceBrowserTarget(BaseModel):
    found: bool
    hidden_by_filter: bool
    position: Optional[int] = None
    page_offset: Optional[int] = None


class WorkspaceBrowserResponse(BaseModel):
    view: Literal["editais", "atas"]
    rows: List[WorkspaceBrowserEditalRow | WorkspaceBrowserAtaRow]
    total: int
    total_candidates: int
    total_atas: int
    offset: int
    limit: int
    next_offset: Optional[int] = None
    target: Optional[WorkspaceBrowserTarget] = None


class WorkspaceBrowserReference(BaseModel):
    candidate_id: int
    title: Optional[str] = None
    numero_controle_pncp: str
    reference: str
    ata_pncp_id: Optional[str] = None
    ata_numero: Optional[str] = None


class WorkspaceBrowserReferencesResponse(BaseModel):
    results: List[WorkspaceBrowserReference]
    total: int
    offset: int
    limit: int
    next_offset: Optional[int] = None


class CandidateBaseError(BaseModel):
    reason: str
    retryable: bool


class CandidateBaseSummary(BaseModel):
    candidate_id: int
    numero_controle_pncp: str
    title: Optional[str] = None
    objeto: Optional[str] = None
    orgao_nome: Optional[str] = None
    local: Optional[str] = None
    modalidade: Optional[str] = None
    valor_estimado: Optional[float] = None
    valor_homologado: Optional[float] = None
    sigiloso: bool = False
    data_atualizacao: Optional[str] = None


class CandidatePrepareBaseResponse(BaseModel):
    candidate_id: int
    ready: bool
    base_state: str
    candidate_summary: CandidateBaseSummary
    error: Optional[CandidateBaseError] = None


class CandidateAtaFilesResponse(BaseModel):
    candidate_id: int
    ata_pncp_id: str
    files: List[Dict[str, Any]]
    state: str
    freshness: Optional[Dict[str, Any]] = None
    total_count: int
    included_count: int
    omitted_count: int
    next_cursor: Optional[str] = None
    errors: Dict[str, str] = Field(default_factory=dict)


class FinishInvestigationRequest(BaseModel):
    status: InvestigationLifecycleStatus
    completion_reason: str = Field(..., min_length=1)

    @field_validator("status")
    @classmethod
    def validate_terminal_status(
        cls, value: InvestigationLifecycleStatus
    ) -> InvestigationLifecycleStatus:
        if value is InvestigationLifecycleStatus.OPEN:
            raise ValueError("finish exige um lifecycle terminal")
        return value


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



class WorkspaceChatSchema(BaseModel):
    id: Optional[int] = None
    candidate_id: Optional[int] = None
    role: str
    content: str
    client_message_id: Optional[str] = Field(default=None, max_length=160)
    delivery_state: Optional[str] = Field(default=None, max_length=32)
    turn_id: Optional[str] = Field(default=None, max_length=120)
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class EntrySourceManifestSchema(BaseModel):
    source_id: str
    name: str
    sha256: str
    type: str
    size_bytes: int
    coverage: Dict[str, Any] | None = None
    warning: str | None = None
    relative_path: str


class EntryReferenceItemSchema(BaseModel):
    """Read confirmed rows without applying the rules of today's proposal writer."""
    model_config = ConfigDict(extra="forbid")

    item_key: str
    numero: int | str
    descricao: str
    unidade: str | None = None
    quantidade: float | None = None
    source_refs: List[str] = Field(default_factory=list)
    base_oficial: Dict[str, str] | None = None
    incluir_na_pesquisa: bool = True
    confirmacao_excepcional: bool = False


class LegacyEntryReferenceItemSchema(EntryReferenceItemSchema):
    # Required here so only persisted rows carrying this field use the legacy shape.
    especificacao: str | None


class EntryReferenceBaseSchema(BaseModel):
    schema_version: Literal[1]
    itens: List[LegacyEntryReferenceItemSchema | EntryReferenceItemSchema]
    fonte_ids: List[str]
    intencao_inicial: str | None = None


class EntryReferenceProjectionSchema(BaseModel):
    schema_version: Literal[1]
    workspace_id: str
    referential_revision: str
    descricao_necessidade: str
    objeto: str
    sinonimos_tecnicos: List[str]
    lacunas: List[str]
    entry_reference: EntryReferenceBaseSchema
    sources: List[EntrySourceManifestSchema]
    sources_unavailable: bool = False



class ConversationTitleRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        # Keep the API error as a normal 422 while sharing the same title
        # normalization rules as direct service callers.
        from app.workspace_core.service import WorkspaceCoreService as _WorkspaceCoreService

        return _WorkspaceCoreService.validate_conversation_title(value)

# Dependencies
def get_candidate_decision_service() -> CandidateDecisionService:
    return CandidateDecisionService()


def get_procurement_acquisition():
    from app.procurement.acquisition import get_procurement_acquisition as _get_procurement_acquisition

    return _get_procurement_acquisition()


def get_hydration_coordinator():
    from app.api.hydration_endpoints import get_hydration_coordinator as _get_hydration_coordinator

    return _get_hydration_coordinator()


def get_workspace_core(request: Request, db: Session = Depends(get_db)) -> WorkspaceCoreService:
    from app.services.ingestion import IngestionService
    from app.hydration_gateway import (
        record_candidate_commit_wake,
        wake_after_candidate_commit,
    )
    from app.workspace_core.service import WorkspaceCoreService as _WorkspaceCoreService

    runtime = getattr(request.app.state, "maestro_agui_runtime", None)
    return _WorkspaceCoreService(
        conversation_active=runtime.conversation_active if runtime else None,
        ingestion_service=IngestionService(db_session=db),
        candidate_commit_notifier=wake_after_candidate_commit,
        candidate_commit_recorder=record_candidate_commit_wake,
    )


def get_workspace_context_service(
    decisions: CandidateDecisionService = Depends(get_candidate_decision_service),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
) -> WorkspaceContextService:
    from app.services.workspace_context_service import WorkspaceContextService as _WorkspaceContextService

    return _WorkspaceContextService(
        decision_service=decisions,
        authorization_policy=policy,
    )


def get_candidate_dossier_cases(
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
    decisions: CandidateDecisionService = Depends(get_candidate_decision_service),
) -> CandidateDossierCases:
    from app.candidate_dossier.cases import CandidateDossierCases as _CandidateDossierCases

    return _CandidateDossierCases(policy=policy, decision_service=decisions)


def get_document_download_service(
    core: WorkspaceCoreService = Depends(get_workspace_core),
) -> WorkspaceDocumentDownloadService:
    from app.services.workspace_document_download import (
        WorkspaceDocumentDownloadService as _WorkspaceDocumentDownloadService,
    )

    return _WorkspaceDocumentDownloadService(workspace_core=core)


def get_document_export_service() -> WorkspaceDocumentExportService:
    from app.core.config import settings
    from app.services.workspace_document_export import WorkspaceDocumentExportService

    return WorkspaceDocumentExportService(
        max_candidates=settings.DOWNLOAD_EXPORT_MAX_CANDIDATES,
        dispatch_claim_seconds=settings.DOWNLOAD_EXPORT_LEASE_SECONDS,
    )


def get_document_export_artifact_client() -> DocumentExportArtifactClient:
    from app.services.document_export_artifact_client import DocumentExportArtifactClient

    return DocumentExportArtifactClient()


def _short_session_factory(db: Session):
    """Derive request-local short sessions and leave the request session idle."""
    if db.in_transaction():
        db.rollback()
    return sessionmaker(bind=db.get_bind(), expire_on_commit=False)


def get_referential_service(
    decisions: CandidateDecisionService = Depends(get_candidate_decision_service),
) -> ReferentialRevisionService:
    return ReferentialRevisionService(decisions)


def get_analysis_criteria_cases(
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
    referentials: ReferentialRevisionService = Depends(get_referential_service),
):
    from app.workspace_core.analysis_criteria import AnalysisCriteriaCases

    return AnalysisCriteriaCases(policy, referentials)


def get_initial_discovery_service() -> InitialDiscoveryService:
    from app.entry_preparation.initial_discovery import build_initial_discovery_service

    return build_initial_discovery_service()


def get_initial_discovery_waker() -> InitialDiscoveryWaker:
    from app.entry_preparation.initial_discovery import initial_discovery_waker

    return initial_discovery_waker


def get_entry_reference_service() -> EntryReferenceService:
    from app.workspace_core.referential_sources import EntryReferenceService as _EntryReferenceService

    return _EntryReferenceService(storage_root=ENTRY_REFERENCE_STORAGE_ROOT)


def get_referential_source_cases(
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
    service: EntryReferenceService = Depends(get_entry_reference_service),
) -> ReferentialSourceCases:
    from app.workspace_core.referential_sources import ReferentialSourceCases as _ReferentialSourceCases

    return _ReferentialSourceCases(policy, service)


def get_price_report_cases(
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
    referentials: ReferentialRevisionService = Depends(get_referential_service),
) -> PriceResearchCases:
    from app.price_research.cases import PriceResearchCases as _PriceResearchCases
    from app.services.price_evidence_service import PriceEvidenceService
    from app.services.report_service import ReportService

    evidence = PriceEvidenceService()
    return _PriceResearchCases(
        evidence,
        policy,
        referentials,
        reports=ReportService(price_evidence_service=evidence),
    )


def get_issued_report_cases(
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
) -> IssuedReportCases:
    from app.price_research.issued_report_cases import IssuedReportCases as _IssuedReportCases

    return _IssuedReportCases(policy)


def get_investigation_cases(
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
) -> InvestigationCases:
    from app.investigation.cases import InvestigationCases as _InvestigationCases

    return _InvestigationCases(policy)


def get_workspace_cases(
    core: WorkspaceCoreService = Depends(get_workspace_core),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
    referentials: ReferentialRevisionService = Depends(get_referential_service),
    procurement: ProcurementAcquisition = Depends(get_procurement_acquisition),
) -> WorkspaceLifecycleCases:
    from app.workspace_core.cases import WorkspaceLifecycleCases as _WorkspaceLifecycleCases

    return _WorkspaceLifecycleCases(
        core,
        policy,
        referentials,
        procurement_acquisition=procurement,
    )


def get_workspace_browser_cases(
    core: WorkspaceCoreService = Depends(get_workspace_core),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
    procurement: ProcurementAcquisition = Depends(get_procurement_acquisition),
) -> WorkspaceBrowserCases:
    from app.workspace_core.cases import WorkspaceBrowserCases as _WorkspaceBrowserCases

    return _WorkspaceBrowserCases(core, policy, procurement)


def get_candidate_navigation_cases(
    core: WorkspaceCoreService = Depends(get_workspace_core),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
    procurement: ProcurementAcquisition = Depends(get_procurement_acquisition),
) -> CandidateNavigationCases:
    from app.workspace_core.cases import CandidateNavigationCases as _CandidateNavigationCases

    return _CandidateNavigationCases(core, policy, procurement)


def get_conversation_retention(
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
) -> ConversationRetentionPort:
    from app.investigation.retention import InvestigationConversationRetention
    from app.price_research.retention import PriceResearchAdmittedStateAdapter
    from app.workspace_core.read_ports import WorkspaceCoreReadPort

    return InvestigationConversationRetention(
        PriceResearchAdmittedStateAdapter(),
        workspace_reads=WorkspaceCoreReadPort(policy),
    )


def get_conversation_cases(
    core: WorkspaceCoreService = Depends(get_workspace_core),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
    retention: ConversationRetentionPort = Depends(get_conversation_retention),
) -> ConversationCases:
    from app.workspace_core.cases import ConversationCases as _ConversationCases

    return _ConversationCases(core, policy, retention)


def get_agent_turn_cases(
    core: WorkspaceCoreService = Depends(get_workspace_core),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
) -> AgentTurnCases:
    from app.workspace_core.cases import AgentTurnCases as _AgentTurnCases

    return _AgentTurnCases(core, policy)


def get_investigation_projection_service(
    request: Request,
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
    price_research: PriceResearchCases = Depends(get_price_report_cases),
    workspaces: WorkspaceLifecycleCases = Depends(get_workspace_cases),
    conversations: ConversationCases = Depends(get_conversation_cases),
    turns: AgentTurnCases = Depends(get_agent_turn_cases),
    context_service: WorkspaceContextService = Depends(get_workspace_context_service),
) -> InvestigationProjectionService:
    def trajectory_history(db, context, workspace_id, conversation_id):
        from anyio import from_thread
        from app.services.maestro_agui_runtime import ProductScope

        from app.api.agui_endpoints import get_product_runtime

        runtime = get_product_runtime(request)
        scope = ProductScope(
            workspace_id, conversation_id, context, policy,
            sessionmaker(bind=db.get_bind(), expire_on_commit=False),
            workspaces, conversations, turns, context_service,
        )
        # The synchronous projection runs in a FastAPI worker; AGY stays on
        # the same event loop as the product runtime and its existing lock.
        return from_thread.run(runtime.trajectory_history, scope)

    from app.investigation.projection import InvestigationProjectionService as _InvestigationProjectionService

    return _InvestigationProjectionService(
        policy, price_research=price_research, trajectory_history=trajectory_history,
    )


def get_candidate_decision_cases(
    decisions: CandidateDecisionService = Depends(get_candidate_decision_service),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
    referentials: ReferentialRevisionService = Depends(get_referential_service),
) -> CandidateDecisionCases:
    from app.workspace_core.cases import CandidateDecisionCases as _CandidateDecisionCases

    return _CandidateDecisionCases(decisions, policy, referentials)


def get_research_cohort_cases(
    decisions: CandidateDecisionService = Depends(get_candidate_decision_service),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
) -> ResearchCohortCases:
    from app.workspace_core.cases import ResearchCohortCases as _ResearchCohortCases

    return _ResearchCohortCases(decisions, policy)




def _raise_case_error(exc: Exception, *, not_found: bool = False) -> None:
    if isinstance(exc, AuthorizationDenied):
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc
    if isinstance(exc, ReferentialDraftConflict):
        raise HTTPException(status_code=409, detail={"code": exc.code}) from exc
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=404 if not_found else 422, detail=str(exc)) from exc
    raise exc


@router.get(
    "/{workspace_id}/browser",
    response_model=WorkspaceBrowserResponse,
    summary="Listar browser local de Editais ou Atas",
)
def get_workspace_browser(
    workspace_id: str,
    view: Literal["editais", "atas"] = Query(...),
    q: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    target_candidate_id: Optional[int] = Query(default=None),
    target_ata_pncp_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    browser: WorkspaceBrowserCases = Depends(get_workspace_browser_cases),
):
    try:
        return browser.page(
            db,
            context,
            workspace_id,
            view=view,
            q=q,
            limit=limit,
            offset=offset,
            target_candidate_id=target_candidate_id,
            target_ata_pncp_id=target_ata_pncp_id,
        )
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found="não encontrado" in str(exc))


@router.get(
    "/{workspace_id}/browser/references",
    response_model=WorkspaceBrowserReferencesResponse,
    summary="Pesquisar referências locais de contratações e atas",
)
def get_workspace_browser_references(
    workspace_id: str,
    q: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    browser: WorkspaceBrowserCases = Depends(get_workspace_browser_cases),
):
    try:
        return browser.references(
            db,
            context,
            workspace_id,
            q=q,
            limit=limit,
            offset=offset,
        )
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found="não encontrado" in str(exc))


@router.get("/{workspace_id}/investigations", summary="Listar Investigations do Workspace")
def list_investigations(
    workspace_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    projections: InvestigationProjectionService = Depends(get_investigation_projection_service),
):
    try:
        return projections.list_investigations(
            db,
            context,
            workspace_id=workspace_id,
        )
    except AuthorizationDenied as exc:
        _raise_case_error(exc)


@router.post(
    "/{workspace_id}/candidate/{candidate_id}/prepare-base",
    response_model=CandidatePrepareBaseResponse,
    summary="Preparar metadados-base de uma contratação canônica",
)
def prepare_candidate_base(
    workspace_id: str,
    candidate_id: int,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    navigation: CandidateNavigationCases = Depends(get_candidate_navigation_cases),
):
    try:
        return navigation.prepare_base(
            db,
            context,
            workspace_id,
            candidate_id,
        )
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    except CandidateNavigationNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        _raise_case_error(exc)


@router.get(
    "/{workspace_id}/candidate/{candidate_id}/ata-files",
    response_model=CandidateAtaFilesResponse,
    summary="Listar arquivos paginados de uma ata vinculada ao candidato",
)
def get_candidate_ata_files(
    workspace_id: str,
    candidate_id: int,
    ata_pncp_id: str = Query(..., min_length=1),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    dossier_cases: CandidateDossierCases = Depends(get_candidate_dossier_cases),
):
    try:
        return dossier_cases.ata_files_page(
            db,
            context,
            workspace_id,
            candidate_id,
            ata_pncp_id=ata_pncp_id,
            limit=limit,
            cursor=cursor,
        )
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    except CandidateDossierNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        _raise_case_error(exc)


@router.get(
    "/{workspace_id}/investigation-trajectories/{trajectory_id}",
    summary="Inspecionar trajetória de Investigation",
)
def inspect_investigation_trajectory(
    workspace_id: str,
    trajectory_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    projections: InvestigationProjectionService = Depends(get_investigation_projection_service),
):
    try:
        return projections.trajectory_inspection_by_id(
            db,
            context,
            workspace_id=workspace_id,
            trajectory_id=trajectory_id,
        )
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found=isinstance(exc, ValueError))


@router.get(
    "/{workspace_id}/investigations/{investigation_id}/artifact",
    summary="Projetar Research Artifact read-only",
)
def get_investigation_research_artifact(
    workspace_id: str,
    investigation_id: str,
    scope_snapshot_id: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    projections: InvestigationProjectionService = Depends(get_investigation_projection_service),
):
    try:
        return projections.research_artifact(
            db,
            context,
            workspace_id=workspace_id,
            investigation_id=investigation_id,
            scope_snapshot_id=scope_snapshot_id,
        )
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found=isinstance(exc, ValueError))


@router.post(
    "/{workspace_id}/investigations/{investigation_id}/finish",
    summary="Finalizar ou cancelar uma Investigation",
)
def finish_investigation(
    workspace_id: str,
    investigation_id: str,
    req: FinishInvestigationRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    investigations: InvestigationCases = Depends(get_investigation_cases),
):
    try:
        return investigations.finish(
            db,
            context,
            InvestigationFinishRequest(
                workspace_id=workspace_id,
                investigation_id=investigation_id,
                status=req.status,
                completion_reason=req.completion_reason,
            ),
        )
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    except ValueError as exc:
        _raise_case_error(
            exc,
            not_found="não encontrada" in str(exc).lower(),
        )


@router.post("", summary="Criar um novo Workspace")
def create_workspace(
    req: CreateWorkspaceRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
):
    try:
        workspace = cases.create(
            db,
            context,
            descricao_necessidade=req.descricao_necessidade,
            criterios=req.criterios,
            max_pncp_results=req.max_pncp_results,
            tipo_busca=req.tipo_busca,
            estimated_value_min=req.estimated_value_min,
            estimated_value_max=req.estimated_value_max,
        )
        return jsonable_encoder(workspace, exclude={"sdk_conversation_id", "sdk_storage_path", "hitl_state_json"})
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)


def _authorize_entry_workspace(
    context: ExecutionContext,
    policy: AuthorizationPolicy,
    workspace_id: str,
    action: str,
) -> None:
    try:
        if context.workspace_id != workspace_id:
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        policy.authorize(context, action=action, workspace_id=workspace_id)
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)


def _require_entry_workspace(context: ExecutionContext, workspace_id: str) -> None:
    if context.workspace_id != workspace_id:
        _raise_case_error(ValueError("ExecutionContext não corresponde ao workspace solicitado"))


@router.get(
    "/{workspace_id}/initial-discovery",
    summary="Consultar a descoberta inicial do Workspace",
)
def get_initial_discovery(
    workspace_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    discovery: InitialDiscoveryService = Depends(get_initial_discovery_service),
    discovery_waker: InitialDiscoveryWaker = Depends(get_initial_discovery_waker),
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    _authorize_entry_workspace(context, policy, workspace_id, "workspace.read")
    try:
        snapshot = discovery.snapshot(db, workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if snapshot["status"] in {"pending", "running"}:
        background_tasks.add_task(discovery_waker.wake, workspace_id)
    return snapshot


@router.post(
    "/{workspace_id}/initial-discovery/retry",
    summary="Retentar a descoberta inicial do Workspace",
)
def retry_initial_discovery(
    workspace_id: str,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    discovery: InitialDiscoveryService = Depends(get_initial_discovery_service),
    discovery_waker: InitialDiscoveryWaker = Depends(get_initial_discovery_waker),
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    _authorize_entry_workspace(context, policy, workspace_id, "workspace.candidates.discover")
    try:
        receipt = discovery.retry(db, workspace_id)
        snapshot = discovery.snapshot(db, workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if receipt.discovery_status == "pending":
        background_tasks.add_task(discovery_waker.wake, workspace_id)
    return snapshot


@router.get(
    "/{workspace_id}/entry-reference",
    response_model=EntryReferenceProjectionSchema,
    summary="Consultar a base de entrada confirmada do Workspace",
)
def get_entry_reference(
    workspace_id: str,
    referential_revision: str | None = None,
    db: Session = Depends(get_db),
    cases: ReferentialSourceCases = Depends(get_referential_source_cases),
    context: ExecutionContext = Depends(get_execution_context),
):
    _require_entry_workspace(context, workspace_id)
    try:
        return cases.projection(db, context, workspace_id, referential_revision)
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "code": "entry_reference_invalid",
                "message": "A base de entrada persistida não pôde ser lida.",
                "retryable": False,
            },
        ) from exc


@router.get("/{workspace_id}/referential-edit/sources", summary="Consultar fontes disponíveis para edição")
def get_referential_edit_sources(
    workspace_id: str,
    referential_revision: str | None = None,
    db: Session = Depends(get_db),
    cases: ReferentialSourceCases = Depends(get_referential_source_cases),
    context: ExecutionContext = Depends(get_execution_context),
):
    _require_entry_workspace(context, workspace_id)
    try:
        return cases.catalog_for_edit(db, context, workspace_id, referential_revision)
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=500, detail={"code": "entry_reference_invalid"}) from exc


@router.get(
    "/{workspace_id}/entry-sources/{source_id}",
    summary="Baixar uma fonte final confirmada do Workspace",
)
def get_entry_source(
    workspace_id: str,
    source_id: str,
    referential_revision: str | None = None,
    db: Session = Depends(get_db),
    cases: ReferentialSourceCases = Depends(get_referential_source_cases),
    context: ExecutionContext = Depends(get_execution_context),
):
    _require_entry_workspace(context, workspace_id)
    try:
        _, path, manifest = cases.open_source(db, context, workspace_id, source_id, referential_revision)
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "code": "entry_source_invalid",
                "message": "A fonte final não pôde ser validada.",
                "retryable": False,
            },
        ) from exc
    media_type = "application/pdf" if manifest.get("type") == "pdf" else "application/octet-stream"
    return FileResponse(
        path=path,
        filename=str(manifest.get("name") or "fonte"),
        media_type=media_type,
    )

@router.patch("/{workspace_id}/auto-triage", summary="Endpoint legado de auto-triagem aposentado")
def toggle_auto_triage(
    workspace_id: str,
    payload: Dict[str, Any],
):
    raise HTTPException(status_code=410, detail="Triagem automática legada aposentada")

@router.patch("/{workspace_id}/llm-batch", summary="Endpoint legado de triagem LLM em lote aposentado")
def toggle_llm_batch(
    workspace_id: str,
    payload: Dict[str, Any],
):
    raise HTTPException(status_code=410, detail="Triagem automática legada aposentada")


@router.get("s", summary="Listar todos os Workspaces")
def list_workspaces(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
):
    try:
        return jsonable_encoder(cases.list(db, context, limit=limit, offset=offset), exclude={"sdk_conversation_id", "sdk_storage_path", "hitl_state_json"})
    except AuthorizationDenied as exc:
        _raise_case_error(exc)


def _purge_workspace_trash():
    from app.db.session import SessionLocal
    from app.workspace_core.trash import purge_expired
    db = SessionLocal()
    try:
        purge_expired(db)
    finally:
        db.close()


@router.get("s/trash", summary="Listar Workspaces na lixeira")
def get_workspace_trash(
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    from app.workspace_core.trash import list_trash
    try:
        policy.authorize(context, action="workspace.list_trash")
        rows = list_trash(db)
        visible = []
        for row in rows:
            try:
                policy.authorize(context, action="workspace.read", workspace_id=row["id"])
            except AuthorizationDenied:
                continue
            visible.append(row)
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    background_tasks.add_task(_purge_workspace_trash)
    return visible


def _change_workspace_trash(db, context, policy, workspace_id, *, restore):
    from app.db.workspace_models import Workspace
    from app.services.workspace_activity import acquire_workspace_activity, workspace_busy_message
    from app.workspace_core.trash import (
        WorkspaceBusyError, WorkspaceNotFoundError, move_to_trash, restore_from_trash,
    )
    try:
        policy.authorize(context, action="workspace.restore" if restore else "workspace.delete", workspace_id=workspace_id)
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    if db.get(Workspace, workspace_id) is None:
        raise HTTPException(404, "Workspace não encontrado")
    guard = acquire_workspace_activity(workspace_id, exclusive=True)
    if guard is None:
        raise HTTPException(409, workspace_busy_message(workspace_id))
    try:
        maestro_guard = acquire_workspace_activity(workspace_id, exclusive=True, maestro=True)
        if maestro_guard is None:
            raise HTTPException(409, "Conclua ou cancele o turno do Maestro antes de alterar a lixeira.")
        try:
            try:
                (restore_from_trash if restore else move_to_trash)(db, workspace_id)
                db.commit()
            except WorkspaceNotFoundError as exc:
                db.rollback()
                raise HTTPException(404, "Workspace não encontrado") from exc
            except WorkspaceBusyError as exc:
                db.rollback()
                raise HTTPException(409, str(exc)) from exc
            except Exception:
                db.rollback()
                raise
        finally:
            maestro_guard.close()
    finally:
        guard.close()
    return Response(status_code=204)


@router.delete("/{workspace_id}", status_code=204)
def trash_workspace(workspace_id: str, db: Session = Depends(get_db), context: ExecutionContext = Depends(get_execution_context), policy: AuthorizationPolicy = Depends(get_authorization_policy)):
    return _change_workspace_trash(db, context, policy, workspace_id, restore=False)


@router.post("/{workspace_id}/restore", status_code=204)
def restore_workspace(workspace_id: str, db: Session = Depends(get_db), context: ExecutionContext = Depends(get_execution_context), policy: AuthorizationPolicy = Depends(get_authorization_policy)):
    return _change_workspace_trash(db, context, policy, workspace_id, restore=True)

@router.get("/{workspace_id}", summary="Obter um Workspace pelo ID")
def get_workspace(
    workspace_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
):
    try:
        ws = cases.get(db, context, workspace_id)
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    get_hydration_coordinator().wake(
        reason="workspace_opened",
        active_workspace_id=workspace_id,
    )
    return jsonable_encoder(ws, exclude={"sdk_conversation_id", "sdk_storage_path", "hitl_state_json"})


def _conversation_payload(conversation):
    """Expose only the durable conversation resource fields to the UI."""
    return {
        "id": conversation.id,
        "workspace_id": conversation.workspace_id,
        "title": conversation.title,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
    }


@router.get("/{workspace_id}/conversations", summary="Listar conversas duráveis do workspace")
def list_workspace_conversations(
    workspace_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: ConversationCases = Depends(get_conversation_cases),
):
    try:
        conversations = cases.list(db, context, workspace_id)
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found=True)
    if conversations is None:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return [_conversation_payload(item) for item in conversations]


@router.post(
    "/{workspace_id}/conversations",
    status_code=201,
    summary="Criar conversa durável no workspace",
)
def create_workspace_conversation(
    workspace_id: str,
    req: ConversationTitleRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: ConversationCases = Depends(get_conversation_cases),
):
    try:
        conversation = cases.create(db, context, workspace_id, req.title)
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)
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
    context: ExecutionContext = Depends(get_execution_context),
    cases: ConversationCases = Depends(get_conversation_cases),
):
    try:
        conversation = cases.get(
            db, context, workspace_id, conversation_id
        )
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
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
    context: ExecutionContext = Depends(get_execution_context),
    cases: ConversationCases = Depends(get_conversation_cases),
):
    try:
        conversation = cases.rename(
            db, context, workspace_id, conversation_id, req.title
        )
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return _conversation_payload(conversation)


@router.delete(
    "/{workspace_id}/conversations/{conversation_id}",
    summary="Excluir conversa durável",
)
async def delete_workspace_conversation(
    workspace_id: str,
    conversation_id: str,
    request: Request,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: ConversationCases = Depends(get_conversation_cases),
):
    try:
        runtime = getattr(request.app.state, "maestro_agui_runtime", None)
        if runtime is None:
            result = cases.delete(db, context, workspace_id, conversation_id)
        else:
            async with runtime.deletion_guard():
                result = cases.delete(db, context, workspace_id, conversation_id)
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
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

@router.get("/{workspace_id}/candidates", summary="Listar candidatos na ordem natural da descoberta PNCP")
def get_workspace_candidates(
    workspace_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    exclude_discarded: bool = Query(default=False, description="Excluir candidatos descartados pelo Quick Discard"),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
):
    try:
        return cases.list_candidates(
            db,
            context,
            workspace_id,
            limit=limit,
            offset=offset,
            exclude_discarded=exclude_discarded,
        )
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found=True)


@router.get(
    "/{workspace_id}/candidate-decisions",
    summary="Listar dimensões independentes de decisão dos candidatos",
)
def list_candidate_decisions(
    workspace_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: CandidateDecisionCases = Depends(get_candidate_decision_cases),
):
    try:
        return cases.list(db, context, workspace_id)
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found=True)


@router.get(
    "/{workspace_id}/candidate/{candidate_id}/decisions",
    summary="Obter estado e histórico de decisões de um candidato",
)
def get_candidate_decisions(
    workspace_id: str,
    candidate_id: int,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: CandidateDecisionCases = Depends(get_candidate_decision_cases),
):
    try:
        return cases.get(db, context, workspace_id, candidate_id)
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found=True)


def _decision_state_response(call):
    try:
        return call()
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)


@router.post(
    "/{workspace_id}/candidate-decisions/quick-viability",
    summary="Registrar viabilidade rápida sem excluir o candidato",
)
def record_quick_viability(
    workspace_id: str,
    req: QuickViabilityRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: CandidateDecisionCases = Depends(get_candidate_decision_cases),
):
    return _decision_state_response(
        lambda: cases.record_quick_viability(
            db,
            context,
            workspace_id,
            req.candidate_id,
            req.status,
            req.reason,
            client_actor=req.actor,
        )
    )


@router.post(
    "/{workspace_id}/candidate-decisions/semantic-triage",
    summary="Registrar triagem semântica revisionada",
)
def record_semantic_triage(
    workspace_id: str,
    req: SemanticTriageRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: CandidateDecisionCases = Depends(get_candidate_decision_cases),
):
    return _decision_state_response(
        lambda: cases.record_semantic_triage(
            db,
            context,
            workspace_id,
            req.candidate_id,
            req.result,
            req.rationale,
            req.referential_revision,
            client_actor=req.actor,
        )
    )


@router.post(
    "/{workspace_id}/candidate-decisions/disposition",
    summary="Registrar disposição reversível do usuário",
)
def set_candidate_disposition(
    workspace_id: str,
    req: CandidateDispositionRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: CandidateDecisionCases = Depends(get_candidate_decision_cases),
):
    return _decision_state_response(
        lambda: cases.set_disposition(
            db,
            context,
            workspace_id,
            req.candidate_id,
            req.disposition,
            req.reason,
            req.referential_revision,
            client_actor=req.actor,
        )
    )


@router.post(
    "/{workspace_id}/candidate-decisions/analysis-lifecycle",
    summary="Atualizar ciclo de análise independente da evidência",
)
def set_candidate_analysis_lifecycle(
    workspace_id: str,
    req: AnalysisLifecycleRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: CandidateDecisionCases = Depends(get_candidate_decision_cases),
):
    return _decision_state_response(
        lambda: cases.set_analysis_lifecycle(
            db,
            context,
            workspace_id,
            req.candidate_id,
            req.status,
            req.reason,
            req.referential_revision,
            client_actor=req.actor,
        )
    )


@router.post(
    "/{workspace_id}/candidate-decisions/evidence-eligibility",
    summary="Registrar elegibilidade de evidência revisionada",
)
def set_candidate_evidence_eligibility(
    workspace_id: str,
    req: EvidenceEligibilityRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: CandidateDecisionCases = Depends(get_candidate_decision_cases),
):
    return _decision_state_response(
        lambda: cases.set_evidence_eligibility(
            db,
            context,
            workspace_id,
            req.candidate_id,
            req.status,
            req.reason,
            req.referential_revision,
            client_actor=req.actor,
        )
    )


@router.post(
    "/{workspace_id}/candidate-decisions/referential-revision",
    summary="Avançar a revisão do referencial e marcar resultados obsoletos",
)
def advance_candidate_referential_revision(
    workspace_id: str,
    req: ReferentialRevisionRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: CandidateDecisionCases = Depends(get_candidate_decision_cases),
):
    return _decision_state_response(
        lambda: cases.advance_referential(
            db, context, workspace_id, req.referential_revision
        )
    )


@router.get("/{workspace_id}/cohorts", summary="Listar coortes de pesquisa do workspace")
def list_research_cohorts(
    workspace_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: ResearchCohortCases = Depends(get_research_cohort_cases),
):
    try:
        return cases.list(db, context, workspace_id)
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found=True)


@router.post("/{workspace_id}/cohorts", summary="Criar coorte de pesquisa sem alterar elegibilidade")
def create_research_cohort(
    workspace_id: str,
    req: CreateResearchCohortRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: ResearchCohortCases = Depends(get_research_cohort_cases),
):
    try:
        return cases.create(
            db,
            context,
            workspace_id,
            req.name,
            req.candidate_ids,
            description=req.description,
            referential_revision=req.referential_revision,
            client_actor=req.created_by,
        )
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)


@router.post(
    "/{workspace_id}/cohorts/{cohort_id}/members",
    summary="Adicionar candidato à coorte de pesquisa",
)
def add_research_cohort_member(
    workspace_id: str,
    cohort_id: str,
    req: AddResearchCohortMemberRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: ResearchCohortCases = Depends(get_research_cohort_cases),
):
    try:
        return cases.add_member(
            db,
            context,
            workspace_id,
            cohort_id,
            req.candidate_id,
            client_actor=req.added_by,
        )
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)


@router.delete(
    "/{workspace_id}/cohorts/{cohort_id}/members/{candidate_id}",
    summary="Remover candidato da coorte de pesquisa",
)
def remove_research_cohort_member(
    workspace_id: str,
    cohort_id: str,
    candidate_id: int,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: ResearchCohortCases = Depends(get_research_cohort_cases),
):
    try:
        removed = cases.remove_member(
            db, context, workspace_id, cohort_id, candidate_id
        )
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)
    return {"removed": removed}


@router.get(
    "/{workspace_id}/cohorts/{cohort_id}/download-files",
    summary="Baixar arquivos da coorte de pesquisa",
)
def download_research_cohort_files(
    workspace_id: str,
    cohort_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: ResearchCohortCases = Depends(get_research_cohort_cases),
):
    try:
        result = cases.download(db, context, workspace_id, cohort_id)
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found=True)
    if result is None:
        raise HTTPException(status_code=404, detail="Nenhum arquivo encontrado na coorte")
    content, filename = result
    return Response(content=content, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{filename}"'})





@router.get("/{workspace_id}/analysis-criteria")
@router.get("/{workspace_id}/analysis-criteria/{version}")
def get_analysis_criteria(
    workspace_id: str,
    version: int | None = None,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases=Depends(get_analysis_criteria_cases),
):
    try:
        return cases.get(db, context, workspace_id, version=version)
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found=isinstance(exc, AnalysisCriteriaNotFound))


@router.put("/{workspace_id}/analysis-criteria")
def save_analysis_criteria(
    workspace_id: str,
    req: SaveAnalysisCriteriaRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases=Depends(get_analysis_criteria_cases),
):
    try:
        current, _ = cases.save(db, context, workspace_id, text=req.text, expected_version=req.expected_version)
        return current
    except AnalysisCriteriaConflict as exc:
        raise HTTPException(
            status_code=409, detail={"code": exc.code, "current": jsonable_encoder(exc.current)},
        ) from exc
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found=isinstance(exc, AnalysisCriteriaNotFound))


@router.patch("/{workspace_id}/criteria", summary="Editar critérios de busca do Workspace")
def update_criteria(
    workspace_id: str,
    req: UpdateCriteriaRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
):
    try:
        ws = cases.update_criteria(db, context, workspace_id, req.criterios)
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return jsonable_encoder(ws, exclude={"sdk_conversation_id", "sdk_storage_path", "hitl_state_json"})


@router.get("/{workspace_id}/referential-edit", summary="Consultar base de edição do referencial")
def get_referential_edit(
    workspace_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
):
    try:
        result = cases.get_referential_edit(db, context, workspace_id)
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)
    if result is None:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return result


@router.post("/{workspace_id}/referential-revisions/confirm", summary="Confirmar proposta do referencial")
def confirm_referential_proposal(
    workspace_id: str,
    req: ReferentialConfirmationRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
):
    try:
        result = cases.confirm_referential_proposal(
            db, context, workspace_id, command_id=req.command_id,
            expected_base_revision=req.base_revision,
            descricao_necessidade=req.descricao_necessidade, criterios=req.criterios,
        )
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)
    if result is None:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return result


@router.patch(
    "/{workspace_id}/capability",
    summary="Selecionar a capacidade de pesquisa ativa sem recriar o Workspace",
)
def switch_research_capability(
    workspace_id: str,
    req: ResearchCapabilityRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
):
    try:
        workspace = cases.switch_capability(
            db, context, workspace_id, req.modo_operacao
        )
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    return jsonable_encoder(workspace, exclude={"sdk_conversation_id", "sdk_storage_path", "hitl_state_json"})


@router.get(
    "/{workspace_id}/referential-revisions",
    summary="Listar revisões confirmadas e imutáveis do referencial do Workspace",
)
def list_referential_revisions(
    workspace_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
):
    try:
        revisions = cases.referential_revisions(db, context, workspace_id)
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found=True)
    return [
        {
            "revision_id": revision.revision_id,
            "sequence": revision.sequence,
            "descricao_necessidade": revision.descricao_necessidade,
            "criterios": json.loads(revision.criterios_json),
            "confirmed_by": revision.confirmed_by,
            "confirmed_at": revision.confirmed_at,
        }
        for revision in revisions
    ]


@router.post(
    "/{workspace_id}/referential-revisions/confirm-successor",
    summary="Comando legado de confirmação de revisão aposentado",
)
def confirm_referential_successor(
    workspace_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    policy: AuthorizationPolicy = Depends(get_authorization_policy),
    core: WorkspaceCoreService = Depends(get_workspace_core),
    referentials: ReferentialRevisionService = Depends(get_referential_service),
):
    # ADR-014: a retired command has only a transport tombstone.
    try:
        if context.workspace_id not in (None, workspace_id):
            raise ValueError("ExecutionContext não corresponde ao workspace solicitado")
        policy.authorize(context, action="workspace.referential.confirm", workspace_id=workspace_id,
                         resource_kind=None, resource_id=None)
        if core.get_workspace(db, workspace_id) is None:
            raise HTTPException(status_code=404, detail="Workspace não encontrado")
        if referentials.active_revision_id(db, workspace_id) is None:
            raise ValueError("Referencial ainda não possui revisão ativa")
        raise ReferentialDraftConflict("formal_draft_required")
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)


@router.post("/{workspace_id}/evaluate-batch", summary="Endpoint legado de avaliação em lote aposentado")
def evaluate_batch(
    workspace_id: str,
    payload: Dict[str, Any],
):
    raise HTTPException(status_code=410, detail="Triagem automática legada aposentada")

@router.post("/{workspace_id}/rerank", summary="Endpoint legado de reranking aposentado")
def rerank_workspace(
    workspace_id: str,
):
    raise HTTPException(status_code=410, detail="Reranking legado aposentado")


PriceCollectionGoals = dict[str, Annotated[int, Field(strict=True, gt=0)]]


class WorkspaceChatRequest(BaseModel):
    candidate_id: Optional[int] = None
    candidate_ids: List[int] = Field(default_factory=list, max_length=20)
    autonomous_candidate_id: Optional[int] = None
    investigation_id: Optional[str] = None
    price_collection_goals: PriceCollectionGoals = Field(default_factory=dict)
    message: str
    conversation_id: str = Field(min_length=1)
    show_reasoning: bool = False
    client_message_id: str = Field(min_length=1, max_length=160)


_CANDIDATE_REFERENCE = re.compile(r"(?<![\w-])@(?:candidate-)?\d+\b", re.IGNORECASE)


def _candidate_reference_from_message(message: str) -> Optional[str]:
    """Extract the first stable candidate reference from explicit user intent."""
    match = _CANDIDATE_REFERENCE.search(message or "")
    return match.group(0) if match else None


def _candidate_reference_ids_from_message(message: str) -> tuple[int, ...]:
    """Resolve every explicit candidate mention through the same scoped ID path."""
    return tuple(int(match.group(0).lower().removeprefix("@").removeprefix("candidate-"))
                 for match in _CANDIDATE_REFERENCE.finditer(message or ""))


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


class TurnQueueRequest(BaseModel):
    """Durable NORMAL admission for the browser-owned assistant-ui queue."""

    message: str = Field(..., min_length=1, max_length=20_000)
    client_message_id: str = Field(..., min_length=1, max_length=160)
    idempotency_key: Optional[str] = Field(default=None, min_length=1, max_length=160)
    candidate_id: Optional[int] = None
    candidate_ids: List[int] = Field(default_factory=list, max_length=20)
    autonomous_candidate_id: Optional[int] = None
    investigation_id: Optional[str] = Field(default=None, max_length=160)
    show_reasoning: bool = False


def _workspace_turn_or_404(
    cases: AgentTurnCases,
    db: Session,
    context: ExecutionContext,
    workspace_id: str,
    turn_id: str,
) -> dict[str, Any]:
    turn = cases.turn_snapshot(db, context, workspace_id, turn_id)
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
    context: ExecutionContext,
    cases: AgentTurnCases,
):
    turn = _workspace_turn_or_404(cases, db, context, workspace_id, turn_id)
    if turn["outcome_status"] not in {"running", "awaiting_input", "waiting_for_input"}:
        raise HTTPException(status_code=409, detail="O turno já foi finalizado.")
    control = turn_execution_registry.get(turn_id)
    if control is None:
        raise HTTPException(status_code=409, detail=_restart_limited_detail())
    conversation_id = turn.get("conversation_id")
    if conversation_id:
        TurnSteeringService(db).pause_pending(conversation_id)
    await control.cancel()
    return {
        "turn_id": turn_id,
        "status": "cancel_requested",
        "ready_for_next_run": False,
    }


async def _answer_workspace_turn(
    workspace_id: str,
    turn_id: str,
    req: TurnInputRequest,
    db: Session,
    context: ExecutionContext,
    cases: AgentTurnCases,
):
    turn = _workspace_turn_or_404(cases, db, context, workspace_id, turn_id)
    control = turn_execution_registry.get(turn_id)
    if control is None:
        if turn["outcome_status"] in {"running", "awaiting_input", "waiting_for_input"}:
            raise HTTPException(status_code=409, detail=_restart_limited_detail())
        raise HTTPException(status_code=409, detail="O turno não está aguardando entrada.")
    if turn["outcome_status"] not in {"running", "awaiting_input", "waiting_for_input"}:
        raise HTTPException(status_code=409, detail="O turno não está aguardando entrada.")
    _short_session_factory(db)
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


@router.post(
    "/{workspace_id}/turns/{turn_id}/cancel",
    summary="Solicitar cancelamento de um turno ativo",
    status_code=202,
)
async def cancel_workspace_turn(
    workspace_id: str,
    turn_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: AgentTurnCases = Depends(get_agent_turn_cases),
):
    try:
        return await _cancel_workspace_turn(workspace_id, turn_id, db, context, cases)
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc


@router.post("/{workspace_id}/turns/{turn_id}/input", summary="Responder a uma interação ativa")
async def answer_workspace_turn(
    workspace_id: str,
    turn_id: str,
    req: TurnInputRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: AgentTurnCases = Depends(get_agent_turn_cases),
):
    try:
        return await _answer_workspace_turn(workspace_id, turn_id, req, db, context, cases)
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc


@router.post(
    "/{workspace_id}/conversations/{conversation_id}/queue",
    summary="Persistir mensagem NORMAL na fila da conversa",
)
def enqueue_workspace_conversation_message(
    workspace_id: str,
    conversation_id: str,
    req: TurnQueueRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    conversation_cases: ConversationCases = Depends(get_conversation_cases),
):
    try:
        conversation = conversation_cases.get(
            db,
            context,
            workspace_id,
            conversation_id,
        )
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")

    blocking_turn = TurnActivityService(db).latest_root_turn(workspace_id, conversation_id)
    if blocking_turn is None:
        raise HTTPException(status_code=409, detail="A conversa ainda não possui turno para enfileirar.")

    envelope = {
        "message": req.message.strip(),
        "candidate_ids": list(req.candidate_ids),
    }
    if req.candidate_id is not None:
        envelope["candidate_id"] = req.candidate_id
    if req.autonomous_candidate_id is not None:
        envelope["autonomous_candidate_id"] = req.autonomous_candidate_id
    if req.investigation_id:
        envelope["investigation_id"] = req.investigation_id
    if req.show_reasoning:
        envelope["show_reasoning"] = True

    try:
        admission = TurnSteeringService(db).enqueue(
            workspace_id,
            conversation_id,
            blocking_turn.id,
            content=req.message.strip(),
            client_message_id=req.client_message_id,
            idempotency_key=req.idempotency_key or req.client_message_id,
            investigation_id=req.investigation_id,
            envelope=envelope,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return serialize_queue_admission(admission)


@router.get(
    "/{workspace_id}/conversations/{conversation_id}/queue",
    summary="Recuperar fila NORMAL durável da conversa",
)
def get_workspace_conversation_queue(
    workspace_id: str,
    conversation_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    conversation_cases: ConversationCases = Depends(get_conversation_cases),
):
    try:
        conversation = conversation_cases.get(
            db,
            context,
            workspace_id,
            conversation_id,
        )
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")

    rows = TurnSteeringService(db).list_pending_for_conversation(conversation_id)
    blocking_turn = TurnActivityService(db).latest_root_turn(workspace_id, conversation_id)
    return {
        "paused": any(row.status == "paused" for row in rows),
        "blocking_turn": serialize_turn(blocking_turn) if blocking_turn is not None else None,
        "items": [serialize_queue_admission(row) for row in rows],
    }






def _workspace_turn_context(
    ws,
    message: str,
    candidate_id: Optional[int] = None,
    conversation=None,
    turn_id: Optional[str] = None,
    *,
    db: Optional[Session] = None,
    context_service: Optional[WorkspaceContextService] = None,
    execution_context: Optional[ExecutionContext] = None,
    autonomous_candidate_id: Optional[int] = None,
    investigation_id: Optional[str] = None,
    referenced_candidate_ids: Optional[Sequence[int]] = None,
    authorization_policy: Optional[AuthorizationPolicy] = None,
    price_collection_goals: Optional[PriceCollectionGoals] = None,
):
    from app.domain.agent_contract import AgentInputContext

    try:
        criterios = json.loads(ws.criterios_json) if ws.criterios_json else {}
    except (TypeError, json.JSONDecodeError):
        criterios = {}
    metadata = {"conversation_id": conversation.id}
    if price_collection_goals:
        metadata["price_collection_goals"] = dict(price_collection_goals)
    revision_id = getattr(ws, "active_referential_revision", None)
    if revision_id:
        metadata["active_referential_revision"] = revision_id
    if investigation_id:
        metadata["investigation_id"] = investigation_id
    if db is not None and context_service is not None:
        snapshot = context_service.build_maestro_turn_snapshot(
            db, ws.id, message=message, context=execution_context or ExecutionContext.http(ws.id),
            authorization_policy=authorization_policy,
            selected_candidate_id=candidate_id,
            autonomous_candidate_id=autonomous_candidate_id,
            referenced_candidate_ids=(
                *(referenced_candidate_ids or ()),
                *_candidate_reference_ids_from_message(message),
            ),
            investigation_id=investigation_id,
            price_collection_goals=price_collection_goals,
            previous_conversation_revision=getattr(conversation, "last_referential_revision", None),
        )
        metadata["maestro_turn_snapshot"] = snapshot
        canonical_refs = snapshot["turn"]["explicit_candidate_refs"]
        if canonical_refs:
            metadata["referenced_candidate_ids"] = [
                int(ref.removeprefix("@candidate-")) for ref in canonical_refs
            ]
        focus = snapshot["focus"]
        if focus:
            metadata["focused_candidate_id"] = int(focus["candidate_ref"].removeprefix("@candidate-"))
        revision = snapshot["referential"]["revision"]
        if revision:
            metadata["active_referential_revision"] = revision
    elif candidate_id is not None:
        metadata["focused_candidate_id"] = int(candidate_id)
    return AgentInputContext(
        workspace_id=ws.id,
        workspace_type=ws.modo_operacao or "pesquisa_precos",
        descricao_necessidade=ws.descricao_necessidade,
        criterios=criterios,
        maestro_instructions=ws.maestro_instructions or "",
        user_message=message,
        session_id=conversation.sdk_conversation_id,
        metadata={**metadata, **({"turn_id": turn_id} if turn_id else {})},
    )


def _validate_workspace_conversation(conversation) -> None:
    from app.services.maestro_agent import validate_saved_agent_conversation_id

    saved_id = conversation.sdk_conversation_id
    try:
        validate_saved_agent_conversation_id(saved_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def _validated_chat_reference_ids(
    context_service: WorkspaceContextService,
    db: Session,
    workspace_id: str,
    candidate_ids: Sequence[int],
) -> tuple[int, ...]:
    try:
        return context_service.resolve_candidate_ids(db, workspace_id, candidate_ids)
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Referência de candidato não encontrada no Workspace") from exc


_PRICE_GOAL_WORDS = {
    "um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "quatro": 4,
    "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9, "dez": 10,
    "onze": 11, "doze": 12, "treze": 13, "quatorze": 14, "quinze": 15,
    "dezesseis": 16, "dezessete": 17, "dezoito": 18, "dezenove": 19,
    "vinte": 20,
}
_PRICE_GOAL_NUMBER = r"(?:[1-9][0-9]*|" + "|".join(_PRICE_GOAL_WORDS) + ")"


def _normalized_goal_text(value: str) -> str:
    text = unicodedata.normalize("NFKD", value.casefold())
    return " ".join("".join(c for c in text if not unicodedata.combining(c)).split())


def _explicit_price_collection_goals(message: str, targets: dict) -> PriceCollectionGoals:
    """Recognize direct, unambiguous collection requests; leave interpretation to Maestro otherwise."""
    request = re.fullmatch(
        r"(?:por favor,? )?(?:quero|preciso de|busque|pesquise|encontre|obtenha|"
        r"colete|levante|traga|consiga|(?:faca|realize) (?:uma )?pesquisa de precos com) (.+?)[.!]?",
        _normalized_goal_text(message),
    )
    if not request or not targets:
        return {}
    clauses = re.split(r"(?:, ?(?:e )?| e )(?=" + _PRICE_GOAL_NUMBER + r"\b)", request[1])
    goals: PriceCollectionGoals = {}
    for index, clause in enumerate(clauses):
        match = re.fullmatch(
            rf"({_PRICE_GOAL_NUMBER})(?: (precos?|referencias?|observacao|observacoes))?(?: (.+))?",
            clause,
        )
        if not match or (index == 0 and not match[2]):
            return {}
        quantity = _PRICE_GOAL_WORDS.get(match[1])
        if quantity is None:
            try:
                quantity = int(match[1])
            except ValueError:
                return {}
        scope = match[3] or ""
        if scope in {"por item", "por alvo", "para cada item", "para cada alvo",
                     "de cada item", "de cada alvo", "para todos os itens", "para todos os alvos"}:
            references = list(targets)
        elif not scope:
            references = list(targets) if len(targets) == 1 else []
        else:
            scope = re.sub(r"^(?:de|do|da|dos|das|para(?: o| a| os| as)?) ", "", scope)
            references = []
            for reference, target in targets.items():
                name = _normalized_goal_text(target["description"].split("\n\n", 1)[0])
                aliases = {reference, name}
                if name.endswith(("a", "e", "i", "o", "u")):
                    aliases.add(name + "s")
                if target["numero"] is not None:
                    aliases.add(f'item {target["numero"]}')
                if scope in aliases:
                    references.append(reference)
            if len(references) != 1:
                return {}
        if not references or any(ref in goals and goals[ref] != quantity for ref in references):
            return {}
        goals.update({ref: quantity for ref in references})
    return goals


def _validated_price_collection_goals(
    db: Session, workspace_id: str, goals: PriceCollectionGoals, message: str = "",
) -> PriceCollectionGoals:
    """Validate structured user intent or extract a direct explicit quantity request."""
    if not goals and not re.match(
        r"^(?:por favor,? )?(?:quero|preciso de|busque|pesquise|encontre|obtenha|"
        r"colete|levante|traga|consiga|faca|realize)\b",
        _normalized_goal_text(message),
    ):
        return {}
    from app.domain.maestro_acervo import price_research_targets

    referentials = ReferentialRevisionService(CandidateDecisionService())
    revision = referentials.active_revision_id(db, workspace_id)
    if not revision:
        if not goals:
            return {}
        raise HTTPException(status_code=409, detail="Metas exigem referencial confirmado.")
    targets = price_research_targets(workspace_id, referentials.targets(db, workspace_id, revision))
    if not goals:
        return _explicit_price_collection_goals(message, targets)
    references = set(targets)
    if not references or set(goals) - references - {"todos"}:
        raise HTTPException(status_code=422, detail="Meta contém alvo fora da revisão vigente.")
    return {
        reference: goals[reference] if reference in goals else goals["todos"]
        for reference in references if reference in goals or "todos" in goals
    }


def _accumulate_assistant_text(current: str, payload: dict[str, Any]) -> str:
    """Apply the public message snapshot/delta contract to a root answer."""
    text = payload.get("text")
    if not isinstance(text, str):
        text = payload.get("content")
    if not isinstance(text, str):
        return current
    return text if payload.get("delta") is False else current + text


def _finalize_workspace_chat_turn(
    activity_db: Session,
    conversation_cases: ConversationCases,
    execution_context: ExecutionContext,
    workspace_id: str,
    conversation_id: str,
    turn_id: str,
    turn_status: str,
    assistant_text: str,
) -> None:
    """Persist the server-owned root answer and close one durable chat turn."""
    if turn_status in {"completed", "stopped", "failed"} and assistant_text.strip():
        conversation_cases.persist_assistant_turn_message(
            activity_db,
            execution_context,
            workspace_id,
            conversation_id=conversation_id,
            turn_id=turn_id,
            content=assistant_text,
        )
    TurnActivityService(activity_db).finish_turn(
        workspace_id,
        turn_id,
        status=turn_status,
        conversation_id=conversation_id,
    )



@router.post("/{workspace_id}/chat/stream", summary="Chat streaming via SSE")
async def workspace_chat_stream(
    workspace_id: str,
    req: WorkspaceChatRequest,
    request: Request,
    db: Session = Depends(get_db),
    context_service: WorkspaceContextService = Depends(get_workspace_context_service),
    workspace_cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
    conversation_cases: ConversationCases = Depends(get_conversation_cases),
    execution_context: ExecutionContext = Depends(get_execution_context),
    authorization_policy: AuthorizationPolicy = Depends(get_authorization_policy),
):
    """
    SSE streaming version of the chat endpoint.
    Streams thought, tool_call, tool_result, pipeline_step, message, and error events.

    Reasoning deltas share activity identity within a Step; subsequent Steps
    or real tool boundaries retain separate ordered envelopes per trajectory.
    Text and delta/snapshot mode are live opt-in only. Durable activity stores
    safe summaries, so reload cannot reconstruct unsaved reasoning text.
    """
    try:
        ws = workspace_cases.get(db, execution_context, workspace_id)
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    try:
        conversation = conversation_cases.get(
            db, execution_context, workspace_id, req.conversation_id
        )
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc) or "Acesso negado") from exc
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    _validate_workspace_conversation(conversation)
    conversation_id = conversation.id
    canonical_reference_ids = _validated_chat_reference_ids(
        context_service,
        db,
        workspace_id,
        (*req.candidate_ids, *_candidate_reference_ids_from_message(req.message)),
    )
    price_collection_goals = _validated_price_collection_goals(
        db, workspace_id, req.price_collection_goals, req.message,
    )

    try:
        lease = acquire_workspace_lease(
            conversation_cases,
            execution_context,
            db,
            workspace_id,
            conversation_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    activity_sessions = _short_session_factory(db)
    with activity_sessions() as activity_db:
        turn_id = TurnActivityService(activity_db).start_turn(
            workspace_id,
            conversation_id=conversation_id,
            turn_id=lease.token,
        )
        TurnSteeringService(activity_db).bind_root_message(
            workspace_id,
            conversation_id,
            turn_id,
            content=req.message.strip(),
            client_message_id=req.client_message_id,
        )
    turn_execution_registry.register(workspace_id, turn_id)
    agent_context = _workspace_turn_context(
        ws,
        req.message,
        req.candidate_id,
        conversation,
        db=db,
        context_service=context_service,
        execution_context=execution_context,
        turn_id=turn_id,
        autonomous_candidate_id=req.autonomous_candidate_id,
        investigation_id=req.investigation_id,
        referenced_candidate_ids=canonical_reference_ids,
        authorization_policy=authorization_policy,
        price_collection_goals=price_collection_goals,
    )
    if db.in_transaction():
        db.rollback()
    from app.services.e2e_agent import resolve_e2e_agent_service
    e2e_agent = resolve_e2e_agent_service(request)

    async def chat_event_generator() -> AsyncGenerator[dict, None]:
        from app.services.maestro_agent import MaestroAgentService

        turn_status = "completed"
        assistant_text = ""
        stream_exhausted = False
        runtime_stream = None
        runtime_cleanup_succeeded = False
        finalization_succeeded = False
        reasoning_activity_cache: dict[
            tuple[Optional[str], Optional[str], Optional[str], Optional[str]],
            dict[str, Any],
        ] = {}
        try:
            agent_service = e2e_agent or MaestroAgentService(
                session_factory=activity_sessions,
                authorization_policy=authorization_policy
            )
            runtime_stream = agent_service.stream_run(
                agent_context,
                db=None,
                execution_context=execution_context,
            )
            async for event in runtime_stream:
                reasoning_cache_key = None
                activity_payload = None
                if event.event_type in {
                    AgentEventType.THOUGHT, AgentEventType.TOOL_CALL, AgentEventType.TOOL_RESULT,
                }:
                    relation, parent_sdk_trajectory_id = event_trajectory_relation(event)
                    trajectory_key = (
                        event_sdk_trajectory_id(event),
                        relation,
                        parent_sdk_trajectory_id,
                    )
                    if event.event_type in {AgentEventType.TOOL_CALL, AgentEventType.TOOL_RESULT}:
                        # A real tool boundary ends only this trajectory's
                        # segment, including streams without Step identities.
                        for key in list(reasoning_activity_cache):
                            if key[:3] == trajectory_key:
                                del reasoning_activity_cache[key]
                    else:
                        reasoning_cache_key = (
                            *trajectory_key,
                            # Deltas of one Step share an envelope; a later Step
                            # must keep its own identity and position after tools.
                            event.payload.get("step_id"),
                        )
                        activity_payload = reasoning_activity_cache.get(reasoning_cache_key)

                if activity_payload is None:
                    if event.event_type is AgentEventType.THOUGHT and not event.payload.get("step_id"):
                        event = AgentEvent(
                            event.event_type,
                            {**event.payload, "step_id": f"reasoning:{uuid4().hex}"},
                            timestamp=event.timestamp,
                        )
                    with activity_sessions() as activity_db:
                        activity = TurnActivityService(activity_db)
                        activity_row = activity.record_event(
                            workspace_id,
                            turn_id,
                            event,
                            conversation_id=conversation_id,
                        )
                        parent_event = activity_row.turn_id == turn_id
                        if parent_event and event.event_type is AgentEventType.ERROR:
                            turn_status = "failed"
                        elif parent_event and event.event_type is AgentEventType.CHECKPOINT:
                            turn_status = "awaiting_input"
                            activity.mark_awaiting_input(
                                workspace_id,
                                turn_id,
                                conversation_id=conversation_id,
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
                        public_activity = jsonable_encoder(serialize_activity(activity_row))
                        activity_payload = {
                            "activity": public_activity,
                            # The outer identity addresses the root stream even
                            # when the persisted activity belongs to a child.
                            "turn_id": turn_id,
                            "activity_id": public_activity["id"],
                            "trajectory_id": activity_row.turn.trajectory_id,
                            **{key: public_activity[key] for key in (
                                "sequence", "created_at", "parent_turn_id",
                                "trajectory_kind", "trajectory_label",
                            )},
                        }
                    if reasoning_cache_key is not None:
                        reasoning_activity_cache[reasoning_cache_key] = activity_payload

                if (
                    event.event_type is AgentEventType.MESSAGE
                    and activity_payload.get("trajectory_kind") != "child"
                ):
                    assistant_text = _accumulate_assistant_text(assistant_text, event.payload)

                payload = public_agent_event_payload(event)
                if req.show_reasoning and event.event_type is AgentEventType.THOUGHT:
                    reasoning_text = event.payload.get("text")
                    if isinstance(reasoning_text, str) and reasoning_text.strip():
                        payload["text"] = reasoning_text[:8_000]
                        if isinstance(event.payload.get("delta"), bool):
                            payload["delta"] = event.payload["delta"]
                payload.update(activity_payload)
                yield {"event": event.event_type.value,
                       "data": json.dumps(payload, ensure_ascii=False)}
            stream_exhausted = True
        except asyncio.CancelledError:
            turn_status = "stopped"
            raise
        except Exception:
            turn_status = "failed"
            raise
        finally:
            try:
                if runtime_stream is not None:
                    await runtime_stream.aclose()
                runtime_cleanup_succeeded = True
            finally:
                try:
                    if turn_status == "awaiting_input":
                        turn_status = "failed"
                    if not stream_exhausted and turn_status == "completed":
                        turn_status = "stopped"
                    control = turn_execution_registry.get(turn_id)
                    if control is not None and control.cancel_requested:
                        turn_status = "stopped"
                    with activity_sessions() as activity_db:
                        _finalize_workspace_chat_turn(
                            activity_db,
                            conversation_cases,
                            execution_context,
                            workspace_id,
                            conversation_id,
                            turn_id,
                            turn_status,
                            assistant_text,
                        )
                    finalization_succeeded = True
                finally:
                    turn_execution_registry.unregister(turn_id)
                if runtime_cleanup_succeeded and finalization_succeeded:
                    lease.mark_consumer_finalized(turn_status)

    from sse_starlette.sse import EventSourceResponse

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
    conversation_id: str = Query(..., min_length=1),
    limit: int = Query(default=500, ge=1, le=1000),
    cursor: Optional[str] = Query(default=None, max_length=4096),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    workspace_cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
    conversation_cases: ConversationCases = Depends(get_conversation_cases),
):
    try:
        ws = workspace_cases.get(db, context, workspace_id)
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace não encontrado")
    try:
        conversation = conversation_cases.get(
            db,
            context,
            workspace_id,
            conversation_id,
        )
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    resolved_conversation_id = conversation.id
    activity_service = TurnActivityService(db)
    try:
        page = activity_service.list_history_page(
            workspace_id,
            turn_id=turn_id,
            conversation_id=resolved_conversation_id,
            limit=limit,
            cursor=cursor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Cursor de histórico inválido") from exc
    return {
        "conversation_id": resolved_conversation_id,
        "turn_id": turn_id,
        "turns": [serialize_turn(turn) for turn in page["turns"]],
        "activity": [serialize_activity(row) for row in page["activity"]],
        "has_more": page["has_more"],
        "next_cursor": page["next_cursor"],
    }




@router.get(
    "/{workspace_id}/conversations/{conversation_id}/chat",
    summary="Obter o histórico de uma conversa",
)
def get_conversation_chat(
    workspace_id: str,
    conversation_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: ConversationCases = Depends(get_conversation_cases),
):
    try:
        conversation = cases.get(
            db, context, workspace_id, conversation_id
        )
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc, not_found=True)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversa não encontrada")
    return {
        "conversation_id": conversation.id,
        "messages": [WorkspaceChatSchema.model_validate(row) for row in cases.history(db, context, workspace_id, conversation.id)],
    }




class CandidateHydrationFocusRequest(BaseModel):
    active: bool


@router.put("/{workspace_id}/candidate/{candidate_id}/hydration-focus")
def set_candidate_hydration_focus(
    workspace_id: str,
    candidate_id: int,
    request: CandidateHydrationFocusRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
    coordinator: HydrationCoordinator = Depends(get_hydration_coordinator),
):
    """Update a local selection preference without waking deferred work."""
    try:
        candidate = cases.candidate_read_snapshot(db, context, workspace_id, candidate_id)
    except (AuthorizationDenied, ValueError) as exc:
        _raise_case_error(exc)
    if candidate is None:
        raise HTTPException(status_code=404, detail="Candidato não encontrado neste Workspace")
    if request.active:
        coordinator.focus_candidate(workspace_id, candidate_id)
        return {"updated": True}
    return {"updated": coordinator.clear_candidate_focus(workspace_id, candidate_id)}


@router.get("/{workspace_id}/candidate/{candidate_id}", summary="Obter detalhes de metadados e arquivos de um candidato")
def get_candidate_detail(
    workspace_id: str,
    candidate_id: int,
    fetch_files: bool = Query(default=False, description="Se true, inclui listagem de anexos"),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    dossier_cases: CandidateDossierCases = Depends(get_candidate_dossier_cases),
):
    try:
        detail = dossier_cases.candidate_details(
            db,
            context,
            workspace_id,
            candidate_id,
        ).to_dict()
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    except CandidateDossierNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        _raise_case_error(exc)
    except ProjectionBudgetExceeded as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ReferentialRevisionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not fetch_files:
        detail["arquivos"] = []
    return detail


@router.get(
    "/{workspace_id}/candidate/{candidate_id}/archive-manifest",
    summary="Consultar manifesto paginado dos arquivos compactados de um candidato",
)
def get_candidate_archive_manifest(
    workspace_id: str,
    candidate_id: int,
    archive_id: Optional[str] = Query(default=None),
    path: Optional[str] = Query(default=None),
    name: Optional[str] = Query(default=None),
    detected_type: Optional[str] = Query(default=None),
    source: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    dossier_cases: CandidateDossierCases = Depends(get_candidate_dossier_cases),
):
    try:
        query = ArchiveManifestQuery(
            archive_id=archive_id,
            path=path,
            name=name,
            detected_type=detected_type,
            source=source,
            status=status,
            limit=limit,
            cursor=cursor,
        )
        return dossier_cases.archive_manifest_page(
            db,
            context,
            workspace_id,
            candidate_id,
            query,
        ).to_dict()
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    except CandidateDossierNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        _raise_case_error(exc)
    except ProjectionBudgetExceeded as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ReferentialRevisionConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

class DocumentExportRequest(BaseModel):
    scope: Literal["analyzed", "selected"]
    candidate_ids: List[int] = Field(default_factory=list)


@router.post(
    "/{workspace_id}/document-exports",
    status_code=202,
    summary="Iniciar exportação coletiva de documentos do Workspace",
)
def create_document_export(
    workspace_id: str,
    req: DocumentExportRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    workspace_cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
    exports: WorkspaceDocumentExportService = Depends(get_document_export_service),
):
    from app.services.workspace_document_export import (
        DocumentExportEmpty,
        DocumentExportLimitExceeded,
        DocumentExportSelectionInvalid,
    )

    try:
        if workspace_cases.get(db, context, workspace_id) is None:
            raise HTTPException(status_code=404, detail="Workspace não encontrado")
    except AuthorizationDenied as exc:
        _raise_case_error(exc)

    try:
        job, created = exports.create_export(
            db,
            workspace_id,
            scope=req.scope,
            candidate_ids=req.candidate_ids,
        )
    except DocumentExportLimitExceeded as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except DocumentExportEmpty as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DocumentExportSelectionInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return exports.serialize(job, reused=not created)


@router.get(
    "/{workspace_id}/document-exports/{export_id}",
    summary="Consultar progresso de uma exportação coletiva",
)
def get_document_export(
    workspace_id: str,
    export_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    workspace_cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
    exports: WorkspaceDocumentExportService = Depends(get_document_export_service),
):
    try:
        if workspace_cases.get(db, context, workspace_id) is None:
            raise HTTPException(status_code=404, detail="Workspace não encontrado")
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    job = exports.get_export(db, workspace_id, export_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Exportação não encontrada")
    return exports.serialize(job)


@router.get(
    "/{workspace_id}/document-exports/{export_id}/download",
    summary="Baixar o ZIP concluído por meio do backend autenticado",
)
def download_document_export(
    workspace_id: str,
    export_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    workspace_cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
    exports: WorkspaceDocumentExportService = Depends(get_document_export_service),
    artifacts: DocumentExportArtifactClient = Depends(get_document_export_artifact_client),
):
    from app.db.workspace_document_export_models import WorkspaceDocumentExport
    from app.services.document_export_artifact_client import (
        DocumentExportArtifactUnavailable,
        DocumentExportWorkerUnavailable,
    )

    try:
        if workspace_cases.get(db, context, workspace_id) is None:
            raise HTTPException(status_code=404, detail="Workspace não encontrado")
    except AuthorizationDenied as exc:
        _raise_case_error(exc)

    job = exports.get_export(db, workspace_id, export_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Exportação não encontrada")
    if job.status == "expired":
        raise HTTPException(status_code=410, detail="O pacote ZIP expirou.")
    if job.status == "failed":
        raise HTTPException(status_code=409, detail=job.error or "A exportação falhou.")
    if job.status not in {"completed", "completed_partial"} or not job.artifact_key:
        raise HTTPException(status_code=409, detail="A exportação ainda está em processamento.")

    job_id = job.id
    filename = job.filename or f"workspace_{workspace_id[:8]}_documentos.zip"
    short_session = _short_session_factory(db)
    try:
        response = artifacts.open(job_id)
    except DocumentExportArtifactUnavailable as exc:
        with short_session() as short_db:
            current = short_db.get(WorkspaceDocumentExport, job_id)
            if current is not None and current.status in {"completed", "completed_partial"}:
                current.status = "expired"
                short_db.commit()
        raise HTTPException(status_code=410, detail=str(exc)) from exc
    except DocumentExportWorkerUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"'
    }
    if response.headers.get("Content-Length"):
        headers["Content-Length"] = response.headers["Content-Length"]
    return StreamingResponse(
        artifacts.iter_content(response),
        media_type="application/zip",
        headers=headers,
    )


@router.get("/{workspace_id}/candidate/{candidate_id}/download-files", summary="Baixar e compactar (ZIP) todos os arquivos anexos de uma contratação")
def download_candidate_files_zip(
    workspace_id: str,
    candidate_id: int,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    workspace_cases: WorkspaceLifecycleCases = Depends(get_workspace_cases),
    downloads: WorkspaceDocumentDownloadService = Depends(get_document_download_service),
):
    try:
        if workspace_cases.get_candidate(db, context, workspace_id, candidate_id) is None:
            raise HTTPException(status_code=404, detail="Candidato não encontrado")
    except AuthorizationDenied as exc:
        _raise_case_error(exc)
    result = downloads.download_candidate_files_zip(db, workspace_id, candidate_id)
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
    reference_target_key: Optional[str] = Field(default=None, min_length=1)
    metrica_referencia: str = Field(default="mediana", description="mediana ou media")
    observacoes_usuario: Optional[str] = None
    report_observation_ids: Optional[list[str]] = None
    referential_revision: Optional[str] = Field(
        default=None, description="Revisão referencial das avaliações de comparabilidade"
    )
    objective: str = Field(
        default="neutral",
        description="neutral, upper, lower, bounded ou exploratory",
    )
    objective_threshold: Optional[float] = None
    objective_referential_revision: Optional[str] = None

class ReportExportRequest(BaseModel):
    reference_target_key: Optional[str] = Field(default=None, min_length=1)
    metrica_referencia: str = Field(default="mediana", description="mediana ou media")
    observacoes_usuario: Optional[str] = None
    report_observation_ids: Optional[list[str]] = None
    format: str = Field(default="excel", description="excel, pdf, ou json")
    referential_revision: Optional[str] = Field(
        default=None, description="Revisão referencial das avaliações de comparabilidade"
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
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_report_cases),
):
    try:
        return await cases.consolidated_report(
            db,
            context,
            workspace_id,
            metrica_ref=req.metrica_referencia,
            observacoes_usuario=req.observacoes_usuario,
            referential_revision=req.referential_revision,
            objective=req.objective,
            objective_threshold=req.objective_threshold,
            objective_referential_revision=req.objective_referential_revision,
            reference_target_key=req.reference_target_key,
            report_observation_ids=req.report_observation_ids,
        )
    except AuthorizationDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao gerar prévia do relatório: {e}") from e

@router.post("/{workspace_id}/relatorio/export", summary="Exportar o Relatório Consolidado (Excel .xlsx 3 abas, PDF ou JSON)")
async def report_export(
    workspace_id: str,
    req: ReportExportRequest,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: PriceResearchCases = Depends(get_price_report_cases),
    issued_reports: IssuedReportCases = Depends(get_issued_report_cases),
):
    try:
        data = await cases.consolidated_report(
            db,
            context,
            workspace_id,
            metrica_ref=req.metrica_referencia,
            observacoes_usuario=req.observacoes_usuario,
            referential_revision=req.referential_revision,
            objective=req.objective,
            objective_threshold=req.objective_threshold,
            objective_referential_revision=req.objective_referential_revision,
            reference_target_key=req.reference_target_key,
            report_observation_ids=req.report_observation_ids,
        )
        content, media_type, extension = cases.render_report_export(
            context, workspace_id, data, req.format
        )
        filename = f"Relatorio_Pesquisa_Mercado_{workspace_id[:8]}.{extension}"
        issued_report_id = None
        if extension == "pdf":
            issued = issued_reports.record_pdf(
                db,
                context,
                workspace_id,
                content,
                filename=filename,
                media_type=media_type,
                query=req.model_dump(exclude={"format"}),
                report_context={
                    "descricao_necessidade": data.get("descricao_necessidade"),
                    "data_geracao": data.get("data_geracao"),
                    "referential_revision": data.get("referential_revision"),
                    "reference_target_key": data.get("reference_target_key"),
                    "research_result": data.get("research_result"),
                    "objective": data.get("objective"),
                    "objective_threshold": data.get("objective_threshold"),
                    "estimator": data.get("estimator"),
                    "analysis_criteria": data.get("analysis_criteria"),
                    "primary_observation_ids": [row["observation_id"] for row in data.get("itens_tabela", []) if row.get("primary_sample")],
                },
            )
            issued_report_id = issued["id"]
        headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
        if issued_report_id is not None:
            headers["X-Issued-Report-Id"] = issued_report_id
        return Response(
            content=content,
            media_type=media_type,
            headers=headers,
        )
    except AuthorizationDenied as e:
        raise HTTPException(status_code=403, detail=str(e)) from e
    except ValueError as e:
        if "Formato de exportação" in str(e):
            raise HTTPException(status_code=400, detail=str(e)) from e
        raise HTTPException(status_code=404, detail=str(e)) from e
    except Exception as e:
        logger.exception("Erro ao exportar relatorio:")
        raise HTTPException(status_code=500, detail=f"Erro ao exportar relatório: {e}") from e


@router.get(
    "/{workspace_id}/relatorio/pdfs-emitidos",
    summary="Listar PDFs efetivamente emitidos para o workspace",
)
def list_issued_report_pdfs(
    workspace_id: str,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: IssuedReportCases = Depends(get_issued_report_cases),
):
    try:
        return cases.list_history(
            db, context, workspace_id, limit=limit, offset=offset
        )
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get(
    "/{workspace_id}/relatorio/pdfs-emitidos/{report_id}/download",
    summary="Baixar os bytes originais de um PDF emitido",
)
def download_issued_report_pdf(
    workspace_id: str,
    report_id: str,
    db: Session = Depends(get_db),
    context: ExecutionContext = Depends(get_execution_context),
    cases: IssuedReportCases = Depends(get_issued_report_cases),
):
    try:
        metadata, content = cases.download(db, context, workspace_id, report_id)
    except AuthorizationDenied as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    filename = str(metadata["filename"]).replace("\r", "").replace("\n", "").replace('"', "")
    return Response(
        content=content,
        media_type=metadata["media_type"],
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-SHA256": metadata["sha256"],
        },
    )

